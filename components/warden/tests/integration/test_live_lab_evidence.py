"""Opted-in live lab evidence binds real HTTP resource identifiers to dispatch."""
import json
import pytest
from tests.conftest import idem, plan, req
from warden.evidence import synthetic_identifiers
from warden.gateway import GatewayResult


def test_synthetic_values_are_fixed_minimal_and_complete():
    def result(data, **kw):
        return GatewayResult(200, "application/json", json.dumps(data).encode(),
                             kw.get("truncated", False), False, "rev-1")
    assert synthetic_identifiers(result({"booking_id": "bk-bob-001", "owner_ref": "secret", "extra": "secret"})) == {"booking_id": "bk-bob-001"}
    assert synthetic_identifiers(result({"booking_id": ["bk-bob-001"]})) == {}
    assert synthetic_identifiers(result({"booking_id": "bk-bob-001"}, truncated=True)) == {}
    assert synthetic_identifiers(result([{"booking_id": "bk-bob-001"}])) == {}


@pytest.mark.anyio
async def test_live_evidence_binds_actual_response_and_receipt(env_vuln, monkeypatch):
    monkeypatch.setenv("WARDEN_LIVE_LAB_EVIDENCE", "1")
    test_plan = plan()
    async with env_vuln.client() as c:
        response = await c.post("/v1/execute", json=req("run-bound", test_plan), headers=idem())
        assert response.status_code == 200, response.text
        evidence_ref = response.json()["data"]["evidence_refs"][0]
        evidence = (await c.get(f"/v1/evidence/{evidence_ref}")).json()["data"]
        receipts = (await c.get("/v1/runs/run-bound/receipts")).json()["data"]["items"]
    measurement = evidence["measurement"]
    assert measurement["synthetic_identifiers"] == {"booking_id": "bk-bob-001", "owner_ref": "user-bob", "agency_ref": "agency-moon"}
    binding = measurement["execution_binding"]
    assert binding == {"identity_ref": "id-alice", "fixture_ref": "fx-bob-booking", "receipt_id": receipts[0]["receipt_id"], "policy_ref": "pol-lab", "policy_revision": 1, "capability_ref": "cap.read_booking"}
    assert receipts[0]["plan_id"] == evidence["record"]["plan_id"] == test_plan["plan_id"]
    assert receipts[0]["outcome"] == "completed"


@pytest.mark.anyio
async def test_default_evidence_has_no_identifier_values(env_vuln, monkeypatch):
    monkeypatch.delenv("WARDEN_LIVE_LAB_EVIDENCE", raising=False)
    async with env_vuln.client() as c:
        response = await c.post("/v1/execute", json=req("run-default", plan()), headers=idem())
        ref = response.json()["data"]["evidence_refs"][0]
        measurement = (await c.get(f"/v1/evidence/{ref}")).json()["data"]["measurement"]
    assert "synthetic_identifiers" not in measurement
    assert "execution_binding" not in measurement


@pytest.mark.anyio
async def test_v1_v2_v3_real_http_controlled_revision_lifecycle(env_vuln, monkeypatch):
    import httpx
    monkeypatch.setenv("WARDEN_LIVE_LAB_EVIDENCE", "1")
    revisions = []
    async with env_vuln.client() as c:
        for variant, expected_status in (("v1", 403), ("v2", 200), ("v3", 403)):
            async with httpx.AsyncClient(trust_env=False) as deploy:
                changed = await deploy.post(f"{env_vuln.lab.url}/__lab/patch/{variant}", headers={"X-Observer-Token": env_vuln.lab.observer_token})
            assert changed.status_code == 200
            response = await c.post("/v1/execute", json=req(f"run-{variant}", plan()), headers=idem())
            assert response.status_code == 200, response.text
            ref = response.json()["data"]["evidence_refs"][0]
            evidence = (await c.get(f"/v1/evidence/{ref}")).json()["data"]
            assert evidence["measurement"]["status_code"] == expected_status
            assert evidence["record"]["revision"] == changed.json()["revision"]
            revisions.append(evidence["record"]["revision"])
            if expected_status == 403:
                assert evidence["measurement"]["synthetic_identifiers"] == {}
    assert len(set(revisions)) == 3
