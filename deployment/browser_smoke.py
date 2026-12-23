"""Offline Chromium smoke test. Run from repo root after node deployment/static.mjs."""

import json
import mimetypes
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path("components/product").resolve()))
from demo_runtime import configuration, fixture_app
from server.app import create_app

PUBLIC = "https://public.example.test"
CONSOLE = "https://operator.example.test"
ORIGIN = os.environ.get("KESTREL_CONSOLE_ORIGIN")
LOGIN_LINK = ORIGIN + "/#/login" if ORIGIN else "/unavailable.html"
DIST = Path("dist")
HEADERS = {
    h["key"]: h["value"]
    for h in json.loads(Path("vercel.json").read_text())["headers"][0]["headers"]
}


def public_page(browser, width, height):
    page = browser.new_page(viewport={"width": width, "height": height})
    errors = []
    seen = set()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "console", lambda msg: errors.append(msg.text) if msg.type == "error" else None
    )

    def serve(route):
        url = urlsplit(route.request.url)
        path = url.path.lstrip("/") or "index.html"
        seen.add(path)
        if (
            url.hostname != "public.example.test"
            or ".." in path
            or not (DIST / path).is_file()
        ):
            errors.append(path)
            route.abort()
            return
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if path.endswith(".js"):
            mime = "text/javascript"
        route.fulfill(
            body=(DIST / path).read_bytes(), content_type=mime, headers=HEADERS
        )

    page.route("**/*", serve)
    page.goto(PUBLIC)
    expect(page.locator("#siteStatus")).to_contain_text("PUBLIC SYNTHETIC DEMO")
    expect(page.locator(".headerCta")).to_have_attribute("href", LOGIN_LINK)
    expect(page.locator('a[href="/presentation.html"]')).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    if width > 700:
        expect(page.locator("#birdStage.webglReady canvas")).to_be_visible(
            timeout=15000
        )
        page.locator('[data-stage="4"]').click()
        expect(page.locator(".orbital .orbitCanvas")).to_be_visible()
        page.locator('[data-policy="5"]').click()
        expect(page.locator(".wardenCore.webglReady canvas")).to_be_visible()
        page.get_by_role("button", name="3D view").click()
        expect(page.locator(".graph3DViewport canvas")).to_be_visible()
    else:
        page.locator(".menuToggle").click()
        page.locator('#siteNav a[href="#capabilities"]').click()
        expect(page.locator(".menuToggle")).to_have_attribute("aria-expanded", "false")
    page.locator('a[href="/demo.html"]').first.click()
    expect(page).to_have_url(PUBLIC + "/demo.html")
    expect(page.locator(".demoNav a").last).to_have_attribute("href", LOGIN_LINK)
    page.get_by_role("tab", name="API inventory").click()
    expect(page.locator("#demoPanel")).to_contain_text("Synthetic API inventory")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    if not ORIGIN:
        page.locator(".demoFooter a").last.click()
        expect(page).to_have_url(PUBLIC + "/unavailable.html")
        expect(page.get_by_role("heading")).to_have_text("Demo backend unavailable")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    page.goto(PUBLIC + "/404.html")
    expect(page.get_by_role("heading")).to_have_text("Page not found")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert any(p.endswith(".woff2") for p in seen)
    assert not errors, errors
    print(f"{width}x{height} public tour passed ({len(seen)} resources)")
    page.close()


def check_reports(page, run_id, revision, finding=None):
    downloads = {}
    for label, extension in (("JSON", "json"), ("Markdown", "md")):
        link = page.get_by_role("link", name="Download " + label, exact=True)
        expect(link).to_have_attribute(
            "href", f"/api/v1/runs/{run_id}/report.{extension}"
        )
        filename = f"kestrel-report-{run_id}.{extension}"
        expect(link).to_be_visible()
        expect(link).to_have_attribute("download", filename)
        # Native downloads bypass Chromium's offline page routing. Fetch the actual
        # link in the browser with its own session and verify the attachment.
        status, disposition, body = link.evaluate(
            """async link => {
                const response = await fetch(link.href);
                return [response.status, response.headers.get('Content-Disposition'),
                        await response.text()];
            }"""
        )
        assert status == 200 and disposition == f'attachment; filename="{filename}"'
        downloads[extension] = body

    report = json.loads(downloads["json"])
    markdown = downloads["md"]
    assert report["product"]["data_origin"] == "STANDALONE FIXTURE — NOT LIVE"
    run = report["run"]["data"]
    assert run["run_id"] == run_id and run["target_ref"] == "lab-1"
    assert run["status"] == "completed" and run["stage"] == "REPORT"
    assert run["revision"] == revision
    assert f"- Run: {run_id} — target lab-1 @ {revision}" in markdown
    assert "- Status: completed (stage REPORT)" in markdown
    if finding:
        (result,) = report["retest_results"]["data"]["items"]
        assert result["finding_id"] == finding and result["outcome"] == "fixed"
        assert result["previous_revision"] == "r1" and result["revision"] == "r2"
        assert f"Original finding: {finding}" in markdown
        assert "Outcome: **fixed**" in markdown


