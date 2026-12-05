"""V1 negative contract cases; no application targets or live peers."""

import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from controller.api import create_app
from controller.contracts import (
    ApprovalRequest,
    ChangeEvent,
    Envelope,
    HaltRequest,
    Limits,
    RetestRequest,
    RunRequest,
    TargetProfile,
)


def future():
    return (datetime.now(UTC) + timedelta(hours=1)).isoformat()


@pytest.mark.parametrize(
    ("model", "valid", "invalid"),
    [
        (
            TargetProfile,
            {
                "target_ref": "t",
                "policy_ref": "p",
                "revision": "v",
                "identity_refs": ["i"],
                "expires_at": future(),
                "environment": "synthetic_lab",
                "authorized": True,
            },
            {"environment": "production"},
        ),
        (
            ChangeEvent,
            {
                "event_id": "e",
                "target_ref": "t",
                "revision": "v2",
                "previous_revision": "v1",
                "observed_at": future(),
                "source": "deploy",
                "source_verified": True,
                "affected_refs": [],
                "evidence_refs": [],
            },
            {"source_verified": "true"},
        ),
        (
            Limits,
            {
                "limits_ref": "l",
                "deadline_at": future(),
                "max_steps": 10,
                "max_requests": 10,
                "max_retries": 0,
                "max_model_calls": 0,
                "max_cost_minor": 0,
                "currency": "USD",
            },
            {"max_requests": True},
        ),
        (
            RunRequest,
            {"target_ref": "t", "revision": "v", "limits_ref": "l"},
            {"target_ref": 123},
        ),
        (HaltRequest, {"reason_code": "operator"}, {"reason_code": 123}),
        (RetestRequest, {"revision": "v2", "limits_ref": "l"}, {"revision": 123}),
        (
            ApprovalRequest,
            {"decision": "approve", "plan_digest": "a" * 64, "reason_code": "reviewed"},
            {"decision": "other"},
        ),
    ],
)
def test_post_schema_roundtrip_and_invalid_fields(model, valid, invalid):
    payload = {"schema_version": "1.0", "request_id": "test", "data": valid}
    schema = Envelope[model]
    assert (
        schema.model_validate_json(
            schema.model_validate(payload).model_dump_json()
        ).data.model_dump(exclude_none=True)
        == valid
    )
    with pytest.raises(ValidationError):
        schema.model_validate({**payload, "data": {**valid, **invalid}})
    with pytest.raises(ValidationError):
        schema.model_validate({**payload, "data": {**valid, "unknown": "invalid"}})
    with pytest.raises(ValidationError):
        schema.model_validate({**payload, "schema_version": "2.0"})


@pytest.mark.parametrize(
    ("method", "path", "expected_status"),
    [("GET", "/v1/not-a-controller-route", 404), ("GET", "/v1/targets", 405)],
)
def test_router_errors_have_contract_envelope(tmp_path, method, path, expected_status):
    app = create_app({"state_dir": tmp_path})
    with TestClient(app) as client:
        response = client.request(method, path)
    assert response.status_code == expected_status
    body = response.json()
    assert set(body) == {"schema_version", "request_id", "error"}
    assert body["schema_version"] == "1.0"
    assert set(body["error"]) == {"code", "message", "retryable"}


def test_post_request_id_roundtrips_in_response(tmp_path):
    config = {
        "state_dir": tmp_path,
        "identities": {
            "auth": {
                "identity_ref": "operator",
                "roles": ["operator"],
                "targets": ["lab"],
            }
        },
    }
    target = {
        "target_ref": "lab",
        "policy_ref": "p",
        "revision": "v",
        "identity_refs": ["i"],
        "expires_at": future(),
        "environment": "synthetic_lab",
        "authorized": True,
    }
    with TestClient(create_app(config)) as client:
        response = client.post(
            "/v1/targets",
            headers={"Authorization": "Bearer auth", "Idempotency-Key": "t"},
            json={
                "schema_version": "1.0",
                "request_id": "correlation-42",
                "data": target,
            },
        )
    assert response.status_code == 200
    assert response.json()["request_id"] == "correlation-42"
    assert response.headers["x-request-id"]


