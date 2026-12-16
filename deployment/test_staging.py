"""Exercise the actual five ASGI services. Only the external identity is simulated."""

import json
import os
import secrets
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from deployment import staging

for role in (*staging.PORTS, "product"):
    sys.path.insert(0, str(Path("components", role).resolve()))

from server.accounts import Accounts, Grant, identity_ref

HOST = "kestrel-stage-product.onrender.com"
ORIGIN = "https://" + HOST
DIRECTORY = "/api/admin/accounts"
WORK = "/api/workspace"
CALLBACK = "/auth/google/callback"
LABS = {"admin": [], "alice": ["alpha"], "bob": ["beta"]}


class Identity:
    def __init__(self, *args, **kwargs):
        pass

    async def authorization_url(self, state, nonce, code_verifier):
        assert len(code_verifier) > 43 and len(nonce) >= 43
        return "https://accounts.example.test/?state=" + state

    async def authenticate(self, code, **kwargs):
        if code == "offline":
            raise ValueError("private-provider-detail")
        return {
            "subject": code,
            "email": "same@example.test",
            "name": "<b>Test</b>",
            "email_verified": True,
        }

    async def aclose(self):
        pass


def clean():
    for key in list(os.environ):
        if key.startswith(("GOOGLE_", "KESTREL_", "UVICORN_")):
            del os.environ[key]


def stack(tmp_path, credentials=None, catalog=True):
    from controller.peers import PeerClient

    credentials = credentials or {s: secrets.token_urlsafe(32) for s in LABS}
    tokens = {p: secrets.token_urlsafe(32) for p in staging.PEERS}
    services = {}
    with patch.dict(os.environ, WEB_CONCURRENCY="1"):
        for name, token in tokens.items():
            clean()
            os.environ["KESTREL_SERVICE_TOKEN"] = token
            if name == "warden":
                os.environ["KESTREL_WARDEN_ANCHOR_KEY"] = secrets.token_hex(32)
            staging.configure(name, tmp_path / name)
            services[name] = staging.peer(name, tmp_path / name)
        clean()
        os.environ["KESTREL_IDENTITIES"] = json.dumps(
            {
                t: {
                    "roles": ["viewer"],
                    "targets": LABS[s],
                    "identity_ref": identity_ref(s),
                }
                for s, t in credentials.items()
            }
        )
        if catalog:
            os.environ["KESTREL_STAGING_CATALOG"] = json.dumps(
                [
                    {"workspace": w, "revision": "r1", "endpoints": [w + "-read"]}
                    for w in ("alpha", "beta")
                ]
            )
        for name, t in tokens.items():
            os.environ[f"KESTREL_{name.upper()}_TOKEN"] = t
            os.environ[f"KESTREL_{name.upper()}_HOST"] = "kestrel-stage-" + name
        staging.configure("controller", tmp_path / "controller")
        from controller.api import create_app

        # Route only these three private HTTP origins in-process. Production
        # PeerClient keeps its integrated-mode rejection of fixture transports.
        endpoints = {staging.internal(p): a for p, a in services.items()}
        real_client = httpx.AsyncClient

        def local(**kwargs):
            return real_client(
                **kwargs,
                transport=httpx.ASGITransport(app=endpoints[kwargs["base_url"]]),
            )

        with patch("httpx.AsyncClient", local):
            peers = PeerClient(
                "integrated",
                urls={p: staging.internal(p) for p in services},
                tokens=tokens,
            )
        controller = create_app({"peers": peers})
        clean()
        os.environ.update(
            RENDER_EXTERNAL_HOSTNAME=HOST,
            GOOGLE_OAUTH_ENABLED="true",
            GOOGLE_CLIENT_ID="offline",
            GOOGLE_CLIENT_SECRET=secrets.token_urlsafe(32),
            GOOGLE_REDIRECT_URI=ORIGIN + CALLBACK,
            KESTREL_ADMIN_SUB="admin",
            GOOGLE_SUBJECT_TOKENS=json.dumps(credentials),
            KESTREL_CONTROLLER_HOST="kestrel-stage-controller",
        )
        staging.configure("product", tmp_path / "product")
        with patch("server.app.GoogleOIDCProvider", Identity):
            app = staging.product(
                tmp_path / "product", httpx.ASGITransport(app=controller)
            )
    return app, controller, services, credentials


def login(client, sub):
    start = client.get("/auth/google", follow_redirects=False)
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    path = CALLBACK + "?state=" + state + "&code=" + sub
    res = client.get(path, follow_redirects=False)
    assert res.status_code == 303
    assert "private-provider-detail" not in str(res.headers)
    return res.headers["location"], path


def write_headers(client):
    return {
        "Origin": ORIGIN,
        "x-kestrel-csrf": client.get("/api/session").json()["data"]["csrf"],
        "Idempotency-Key": secrets.token_hex(16),
    }


def grant(client, subject, role, generation=0, **override):
    return client.post(
        DIRECTORY,
        json={"subject": subject, "role": role, "generation": generation},
        headers={**write_headers(client), **override},
    )


