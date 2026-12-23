from __future__ import annotations

import asyncio
import base64
import json
import time
from dataclasses import replace
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import httpx2
import pytest
from authlib.integrations.base_client import OAuthError
from authlib.oauth2.rfc7636 import create_s256_code_challenge
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import RSAKey
from starlette.testclient import TestClient

from fixtures.controller.fixture_controller import create_fixture_app
from server.app import create_app
from server.config import ConfigError, load_settings
from server.google_auth import GoogleOIDCProvider, OAuthTransaction, OAuthTransactionStore, WindowRateLimiter
from tests.conftest import OPERATOR, TARGET, TOKENS, VIEWER


def oauth_env(subject_map=None, **overrides):
    env = {
        "KESTREL_MODE": "integrated",
        "KESTREL_CONTROLLER_URL": "https://controller.example.test",
        "KESTREL_PORT": "8315",
        "KESTREL_BIND_HOST": "127.0.0.1",
        "KESTREL_GOOGLE_ALLOW_LOOPBACK_HTTP": "1",
        "GOOGLE_OAUTH_ENABLED": "true",
        "GOOGLE_CLIENT_ID": "test-client.apps.googleusercontent.com",
        "GOOGLE_CLIENT_SECRET": "test-secret",
        "GOOGLE_REDIRECT_URI": "http://localhost:8315/auth/google/callback",
        "GOOGLE_SUBJECT_TOKENS": json.dumps(subject_map or {"sub-authorized": OPERATOR}),
    }
    env.update(overrides)
    return env


class FakeGoogle:
    def __init__(self, profile=None):
        self.profile = profile or {
            "subject": "sub-authorized",
            "email": "operator@example.test",
            "email_verified": True,
            "name": "Kestrel Operator",
        }
        self.started = None

    async def authorization_url(self, *, state, nonce, code_verifier):
        self.started = {"state": state, "nonce": nonce, "code_verifier": code_verifier}
        value = create_s256_code_challenge(code_verifier)
        query = urlencode(
            {
                "response_type": "code",
                "state": state,
                "nonce": nonce,
                "code_challenge": value,
                "code_challenge_method": "S256",
            }
        )
        return f"https://accounts.google.com/o/oauth2/v2/auth?{query}"

    async def authenticate(self, **kwargs):
        if (
            kwargs["nonce"] != self.started["nonce"]
            or kwargs["code_verifier"] != self.started["code_verifier"]
        ):
            raise ValueError("transaction binding failed")
        return self.profile

    async def aclose(self):
        return None


def make_test_app(*, profile=None, capacity=64):
    fixture = create_fixture_app("valid", TOKENS)
    transport = httpx.ASGITransport(app=fixture)
    env = oauth_env(
        KESTREL_MODE="standalone", KESTREL_COOKIE_SECURE="1", KESTREL_CONTROLLER_URL="http://127.0.0.1:8295"
    )
    env["KESTREL_MAX_SESSIONS"] = str(capacity)
    app = create_app(load_settings(env), transport=transport)
    provider = FakeGoogle(profile)
    app.state.google_provider = provider
    return app, provider


def test_google_callback_creates_individual_session_only_after_both_admissions():
    app, provider = make_test_app()
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        token_login = client.post("/api/session", json={"token": OPERATOR})
        previous_id = client.cookies.get("kestrel_session")
        assert token_login.status_code == 200
        start = client.get("/auth/google")
        assert start.status_code == 302
        authorization = parse_qs(urlsplit(start.headers["location"]).query)
        assert authorization["state"] == [provider.started["state"]]
        assert authorization["nonce"] == [provider.started["nonce"]]
        assert authorization["code_challenge_method"] == ["S256"]
        assert "code_verifier" not in authorization
        state = provider.started["state"]
        callback = client.get(f"/auth/google/callback?code=one-time-code&state={state}")
        assert callback.status_code == 303
        assert callback.headers["location"] == "/"
        assert "secure" in callback.headers["set-cookie"].lower()
        assert "httponly" in callback.headers["set-cookie"].lower()
        session = client.get("/api/session").json()["data"]
        assert session["authenticated"] is True
        assert session["auth_method"] == "google"
        assert session["identity"] == {
            "provider": "Google",
            "email": "operator@example.test",
            "name": "Kestrel Operator",
        }
        assert len(app.state.sessions) == 1
        assert client.cookies.get("kestrel_session") != previous_id
        assert app.state.sessions.get(previous_id) is None
        assert OPERATOR not in client.get("/api/session").text
        assert "one-time-code" not in callback.headers["location"]


