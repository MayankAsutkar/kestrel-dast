"""Offline Chromium workspace check using a disposable schema on local PostgreSQL."""

import json
import os
import secrets
import shutil
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

PRODUCT = Path(__file__).resolve().parents[1] / "components/product"
sys.path.insert(0, str(PRODUCT))
from workspace.app import create_app
from workspace.auth import COOKIE
from workspace.db import connect

ORIGIN = "https://workspace.example.test"


@contextmanager
def isolated_database():
    dsn = os.environ.get("KESTREL_TEST_DATABASE_URL", "").strip()
    parts = urlsplit(dsn)
    if (
        parts.scheme not in {"postgresql", "postgres"}
        or parts.hostname not in {"localhost", "127.0.0.1", "::1"}
        or parts.query
        or parts.fragment
        or os.getenv("PGHOSTADDR")
        or os.getenv("PGSERVICE")
    ):
        raise RuntimeError(
            "Set KESTREL_TEST_DATABASE_URL to a loopback PostgreSQL URL without options."
        )
    schema = "browser_test_" + uuid4().hex
    name = psycopg.sql.Identifier(schema)
    with psycopg.connect(dsn, autocommit=True, connect_timeout=5) as admin:
        admin.execute(psycopg.sql.SQL("CREATE SCHEMA {}").format(name))
        try:
            scoped = dsn + "?" + urlencode({"options": f"-csearch_path={schema}"})
            with patch.dict(os.environ, DATABASE_URL=scoped):
                with connect() as conn:
                    assert (
                        conn.execute("SELECT current_schema() AS name").fetchone()[
                            "name"
                        ]
                        == schema
                    )
                yield
        finally:
            admin.execute(psycopg.sql.SQL("DROP SCHEMA {} CASCADE").format(name))


def save_code(page):
    code = page.locator("[data-recovery-code]").inner_text()
    assert len(code) == 43
    proceed = page.get_by_role("button", name="Continue to workspace", exact=True)
    expect(proceed).to_be_disabled()
    page.get_by_role("checkbox").check()
    proceed.click()
    expect(page.get_by_role("heading", name="Projects", exact=True)).to_be_visible()
    expect(page.locator("[data-recovery-code]")).to_have_count(0)
    return code


