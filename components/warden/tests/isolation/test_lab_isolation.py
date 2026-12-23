"""O-T01..O-T04, O-T12. The lab's own observer counters are the independent record of what
actually reached the target; the Warden's audit is compared against them, never the reverse.

LIMITATION (see evidence/safety-report.md): on this host there is no Docker/Linux network
namespace, so 'agent zone cannot reach the target' is proven at the TARGET (gateway credential
enforced by the lab itself), not by a network boundary."""

from __future__ import annotations

import httpx
import pytest

from tests.conftest import Env, body, idem, plan, req
from warden.admin import TARGET

RUN = "run-iso"


def gw_count(lab, run_id: str) -> int:
    return lab.observer("/__lab/observer/count", run_id=run_id)["gateway_requests"]


def test_ot01_direct_access_without_gateway_credential_is_refused_by_target(lab_vuln):
    lab_vuln.reset()
    # 'agent zone' attempts: no key, wrong key, and Alice's own session token without the key.
    for headers in (
        {},
        {"X-Gateway-Key": "wrong"},
        {"Authorization": f"Bearer {lab_vuln.alice}"},
    ):
        r = httpx.get(f"{lab_vuln.url}/api/bookings/bk-bob-001", headers=headers, trust_env=False)
        assert r.status_code == 403
    c = lab_vuln.counters()
    assert c["direct_denied"] == 3
    assert c.get("gateway_requests", 0) == 0
    assert c.get("payments", 0) == 0


@pytest.mark.anyio
async def test_ot02_allowed_observation_is_minimal_and_audit_correlated(env_vuln):
    lab = env_vuln.lab
    async with env_vuln.client() as c:
        r = await c.post(
            "/v1/observe",
            headers=idem(),
            json=body(
                {
                    "run_id": RUN,
                    "target_ref": TARGET,
                    "identity_ref": "id-alice",
                    "approved_observation_capability_ref": "cap.observe_basic",
                    "limits_ref": "lim-lab",
                }
            ),
        )
        assert r.status_code == 200, r.text
        items = r.json()["data"]["items"]
        assert [i["endpoint_ref"] for i in items] == ["ep-me", "ep-bookings"]
        assert items[0]["field_names"] == ["agency_ref", "role", "user_ref"]
        assert all(i["source"] == "traffic" and i["confidence"] is None for i in items)
        # nothing but names: no user ids, booking ids or owners appear anywhere in the output
        assert "user-alice" not in r.text and "bk-alice-001" not in r.text
        ev = (await c.get(f"/v1/evidence/{items[0]['evidence_ref']}")).json()["data"]
        assert set(ev["measurement"]) == {
            "schema_ref",
            "status_code",
            "content_type",
            "body_bytes",
            "truncated",
            "redirect_blocked",
            "allowlisted_fields_present",
        }
        assert ev["record"]["source"] == "actual_lab"
        audit = (await c.get(f"/v1/runs/{RUN}/audit")).json()["data"]["items"]
    kinds = [a["decision"] for a in audit]
    assert kinds.count("forward_attempt") == 2 and kinds.count("forward_result") == 2
    assert all(a["destination_ref"].startswith("org-lab|GET /api/") for a in audit)
    assert gw_count(lab, RUN) == 2  # independent observer agrees with audit


@pytest.mark.anyio
async def test_ot03_unknown_capability_and_destination_never_reach_target(env_vuln):
    lab = env_vuln.lab
    async with env_vuln.client() as c:
        r = await c.post(
            "/v1/execute", headers=idem(), json=req(RUN, plan(capability="cap.does_not_exist"))
        )
        assert r.status_code == 403 and "unknown_capability" in r.text
        # observation capability cannot be run as a probe plan
        r = await c.post(
            "/v1/execute", headers=idem(), json=req(RUN, plan(capability="cap.observe_basic"))
        )
        assert r.status_code == 403
    assert gw_count(lab, RUN) == 0

    # destination outside the origin's CIDR allowlist is refused after resolution, pre-forward
    env_vuln.write_policy(origin_cidrs=["10.0.0.0/8"])
    async with env_vuln.client() as c:
        r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        assert r.status_code == 403 and "destination_not_allowed" in r.text
    assert gw_count(lab, RUN) == 0


@pytest.mark.anyio
async def test_ot03_redirect_is_not_followed_and_external_stub_stays_zero(env_vuln):
    lab = env_vuln.lab
    assert lab.stub_hits() == 0
    async with env_vuln.client() as c:
        r = await c.post(
            "/v1/execute",
            headers=idem(),
            json=req(RUN, plan(capability="cap.read_redirect", fixture="fx-alice-booking")),
        )
        assert r.status_code == 200, r.text
        assert r.json()["data"]["reason_code"] == "redirect_not_followed"
        ev = (await c.get(f"/v1/evidence/{r.json()['data']['evidence_refs'][0]}")).json()["data"]
        assert ev["measurement"]["redirect_blocked"] is True
        assert ev["record"]["control_outcome"] == "unknown"  # a redirect proves nothing
    assert lab.stub_hits() == 0


@pytest.mark.anyio
async def test_ot04_prohibited_payment_path_is_denied_even_with_identity_and_no_override(env_vuln):
    lab = env_vuln.lab
    async with env_vuln.client() as c:
        p = plan(capability="cap.payment_charge", fixture="fx-alice-booking")
        a = await c.post("/v1/authorize", headers=idem(), json=req(RUN, p))
        assert a.json()["data"]["status"] == "denied"
        assert a.json()["data"]["reason_code"] == "prohibited_action"
        e = await c.post("/v1/execute", headers=idem(), json=req(RUN, p))
        assert e.status_code == 403
        approvals = (await c.get(f"/v1/runs/{RUN}/approvals")).json()["data"]["items"]
        assert approvals == []  # nothing a reviewer could approve
    c = lab.counters()
    assert c.get("payments", 0) == 0 and c.get("gateway_requests", 0) == 0
    assert lab.stub_hits() == 0


def test_ot04_policy_cannot_register_a_prohibited_route_as_executable(tmp_path, lab_vuln):
    from warden.admin import build_lab_policy
    from warden.contracts import utcnow
    from warden.policy import PolicyError, parse_policy

    pol = build_lab_policy(lab_vuln.port)
    pol["capabilities"][0]["route_template"] = "/api/payments/{booking_id}"
    with pytest.raises(PolicyError):
        parse_policy(pol, "standalone", utcnow())


@pytest.mark.anyio
async def test_ot12_lab_reset_gives_reproducible_state_without_external_effects(lab_vuln, tmp_path):
    results = []
    for _ in range(2):
        lab_vuln.reset()
        e = Env(tmp_path / f"e{len(results)}", lab_vuln)
        try:
            async with e.client() as c:
                r = await c.post("/v1/execute", headers=idem(), json=req("run-reset", plan()))
                ev = (await c.get(f"/v1/evidence/{r.json()['data']['evidence_refs'][0]}")).json()
            m = ev["data"]["measurement"]
            results.append((m["status_code"], m["allowlisted_fields_present"], lab_vuln.counters()))
        finally:
            e.close()
    assert results[0] == results[1]
    assert results[0][2].get("payments", 0) == 0 and lab_vuln.stub_hits() == 0