def client_for(app):
    return TestClient(app, base_url=ORIGIN)


def test_authorization_and_restart(tmp_path):
    app, controller, _services, credentials = stack(tmp_path)
    with closing(sqlite3.connect(controller.state.db_path)) as db, db:
        db.execute("""INSERT INTO controller_runs(run_id,target_ref,revision,target_json,
         limits_json,caller,idem,input_json,status,stage) VALUES
         ('sample','alpha','r1','{}','{}','synthetic','offline','{}','blocked','blocked')""")
    with client_for(app) as admin:
        assert admin.get("/livez").json() == {
            "connected": True,
            "execution_ready": False,
        }
        assert admin.get("/api/meta").json()["data"]["controller"]["ready"] is False
        assert admin.get(WORK).status_code == 401
        assert (
            admin.post(
                "/api/session",
                headers={"origin": ORIGIN},
                json={"token": credentials["admin"]},
            ).status_code
            == 403
        )
        assert login(admin, "admin")[0] == "/"
        assert grant(admin, "admin", "viewer", 1).status_code == 403
        assert (
            grant(
                admin, "alice", "exporter", Origin="https://other.invalid"
            ).status_code
            == 403
        )
        assert (
            grant(
                admin, "alice", "exporter", **{"x-kestrel-csrf": "invalid"}
            ).status_code
            == 403
        )
        assert grant(admin, "alice", "exporter").status_code == 200
        assert grant(admin, "alice", "viewer").status_code == 409
        assert grant(admin, "bob", "viewer").status_code == 200
        alice, bob = client_for(app), client_for(app)
        assert login(alice, "alice")[0] == login(bob, "bob")[0] == "/"
        a = alice.get(WORK).json()["data"]
        assert a["services"] == {
            "discovery": "unavailable",
            "verification": "blocked",
            "warden": "unavailable",
        }
        assert a["targets"] == ["alpha"] and a["runs"][0]["run_id"] == "sample"
        assert a["revisions"][0]["source"] == "synthetic_manifest"
        assert "alpha" not in bob.get(WORK).text
        assert bob.get(DIRECTORY).status_code == 403
        assert grant(bob, "bob", "exporter", 1).status_code == 403
        run = "/api/v1/runs/sample"
        assert bob.get(run).status_code == 403
        assert bob.get(run + "/report.json").status_code == 403
        for path in (
            "/api/v1/targets",
            "/api/v1/runs",
            "/api/v1/findings/f/retest",
            "/api/v1/approvals/a/decision",
            run + "/halt",
        ):
            assert (
                alice.post(path, headers=write_headers(alice), json={}).status_code
                == 403
            )
        report = alice.get(run + "/report.json")
        assert report.status_code == 200 and "EXECUTION BLOCKED" in report.text
        assert alice.get(run + "/archive.json").json() == report.json()
        old = alice.cookies.get("kestrel_session")
        assert login(alice, "alice")[0] == "/"
        assert old != alice.cookies.get("kestrel_session")
        assert grant(admin, "alice", "revoked", 1).status_code == 200
        assert alice.get(WORK).status_code == 401
        assert bob.delete("/api/session", headers=write_headers(bob)).status_code == 200
        assert bob.get(WORK).status_code == 401
        assert credentials["alice"] not in admin.get(DIRECTORY).text
        previous = admin.cookies.get("kestrel_session")
    app2, *_ = stack(tmp_path, credentials, catalog=False)
    with client_for(app2) as fresh:
        fresh.cookies.set("kestrel_session", previous)
        assert fresh.get(WORK).status_code == 401
        fresh.cookies.clear()
        assert "access_denied" in login(fresh, "alice")[0]
        assert login(fresh, "bob")[0] == "/"
        assert "beta-read" in fresh.get(WORK).text
        assert "sample" not in fresh.get(WORK).text


def test_admission(tmp_path):
    app, controller, services, _credentials = stack(tmp_path)
    with client_for(app) as client:
        for sub in ("offline", "alice", "unknown"):
            location, path = login(client, sub)
            assert "auth_error" in location
            assert (
                "auth_error"
                in client.get(path, follow_redirects=False).headers["location"]
            )
            assert not client.cookies.get("kestrel_session")
        assert (
            client.get(
                "/api/meta", headers={"host": "other.test", "x-forwarded-host": HOST}
            ).status_code
            == 400
        )
        res = client.get("/api/meta", headers={"origin": "https://other.invalid"})
        assert "access-control-allow-origin" not in res.headers
        assert "content-security-policy" in res.headers
        assert (
            client.post(
                DIRECTORY, content="x" * 65537, headers={"Origin": ORIGIN}
            ).status_code
            == 413
        )
        for _ in range(3):
            start = client.get("/auth/google", follow_redirects=False)
        assert "temporarily_unavailable" in start.headers["location"]
    with TestClient(controller) as api:
        assert api.post("/v1/runs", json={}).status_code == 403
        assert (
            api.get(
                "/v1/staging/workspace", headers={"Authorization": "Bearer invalid"}
            ).status_code
            == 401
        )
    for name, service in services.items():
        with TestClient(service) as private:
            assert private.get("/v1/health").status_code == 403
            native = private.get(
                "/v1/health", headers={"Authorization": service.header.decode()}
            )
            assert native.status_code == (200 if name == "verification" else 503)
            if name == "discovery":
                assert native.json()["error"]["code"] == "dependency_unavailable"
            else:
                assert native.json()["data"]["readiness"] is False
            assert (
                private.get(
                    "/v1/capabilities",
                    headers={"Authorization": service.header.decode()},
                ).status_code
                == 403
            )
            assert (
                private.post(
                    "/v1/authorize", headers={"Authorization": service.header.decode()}
                ).status_code
                == 403
            )


