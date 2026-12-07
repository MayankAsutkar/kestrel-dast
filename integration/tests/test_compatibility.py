"""Real producer/consumer code over local ASGI; no target or provider traffic."""

import asyncio
import copy
import json

import httpx
import pytest
from controller.api import create_app
from controller.compatibility import dispatch_allowed, peer_is_ready, wire_payload
from controller.contracts import Envelope, Limits
from controller.orchestration import GraphSnapshot, Orchestrator
from controller.peers import PeerClient
from discovery.contracts import Discover
from fastapi.testclient import TestClient
from pydantic import ValidationError
from verification.contracts import PlanInput, VerifyInput
from warden.contracts import AuthorizeRequest

TARGET = {
    "target_ref": "synthetic-target",
    "policy_ref": "synthetic-policy",
    "revision": "v1",
    "identity_refs": ["synthetic-identity"],
    "expires_at": "2099-01-01T00:00:00Z",
    "environment": "synthetic_lab",
    "authorized": True,
}
LIMITS = {
    "limits_ref": "synthetic-limits",
    "deadline_at": "2099-01-01T00:00:00Z",
    "max_steps": 20,
    "max_requests": 20,
    "max_retries": 0,
    "max_model_calls": 0,
    "max_cost_minor": 0,
    "currency": "USD",
}


def test_actual_peer_request_models_and_shared_exports():
    async def check():
        peers = PeerClient("standalone")
        try:
            data = {
                "run_id": "synthetic-run",
                "target_profile": TARGET,
                "limits": LIMITS,
                "approved_observation_refs": [],
            }
            Discover.model_validate(wire_payload("discovery", "/v1/discover", data))
            graph = await peers.call(
                "discovery", "POST", "/v1/discover", data, "discover-1"
            )
            GraphSnapshot.model_validate(graph)
            request = {
                "run_id": "synthetic-run",
                "target_profile": TARGET,
                "graph_snapshot": graph,
                "limits": LIMITS,
            }
            PlanInput.model_validate(wire_payload("verification", "/v1/plan", request))
            plan = (
                await peers.call("verification", "POST", "/v1/plan", request, "plan-1")
            )["plans"][0]
            AuthorizeRequest.model_validate(
                wire_payload(
                    "warden",
                    "/v1/authorize",
                    {
                        "run_id": "synthetic-run",
                        "plan": plan,
                        "identity_ref": "synthetic-identity",
                    },
                )
            )
            VerifyInput.model_validate(
                wire_payload(
                    "verification",
                    "/v1/verify",
                    {
                        "run_id": "synthetic-run",
                        "plan": plan,
                        "revision": "v1",
                        "evidence_refs": [],
                    },
                )
            )
        finally:
            await peers.aclose()

    asyncio.run(check())


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": "2.0"},
        {"untrusted": True},
        {"data": {**LIMITS, "max_cost_minor": True}},
    ],
)
def test_strict_envelope_rejects_before_mutation(change):
    value = {"schema_version": "1.0", "request_id": "test", "data": LIMITS}
    value.update(change)
    with pytest.raises(ValidationError):
        Envelope[Limits].model_validate(value)


def test_alias_conflict_and_readiness_fail_closed():
    with pytest.raises(ValueError):
        wire_payload("warden", "/v1/execute", {"plan": {}, "test_plan": {}})
    good = {"mode": "integrated", "contract_version": "1.0", "readiness": True}
    assert peer_is_ready("verification", good)
    assert peer_is_ready("warden", good)
    assert not peer_is_ready("warden", {**good, "ready": False})
    assert not peer_is_ready("warden", {**good, "readiness": "true"})
    for bad in (
        {**good, "readiness": "true"},
        {**good, "ready": False},
        {**good, "mode": "standalone"},
        {**good, "contract_version": "2.0"},
    ):
        assert not peer_is_ready("verification", bad)
    assert not dispatch_allowed("integrated")


def test_limits_cannot_change_after_restart(tmp_path):
    config = {"state_dir": tmp_path, "limits": {LIMITS["limits_ref"]: LIMITS}}
    create_app(config)
    create_app(config)
    changed = copy.deepcopy(config)
    changed["limits"][LIMITS["limits_ref"]]["max_cost_minor"] = 1
    with pytest.raises(ValueError, match="immutable"):
        create_app(changed)


def test_durable_replay_has_stable_header_and_envelope_correlation():
    async def check():
        observed = []
        saved = {}

        async def handler(request):
            body = json.loads(request.content)
            assert request.headers["X-Request-ID"] == body["request_id"]
            assert "test_plan" in body["data"] and "plan" not in body["data"]
            observed.append(body["request_id"])
            saved.setdefault(
                "response",
                {
                    "schema_version": "1.0",
                    "request_id": body["request_id"],
                    "data": {"status": "denied"},
                },
            )
            return httpx.Response(200, json=saved["response"])

        peers = PeerClient(
            "integrated",
            urls={
                n: "http://127.0.0.1:1" for n in ("discovery", "verification", "warden")
            },
            tokens={
                n: f"synthetic-test-only-{n}"
                for n in ("discovery", "verification", "warden")
            },
        )
        await peers._clients["warden"].aclose()
        # Test-only transport replacement exercises the real adapter, never a target.
        peers._clients["warden"] = httpx.AsyncClient(
            transport=httpx.MockTransport(handler), base_url="http://local"
        )
        try:
            for _ in range(2):
                await peers.call(
                    "warden", "POST", "/v1/authorize", {"plan": {}}, "same-key"
                )
            assert observed[0] == observed[1]
        finally:
            await peers.aclose()

    asyncio.run(check())


def test_actual_discovery_and_verifier_stay_unready_integrated(tmp_path, monkeypatch):
    from discovery.api import create_app as discovery_app
    from verification.api import create_app as verifier_app

    monkeypatch.setenv("KESTREL_STATE_DIR", str(tmp_path / "verification"))
    with TestClient(
        discovery_app(state_dir=tmp_path / "discovery", mode="integrated")
    ) as client:
        assert client.get("/v1/health").status_code == 503
    with TestClient(
        verifier_app(
            mode="integrated",
            token="synthetic-test-only",
            integrated_policy_approved=False,
        )
    ) as client:
        response = client.get(
            "/v1/capabilities", headers={"Authorization": "Bearer synthetic-test-only"}
        )
        assert response.status_code == 200
        assert response.json()["data"]["readiness"] is False


def test_integrated_scheduler_never_dispatches_with_pending_decisions(tmp_path):
    class ForbiddenPeers:
        async def call(self, *args, **kwargs):
            raise AssertionError("Unreviewed target operation attempted")

    scheduler = Orchestrator(tmp_path / "state.sqlite3", ForbiddenPeers(), "integrated")
    run = scheduler.create_run(TARGET, LIMITS, "run-key", "operator")
    asyncio.run(scheduler.advance(run["run_id"]))
    assert scheduler.get_run(run["run_id"])["status"] == "pending"


def test_exported_candidates_have_no_drift():
    from contracts.export import ROOT, artifacts

    for name, expected in zip(("schemas.json", "manifest.json"), artifacts()):
        assert (ROOT / "contracts" / name).read_text(encoding="utf-8") == expected
