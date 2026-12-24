"""Google account flows on a disposable local database. No calls to Google."""

import json
import secrets
import threading
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from tests.workspace import test_projects
from tests.workspace.test_projects import AUTH, PROJECTS, USER, application, browser, create, sign_in
from workspace import google
from workspace.db import connect

workspace_app = test_projects.app
GOOGLE = AUTH + "google"
START = GOOGLE + "/challenge"
UNLINK = GOOGLE + "/unlink"
SESSION = AUTH + "session"
CLIENT_ID = "123456789012-abcdefghijklmnopqrstuvwxyzabcdef.apps.googleusercontent.com"
ALICE = "100000000000000000001"
BOB = "100000000000000000002"
PASSWORD = {"password": USER["password"]}
CSRF = "X-Kestrel-CSRF"


def test_google_adapter_verifies_certificate_and_identity_claims(monkeypatch):
    """Keep the real Google verifier and substitute only its certificate response."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from google.auth import crypt, exceptions, jwt

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Kestrel offline test")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(minutes=10))
        .sign(key, hashes.SHA256())
    )
    content = json.dumps({"offline": cert.public_bytes(serialization.Encoding.PEM).decode()}).encode()

    def certificates(self, method, url, **kwargs):
        assert method == "GET" and url == "https://www.googleapis.com/oauth2/v1/certs"
        assert not kwargs["allow_redirects"] and kwargs["timeout"] <= 10
        return SimpleNamespace(status_code=200, content=content, headers={})

    monkeypatch.setattr(google, "_local", threading.local())
    monkeypatch.setattr("requests.Session.request", certificates)
    timestamp = int(now.timestamp())
    claims = {
        "sub": ALICE,
        "nonce": "first",
        "email_verified": True,
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "iat": timestamp,
        "exp": timestamp + 300,
    }

    def verify(signer=key, **changes):
        proof = jwt.encode(crypt.RSASigner(signer, "offline"), claims | changes)
        return google.verify_credential(proof.decode(), CLIENT_ID, "first")

    assert verify() == ALICE
    for bad in (
        {"iss": "https://other.test"},
        {"aud": "other"},
        {"azp": "other"},
        {"nonce": "second"},
        {"email_verified": False},
        {"sub": ""},
        {"iat": timestamp - 400, "exp": timestamp - 100},
        {"signer": rsa.generate_private_key(public_exponent=65537, key_size=2048)},
    ):
        with pytest.raises((exceptions.GoogleAuthError, ValueError)):
            verify(**bad)


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", CLIENT_ID)


@pytest.fixture
def provider(monkeypatch):
    """Use opaque test credentials bound to exactly one client, nonce and subject."""
    issued = {}

    def mint(subject, nonce):
        token = ".".join(secrets.token_urlsafe(64) for _ in range(3))
        issued[token] = (subject, nonce)
        return {"credential": token}

    def verify(credential, client_id, nonce):
        record = issued.get(credential)
        if not record or client_id != CLIENT_ID or record[1] != nonce:
            raise ValueError("Unrecognized test credential")
        return record[0]

    monkeypatch.setattr("workspace.google.verify_credential", verify)
    return mint


@pytest.fixture
def client(workspace_app):
    with browser(workspace_app) as first:
        yield first


def begin(client, mint, subject=ALICE, action="login"):
    body = {"action": action}
    if action == "link":
        body.update(PASSWORD)
    response = client.post(START, json=body)
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "domain=" not in cookie
    nonce = response.json()["nonce"]
    assert len(nonce) >= 32
    assert response.json() == {"nonce": nonce, "client_id": CLIENT_ID, "action": action}
    return mint(subject, nonce)


def accept(client, credential, *, google_only=True):
    result = client.post(GOOGLE, json=credential)
    assert result.status_code == 200
    session = result.json()
    assert session["authenticated"] and session["google_linked"]
    assert session["google_only"] is google_only
    assert "recovery_code" not in session
    assert client.get(SESSION).json() == session
    client.headers[CSRF] = session["csrf"]
    return session["username"]


def test_disabled_preserves_password_login(workspace_app, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID")
    with browser(application()) as local:
        assert local.get(GOOGLE + "/config").json() == {"enabled": False}
        assert local.post(START, json={"action": "login"}).status_code == 503
        sign_in(local)
        assert local.get(PROJECTS).json() == []


def test_login_survives_restart_and_isolates_accounts(client, provider):
    assert client.get(GOOGLE + "/config").json()["enabled"] is True
    alice = accept(client, begin(client, provider))
    path = create(client)
    assert client.post(AUTH + "logout", json={}).status_code == 200
    with browser(application()) as fresh:
        assert accept(fresh, begin(fresh, provider)) == alice
        assert fresh.get(path).status_code == 200
    assert accept(client, begin(client, provider, BOB)) != alice
    assert client.get(path).status_code == 404
    assert client.get(PROJECTS).json() == []


def test_browser_binding_nonce_and_single_use(client, workspace_app, provider):
    proof = begin(client, provider)
    with browser(workspace_app) as other, browser(workspace_app) as replay:
        replay.cookies.update(client.cookies)
        begin(other, provider)
        refused = other.post(GOOGLE, json=proof)
        assert refused.status_code == 401 and proof["credential"] not in refused.text
        assert other.get(SESSION).json() == {"authenticated": False}
        accept(client, proof)
        assert replay.post(GOOGLE, json=proof).status_code == 401
        assert replay.get(SESSION).json() == {"authenticated": False}


def test_expired_challenge_rejected_before_registration(client, provider):
    proof = begin(client, provider)
    with connect() as conn:
        conn.execute("UPDATE ws_google_challenges SET expires_at=now() - interval '1 minute'")
    assert client.post(GOOGLE, json=proof).status_code == 401
    with connect() as conn:
        assert not conn.execute("SELECT 1 FROM ws_users").fetchone()


def test_link_cannot_be_completed_without_csrf_or_from_a_new_session(client, provider):
    sign_in(client)
    proof = begin(client, provider, action="link")
    assert client.post(GOOGLE, json=proof, headers={CSRF: "wrong"}).status_code == 403
    stale = begin(client, provider, action="link")
    assert client.post(AUTH + "logout", json={}).status_code == 200
    sign_in(client, account=USER | {"username": "different-account"})
    assert client.post(GOOGLE, json=stale).status_code in {401, 403}
    assert not client.get(SESSION).json().get("google_linked")
    sign_in(client, "login")
    assert not client.get(SESSION).json().get("google_linked")


def test_link_requires_password_and_csrf_and_unlink_preserves_password(client, provider):
    sign_in(client)
    path = create(client)
    link = {"action": "link", **PASSWORD}
    wrong = {"password": "incorrect password"}
    assert client.post(START, json=link, headers={CSRF: "wrong"}).status_code == 403
    assert client.post(START, json=link | wrong).status_code == 401
    assert accept(client, begin(client, provider, action="link"), google_only=False) == USER["username"]
    assert client.post(AUTH + "logout", json={}).status_code == 200
    assert accept(client, begin(client, provider), google_only=False) == USER["username"]
    assert client.get(path).status_code == 200
    assert client.post(UNLINK, json=PASSWORD, headers={CSRF: "wrong"}).status_code == 403
    assert client.post(UNLINK, json=wrong).status_code == 401
    result = client.post(UNLINK, json=PASSWORD)
    assert result.status_code == 200 and not result.json().get("google_linked")
    client.headers[CSRF] = result.json()["csrf"]
    assert client.post(AUTH + "logout", json={}).status_code == 200
    sign_in(client, "login")
    assert client.get(path).status_code == 200
    with browser(application()) as fresh:
        assert accept(fresh, begin(fresh, provider)) != USER["username"]
        assert fresh.get(path).status_code == 404


def test_cannot_claim_another_accounts_subject(client, workspace_app, provider):
    sign_in(client)
    private = create(client)
    with browser(workspace_app) as other:
        accept(other, begin(other, provider))
        assert other.get(private).status_code == 404
        path = create(other)
        assert client.post(GOOGLE, json=begin(client, provider, action="link")).status_code == 409
        assert client.get(path).status_code == 404 and other.get(path).status_code == 200
        assert not client.get(SESSION).json().get("google_linked")


def test_google_only_deletion_needs_fresh_matching_identity(client, workspace_app, provider):
    username = accept(client, begin(client, provider))
    path = create(client)
    with browser(workspace_app) as second:
        assert second.post(AUTH + "login", json={"username": username, **PASSWORD}).status_code == 401
        assert accept(second, begin(second, provider)) == username
        assert client.post(START, json={"action": "delete"}, headers={CSRF: "wrong"}).status_code == 403
        mismatch = begin(client, provider, BOB, action="delete")
        assert client.post(GOOGLE, json=mismatch).status_code in {401, 403}
        assert client.get(path).status_code == 200
        proof = begin(client, provider, action="delete")
        assert client.post(GOOGLE, json=proof).json() == {"authenticated": False}
        for account in (client, second):
            assert account.get(SESSION).json() == {"authenticated": False}
        assert accept(second, begin(second, provider))
        assert second.get(path).status_code == 404
