"""Product session admission against the live-lab Controller contract (GET /v1/auth/session)."""

import httpx
import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.config import load_settings

VIEWER = "lab-viewer-token"
OPERATOR = "lab-operator-token"


def envelope(data, request_id="r"):
    return {"schema_version": "1.0", "request_id": request_id, "data": data}


UNAUTHENTICATED = {
    "schema_version": "1.0",
    "request_id": "u",
    "error": {"code": "unauthenticated", "message": "Authentication required", "retryable": False},
}


def lab_controller(admission_mode="lab", admission_data=None, health_mode="lab", plain_401=False):
    """Scripted lab Controller: reader tokens are admitted; anything else gets the V1 401 envelope."""
    readers = {f"Bearer {VIEWER}", f"Bearer {OPERATOR}"}

    def handler(request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("Authorization")
        if request.url.path == "/v1/auth/session":
            if auth not in readers:
                return httpx.Response(401, json={"detail": "denied"} if plain_401 else UNAUTHENTICATED)
            data = (
                admission_data
                if admission_data is not None
                else {"authenticated": True, "mode": admission_mode}
            )
            return httpx.Response(200, json=envelope(data))
        if request.url.path in {"/v1/health", "/v1/capabilities"}:
            data = {"mode": health_mode, "revision": "live-lab", "contract_version": "1.0", "ready": True}
            if request.url.path == "/v1/capabilities":
                data["capabilities"] = ["live_lab_runs", "live_lab_findings"]
            return httpx.Response(200, json=envelope(data))
        if request.url.path == "/runs":
            if auth not in readers:
                return httpx.Response(401, json={"detail": "viewer authentication required"})
            return httpx.Response(200, json=[])
        return httpx.Response(404, json={"detail": "not found"})

    return httpx.MockTransport(handler)


def product(mode, transport, **env):
    settings = load_settings({"KESTREL_MODE": mode, **env})
    return TestClient(create_app(settings, transport=transport))


def test_lab_product_admits_authorized_lab_tokens():
    for token in (VIEWER, OPERATOR):
        with product("lab", lab_controller()) as client:
            response = client.post("/api/session", json={"token": token})
            assert response.status_code == 200, response.text
            assert "kestrel_session" in response.headers.get("set-cookie", "")
            assert client.get("/api/session").json()["data"]["authenticated"] is True
            assert len(client.app.state.sessions) == 1


@pytest.mark.parametrize("token", ["invalid-synthetic-token", VIEWER + "x"])
def test_lab_product_rejects_invalid_credentials_without_a_session(token):
    with product("lab", lab_controller()) as client:
        response = client.post("/api/session", json={"token": token})
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthenticated"
        assert "set-cookie" not in response.headers
        assert client.get("/api/session").json()["data"]["authenticated"] is False
        assert len(client.app.state.sessions) == 0


def test_non_envelope_rejection_still_fails_closed():
    with product("lab", lab_controller(plain_401=True)) as client:
        response = client.post("/api/session", json={"token": "invalid-synthetic-token"})
        assert response.status_code == 503
        assert "set-cookie" not in response.headers
        assert client.get("/api/session").json()["data"]["authenticated"] is False
        assert len(client.app.state.sessions) == 0


def test_lab_data_requires_a_session():
    with product("lab", lab_controller()) as client:
        assert client.get("/api/lab/runs").status_code == 401
        assert client.get("/api/lab/findings").status_code == 401


@pytest.mark.parametrize(
    "data",
    [
        {"authenticated": True},
        {"authenticated": False, "mode": "lab"},
        {"authenticated": True, "mode": "lab", "role": "operator"},
        {"authenticated": "yes", "mode": "lab"},
        {"authenticated": True, "mode": 1},
    ],
)
def test_lab_product_rejects_malformed_admission(data):
    with product("lab", lab_controller(admission_data=data)) as client:
        response = client.post("/api/session", json={"token": VIEWER})
        assert response.status_code == 502
        assert response.json()["error"]["code"] == "invalid_upstream"
        assert len(client.app.state.sessions) == 0


@pytest.mark.parametrize(
    ("product_mode", "admission_mode", "env"),
    [
        ("standalone", "lab", {}),
        ("integrated", "lab", {"KESTREL_CONTROLLER_URL": "http://controller:8101"}),
        ("lab", "integrated", {}),
        ("lab", "production", {}),
        # A lab Product accepts exactly "lab": standalone modes, case and padding variants
        # and empty strings are all mismatches.
        ("lab", "standalone", {}),
        ("lab", "standalone_fixture", {}),
        ("lab", "LAB", {}),
        ("lab", "Lab", {}),
        ("lab", " lab", {}),
        ("lab", "lab ", {}),
        ("lab", "lab-v5", {}),
        ("lab", "", {}),
    ],
)
def test_admission_modes_stay_isolated(product_mode, admission_mode, env):
    with product(product_mode, lab_controller(admission_mode=admission_mode), **env) as client:
        response = client.post("/api/session", json={"token": VIEWER})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "controller_mode_mismatch"
        assert "set-cookie" not in response.headers
        assert len(client.app.state.sessions) == 0


@pytest.mark.parametrize("mode", ["integrated", "production", "standalone", ""])
def test_fixture_double_cannot_claim_other_admission_modes(mode):
    from fixtures.controller.fixture_controller import create_fixture_app

    with pytest.raises(ValueError, match="admission mode"):
        create_fixture_app("valid", {}, admission_mode=mode)
