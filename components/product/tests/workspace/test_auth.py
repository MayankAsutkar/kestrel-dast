"""Run against a disposable local PostgreSQL instance via KESTREL_TEST_DATABASE_URL."""

import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

psycopg = pytest.importorskip("psycopg")
pytest.importorskip("argon2")
from workspace import auth  # noqa: E402

URL = "https://testserver"
API = "/api/auth"
PASSWORD = " an example passphrase "
NEW_PASSWORD = "replacement password 12"
ACCOUNT = {"username": "Test_User-1", "password": PASSWORD}


@pytest.fixture
def app(monkeypatch):
    dsn = os.environ.get("KESTREL_TEST_DATABASE_URL", "").strip()
    if not dsn:
        pytest.skip("No local KESTREL_TEST_DATABASE_URL configured")
    parts = urlsplit(dsn)
    if parts.hostname not in {"localhost", "::1", "127.0.0.1"} or parts.query or parts.fragment:
        pytest.fail("Provide an isolated loopback test database URL without query options.")
    # Restrict both setup and teardown to a schema created by this test.
    schema = "auth_test_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(psycopg.sql.SQL("CREATE SCHEMA {}").format(psycopg.sql.Identifier(schema)))
        try:
            monkeypatch.setenv("DATABASE_URL", dsn + "?" + urlencode({"options": f"-csearch_path={schema}"}))
            with auth.connect() as conn:
                assert conn.execute("SELECT current_schema() AS s").fetchone()["s"] == schema
                auth.init_auth(conn)
                auth.init_auth(conn)
            server = FastAPI()
            server.include_router(auth.router)

            @server.post("/private")
            def private(user: auth.User):
                return {"id": user["id"], "username": user["username"]}

            yield server
        finally:
            admin.execute(psycopg.sql.SQL("DROP SCHEMA {} CASCADE").format(psycopg.sql.Identifier(schema)))


@pytest.fixture
def client(app):
    with TestClient(app, base_url=URL) as browser:
        yield browser


def signup(browser, **changes):
    response = browser.post(API + "/signup", json=ACCOUNT | changes)
    assert response.status_code == 200
    return response.json()


def csrf(session):
    return {"X-Kestrel-CSRF": session["csrf"]}


def test_session_signup_storage_cookie_csrf_logout(client):
    assert client.get(API + "/session").json() == {"authenticated": False}
    assert client.post("/private").status_code == 401
    result = client.post(API + "/signup", json=ACCOUNT)
    assert result.status_code == 200
    cookie = result.headers["set-cookie"].lower()
    assert all(flag in cookie for flag in ("secure", "httponly", "samesite=strict", "path=/"))
    assert "domain=" not in cookie
    first = result.json()
    assert set(first) == {"authenticated", "username", "csrf", "recovery_code"}
    assert first["authenticated"] is True and first["username"] == "test_user-1"
    assert len(first["recovery_code"]) == 43
    session = client.get(API + "/session").json()
    assert session == {key: value for key, value in first.items() if key != "recovery_code"}
    raw = client.cookies[auth.COOKIE]
    with auth.connect() as conn:
        row = conn.execute("SELECT * FROM ws_users JOIN ws_sessions ON id = user_id").fetchone()
        assert row["password_hash"].startswith("$argon2id$")
        assert all(s not in str(row) for s in (PASSWORD, raw, first["csrf"], first["recovery_code"]))
    assert client.post("/private", headers=csrf(first)).json() == {
        "id": row["id"],
        "username": row["username"],
    }
    for headers in ({}, {"X-Kestrel-CSRF": "wrong"}, [("X-Kestrel-CSRF", first["csrf"])] * 2):
        assert client.post("/private", headers=headers).status_code == 403
        assert client.post(API + "/logout", headers=headers).status_code == 403
    assert client.post(API + "/logout", headers=csrf(first)).json() == {"authenticated": False}
    assert auth.COOKIE not in client.cookies
    client.cookies.set(auth.COOKIE, raw)
    assert client.get(API + "/session").json() == {"authenticated": False}


def test_validation_case_insensitive_uniqueness_and_password_whitespace(client):
    for username in ("xy", "a" * 33, "has spaces", "_prefix", "x@y", "café"):
        invalid = client.post(API + "/signup", json=ACCOUNT | {"username": username})
        assert invalid.status_code == 400 and isinstance(invalid.json()["detail"], str)
    for invalid in ({"password": "x" * 14}, {"password": "x" * 129}, {"password": 123}, {"extra": "x"}):
        response = client.post(API + "/signup", json=ACCOUNT | invalid)
        assert response.status_code == 400 and PASSWORD not in response.text
    assert client.post(API + "/signup", content="{}").status_code == 415
    assert (
        client.post(API + "/signup", content="{", headers={"Content-Type": "application/json"}).status_code
        == 400
    )
    signup(client)
    assert client.post(API + "/signup", json=ACCOUNT | {"username": "TEST_USER-1"}).status_code == 409
    bad = client.post(API + "/login", json=ACCOUNT | {"password": PASSWORD.strip()})
    missing = client.post(API + "/login", json=ACCOUNT | {"username": "missing"})
    assert bad.status_code == missing.status_code == 401
    assert bad.json() == missing.json()
    old = client.cookies[auth.COOKIE]
    signed = client.post(API + "/login", json=ACCOUNT | {"username": "TEST_USER-1"})
    assert signed.status_code == 200 and "recovery_code" not in signed.json()
    assert old != client.cookies[auth.COOKIE]
    client.cookies.clear()
    client.cookies.set(auth.COOKIE, old)
    assert client.get(API + "/session").json() == {"authenticated": False}
    for length in (15, 128):
        assert signup(client, username=f"user{length}", password=" " + "å" * (length - 1))["authenticated"]


