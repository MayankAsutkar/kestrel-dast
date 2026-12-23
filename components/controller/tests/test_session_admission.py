"""Defensive session admission tests using only a local Controller."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from controller import api


def test_session_admission_is_shared_persistent_and_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "SESSION_ADMISSION_LIMIT", 3)
    current = [datetime(2026, 1, 1, tzinfo=UTC)]
    monkeypatch.setattr(api, "now", lambda: current[0])
    config = {
        "mode": "standalone",
        "state_dir": tmp_path,
        "identities": {
            "fixture-viewer": {
                "identity_ref": "viewer",
                "roles": ["viewer"],
                "targets": ["lab"],
            },
            "fixture-deployer": {
                "identity_ref": "deployer",
                "roles": ["deployer"],
                "targets": ["lab"],
            },
        },
        "limits": {},
    }
    first = api.create_app(config)
    with TestClient(first) as client:
        assert client.get("/v1/auth/session").status_code == 401
        denied = client.get(
            "/v1/auth/session", headers={"Authorization": "Bearer fixture-deployer"}
        )
        assert denied.status_code == 401
        response = client.get(
            "/v1/auth/session", headers={"Authorization": "Bearer fixture-viewer"}
        )
        assert response.status_code == 200
        assert response.json()["data"] == {"authenticated": True, "mode": "standalone"}
        assert response.headers["cache-control"] == "no-store"
    second = api.create_app(config)
    with TestClient(second) as client:
        headers = {
            "Authorization": "Bearer fixture-viewer",
            "X-Forwarded-For": "192.0.2.1",
        }
        denied = client.get("/v1/auth/session", headers=headers)
        assert denied.status_code == 429
        assert denied.headers["retry-after"] == "60"
        assert denied.json()["error"]["retryable"] is True
        current[0] += timedelta(seconds=60)
        assert client.get("/v1/auth/session", headers=headers).status_code == 200


def test_body_cap_applies_while_reading_the_stream(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "MAX_REQUEST_BYTES", 8)
    app = api.create_app(
        {"mode": "standalone", "state_dir": tmp_path, "identities": {}}
    )
    with TestClient(app) as client:
        response = client.post(
            "/v1/runs", headers={"Content-Length": "2"}, content=b" " * 9
        )
        assert response.status_code == 413
        assert response.json()["error"]["message"] == "Request too large"
        assert response.headers["cache-control"] == "no-store"