def test_google_identity_retains_controller_role_limits_and_logout_revokes_session():
    env = oauth_env({"sub-viewer": VIEWER})
    fixture = create_fixture_app("valid", TOKENS)
    # Exercise Controller's viewer-role denial on its standalone fixture. The
    # integrated readiness gate correctly refuses this fixture in production.
    settings = replace(load_settings(env), mode="standalone")
    app = create_app(settings, transport=httpx.ASGITransport(app=fixture))
    app.state.google_provider = FakeGoogle(
        {"subject": "sub-viewer", "email": "viewer@example.test", "email_verified": True, "name": "Viewer"}
    )
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        client.get("/auth/google")
        state = app.state.google_provider.started["state"]
        assert client.get(f"/auth/google/callback?code=code&state={state}").headers["location"] == "/"
        csrf = client.get("/api/session").json()["data"]["csrf"]
        denied = client.post(
            "/api/v1/targets",
            json={"data": TARGET},
            headers={"X-Kestrel-CSRF": csrf, "Idempotency-Key": "google-viewer-0001"},
        )
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "denied"
        logout = client.delete("/api/session", headers={"X-Kestrel-CSRF": csrf})
        assert logout.status_code == 200
        assert client.get("/api/session").json()["data"]["authenticated"] is False
        assert len(app.state.sessions) == 0


@pytest.mark.parametrize(
    "profile",
    [
        {"subject": "unknown", "email": "someone@example.test", "email_verified": True, "name": "Unknown"},
        {
            "subject": "sub-authorized",
            "email": "operator@example.test",
            "email_verified": False,
            "name": "Operator",
        },
    ],
)
def test_unknown_or_unverified_google_identity_never_allocates_session(profile):
    app, provider = make_test_app(profile=profile)
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        client.get("/auth/google")
        state = provider.started["state"]
        response = client.get(f"/auth/google/callback?code=code&state={state}")
        assert response.status_code == 303
        expected = "authentication_failed" if profile["email_verified"] is False else "access_denied"
        assert expected in response.headers["location"]
        assert len(app.state.sessions) == 0


@pytest.mark.parametrize(
    "mutation", ["wrong-state", "missing-state", "duplicate-state", "replay", "wrong-browser"]
)
def test_state_nonce_transaction_is_bound_single_use_and_replay_safe(mutation):
    app, provider = make_test_app()
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        client.get("/auth/google")
        state = provider.started["state"]
        if mutation == "wrong-browser":
            client.cookies.clear()
        if mutation == "missing-state":
            path = "/auth/google/callback?code=code"
        elif mutation == "duplicate-state":
            path = f"/auth/google/callback?code=code&state={state}&state={state}"
        elif mutation == "wrong-state":
            path = "/auth/google/callback?code=code&state=attacker-state"
        else:
            path = f"/auth/google/callback?code=code&state={state}"
        if mutation == "replay":
            first = client.get(path)
            assert first.headers["location"] == "/"
            assert len(app.state.sessions) == 1
            response = client.get(path)
            assert "authentication_failed" in response.headers["location"]
            assert len(app.state.sessions) == 1
            return
        response = client.get(path)
        assert response.status_code == 303
        assert "authentication_failed" in response.headers["location"]
        assert len(app.state.sessions) == 0


def test_provider_failure_and_session_capacity_fail_closed():
    app, provider = make_test_app(capacity=1)
    app.state.sessions.create("already-active-token")
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        client.get("/auth/google")
        state = provider.started["state"]
        response = client.get(f"/auth/google/callback?code=code&state={state}")
        assert "temporarily_unavailable" in response.headers["location"]
        assert len(app.state.sessions) == 1