def test_password_change_revokes_other_sessions_and_preserves_recovery_code(app, client):
    first = signup(client)
    change = {"current_password": PASSWORD, "new_password": NEW_PASSWORD}
    with TestClient(app, base_url=URL) as other:
        assert other.post(API + "/login", json=ACCOUNT).status_code == 200
        assert client.post(API + "/password", json=change).status_code == 403
        wrong = client.post(
            API + "/password", json=change | {"current_password": NEW_PASSWORD}, headers=csrf(first)
        )
        assert wrong.status_code == 401
        updated = client.post(API + "/password", json=change, headers=csrf(first)).json()
        assert updated["authenticated"] and updated["csrf"] != first["csrf"]
        assert "recovery_code" not in updated
        assert other.get(API + "/session").json() == {"authenticated": False}
        assert other.post(API + "/login", json=ACCOUNT).status_code == 401
        assert other.post(API + "/login", json=ACCOUNT | {"password": NEW_PASSWORD}).status_code == 200
        reset = {
            "username": first["username"],
            "recovery_code": first["recovery_code"],
            "new_password": PASSWORD,
        }
        recovered = client.post(API + "/recover", json=reset).json()
        assert recovered["authenticated"] and recovered["recovery_code"] != first["recovery_code"]
        assert client.post(API + "/recover", json=reset).status_code == 401
        assert other.get(API + "/session").json() == {"authenticated": False}
        assert other.post(API + "/login", json=ACCOUNT | {"password": NEW_PASSWORD}).status_code == 401
        assert other.post(API + "/login", json=ACCOUNT).status_code == 200


def test_recovery_code_is_account_bound_and_single_use_under_race(app, client):
    alice = signup(client)
    bob = signup(client, username="bob")
    payload = {"username": "bob", "recovery_code": alice["recovery_code"], "new_password": NEW_PASSWORD}
    assert client.post(API + "/recover", json=payload).status_code == 401
    payload["username"] = alice["username"]
    barrier = Barrier(2)

    def recover(_):
        with TestClient(app, base_url=URL) as browser:
            barrier.wait(timeout=10)
            return browser.post(API + "/recover", json=payload).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(recover, range(2))) == [200, 401]
    assert client.get(API + "/session").json()["username"] == bob["username"]


def test_deletion_reauthenticates_and_cascades_only_owned_rows(app, client):
    first = signup(client)
    payload = {"password": PASSWORD}
    with TestClient(app, base_url=URL) as second, TestClient(app, base_url=URL) as other:
        assert second.post(API + "/login", json=ACCOUNT).status_code == 200
        signup(other, username="another")
        with auth.connect() as conn:
            conn.execute("CREATE TABLE owned (owner_id TEXT REFERENCES ws_users(id) ON DELETE CASCADE)")
            conn.execute("INSERT INTO owned SELECT id FROM ws_users")
        assert client.post(API + "/delete", json=payload).status_code == 403
        assert (
            client.post(API + "/delete", json={"password": NEW_PASSWORD}, headers=csrf(first)).status_code
            == 401
        )
        assert (
            client.post(
                API + "/delete", json=payload | {"username": "another"}, headers=csrf(first)
            ).status_code
            == 400
        )
        assert second.get(API + "/session").json()["authenticated"]
        assert client.post(API + "/delete", json=payload, headers=csrf(first)).json() == {
            "authenticated": False
        }
        assert auth.COOKIE not in client.cookies
        assert second.get(API + "/session").json() == {"authenticated": False}
        assert second.post(API + "/login", json=ACCOUNT).status_code == 401
        assert other.get(API + "/session").json()["username"] == "another"
        with auth.connect() as conn:
            assert conn.execute("SELECT count(*) AS n FROM owned").fetchone()["n"] == 1
            assert conn.execute("SELECT count(*) AS n FROM ws_sessions").fetchone()["n"] == 1


def test_failed_attempts_persist_and_expire_without_trusting_forwarded_headers(client):
    signup(client)
    for i in range(8):
        wrong = ACCOUNT | {"password": secrets.token_urlsafe(18)}
        assert (
            client.post(API + "/login", json=wrong, headers={"X-Forwarded-For": f"192.0.2.{i}"}).status_code
            == 401
        )
    assert client.post(API + "/login", json=ACCOUNT).status_code == 429
    with auth.connect() as conn:
        conn.execute("UPDATE ws_auth_limits SET expires_at = now() - interval '1 minute'")
    assert client.post(API + "/login", json=ACCOUNT).status_code == 200
    with auth.connect() as conn:
        conn.execute("UPDATE ws_sessions SET expires_at = now() - interval '1 minute'")
    assert client.get(API + "/session").json() == {"authenticated": False}
    assert client.post("/private").status_code == 401
