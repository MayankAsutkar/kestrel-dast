"""Workspace API tests with real PostgreSQL and in-process HTTPS clients only."""

import os
import socket
from urllib.parse import urlencode, urlsplit
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

psycopg = pytest.importorskip("psycopg")
pytest.importorskip("argon2")
from workspace.app import LIMIT, create_app  # noqa: E402
from workspace.db import connect  # noqa: E402

ORIGIN = "https://operator.test"
AUTH = "/api/auth/"
PROJECTS = "/api/projects"
USER = {"username": "project-owner", "password": "private test password"}
PROJECT = {"name": "Travel desk", "revision": "r1", "description": "Inventory review"}
ENDPOINT = {"method": "GET", "path": "/journeys/{id}", "classification": "active"}
FINDING = {"title": "Fix stale documentation", "severity": "low", "remediation": "Publish a new guide"}


def application():
    return create_app(origin=ORIGIN, revision="local")


def browser(app):
    return TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})


@pytest.fixture
def app(monkeypatch):
    dsn = os.environ.get("KESTREL_TEST_DATABASE_URL", "").strip()
    if not dsn:
        pytest.skip("No local KESTREL_TEST_DATABASE_URL configured")
    parts = urlsplit(dsn)
    if parts.hostname not in {"localhost", "::1", "127.0.0.1"} or parts.query or parts.fragment:
        pytest.fail("Provide an isolated loopback test database URL without query options.")
    schema = "projects_test_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(psycopg.sql.SQL("CREATE SCHEMA {}").format(psycopg.sql.Identifier(schema)))
        try:
            monkeypatch.setenv("DATABASE_URL", dsn + "?" + urlencode({"options": f"-csearch_path={schema}"}))
            with connect() as conn:
                assert conn.execute("SELECT current_schema() AS s").fetchone()["s"] == schema
            yield application()
        finally:
            admin.execute(psycopg.sql.SQL("DROP SCHEMA {} CASCADE").format(psycopg.sql.Identifier(schema)))


def sign_in(client, action="signup", account=USER):
    result = client.post(AUTH + action, json=account)
    assert result.status_code == 200
    client.headers["X-Kestrel-CSRF"] = result.json()["csrf"]


@pytest.fixture
def owner(app):
    with browser(app) as client:
        sign_in(client)
        yield client


def create(client):
    response = client.post(PROJECTS, json=PROJECT)
    assert response.status_code == 201
    data = response.json()
    assert data["version"] == 1 and data["history"][0]["action"] == "Project created"
    return PROJECTS + "/" + data["id"]


def update(client, path, version, fields):
    result = client.post(path, json={"version": version, **fields})
    assert result.status_code == 200, result.text
    assert result.json()["version"] == version + 1
    return result.json()


def test_capacity_does_not_block_existing_users_or_leave_partial_edits(app, owner, monkeypatch):
    monkeypatch.setattr("workspace.auth.MAX_USERS", 1)
    with browser(app) as other:
        result = other.post(AUTH + "signup", json=USER | {"username": "second-user"})
        assert result.status_code == 503
        sign_in(other, "login")
    path = create(owner)
    original = owner.get(path).json()
    monkeypatch.setattr("workspace.projects.ACCOUNT_BYTES", 1)
    assert owner.post(path + "/findings", json={"version": 1, **FINDING}).status_code == 422
    assert owner.post(PROJECTS, json=PROJECT).status_code == 422
    assert owner.get(path).json() == original
    assert len(owner.get(PROJECTS).json()) == 1
    assert owner.post(path + "/delete", json={"version": 1, "confirm": PROJECT["name"]}).status_code == 200