def test_oauth_disabled_by_default_and_invalid_configuration_fails_closed():
    assert load_settings({}).google_oauth_enabled is False
    with pytest.raises(ConfigError):
        load_settings(oauth_env(GOOGLE_SUBJECT_TOKENS="{}"))
    with pytest.raises(ConfigError):
        load_settings(oauth_env(GOOGLE_REDIRECT_URI="https://attacker.example/callback"))
    with pytest.raises(ConfigError):
        load_settings(oauth_env({"sub-a": OPERATOR, "sub-b": OPERATOR}))
    with pytest.raises(ConfigError):
        load_settings(oauth_env(GOOGLE_REDIRECT_URI="http://127.0.0.1:8315/auth/google/callback"))
    with pytest.raises(ConfigError):
        load_settings(oauth_env(GOOGLE_REDIRECT_URI="http://localhost:invalid/auth/google/callback"))
    with pytest.raises(ConfigError):
        load_settings(oauth_env(GOOGLE_OAUTH_ENABLED="perhaps"))


def test_google_oauth_loopback_http_is_available_for_isolated_standalone_only():
    env = oauth_env(
        KESTREL_MODE="standalone",
        KESTREL_CONTROLLER_URL="http://127.0.0.1:8310",
        KESTREL_COOKIE_SECURE="1",
    )
    settings = load_settings(env)
    assert settings.google_oauth_enabled is True
    assert settings.mode == "standalone"
    # The same local callback must fail closed without the explicit opt-in,
    # on a non-loopback Product bind, or when its callback port differs.
    with pytest.raises(ConfigError):
        load_settings({**env, "KESTREL_GOOGLE_ALLOW_LOOPBACK_HTTP": "0"})
    with pytest.raises(ConfigError):
        load_settings({**env, "KESTREL_BIND_HOST": "0.0.0.0", "KESTREL_ALLOW_NON_LOOPBACK_BIND": "1"})
    with pytest.raises(ConfigError):
        load_settings({**env, "GOOGLE_REDIRECT_URI": "http://localhost:8316/auth/google/callback"})
    # A standalone Product cannot point at a remote Controller.
    with pytest.raises(ConfigError):
        load_settings({**env, "KESTREL_CONTROLLER_URL": "https://controller.example.test"})


def test_google_oauth_local_lab_uses_only_fixed_host_loopback_publish():
    env = oauth_env(
        KESTREL_MODE="lab",
        KESTREL_LAB_CONTAINER="1",
        KESTREL_CONTROLLER_URL="http://controller:8111",
        KESTREL_PORT="8115",
        KESTREL_BIND_HOST="0.0.0.0",
        KESTREL_ALLOW_NON_LOOPBACK_BIND="1",
        KESTREL_COOKIE_SECURE="1",
        GOOGLE_REDIRECT_URI="http://127.0.0.1:8116/auth/google/callback",
    )
    assert load_settings(env).google_oauth_enabled is True
    for changes in (
        {"KESTREL_GOOGLE_ALLOW_LOOPBACK_HTTP": "0"},
        {"KESTREL_COOKIE_SECURE": "0"},
        {"KESTREL_LAB_CONTAINER": "0"},
        {"KESTREL_MODE": "integrated"},
        {"KESTREL_CONTROLLER_URL": "http://other:8111"},
        {"GOOGLE_REDIRECT_URI": "http://localhost:8115/auth/google/callback"},
        {"GOOGLE_REDIRECT_URI": "http://localhost:8116/auth/google/callback"},
        {"GOOGLE_REDIRECT_URI": "http://localhost:8117/auth/google/callback"},
        {"GOOGLE_REDIRECT_URI": "http://127.0.0.1:8115/auth/google/callback"},
        {"GOOGLE_REDIRECT_URI": "http://127.0.0.1:8117/auth/google/callback"},
        {"GOOGLE_REDIRECT_URI": "http://127.0.0.1:8116/auth/google/callback/"},
        {"GOOGLE_REDIRECT_URI": "https://127.0.0.1:8116/auth/google/callback"},
        {"GOOGLE_REDIRECT_URI": "http://0.0.0.0:8116/auth/google/callback"},
        {"KESTREL_PORT": "8116"},
        {"KESTREL_BIND_HOST": "192.0.2.10"},
        {"KESTREL_CONTROLLER_URL": "http://controller:8111/"},
    ):
        with pytest.raises(ConfigError):
            load_settings({**env, **changes})
    compose = (Path(__file__).resolve().parents[4] / "compose.live-lab.yaml").read_text()
    assert 'ports: ["127.0.0.1:8116:8115"]' in compose


