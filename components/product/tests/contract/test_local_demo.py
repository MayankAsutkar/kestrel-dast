import pytest

from server.config import ConfigError, load_settings
from tests.conftest import OPERATOR

DEMO_ENV = {"KESTREL_MODE": "lab", "KESTREL_LOCAL_DEMO_TOKEN": OPERATOR}
LOCAL = "http://127.0.0.1:8105"


def test_direct_demo_creates_private_session_without_login(make_harness):
    harness = make_harness(env=DEMO_ENV)
    response = harness.client.get(f"{LOCAL}/api/session")
    assert response.status_code == 200
    session = response.json()["data"]
    assert session["authenticated"] is True
    assert session["auth_method"] == "local_demo"
    assert session["csrf"]
    assert OPERATOR not in response.text
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "SameSite=strict" in response.headers["set-cookie"]
    assert harness.client.get(f"{LOCAL}/api/session").json()["data"]["csrf"] == session["csrf"]
    assert "set-cookie" not in harness.client.get(f"{LOCAL}/api/session").headers


@pytest.mark.parametrize(
    "headers",
    [
        {"Host": "attacker.example"},
        {"Host": "127.0.0.1:9999"},
        {"Origin": "https://attacker.example"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
    ],
)
def test_direct_demo_rejects_other_origins(make_harness, headers):
    harness = make_harness(env=DEMO_ENV)
    response = harness.client.get(f"{LOCAL}/api/session", headers=headers)
    assert response.status_code == 403
    assert "set-cookie" not in response.headers


def test_direct_demo_keeps_controller_admission_and_csrf(make_harness):
    refused = make_harness(env={**DEMO_ENV, "KESTREL_LOCAL_DEMO_TOKEN": "not-admitted"})
    response = refused.client.get(f"{LOCAL}/api/session")
    assert response.status_code == 401
    assert "set-cookie" not in response.headers
    harness = make_harness(env=DEMO_ENV)
    session = harness.client.get(f"{LOCAL}/api/session").json()["data"]
    path = f"{LOCAL}/api/session"
    headers = {"Origin": LOCAL}
    assert harness.client.delete(path, headers=headers).status_code == 403
    headers["X-Kestrel-CSRF"] = session["csrf"]
    assert harness.client.delete(path, headers=headers).status_code == 200
    assert harness.client.post(f"{LOCAL}/api/session", json={"token": OPERATOR}).status_code == 403


def test_direct_demo_capacity_fails_closed(make_harness):
    harness = make_harness(env={**DEMO_ENV, "KESTREL_MAX_SESSIONS": "1"})
    assert harness.client.get(f"{LOCAL}/api/session").status_code == 200
    harness.client.cookies.clear()
    response = harness.client.get(f"{LOCAL}/api/session")
    assert response.status_code == 503
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize("mode", ["standalone", "integrated"])
def test_direct_demo_refuses_other_modes(mode):
    with pytest.raises(ConfigError, match="Direct demo"):
        load_settings({**DEMO_ENV, "KESTREL_MODE": mode, "KESTREL_CONTROLLER_URL": LOCAL})


def test_direct_demo_refuses_public_binding_and_invalid_token():
    with pytest.raises(ConfigError, match="Direct demo"):
        load_settings({**DEMO_ENV, "KESTREL_BIND_HOST": "0.0.0.0", "KESTREL_ALLOW_NON_LOOPBACK_BIND": "1"})
    with pytest.raises(ConfigError, match="Invalid local demo"):
        load_settings({**DEMO_ENV, "KESTREL_LOCAL_DEMO_TOKEN": "bad token"})
    settings = load_settings(DEMO_ENV)
    assert OPERATOR not in repr(settings)
    assert settings.local_demo_host == "127.0.0.1:8105"


def test_direct_demo_fixed_container_configuration():
    settings = load_settings(
        {
            **DEMO_ENV,
            "KESTREL_BIND_HOST": "0.0.0.0",
            "KESTREL_ALLOW_NON_LOOPBACK_BIND": "1",
            "KESTREL_LAB_CONTAINER": "1",
            "KESTREL_CONTROLLER_URL": "http://controller:8111",
            "KESTREL_PORT": "8115",
        }
    )
    assert settings.local_demo_host == "127.0.0.1:8116"


def test_normal_mode_still_requires_login(make_harness):
    harness = make_harness()
    assert harness.client.get("/api/session").json()["data"]["authenticated"] is False
    assert harness.client.get("/api/v1/runs/unknown").status_code == 401


def test_direct_demo_and_google_cannot_be_enabled_together():
    with pytest.raises(ConfigError, match="Direct demo"):
        load_settings(
            {
                **DEMO_ENV,
                "GOOGLE_OAUTH_ENABLED": "true",
                "GOOGLE_CLIENT_ID": "test-client",
                "GOOGLE_CLIENT_SECRET": "test-secret",
                "GOOGLE_REDIRECT_URI": "http://localhost:8105/auth/google/callback",
                "GOOGLE_SUBJECT_TOKENS": '{"enrolled": "scoped-token"}',
                "KESTREL_COOKIE_SECURE": "1",
                "KESTREL_GOOGLE_ALLOW_LOOPBACK_HTTP": "1",
            }
        )