def test_storage_and_recovery(tmp_path):
    path = tmp_path / "accounts.sqlite3"
    users = Accounts(path, "admin", LABS)
    users.change("admin", Grant(subject="bob", role="viewer", generation=0))
    users.archive("alice", "one", {"source": "synthetic"})
    assert not users.recent("bob", "one")
    backup = tmp_path / "restore.db"
    with (
        closing(sqlite3.connect(path)) as source,
        closing(sqlite3.connect(backup)) as dest,
    ):
        source.backup(dest)
        assert dest.execute("pragma integrity_check").fetchall() == [("ok",)]
    restored = Accounts(backup, "admin", LABS)
    assert restored.active("bob")["role"] == "viewer"
    assert "synthetic" in restored.recent("alice", "one")
    with pytest.raises(ValueError):
        Accounts(backup, "alice", LABS)
    with closing(sqlite3.connect(path)) as db:
        db.execute("pragma user_version=9")
    with pytest.raises(ValueError):
        Accounts(path, "admin", LABS)
    with pytest.raises(sqlite3.Error):
        Accounts(tmp_path, "admin", LABS)


def test_guardrails(tmp_path):
    with patch.dict(
        os.environ,
        KESTREL_MODE="standalone",
        KESTREL_CONTROLLER_HOST="external.invalid",
    ):
        with pytest.raises(ValueError):
            staging.configure("product", tmp_path)
        with pytest.raises(ValueError):
            staging.internal("controller")


def test_outages_and_binding(tmp_path):
    app, controller, services, credentials = stack(tmp_path)
    with client_for(app) as admin:
        assert login(admin, "admin")[0] == "/"
        token = credentials["admin"]
        record = controller.state.identities[token]
        record["targets"] = ["alpha"]
        assert admin.get("/livez").status_code == 503
        assert admin.get(DIRECTORY).status_code == 403
        record["targets"] = []
        record["identity_ref"] = identity_ref("alice")
        assert admin.get(WORK).status_code == 403
        record["identity_ref"] = identity_ref("admin")
        services["verification"].header = b"rotated"
        assert (
            admin.get(WORK).json()["data"]["services"]["verification"] == "unavailable"
        )
        del controller.state.identities[token]
        assert admin.get("/livez").status_code == 503
        assert admin.get(DIRECTORY).status_code == 401
        assert admin.get("/api/session").status_code == 401


def test_expiry_and_replay():
    from server.google_auth import (
        OAuthTransaction,
        OAuthTransactionError,
        OAuthTransactionStore,
    )
    from server.sessions import SessionStore

    now = [0]
    transactions = OAuthTransactionStore(clock=lambda: now[0], ttl_seconds=5)
    transactions.issue("a", OAuthTransaction("nonce", "pkce", "browser", "/", 30))
    store = SessionStore(10, 3, clock=lambda: now[0], idle_ttl_seconds=3)
    session = store.rotate(None, secrets.token_urlsafe(32))
    now[0] = 6
    assert store.get(session.session_id) is None
    with pytest.raises(OAuthTransactionError):
        transactions.consume("a", "browser")
    transactions.issue("b", OAuthTransaction("nonce", "pkce", "browser", "/", 30))
    transactions.consume("b", "browser")
    with pytest.raises(OAuthTransactionError):
        transactions.consume("b", "browser")


def test_catalog_cannot_authorize_or_replace(tmp_path):
    from controller.staging import initialize

    db = tmp_path / "db"
    record = {
        "roles": ["viewer"],
        "targets": ["alpha"],
        "identity_ref": identity_ref("alice"),
    }
    users = {secrets.token_urlsafe(32): record}
    manifest = {"workspace": "alpha", "revision": "r1", "endpoints": ["read"]}
    initialize(db, users, [manifest])
    for changes in ({"endpoints": ["other"]}, {"url": "https://example.invalid"}):
        with pytest.raises(ValueError):
            initialize(db, users, [{**manifest, **changes}])
    for changes in ({"roles": ["operator"]}, {"targets": ["*"]}):
        with pytest.raises(ValueError):
            initialize(db, {secrets.token_urlsafe(32): {**record, **changes}}, [])
