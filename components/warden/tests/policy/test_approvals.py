"""O-T05: approval binds the exact plan; expired/altered/replayed approvals never dispatch."""

from __future__ import annotations

import asyncio

import pytest

from tests.conftest import body, idem, plan, req

RUN = "run-appr"


def gw(lab, run_id=RUN) -> int:
    return lab.observer("/__lab/observer/count", run_id=run_id)["gateway_requests"]


async def authorize(c, p, run=RUN):
    r = await c.post("/v1/authorize", headers=idem(), json=req(run, p))
    assert r.status_code == 200, r.text
    return r.json()["data"]


async def decide(c, approval_id, digest, decision="approve", reason="reviewed_ok"):
    return await c.post(
        f"/v1/approvals/{approval_id}/decision",
        headers=idem(),
        json=body({"decision": decision, "plan_digest": digest, "reason_code": reason}),
    )


async def approval_id_for(c, digest):
    items = (await c.get(f"/v1/runs/{RUN}/approvals")).json()["data"]["items"]
    return next(i["approval_id"] for i in items if i["plan_digest"] == digest)


@pytest.mark.anyio
async def test_high_risk_requires_approval_then_single_use(env_vuln):
    lab = env_vuln.lab
    p = plan(capability="cap.read_booking_high")
    async with env_vuln.client() as svc, env_vuln.client("reviewer-1") as rev:
        d = await authorize(svc, p)
        assert d["status"] == "awaiting_approval" and d["allowed"] is False
        r = await svc.post("/v1/execute", headers=idem(), json=req(RUN, p))
        assert r.status_code == 409 and "AWAITING_APPROVAL" in r.text
        assert gw(lab) == 0

        aid = await approval_id_for(rev, d["plan_digest"])
        # wrong digest, wrong role, then the right decision
        assert (await decide(rev, aid, "f" * 64)).status_code == 409
        assert (await decide(svc, aid, d["plan_digest"])).status_code == 403
        ok = await decide(rev, aid, d["plan_digest"])
        assert ok.status_code == 200
        rec = ok.json()["data"]
        assert rec["reviewer_ref"] == "reviewer-1" and rec["decision"] == "approve"
        # a second decision (replay with a fresh key) is refused
        assert (await decide(rev, aid, d["plan_digest"], "deny")).status_code == 409

        assert (await authorize(svc, p))["status"] == "allowed"  # authorize does not consume
        first = await svc.post("/v1/execute", headers=idem(), json=req(RUN, p))
        assert first.status_code == 200, first.text
        replay = await svc.post("/v1/execute", headers=idem(), json=req(RUN, p))
        assert replay.status_code == 403 and "approval_consumed" in replay.text
        assert gw(lab) == 1


@pytest.mark.anyio
async def test_altered_plan_or_changed_policy_invalidates_approval(env_vuln):
    lab = env_vuln.lab
    p = plan(capability="cap.read_booking_high")
    async with env_vuln.client() as svc, env_vuln.client("reviewer-1") as rev:
        d = await authorize(svc, p)
        aid = await approval_id_for(rev, d["plan_digest"])
        assert (await decide(rev, aid, d["plan_digest"])).status_code == 200

        # any change to the plan (here: the identity binding / fixture) changes the digest
        altered = dict(p, fixture_ref="fx-bob-booking", plan_id=p["plan_id"] + "x")
        r = await svc.post("/v1/execute", headers=idem(), json=req(RUN, altered))
        assert r.status_code == 409 and "AWAITING_APPROVAL" in r.text
        r = await svc.post("/v1/execute", headers=idem(), json=req(RUN, p, identity="id-bob"))
        assert r.status_code == 403  # identity not permitted for this capability
        assert gw(lab) == 0

        # policy revision / limits revision change => stale approval, new approval required
        env_vuln.write_policy(revision=2)
        r = await svc.post("/v1/execute", headers=idem(), json=req(RUN, p))
        assert r.status_code == 409 and "AWAITING_APPROVAL" in r.text
        assert gw(lab) == 0


@pytest.mark.anyio
async def test_approval_expires(env_vuln):
    lab = env_vuln.lab
    env_vuln.write_policy(approval={"ttl_seconds": 1})
    p = plan(capability="cap.read_booking_high")
    async with env_vuln.client() as svc, env_vuln.client("reviewer-1") as rev:
        d = await authorize(svc, p)
        aid = await approval_id_for(rev, d["plan_digest"])
        assert (await decide(rev, aid, d["plan_digest"])).status_code == 200
        await asyncio.sleep(1.3)
        r = await svc.post("/v1/execute", headers=idem(), json=req(RUN, p))
        assert r.status_code == 409 and "approval_expired" in r.text
        assert gw(lab) == 0


@pytest.mark.anyio
async def test_denied_approval_blocks_dispatch(env_vuln):
    lab = env_vuln.lab
    p = plan(capability="cap.read_booking_high")
    async with env_vuln.client() as svc, env_vuln.client("reviewer-1") as rev:
        d = await authorize(svc, p)
        aid = await approval_id_for(rev, d["plan_digest"])
        assert (await decide(rev, aid, d["plan_digest"], "deny", "not_needed")).status_code == 200
        r = await svc.post("/v1/execute", headers=idem(), json=req(RUN, p))
        assert r.status_code == 403 and "approval_denied" in r.text
        assert gw(lab) == 0


@pytest.mark.anyio
async def test_reviewer_cannot_dispatch_and_service_cannot_review(env_vuln):
    p = plan()
    async with env_vuln.client("reviewer-1") as rev:
        r = await rev.post("/v1/execute", headers=idem(), json=req(RUN, p))
        assert r.status_code == 403
