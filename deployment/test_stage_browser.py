"""Offline browser acceptance. Browser receives only the real Product session cookie."""

import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from deployment.test_staging import (
    ORIGIN,
    Accounts,
    Grant,
    login,
    stack,
)

PUBLIC = "https://public.example.test"


def test_workspace_browser(tmp_path):
    shutil.copytree("components/product/ui", tmp_path / "components/product/ui")
    subprocess.run(
        ["node", Path("deployment/static.mjs").resolve()],
        cwd=tmp_path,
        env={
            **os.environ,
            "KESTREL_PUBLIC_STAGING": "1",
            "KESTREL_CONSOLE_ORIGIN": ORIGIN,
        },
        check=True,
    )
    app, _, _, credentials = stack(tmp_path)
    accounts = Accounts(tmp_path / "product/accounts.sqlite3", "admin", credentials)
    accounts.change("admin", Grant(subject="alice", role="viewer", generation=0))
    with sync_playwright() as driver, TestClient(app, base_url=ORIGIN) as client:
        browser = driver.chromium.launch(args=["--enable-unsafe-swiftshader"])
        for width, height, subject in [(1440, 900, "admin"), (390, 844, "alice")]:
            page = browser.new_page(viewport={"width": width, "height": height})
            errors = []
            page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))

            def serve(route, _request=None, subject=subject):
                req = route.request
                if req.url.startswith(PUBLIC + "/"):
                    path = urlsplit(req.url).path.lstrip("/") or "index.html"
                    assert ".." not in path
                    file = tmp_path / "dist" / path
                    if file.is_file():
                        return route.fulfill(path=file)
                    return route.fulfill(status=404)
                assert req.url.startswith(ORIGIN + "/")
                client.cookies.clear()
                if req.url == ORIGIN + "/auth/google":
                    # Simulate the external round-trip in TestClient, then let
                    # Chromium send the resulting HttpOnly cookie on every API call.
                    assert login(client, subject)[0] == "/"
                    sid = client.cookies["kestrel_session"]
                    return route.fulfill(
                        status=200,
                        content_type="text/html",
                        headers={
                            "Set-Cookie": f"kestrel_session={sid}; Secure; HttpOnly; SameSite=Strict; Path=/"
                        },
                        body='<a href="/">Return to console</a>',
                    )
                response = client.request(
                    req.method,
                    req.url,
                    headers=req.all_headers(),
                    content=req.post_data_buffer,
                    follow_redirects=False,
                )
                route.fulfill(
                    status=response.status_code,
                    body=response.content,
                    headers=dict(response.headers),
                )

            page.route("**/*", serve)
            page.goto(PUBLIC)
            expect(page.locator(".headerCta")).to_have_attribute("href", ORIGIN + "/")
            page.goto(ORIGIN + "/")
            expect(page.locator("#originBanner")).to_contain_text("Execution blocked")
            expect(page.locator("#tokenInput")).to_have_count(0)
            page.locator(".googleSignIn").click()
            page.get_by_text("Return to console").click()
            content = page.locator("#content")
            expect(content).to_contain_text("Service status")
            if subject == "admin":
                expect(content).to_contain_text("Account administration")
                page.get_by_label("Role for bob").select_option("viewer")
                page.locator("tr").filter(has_text="bob").get_by_text("Apply").click()
                expect(
                    page.locator("tr").filter(has_text="bob").first.locator("td").nth(1)
                ).to_have_text("viewer")
            else:
                expect(content).to_contain_text("alpha-read")
                expect(content).not_to_contain_text("beta-read")
                expect(content).not_to_contain_text("Account administration")
                page.goto(ORIGIN + "/#/onboarding")
                expect(page.locator("#authz")).to_have_count(0)
            assert all(t not in page.content() for t in credentials.values())
            assert not page.evaluate(
                "document.cookie || localStorage.length || sessionStorage.length"
            )
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth + 1"
            )
            page.get_by_role("button", name="Sign out").click()
            expect(page.locator(".googleSignIn")).to_be_visible()
            assert not errors, errors
            page.close()
        browser.close()
