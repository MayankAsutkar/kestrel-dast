"""W-D08..W-D10: Warden's real response bytes satisfy the peers' strict parsers (see mirrors)."""

from __future__ import annotations

from datetime import datetime

import pytest

from tests.conftest import body, idem, plan, req
from tests.contract.peer_mirrors import (
    C_ApprovalSummary,
    C_AuditRecord,
    C_ExecutionResult,
    C_PolicyDecision,
    V_Capabilities,
    V_Envelope,
    V_Evidence,
    V_Health,
)

RUN = "run-contract"


def ts(value: str) -> None:
    assert datetime.fromisoformat(value).utcoffset().total_seconds() == 0


@pytest.mark.anyio
async def test_health_and_capabilities_match_verification_strict_models(env_vuln):
    async with env_vuln.client(None) as anon, env_vuln.client("verif") as ver:
        h = (await anon.get("/v1/health")).json()
        V_Envelope.model_validate(h)
        health = V_Health.model_validate(h["data"])
        assert health.readiness is True and health.contract_version == "1.0"
        caps_json = (await ver.get("/v1/capabilities")).json()
        caps = V_Capabilities.model_validate(caps_json["data"])
        assert "cap.read_booking" in caps.supported_capabilities
        assert "http-observation.v1" in caps.evidence_schema_ids
        # diagnostics are NOT on the peer-facing endpoints; they need an operator/viewer/reviewer
        assert "checks" not in h["data"]
        assert (await ver.get("/v1/health/details")).status_code == 403
    async with env_vuln.client("operator-1") as op:
        det = (await op.get("/v1/health/details")).json()["data"]
        assert det["checks"]["audit_integrity"] == "valid" and det["readiness"] is True


@pytest.mark.anyio
async def test_unready_warden_advertises_no_capabilities(env_vuln):
    env_vuln.policy_path.write_text("{not json")
    async with env_vuln.client(None) as anon, env_vuln.client("verif") as ver:
        r = await anon.get("/v1/health")
        assert r.status_code == 503
        health = V_Health.model_validate(r.json()["data"])
        assert health.readiness is False and health.supported_capabilities == []
        caps = V_Capabilities.model_validate((await ver.get("/v1/capabilities")).json()["data"])
        assert caps.readiness is False and caps.evidence_schema_ids == []


@pytest.mark.anyio
async def test_authorize_execute_evidence_audit_match_peer_parsers(env_vuln):
    p = plan()
    async with env_vuln.client("ctl") as ctl, env_vuln.client("verif") as ver:
        r = await ctl.post("/v1/authorize", headers=idem(), json=req(RUN, p))
        dec = C_PolicyDecision.model_validate(r.json()["data"])
        ts(dec.evaluated_at)
        assert dec.status == "allowed"
        r = await ctl.post("/v1/execute", headers=idem(), json=req(RUN, p))
        ex = C_ExecutionResult.model_validate(r.json()["data"])
        assert ex.status == "completed" and len(ex.evidence_refs) == 1
        ev = V_Evidence.model_validate(
            (await ver.get(f"/v1/evidence/{ex.evidence_refs[0]}")).json()["data"]
        )
        ts(ev.record.observed_at)
        assert ev.record.source == "actual_lab"
        assert ev.measurement["schema_ref"] == "http-observation.v1"
        audit = (await ctl.get(f"/v1/runs/{RUN}/audit")).json()["data"]
        assert audit["next_cursor"] is None and audit["items"]
        for item in audit["items"]:
            ts(C_AuditRecord.model_validate(item).occurred_at)


@pytest.mark.anyio
async def test_controller_plan_field_spelling_is_accepted_and_binds_identically(env_vuln):
    """The Controller sends `plan`; the contract text says TestPlan. Same digest, one spelling."""
    p = plan(plan_id="plan-alias-1")
    legacy = req(RUN, p)
    ctl_style = body({"run_id": RUN, "plan": p, "identity_ref": "id-alice"})
    both = body({"run_id": RUN, "plan": p, "test_plan": p, "identity_ref": "id-alice"})
    async with env_vuln.client("ctl") as ctl:
        a = (await ctl.post("/v1/authorize", headers=idem(), json=legacy)).json()["data"]
        b = (await ctl.post("/v1/authorize", headers=idem(), json=ctl_style)).json()["data"]
        assert a["plan_digest"] == b["plan_digest"] and b["status"] == "allowed"
        bad = await ctl.post("/v1/authorize", headers=idem(), json=both)
        assert bad.status_code == 400


@pytest.mark.anyio
async def test_pending_approval_listing_uses_controller_status_value(env_vuln):
    p = plan(capability="cap.read_booking_high", plan_id="plan-hi-1")
    async with env_vuln.client("ctl") as ctl, env_vuln.client("reviewer-1") as rev:
        d = (await ctl.post("/v1/authorize", headers=idem(), json=req(RUN, p))).json()["data"]
        assert d["status"] == "awaiting_approval"
        items = (await ctl.get(f"/v1/runs/{RUN}/approvals")).json()["data"]["items"]
        summary = C_ApprovalSummary.model_validate(items[0])
        assert summary.status == "awaiting_approval" and summary.plan_digest == d["plan_digest"]
        r = await rev.post(
            f"/v1/approvals/{summary.approval_id}/decision",
            headers=idem(),
            json=body(
                {"decision": "approve", "plan_digest": d["plan_digest"], "reason_code": "ok_x"}
            ),
        )
        assert r.status_code == 200
        items = (await ctl.get(f"/v1/runs/{RUN}/approvals")).json()["data"]["items"]
        assert items[0]["status"] == "approved"