def test_workspace_admission_and_origin(app):
    with TestClient(app, base_url=ORIGIN) as client:
        ready = client.get("/api/ready")
        assert ready.json() == {"ready": True, "mode": "workspace", "revision": "local"}
        assert "no-store" in ready.headers["Cache-Control"]
        assert "connect-src 'self'" in ready.headers["Content-Security-Policy"]
        assert client.get(PROJECTS).status_code == 401
        assert client.get(PROJECTS, headers={"Host": "other.test"}).status_code == 400
        assert client.post(PROJECTS, json=PROJECT, headers={"Origin": ORIGIN}).status_code == 401
        for headers in ({}, {"Origin": "https://other.test"}, [("Origin", ORIGIN)] * 2):
            assert client.post(AUTH + "signup", json=USER, headers=headers).status_code == 403
        client.headers["Origin"] = ORIGIN
        token = client.post(AUTH + "signup", json=USER).json()["csrf"]
        assert client.post(PROJECTS, json=PROJECT).status_code == 403
        client.headers["X-Kestrel-CSRF"] = token
        assert (
            client.post(PROJECTS, json=PROJECT, headers={"Origin": "https://other.test"}).status_code == 403
        )
        assert client.post(PROJECTS, content="{}").status_code == 415
        assert client.post(PROJECTS, json={"name": "x" * 32768}).status_code == 413
        assert client.get(PROJECTS).json() == []


def test_project_isolation_and_account_deletion(app, owner):
    path = create(owner)
    item = update(owner, path + "/findings", 1, FINDING)
    with browser(app) as second:
        sign_in(second, account=USER | {"username": "another-owner"})
        assert second.get(PROJECTS).json() == []
        for suffix in ("", "/report.json", "/report.md"):
            assert second.get(path + suffix).status_code == 404
        for suffix, fields in (
            ("/edit", PROJECT),
            ("/endpoints", ENDPOINT),
            ("/findings", FINDING),
            ("/delete", {"confirm": PROJECT["name"]}),
        ):
            assert second.post(path + suffix, json={"version": 2, **fields}).status_code == 404
        assert owner.get(path).json() == item
        other_path = create(second)
        assert owner.post(AUTH + "delete", json={"password": USER["password"]}).status_code == 200
        assert second.get(other_path).status_code == 200
        with connect() as conn:
            assert conn.execute("SELECT id FROM ws_projects").fetchall() == [
                {"id": UUID(other_path.split("/")[-1])}
            ]


def test_project_persists_across_server_restart_and_sign_in(owner):
    path = create(owner)
    updated = update(owner, path + "/edit", 1, PROJECT | {"revision": "r2"})
    assert "r1 → r2" in updated["history"][0]["detail"]
    with browser(application()) as fresh:
        fresh.cookies.update(owner.cookies)
        assert fresh.get(path).json() == updated
        assert owner.post(AUTH + "logout", json={}).status_code == 200
        assert fresh.get(path).status_code == 401
        sign_in(fresh, "login")
        assert fresh.get(path).json() == updated
        assert fresh.get(PROJECTS).json()[0]["name"] == PROJECT["name"]


def test_version_conflicts_inventory_finding_lifecycle_and_delete_confirmation(owner):
    path = create(owner)
    current = update(owner, path + "/endpoints", 1, ENDPOINT)
    assert current["endpoints"][0]["origin"] == "Manual entry"
    assert owner.post(path + "/edit", json=PROJECT | {"version": 1}).status_code == 409
    assert owner.post(path + "/endpoints", json=ENDPOINT | {"version": 2}).status_code == 409
    assert owner.get(path).json() == current
    added = update(owner, path + "/findings", 2, FINDING)
    finding = added["findings"][0]
    assert finding["status"] == "open"
    review = path + "/findings/" + finding["id"]
    assert owner.post(review, json={"version": 3, "status": "reopened", "note": "Early"}).status_code == 422
    for version, status in enumerate(("in_review", "resolved", "reopened"), 3):
        item = update(owner, review, version, {"status": status, "note": "Reviewed guide"})
        assert item["findings"][0]["status"] == status
        assert "Reviewed guide" in item["history"][0]["detail"]
        assert owner.get(PROJECTS).json()[0]["unresolved"] == int(status != "resolved")
        if status == "resolved":
            assert (
                owner.post(review, json={"version": 5, "status": "open", "note": "Skip"}).status_code == 422
            )
    confirm = {"version": 6, "confirm": PROJECT["name"]}
    assert owner.post(path + "/delete", json=confirm | {"version": 3}).status_code == 409
    assert owner.post(path + "/delete", json=confirm | {"confirm": "other"}).status_code == 422
    assert owner.get(path).json()["version"] == 6
    assert owner.post(path + "/delete", json=confirm).json() == {"deleted": True}
    assert owner.get(path).status_code == 404
    assert owner.get(PROJECTS).json() == []