def test_request_id_control_characters_never_reach_header(tmp_path):
    config = {
        "state_dir": tmp_path,
        "identities": {
            "auth": {
                "identity_ref": "operator",
                "roles": ["operator"],
                "targets": ["lab"],
            }
        },
    }
    target = {
        "target_ref": "lab",
        "policy_ref": "p",
        "revision": "v",
        "identity_refs": ["i"],
        "expires_at": future(),
        "environment": "synthetic_lab",
        "authorized": True,
    }
    with TestClient(create_app(config)) as client:
        response = client.post(
            "/v1/targets",
            headers={"Authorization": "Bearer auth", "Idempotency-Key": "t"},
            json={
                "schema_version": "1.0",
                "request_id": "bad\r\nInjected: yes",
                "data": target,
            },
        )
    assert response.status_code == 200
    assert response.json()["request_id"] == "bad\r\nInjected: yes"
    assert "\r" not in response.headers["x-request-id"]
    assert "\n" not in response.headers["x-request-id"]


def test_health_reports_stopped_scheduler_worker(tmp_path):
    app = create_app(
        {
            "state_dir": tmp_path,
            "identities": {
                "auth": {
                    "identity_ref": "operator",
                    "roles": ["viewer"],
                    "targets": ["lab"],
                }
            },
            "limits": {
                "lim": {
                    "limits_ref": "lim",
                    "deadline_at": future(),
                    "max_steps": 1,
                    "max_requests": 1,
                    "max_retries": 0,
                    "max_model_calls": 0,
                    "max_cost_minor": 0,
                    "currency": "USD",
                }
            },
        }
    )
    with TestClient(app) as client:
        assert client.get("/v1/health").json()["data"]["ready"] is True

        class EndedWorker:
            def done(self):
                return True

        app.state.worker_task = EndedWorker()
        assert client.get("/v1/health").json()["data"]["ready"] is False


@pytest.mark.parametrize("endpoint", ["approvals", "audit"])
def test_peer_proxy_rejects_cross_scope_records(tmp_path, endpoint):
    async def exercise():
        identities = {
            "auth": {
                "identity_ref": "operator",
                "roles": ["operator", "viewer"],
                "targets": ["lab"],
            }
        }
        limits = {
            "lim": {
                "limits_ref": "lim",
                "deadline_at": future(),
                "max_steps": 10,
                "max_requests": 10,
                "max_retries": 0,
                "max_model_calls": 0,
                "max_cost_minor": 0,
                "currency": "USD",
            }
        }
        app = create_app(
            {"state_dir": tmp_path, "identities": identities, "limits": limits}
        )
        old_peers = app.state.peers

        class MaliciousPeer:
            async def call(self, service, method, path, **kwargs):
                if path.endswith("/verification"):
                    return {
                        "integrity": "unknown",
                        "record_count": 0,
                        "checked_at": future(),
                        "completeness": "unknown",
                    }
                if endpoint == "approvals":
                    return {
                        "items": [
                            {
                                "approval_id": "a",
                                "plan_digest": "a" * 64,
                                "target_ref": "other-target",
                                "policy_ref": "p",
                                "expires_at": future(),
                                "status": "awaiting_approval",
                            }
                        ],
                        "next_cursor": None,
                    }
                return {
                    "items": [
                        {
                            "audit_ref": "a",
                            "run_id": "other-run",
                            "plan_id": None,
                            "sequence": 1,
                            "occurred_at": future(),
                            "destination_ref": "redacted",
                            "decision": "denied",
                            "reason_code": "test",
                            "response_status": None,
                            "previous_hash": "0" * 64,
                            "hash": "a" * 64,
                        }
                    ],
                    "next_cursor": None,
                }

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://controller.local",
                headers={"Authorization": "Bearer auth"},
            ) as client:

                async def post(path, data, key):
                    return await client.post(
                        path,
                        headers={"Idempotency-Key": key},
                        json={
                            "schema_version": "1.0",
                            "request_id": "test",
                            "data": data,
                        },
                    )

                target = {
                    "target_ref": "lab",
                    "policy_ref": "p",
                    "revision": "v",
                    "identity_refs": ["i"],
                    "expires_at": future(),
                    "environment": "synthetic_lab",
                    "authorized": True,
                }
                assert (await post("/v1/targets", target, "target")).status_code == 200
                created = await post(
                    "/v1/runs",
                    {"target_ref": "lab", "revision": "v", "limits_ref": "lim"},
                    "run",
                )
                assert created.status_code == 200
                run_id = created.json()["data"]["run_id"]
                app.state.peers = MaliciousPeer()
                response = await client.get(f"/v1/runs/{run_id}/{endpoint}")
                assert response.status_code == 503
                assert response.json()["error"]["code"] == "dependency_unavailable"
        finally:
            await old_peers.aclose()

    asyncio.run(exercise())