def console_page(browser):
    token = secrets.token_urlsafe(32)
    settings = configuration(
        {
            "RENDER_EXTERNAL_HOSTNAME": "operator.example.test",
            "KESTREL_DEMO_TOKEN": token,
        }
    )
    fixture = fixture_app(token)
    fixture.state.fixture.step_seconds = 0
    app = create_app(settings, transport=httpx.ASGITransport(app=fixture))
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    with TestClient(app, base_url=CONSOLE) as client:

        def serve(route):
            req = route.request
            assert req.url.startswith(CONSOLE + "/")
            client.cookies.clear()  # The browser must supply its own session cookie.
            response = client.request(
                req.method,
                req.url,
                headers=req.all_headers(),
                content=req.post_data_buffer,
            )
            route.fulfill(
                status=response.status_code,
                body=response.content,
                headers=dict(response.headers),
            )

        page.route("**/*", serve)
        page.goto(CONSOLE + "/#/login")
        expect(page.locator("#originBanner")).to_contain_text(
            "STANDALONE FIXTURE — NOT LIVE"
        )
        page.fill("#tokenInput", token)
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page.locator("#authBox")).to_contain_text("Console access")
        assert not page.evaluate(
            "localStorage.length || sessionStorage.length || document.cookie"
        )
        assert token not in page.content()
        nav = page.locator("#nav")
        nav.get_by_role("link", name="Targets & Runs").click()
        page.check("#authz")
        page.get_by_role("button", name="Register target metadata").click()
        expect(page.locator("#content")).to_contain_text(
            "Controller recorded target lab-1"
        )
        page.get_by_role("button", name="Start run").click()
        expect(page.locator("#content")).to_contain_text(
            "Controller accepted run fx-run-0001"
        )
        page.get_by_role("link", name="Watch synthetic run").click()
        expect(page.locator("#content")).to_contain_text("awaiting_approval")
        nav.get_by_role("link", name="Warden Safety Center").click()
        page.get_by_role("button", name="Approve this digest").click()
        expect(page.locator("#content")).to_contain_text('Warden recorded "approve"')
        expect(page.locator("#content")).to_contain_text("Run status: completed")
        expect(page.locator("#content")).to_contain_text("Integrity: valid")
        nav.get_by_role("link", name="API Inventory").click()
        expect(
            page.get_by_role("searchbox", name="Search endpoint paths")
        ).to_be_visible()
        nav.get_by_role("link", name="Reports").click()
        check_reports(page, "fx-run-0001", "r1")

        # The hosted fixture advances r1 automatically; the browser never deploys.
        nav.get_by_role("link", name="Findings").click()
        finding = "fx-finding-fx-run-0001-1"
        page.locator(f'a[href$="&id={finding}"]').click()
        page.get_by_role("link", name="Request retest").click()
        expect(page.locator("#rtFinding")).to_have_value(finding)
        expect(page.locator("#rtRevision")).to_have_value("r2")
        page.get_by_role("button", name="Request retest").click()
        page.get_by_role("link", name="Watch retest run").click()
        expect(page.locator("#content")).to_contain_text(f"{finding}: fixed (r1 → r2)")
        page.get_by_role("link", name="Open retest report").click()
        check_reports(page, "fx-run-0002", "r2", finding)
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        page.get_by_role("button", name="Sign out", exact=True).click()
        expect(page).to_have_url(CONSOLE + "/landing.html")
        assert not any(c["name"] == "kestrel_session" for c in page.context.cookies())
        page.goto(CONSOLE + "/#/login")
        expect(page.locator("#tokenInput")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        page.fill("#tokenInput", token)
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page.locator(".overviewRecent")).to_contain_text("fx-run-0002")
        nav.get_by_role("link", name="Targets & Runs").click()
        expect(page.locator("#tTarget")).to_have_value("lab-2")
        page.fill("#tTarget", "lab-1")
        page.get_by_role("button", name="Use existing target").click()
        expect(page.locator("#rRevision")).to_have_value("r2")
        page.get_by_role("button", name="Sign out", exact=True).click()
        expect(page).to_have_url(CONSOLE + "/landing.html")
        assert not errors, errors
        page.close()
        print("Browser sign-in, approval, r1/r2 exports, retest and logout passed")


with sync_playwright() as p:
    browser = p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    try:
        public_page(browser, 390, 844)
        public_page(browser, 1440, 900)
        console_page(browser)
    finally:
        browser.close()
