"""Offline Chromium smoke test. Run from repo root after node deployment/static.mjs."""

import json
import mimetypes
import secrets
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path("components/product").resolve()))
from demo_runtime import configuration, fixture_app  # noqa: E402
from server.app import create_app  # noqa: E402

PUBLIC = "https://public.example.test"
CONSOLE = "https://operator.example.test"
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
    expect(page.locator(".headerCta")).to_have_attribute("href", "/unavailable.html")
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
    for path in ("demo.html", "presentation.html", "unavailable.html", "404.html"):
        page.goto(PUBLIC + "/" + path)
        if path == "demo.html":
            page.locator("#demoTabInventory").click()
            expect(page.locator("#demoPanel")).to_contain_text(
                "Synthetic API inventory"
            )
        if path == "presentation.html":
            page.locator("#next").click()
            expect(page.locator("#slideCount")).to_have_text("02 / 08")
        assert page.evaluate(
            "document.documentElement.scrollWidth <= innerWidth + 1"
        ), path
    assert any(p.endswith(".woff2") for p in seen)
    assert not errors, errors
    print(f"{width}x{height} public tour passed ({len(seen)} resources)")
    page.close()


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
        page.goto(CONSOLE + "/")
        page.fill("#tokenInput", token)
        page.get_by_role("button", name="Sign in").click()
        expect(page.locator("#authBox")).to_contain_text("Scoped token session")
        assert not page.evaluate(
            "localStorage.length || sessionStorage.length || document.cookie"
        )
        assert token not in page.content()
        page.goto(CONSOLE + "/#/onboarding")
        page.check("#authz")
        page.get_by_role("button", name="Register target metadata").click()
        expect(page.locator("#content")).to_contain_text(
            "Controller recorded target lab-1"
        )
        page.get_by_role("button", name="Start run").click()
        expect(page.locator("#content")).to_contain_text(
            "Controller accepted run fx-run-0001"
        )
        page.goto(CONSOLE + "/#/warden?run=fx-run-0001")
        page.get_by_role("button", name="Approve this digest").click()
        expect(page.locator("#content")).to_contain_text('Warden recorded "approve"')
        for path in ("inventory", "findings", "reports"):
            page.goto(CONSOLE + "/#/" + path + "?run=fx-run-0001")
            expect(page.locator("#content h1")).to_be_visible()
            expect(page.locator("#content")).not_to_contain_text("Page failed to load")
        page.goto(CONSOLE + "/#/retest?finding=fx-finding-fx-run-0001-1")
        expect(page.locator("#rtRevision")).to_have_value("r2")
        page.get_by_role("button", name="Request retest").click()
        expect(page.locator("#content")).to_contain_text(
            "Controller accepted retest run"
        )
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        assert not errors, errors
        page.close()
        print("Browser cookie, approval and revision retest passed")


with sync_playwright() as p:
    browser = p.chromium.launch(args=["--enable-unsafe-swiftshader"])
    try:
        public_page(browser, 390, 844)
        public_page(browser, 1440, 900)
        console_page(browser)
    finally:
        browser.close()