def test_google_oauth_local_lab_sets_secure_cookies_and_enforces_viewer_limits():
    env = oauth_env(
        subject_map={"sub-viewer": VIEWER},
        KESTREL_MODE="lab",
        KESTREL_LAB_CONTAINER="1",
        KESTREL_CONTROLLER_URL="http://controller:8111",
        KESTREL_PORT="8115",
        KESTREL_BIND_HOST="0.0.0.0",
        KESTREL_ALLOW_NON_LOOPBACK_BIND="1",
        KESTREL_COOKIE_SECURE="1",
        GOOGLE_REDIRECT_URI="http://127.0.0.1:8116/auth/google/callback",
    )
    settings = load_settings(env)
    assert settings.google_redirect_uri == "http://127.0.0.1:8116/auth/google/callback"
    assert settings.cookie_secure is True
    fixture = create_fixture_app("valid", TOKENS, admission_mode="lab")
    app = create_app(settings, transport=httpx.ASGITransport(app=fixture))
    provider = FakeGoogle(
        {
            "subject": "sub-viewer",
            "email": "viewer@example.test",
            "email_verified": True,
            "name": "Lab Viewer",
        }
    )
    app.state.google_provider = provider
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        start = client.get("/auth/google")
        assert start.status_code == 302
        tx_cookie = start.headers["set-cookie"].lower()
        assert "secure" in tx_cookie
        assert "httponly" in tx_cookie
        assert "samesite=lax" in tx_cookie
        state = provider.started["state"]
        callback = client.get(f"/auth/google/callback?code=lab-code&state={state}")
        assert callback.status_code == 303
        assert callback.headers["location"] == "/"
        session_cookie = callback.headers["set-cookie"].lower()
        assert "secure" in session_cookie
        assert "httponly" in session_cookie
        assert "samesite=strict" in session_cookie
        session = client.get("/api/session").json()["data"]
        assert session["authenticated"] is True
        assert session["auth_method"] == "google"
        refused = client.post(
            "/api/v1/targets",
            json={"data": TARGET},
            headers={"X-Kestrel-CSRF": session["csrf"], "Idempotency-Key": "lab-google-viewer-0001"},
        )
        assert refused.status_code == 503
        assert refused.json()["error"]["code"] == "controller_mode_mismatch"
        logout = client.delete("/api/session", headers={"X-Kestrel-CSRF": session["csrf"]})
        assert logout.status_code == 200
        assert client.get("/api/session").json()["data"]["authenticated"] is False
        assert client.get("/api/lab/runs").status_code == 401


def test_oauth_return_path_is_fixed_and_callback_error_consumes_transaction():
    app, provider = make_test_app()
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        start = client.get("/auth/google?next=https%3A%2F%2Fevil.example")
        assert "evil.example" not in start.headers["location"]
        state = provider.started["state"]
        cancelled = client.get(f"/auth/google/callback?error=access_denied&state={state}")
        assert "sign_in_cancelled" in cancelled.headers["location"]
        assert len(app.state.sessions) == 0
        replay = client.get(f"/auth/google/callback?code=code&state={state}")
        assert "authentication_failed" in replay.headers["location"]


def test_oauth_routes_enforce_initiation_and_callback_rate_limits():
    app, provider = make_test_app()
    app.state.auth_rate_limiter = WindowRateLimiter()
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        starts = [client.get("/auth/google") for _ in range(5)]
        assert all(response.status_code == 302 for response in starts)
        assert "temporarily_unavailable" in client.get("/auth/google").headers["location"]

    app, provider = make_test_app()
    app.state.auth_rate_limiter = WindowRateLimiter()
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        client.get("/auth/google")
        state = provider.started["state"]
        for _ in range(12):
            client.get("/auth/google/callback?state=not-valid&code=x")
        blocked = client.get(f"/auth/google/callback?state={state}&code=x")
        assert "temporarily_unavailable" in blocked.headers["location"]
        assert len(app.state.sessions) == 0