def fit(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (
        "Horizontal overflow"
    )


def reports(page):
    # Reading the links with browser fetch keeps both attachments inside the offline router.
    for ext in ("json", "md"):
        link = page.locator(f'a[download][href$="/report.{ext}"]')
        expect(link).to_be_visible()
        status, disposition, body = link.evaluate(
            """async a => {
                const r = await fetch(a.href);
                return [r.status, r.headers.get('content-disposition'), await r.text()];
            }"""
        )
        assert status == 200 and disposition.startswith("attachment;")
        assert "Refresh service documentation" in body
        if ext == "json":
            report = json.loads(body)
            assert report["findings"][0]["status"] == "resolved"
            assert {item["path"] for item in report["endpoints"]} == {
                "/catalog",
                "/orders/{id}",
            }


def exercise(page):
    username = "review_" + secrets.token_hex(5)
    password = secrets.token_urlsafe(24)
    changed = secrets.token_urlsafe(24)
    replacement = secrets.token_urlsafe(24)
    project = "Travel desk"

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    def enter(name, value):
        page.locator(f'[name="{name}"]').fill(value)

    def tab(name):
        page.get_by_role("navigation").get_by_role(
            "link", name=name, exact=True
        ).click()

    def sign_out():
        click("Sign out")
        expect(page.locator("#ka-username")).to_be_visible()
        assert all(cookie["name"] != COOKIE for cookie in page.context.cookies())

    def sign_in(secret):
        enter("username", username)
        enter("password", secret)
        click("Sign in")
        expect(page.get_by_role("heading", name=project, exact=True)).to_be_visible()

    page.goto(ORIGIN + "/")
    click("Create account")
    fit(page)
    enter("username", username)
    enter("password", password)
    enter("confirm_password", password)
    click("Create account")
    recovery = save_code(page)
    (cookie,) = [item for item in page.context.cookies() if item["name"] == COOKIE]
    assert cookie["secure"] and cookie["httpOnly"] and cookie["sameSite"] == "Strict"
    assert not page.evaluate(
        "document.cookie || localStorage.length || sessionStorage.length"
    )
    fit(page)

    click("Create your first project")
    enter("name", project)
    enter("revision", "r1")
    click("Create project")
    expect(page.get_by_role("heading", name=project, exact=True)).to_be_visible()
    fit(page)
    tab("API inventory")
    click("+ Add endpoint")
    enter("path", "/orders/{id}")
    page.locator('[name="classification"]').select_option("active")
    click("Save endpoint")
    expect(page.get_by_text("/orders/{id}", exact=True)).to_be_visible()
    click("↑ Import JSON")
    page.locator('input[type="file"]').set_input_files(
        {
            "name": "catalog.json",
            "mimeType": "application/json",
            "buffer": b'{"openapi":"3.0.3","paths":{"/catalog":{"get":{}}}}',
        }
    )
    click("Import")
    expect(page.get_by_text("/catalog", exact=True)).to_be_visible()
    fit(page)

    tab("Findings")
    click("+ Record finding")
    enter("title", "Refresh service documentation")
    page.locator('[name="severity"]').select_option("low")
    enter("remediation", "Publish revised instructions.")
    click("Save finding")
    click("Review")
    page.locator('[name="status"]').select_option("resolved")
    enter("note", "Updated instructions reviewed.")
    click("Save review")
    expect(page.get_by_text("resolved", exact=True)).to_be_visible()
    fit(page)
    tab("Activity")
    expect(page.get_by_text("Manual review", exact=True)).to_be_visible()
    tab("Reports")
    reports(page)
    sign_out()
    sign_in(password)
    page.get_by_role("heading", name=project, exact=True).click()
    tab("Findings")
    expect(page.get_by_text("resolved", exact=True)).to_be_visible()
    page.get_by_role("link", name=username, exact=True).click()
    enter("current_password", password)
    enter("new_password", changed)
    enter("confirm_password", changed)
    click("Change password")
    expect(page.get_by_role("heading", name=project, exact=True)).to_be_visible()
    sign_out()
    sign_in(changed)
    sign_out()

    click("Forgot password?")
    enter("username", username)
    enter("recovery_code", recovery)
    enter("new_password", replacement)
    enter("confirm_password", replacement)
    click("Reset password")
    rotated = save_code(page)
    assert rotated != recovery
    sign_out()
    sign_in(replacement)
    page.get_by_role("link", name=username, exact=True).click()
    click("Delete account")
    enter("password", replacement)
    expect(
        page.get_by_role("button", name="Permanently delete account")
    ).to_be_disabled()
    click("Cancel")
    click("Delete account")
    enter("password", replacement)
    enter("confirm_username", username)
    fit(page)
    click("Permanently delete account")
    expect(page.get_by_role("button", name="Sign in", exact=True)).to_be_visible()
    assert all(cookie["name"] != COOKIE for cookie in page.context.cookies())
    with connect() as conn:
        for table in ("ws_users", "ws_projects", "ws_sessions"):
            query = psycopg.sql.SQL("SELECT 1 FROM {} LIMIT 1").format(
                psycopg.sql.Identifier(table)
            )
            assert conn.execute(query).fetchone() is None, table


def run(browser, app, width, height):
    errors = []
    context = browser.new_context(
        viewport={"width": width, "height": height}, service_workers="block"
    )
    with TestClient(app, base_url=ORIGIN) as client:

        def serve(route):
            req = route.request
            if not req.url.startswith(ORIGIN + "/"):
                errors.append("Blocked non-workspace request")
                route.abort()
                return
            client.cookies.clear()
            response = client.request(
                req.method,
                req.url,
                headers=req.all_headers(),
                content=req.post_data_buffer,
                follow_redirects=False,
            )
            if response.status_code >= 400:
                errors.append(
                    f"{req.method} {urlsplit(req.url).path} {response.status_code}"
                )
            route.fulfill(
                status=response.status_code,
                body=response.content,
                headers=dict(response.headers),
            )

        context.route("**/*", serve)
        page = context.new_page()
        page.set_default_timeout(8000)
        page.on("pageerror", lambda _: errors.append("Uncaught browser exception"))
        try:
            exercise(page)
        finally:
            context.close()
            assert not errors, errors
    print(f"{width}x{height} workspace workflow passed")


def main():
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        ui = Path(temp) / "ui"
        shutil.copytree(PRODUCT / "workspace/ui", ui)
        shutil.copytree(PRODUCT / "ui/fonts", ui / "fonts")
        for name in ("bird-blueprint.svg", "favicon.svg"):
            shutil.copyfile(PRODUCT / "ui" / name, ui / name)
        browser = pw.chromium.launch(executable_path=os.getenv("KESTREL_TEST_CHROMIUM"))
        try:
            with isolated_database():
                app = create_app(origin=ORIGIN, ui=ui, revision="local")
                for width, height in ((1440, 900), (390, 844)):
                    run(browser, app, width, height)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