def test_openapi_import_projects_paths_only_and_never_dereferences(owner, monkeypatch):
    path = create(owner)
    document = {
        "openapi": "3.1.0",
        "info": {"version": "r5"},
        "servers": [{"url": "https://unused.invalid"}],
        "paths": {
            "/trips": {"get": {"summary": "unused metadata"}, "post": {}},
            "/external": {"$ref": "https://unused.invalid/external.json"},
        },
    }
    original = socket.getaddrinfo

    def local_only(host, *args, **kwargs):
        if host not in {"127.0.0.1", "localhost", "::1"}:
            pytest.fail("Document import attempted an external lookup.")
        return original(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", local_only)
    for version in (1, 2):
        data = update(owner, path + "/import", version, {"document": document})
        assert sorted((row["method"], row["path"]) for row in data["endpoints"]) == [
            ("GET", "/trips"),
            ("POST", "/trips"),
        ]
        assert "unused" not in str(data)
    for invalid in (
        {"unrecognized": "private-value"},
        document | {"paths": {"/trips?secret=private-value": {"get": {}}}},
        document | {"paths": {f"/items/{i}": {"post": {}} for i in range(201)}},
    ):
        result = owner.post(path + "/import", json={"document": invalid, "version": 3})
        assert result.status_code == 422 and "private-value" not in result.text
    large = {"document": {"value": "x" * LIMIT}, "version": 3}
    assert owner.post(path + "/import", json=large).status_code == 413
    assert owner.get(path).json()["version"] == 3


def test_product_import_and_sanitized_workspace_export_round_trip(owner, harness):
    harness.login()
    run = harness.start_run()
    assert harness.approve(run).status_code == 200
    product = harness.client.get(f"/api/v1/runs/{run}/report.json").json()
    product["audit"] = {"raw": "do-not-copy"}
    path = create(owner)
    imported = update(owner, path + "/import", 1, {"document": product})
    assert imported["endpoints"] and imported["findings"]
    assert all(item["origin"] == "Synthetic fixture" for item in imported["findings"])
    assert "do-not-copy" not in str(imported)
    changed = update(
        owner, path + "/findings", 2, FINDING | {"detail": "Bearer private-canary-value <script>"}
    )
    assert "private-canary-value" not in str(changed)
    assert "[REDACTED]" in changed["findings"][-1]["detail"]
    for extension, media in (("json", "application/json"), ("md", "text/markdown")):
        response = owner.get(path + "/report." + extension)
        assert response.status_code == 200 and response.headers["content-type"].startswith(media)
        assert (
            response.headers["content-disposition"]
            == f'attachment; filename="kestrel-{changed["id"]}.{extension}"'
        )
        assert "private-canary-value" not in response.text and "do-not-copy" not in response.text
        assert "Synthetic fixture" in response.text and USER["username"] not in response.text
        if extension == "json":
            snapshot = response.json()
            assert snapshot["report_schema"] == "kestrel.workspace.report"
            assert not {"owner", "version", "id", "csrf"}.intersection(snapshot)
        else:
            assert "<script>" not in response.text and "&lt;script&gt;" in response.text
    destination = create(owner)
    restored = update(owner, destination + "/import", 1, {"document": snapshot})
    assert len(restored["findings"]) == len(changed["findings"])
    assert restored["findings"][-1]["id"] != changed["findings"][-1]["id"]
    assert [row["action"] for row in restored["history"]] == ["Document imported", "Project created"]