def test_oauth_transaction_store_is_bounded_expires_and_consumes_once():
    now = [10.0]
    store = OAuthTransactionStore(maximum=1, ttl_seconds=5, clock=lambda: now[0])
    transaction = OAuthTransaction("n", "v", "b", "/", 15.0)
    store.issue("s", transaction)
    from server.google_auth import OAuthTransactionCapacityError, OAuthTransactionError

    with pytest.raises(OAuthTransactionCapacityError):
        store.issue("s2", transaction)
    assert store.consume("s", "b") == transaction
    with pytest.raises(OAuthTransactionError):
        store.consume("s", "b")
    store.issue("s3", OAuthTransaction("n", "v", "b", "/", 15.0))
    now[0] = 15.0
    assert len(store) == 0


def test_oauth_transaction_store_caps_caller_expiry_to_configured_ttl():
    now = [10.0]
    store = OAuthTransactionStore(maximum=1, ttl_seconds=5, clock=lambda: now[0])
    store.issue("s", OAuthTransaction("n", "v", "b", "/", 1000.0))
    now[0] = 15.0
    from server.google_auth import OAuthTransactionError

    with pytest.raises(OAuthTransactionError):
        store.consume("s", "b")


def test_auth_rate_limiter_bounds_attempts_and_refuses_table_exhaustion():
    limiter = WindowRateLimiter(maximum_keys=1, window_seconds=10)
    assert all(limiter.allow("ip1", "start", limit=2) for _ in range(2))
    assert not limiter.allow("ip1", "start", limit=2)
    assert not limiter.allow("ip2", "start", limit=2)


