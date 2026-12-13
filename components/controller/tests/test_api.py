from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from controller.api import create_app
from controller.peers import PeerClient


def envelope(data, version="1.0"):
    return {"schema_version": version, "request_id": "test", "data": data}


def client(tmp_path):
    app = create_app(
        {
            "state_dir": tmp_path,
            "identities": {
                "fixture-token": {
                    "identity_ref": "operator-1",
                    "roles": ["operator", "viewer", "deployer"],
                    "targets": ["lab"],
                }
            },
            "limits": {},
        }
    )
    return TestClient(app)


def test_integrated_mode_rejects_injected_standalone_peers(tmp_path):
    peers = PeerClient("standalone")
    with pytest.raises(ValueError, match="peer mode"):
        create_app({"mode": "integrated", "state_dir": tmp_path, "peers": peers})


def test_duplicate_json_keys_fail_before_mutation(tmp_path):
    c = client(tmp_path)
    response = c.post(
        "/v1/targets",
        content='{"schema_version":"1.0","schema_version":"1.0","request_id":"x","data":{}}',
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer fixture-token",
            "Idempotency-Key": "x",
        },
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_schema"


def test_health_and_contract_validation(tmp_path):
    c = client(tmp_path)
    response = c.get("/v1/health")
    assert response.status_code == 200
    assert response.json()["data"]["ready"] is False
    headers = {"Authorization": "Bearer fixture-token", "Idempotency-Key": "target-1"}
    target = {
        "target_ref": "lab",
        "policy_ref": "policy",
        "revision": "1",
        "identity_refs": ["identity"],
        "expires_at": "2099-01-01T00:00:00Z",
        "environment": "synthetic_lab",
        "authorized": True,
    }
    assert (
        c.post("/v1/targets", json=envelope(target, "2.0"), headers=headers).status_code
        == 409
    )
    assert (
        c.post(
            "/v1/targets", json=envelope({**target, "unknown": 1}), headers=headers
        ).status_code
        == 400
    )
    assert (
        c.post(
            "/v1/targets",
            json=envelope({**target, "authorized": "true"}),
            headers=headers,
        ).status_code
        == 400
    )
    accepted = c.post("/v1/targets", json=envelope(target), headers=headers)
    assert accepted.status_code == 200
    assert accepted.json()["data"]["target_ref"] == "lab"
    assert (
        c.post("/v1/targets", json=envelope(target), headers=headers).status_code == 200
    )
    assert (
        c.post(
            "/v1/targets", json=envelope({**target, "revision": "2"}), headers=headers
        ).status_code
        == 409
    )
    assert c.post("/v1/targets", json=envelope(target)).status_code == 401
    assert (
        c.post(
            "/v1/targets",
            json=envelope({**target, "target_ref": "other"}),
            headers=headers,
        ).status_code
        == 403
    )


def test_session_validation_requires_registered_controller_identity(tmp_path):
    c = client(tmp_path)
    assert c.get("/v1/session").status_code == 401
    assert (
        c.get("/v1/session", headers={"Authorization": "Bearer unknown"}).status_code
        == 401
    )
    valid = c.get("/v1/session", headers={"Authorization": "Bearer fixture-token"})
    assert valid.status_code == 200
    assert valid.json()["data"] == {"authenticated": True}


def test_deployment_dedup_and_scope(tmp_path):
    c = client(tmp_path)
    headers = {"Authorization": "Bearer fixture-token", "Idempotency-Key": "target"}
    target = {
        "target_ref": "lab",
        "policy_ref": "policy",
        "revision": "1",
        "identity_refs": ["identity"],
        "expires_at": "2099-01-01T00:00:00Z",
        "environment": "synthetic_lab",
        "authorized": True,
    }
    assert (
        c.post("/v1/targets", json=envelope(target), headers=headers).status_code == 200
    )
    event = {
        "event_id": "deploy-1",
        "target_ref": "lab",
        "revision": "2",
        "previous_revision": "1",
        "observed_at": datetime.now(UTC).isoformat(),
        "source": "deploy",
        "source_verified": False,
        "affected_refs": [],
        "evidence_refs": [],
    }
    headers["Idempotency-Key"] = "event-1"
    assert (
        c.post("/v1/events/deploy", json=envelope(event), headers=headers).json()[
            "data"
        ]["duplicate"]
        is False
    )
    headers["Idempotency-Key"] = "event-2"
    assert (
        c.post("/v1/events/deploy", json=envelope(event), headers=headers).json()[
            "data"
        ]["duplicate"]
        is True
    )
    assert (
        c.post(
            "/v1/events/deploy",
            json=envelope({**event, "revision": "3"}),
            headers={**headers, "Idempotency-Key": "event-3"},
        ).status_code
        == 409
    )
