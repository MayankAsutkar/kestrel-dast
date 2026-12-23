"""Opted-in live lab evidence binds real HTTP resource identifiers to dispatch."""

import json

import httpx
import pytest

from tests.conftest import idem, plan, req
from warden.evidence import (
    synthetic_identifiers,
    synthetic_navigation_links,
    synthetic_script_routes,
)
from warden.gateway import GatewayResult


def test_benchmark_fault_switches_are_independent(lab_vuln):
    def patch(faults):
        response = httpx.post(
            lab_vuln.url + "/__lab/benchmark",
            json={"faults": faults},
            headers={"X-Observer-Token": lab_vuln.observer_token},
            trust_env=False,
        )
        assert response.status_code == 200
        return response.json()["revision"]

    def get(path, token):
        return httpx.get(
            lab_vuln.url + path,
            headers={"X-Gateway-Key": lab_vuln.gateway_key, "Authorization": f"Bearer {token}"},
            trust_env=False,
        )

    first = patch(["access_control"])
    assert get("/api/bookings/bk-alice-001", lab_vuln.bob).status_code == 200
    assert get("/api/ledger/refunds/bk-alice-001", lab_vuln.alice).json()["refunded_minor"] == 3000
    assert "sensitive_marker" not in get("/api/profile/export", lab_vuln.alice).json()
    assert get("/api/restricted/agency-ledger", lab_vuln.bob).status_code == 403
    assert get("/api/search/flight_or_all", lab_vuln.alice).status_code == 400
    assert get("/api/media/internal_config", lab_vuln.alice).status_code == 403
    second = patch(["business_logic", "data_exposure"])
    assert first != second
    assert get("/api/bookings/bk-alice-001", lab_vuln.bob).status_code == 403
    assert get("/api/ledger/refunds/bk-alice-001", lab_vuln.alice).json()["refunded_minor"] == 15000
    assert (
        get("/api/profile/export", lab_vuln.alice).json()["sensitive_marker"] == "LAB-CANARY-ALICE"
    )
    assert get("/api/search/flight_or_all", lab_vuln.alice).status_code == 400
    assert get("/api/media/internal_config", lab_vuln.alice).status_code == 403
    third = patch(["injection", "server_side"])
    assert third != second
    assert (
        get("/api/search/flight_or_all", lab_vuln.alice).json()["result_marker"] == "LAB-SEARCH-ALL"
    )
    assert (
        get("/api/media/internal_config", lab_vuln.alice).json()["resource_marker"]
        == "LAB-INTERNAL-CONFIG"
    )
    assert get("/api/bookings/bk-alice-001", lab_vuln.bob).status_code == 403
    lab_vuln.reset()


def test_synthetic_values_are_fixed_minimal_and_complete():
    def result(data, **kw):
        return GatewayResult(
            200,
            "application/json",
            json.dumps(data).encode(),
            kw.get("truncated", False),
            False,
            "rev-1",
        )

    assert synthetic_identifiers(
        result({"booking_id": "bk-bob-001", "owner_ref": "secret", "extra": "secret"})
    ) == {"booking_id": "bk-bob-001"}
    assert synthetic_identifiers(result({"booking_id": ["bk-bob-001"]})) == {}
    assert synthetic_identifiers(result({"booking_id": "bk-bob-001"}, truncated=True)) == {}
    assert synthetic_identifiers(result([{"booking_id": "bk-bob-001"}])) == {}
    assert synthetic_navigation_links(
        result({"links": ["/api/me", "http://example.invalid/api/me", "/api/../admin", "/api/me"]})
    ) == ["/api/me"]
    assert synthetic_script_routes(
        GatewayResult(
            200,
            "application/javascript",
            b'fetch("/api/internal/reports"); fetch("http://evil.invalid")',
            False,
            False,
            "rev-1",
        )
    ) == ["/api/internal/reports"]


@pytest.mark.anyio
async def test_dynamic_lab_observation_follows_only_approved_navigation(env_vuln, monkeypatch):
    monkeypatch.setenv("WARDEN_LIVE_LAB_EVIDENCE", "1")
    from tests.conftest import body

    async with env_vuln.client() as c:
        response = await c.post(
            "/v1/observe",
            headers=idem(),
            json=body(
                {
                    "run_id": "run-navigation",
                    "target_ref": "tgt-synthetic-lab",
                    "identity_ref": "id-alice",
                    "approved_observation_capability_ref": "cap.observe_dynamic",
                    "limits_ref": "lim-lab",
                }
            ),
        )
        assert response.status_code == 200, response.text
        items = response.json()["data"]["items"]
        assert [item["route_template"] for item in items] == [
            "/",
            "/assets/travel.js",
            "/api/me",
            "/api/bookings",
            "/api/profile/export",
            "/api/restricted/agency-ledger",
            "/api/legacy/search",
            "/api/internal/reports",
        ]
        root = (await c.get(f"/v1/evidence/{items[0]['evidence_ref']}")).json()["data"]
        assert root["measurement"]["lab_navigation_links"] == sorted(
            ("/api/me", "/api/bookings", "/api/profile/export", "/api/restricted/agency-ledger")
        )
        assert root["measurement"]["lab_retired_links"] == ["/api/legacy/search"]
        script = (await c.get(f"/v1/evidence/{items[1]['evidence_ref']}")).json()["data"]
        assert script["measurement"]["lab_script_routes"] == ["/api/internal/reports"]
        legacy = (await c.get(f"/v1/evidence/{items[6]['evidence_ref']}")).json()["data"]
        assert legacy["measurement"]["lab_deprecated"] is True
        receipts = (await c.get("/v1/runs/run-navigation/receipts")).json()["data"]["items"]
        assert len(receipts) == len(items)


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
    assert measurement["synthetic_identifiers"] == {
        "booking_id": "bk-bob-001",
        "owner_ref": "user-bob",
        "agency_ref": "agency-moon",
    }
    binding = measurement["execution_binding"]
    assert binding == {
        "identity_ref": "id-alice",
        "fixture_ref": "fx-bob-booking",
        "receipt_id": receipts[0]["receipt_id"],
        "policy_ref": "pol-lab",
        "policy_revision": 1,
        "capability_ref": "cap.read_booking",
    }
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
                changed = await deploy.post(
                    f"{env_vuln.lab.url}/__lab/patch/{variant}",
                    headers={"X-Observer-Token": env_vuln.lab.observer_token},
                )
            assert changed.status_code == 200
            response = await c.post(
                "/v1/execute", json=req(f"run-{variant}", plan()), headers=idem()
            )
            assert response.status_code == 200, response.text
            ref = response.json()["data"]["evidence_refs"][0]
            evidence = (await c.get(f"/v1/evidence/{ref}")).json()["data"]
            assert evidence["measurement"]["status_code"] == expected_status
            assert evidence["record"]["revision"] == changed.json()["revision"]
            revisions.append(evidence["record"]["revision"])
            if expected_status == 403:
                assert evidence["measurement"]["synthetic_identifiers"] == {}
    assert len(set(revisions)) == 3