def _b64int(value: int) -> str:
    raw = value.to_bytes((value.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def make_provider_and_token(*, claims_overrides=None, wrong_signer=False):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_numbers = key.public_key().public_numbers()
    jwk = {
        "kty": "RSA",
        "kid": "local-test-key",
        "use": "sig",
        "alg": "RS256",
        "n": _b64int(public_numbers.n),
        "e": _b64int(public_numbers.e),
    }
    signer = key
    if wrong_signer:
        signer = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = int(time.time())
    claims = {
        "iss": "https://accounts.google.com",
        "sub": "sub-authorized",
        "aud": "test-client.apps.googleusercontent.com",
        "iat": now,
        "exp": now + 300,
        "nonce": "nonce-from-transaction",
        "email": "operator@example.test",
        "email_verified": True,
        "name": "Kestrel Operator",
    }
    claims.update(claims_overrides or {})
    pem = signer.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    signer_key = RSAKey.import_key(pem)
    signed = jwt.encode({"alg": "RS256", "kid": "local-test-key"}, claims, signer_key)
    id_token = signed.decode() if isinstance(signed, bytes) else signed

    recorded = {}

    def provider_http(request):
        if request.url == "https://accounts.google.com/.well-known/openid-configuration":
            return httpx2.Response(
                200,
                json={
                    "issuer": "https://accounts.google.com",
                    "authorization_endpoint": "https://accounts.google.com/o/oauth2/v2/auth",
                    "token_endpoint": "https://oauth2.googleapis.com/token",
                    "jwks_uri": "https://www.googleapis.com/oauth2/v3/certs",
                    "id_token_signing_alg_values_supported": ["RS256"],
                },
            )
        if request.url == "https://oauth2.googleapis.com/token":
            recorded["token_request"] = request
            return httpx2.Response(
                200,
                json={
                    "access_token": "ephemeral-access",
                    "token_type": "Bearer",
                    "expires_in": 300,
                    "id_token": id_token,
                },
            )
        if request.url == "https://www.googleapis.com/oauth2/v3/certs":
            return httpx2.Response(200, json={"keys": [jwk]})
        return httpx2.Response(404)

    settings = load_settings(oauth_env())
    provider = GoogleOIDCProvider(settings, transport=httpx2.MockTransport(provider_http))
    return provider, recorded


@pytest.mark.parametrize(
    "overrides,wrong_signer",
    [
        ({}, False),
        ({"iss": "https://attacker.example"}, False),
        ({"aud": "other-client"}, False),
        ({"nonce": "wrong"}, False),
        ({"exp": int(time.time()) - 120}, False),
        ({}, True),
        ({"email_verified": False}, False),
    ],
)
def test_authlib_validates_signed_id_token_claims_and_google_jwks(overrides, wrong_signer):
    provider, recorded = make_provider_and_token(claims_overrides=overrides, wrong_signer=wrong_signer)

    async def run():
        try:
            return await provider.authenticate(
                code="single-use-code", nonce="nonce-from-transaction", code_verifier="verified-pkce"
            )
        finally:
            await provider.aclose()

    if not overrides and not wrong_signer:
        profile = asyncio.run(run())
        assert profile["subject"] == "sub-authorized"
        assert profile["email_verified"] is True
        request_body = parse_qs(recorded["token_request"].content.decode())
        assert request_body["code_verifier"] == ["verified-pkce"]
        assert request_body["redirect_uri"] == ["http://localhost:8315/auth/google/callback"]
    else:
        with pytest.raises((JoseError, OAuthError, ValueError)):
            asyncio.run(run())


def test_authlib_authorization_url_requests_only_oidc_identity_scopes_and_s256():
    provider, _ = make_provider_and_token()

    async def run():
        try:
            return await provider.authorization_url(
                state="random-state",
                nonce="random-nonce",
                code_verifier="a-long-random-pkce-verifier",
            )
        finally:
            await provider.aclose()

    params = parse_qs(urlsplit(asyncio.run(run())).query)
    assert params["scope"] == ["openid email profile"]
    assert params["state"] == ["random-state"]
    assert params["nonce"] == ["random-nonce"]
    assert params["code_challenge_method"] == ["S256"]
    assert params["code_challenge"] == [create_s256_code_challenge("a-long-random-pkce-verifier")]
    assert "access_type" not in params
    assert "code_verifier" not in params


@pytest.mark.parametrize(
    "admission",
    [
        {"authenticated": True},
        {"authenticated": False, "mode": "standalone_fixture"},
        {"authenticated": True, "mode": "integrated"},
    ],
)
def test_google_rejects_invalid_or_incompatible_canonical_admission(admission):
    app, provider = make_test_app()
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:

        async def call(method, path, **kwargs):
            assert path == "/v1/auth/session"
            return admission

        app.state.client.call = call
        client.get("/auth/google")
        response = client.get(f"/auth/google/callback?code=code&state={provider.started['state']}")
        assert response.headers["location"] != "/"
        assert len(app.state.sessions) == 0


@pytest.mark.parametrize("key", ["WEB_CONCURRENCY", "UVICORN_WORKERS", "KESTREL_PRODUCT_WORKERS"])
def test_google_rejects_multiple_workers(key):
    with pytest.raises(ConfigError, match="one Product worker"):
        load_settings(oauth_env(**{key: "2"}))


def test_google_and_token_login_share_admission_budget_and_release_on_failure(monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    import server.app as app_module

    monkeypatch.setattr(app_module, "MAX_SESSION_ADMISSIONS_IN_FLIGHT", 1)
    app, provider = make_test_app()
    entered = threading.Event()
    release = threading.Event()

    async def failing_provider(**kwargs):
        entered.set()
        while not release.is_set():
            await asyncio.sleep(0.01)
        raise ValueError("provider unavailable")

    provider.authenticate = failing_provider
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        client.get("/auth/google")
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(
                client.get, f"/auth/google/callback?code=x&state={provider.started['state']}"
            )
            try:
                assert entered.wait(5)
                assert client.post("/api/session", json={"token": OPERATOR}).status_code == 429
                assert len(app.state.sessions) == 0
            finally:
                release.set()
            assert pending.result(timeout=5).headers["location"] != "/"
        assert client.post("/api/session", json={"token": OPERATOR}).status_code == 200
