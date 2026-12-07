"""V4 integration hardening: D01 scoped roles, D02 immutable policy revisions, D03 reviewer relay,
D04 uncertain-outcome receipts. Real Warden logic against the real lab subprocess."""

from __future__ import annotations

import asyncio
import json

import pytest

from tests.conftest import Env, body, idem, plan, req

RUN = "run-v4"


def gw(lab, run_id) -> int:
    return lab.observer("/__lab/observer/count", run_id=run_id)["gateway_requests"]


def obs_body(run=RUN):
    return body(
        {
            "run_id": run,
            "target_ref": "tgt-synthetic-lab",
            "identity_ref": "id-alice",
            "approved_observation_capability_ref": "cap.observe_basic",
            "limits_ref": "lim-lab",
        }
    )


# ------------------------------------------------------------------ D01 roles
@pytest.mark.anyio
async def test_scoped_roles_are_least_privilege(env_vuln):
    lab = env_vuln.lab
    p = plan(plan_id="plan-role-1")
    async with (
        env_vuln.client("ctl") as ctl,
        env_vuln.client("disc") as disc,
        env_vuln.client("verif") as ver,
    ):
        # discovery may observe, but cannot authorize/execute/halt
        assert (await disc.post("/v1/observe", headers=idem(), json=obs_body())).status_code == 200
        assert (
            await disc.post("/v1/authorize", headers=idem(), json=req(RUN, p))
        ).status_code == 403
        assert (await disc.post("/v1/execute", headers=idem(), json=req(RUN, p))).status_code == 403
        h = body({"reason_code": "x_stop"})
        assert (await disc.post(f"/v1/runs/{RUN}/halt", headers=idem(), json=h)).status_code == 403
        # controller may authorize/execute, but cannot observe, and never decides approvals
        assert (await ctl.post("/v1/observe", headers=idem(), json=obs_body())).status_code == 403
        assert (await ctl.post("/v1/execute", headers=idem(), json=req(RUN, p))).status_code == 200
        dec = body({"decision": "approve", "plan_digest": "a" * 64, "reason_code": "ok_x"})
        r = await ctl.post("/v1/approvals/appr-x/decision", headers=idem(), json=dec)
        assert r.status_code == 403
        # verifier reads evidence only
        assert (await ver.post("/v1/execute", headers=idem(), json=req(RUN, p))).status_code == 403
        assert (await ver.post("/v1/observe", headers=idem(), json=obs_body())).status_code == 403
        assert (await ver.get(f"/v1/runs/{RUN}/audit")).status_code == 403
        assert (await ver.get(f"/v1/runs/{RUN}/receipts")).status_code == 403
    assert gw(lab, RUN) >= 1


def test_integrated_mode_refuses_legacy_service_role(tmp_path):
    from warden.admin import principal_entry
    from warden.auth import Authenticator

    _, legacy = principal_entry("old", ["service"], ["tgt-synthetic-lab"])
    _, scoped = principal_entry("new", ["controller"], ["tgt-synthetic-lab"])
    f = tmp_path / "p.json"
    f.write_text(json.dumps({"principals": [legacy]}))
    assert Authenticator(f, allow_legacy=True).ready
    refused = Authenticator(f, allow_legacy=False)
    assert not refused.ready and refused.error is not None
    f.write_text(json.dumps({"principals": [scoped]}))
    assert Authenticator(f, allow_legacy=False).ready


# ------------------------------------------------------- D02 policy revisions
@pytest.mark.anyio
async def test_policy_revision_is_immutable_and_cannot_roll_back(env_vuln):
    p = plan(plan_id="plan-rev-1")
    async with env_vuln.client("ctl") as c:
        assert (await c.post("/v1/execute", headers=idem(), json=req(RUN, p))).status_code == 200
        # same revision number, different content (a silently edited policy) -> fail closed
        env_vuln.write_policy(revision=env_vuln._rev, rate=19.0)
        r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan(plan_id="plan-rev-2")))
        assert r.status_code == 503 and "policy_unavailable" in r.text
        assert (await env_vuln.client(None).get("/v1/health")).status_code == 503
        # a genuinely new, higher revision is accepted
        env_vuln.write_policy(revision=10)
        r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan(plan_id="plan-rev-3")))
        assert r.status_code == 200, r.text
        # rolling back to an older revision (even a once-valid one) is refused
        env_vuln.write_policy(revision=5)
        r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan(plan_id="plan-rev-4")))
        assert r.status_code == 503
    # the revision history survives a restart: 10 is still the floor
    env_vuln.write_policy(revision=7)
    env_vuln.restart()
    async with env_vuln.client("ctl") as c:
        r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan(plan_id="plan-rev-5")))
        assert r.status_code == 503


@pytest.mark.anyio
async def test_changed_limits_change_the_binding_digest(env_vuln):
    p = plan(plan_id="plan-lim-1")
    async with env_vuln.client("ctl") as c:
        a = (await c.post("/v1/authorize", headers=idem(), json=req(RUN, p))).json()["data"]
        env_vuln.write_policy(limits_over={"max_requests": 7})
        b = (await c.post("/v1/authorize", headers=idem(), json=req(RUN, p))).json()["data"]
    assert a["plan_digest"] != b["plan_digest"]


# --------------------------------------------------------- D03 reviewer relay
async def _pending(env, ctl, p):
    d = (await ctl.post("/v1/authorize", headers=idem(), json=req(RUN, p))).json()["data"]
    assert d["status"] == "awaiting_approval"
    items = (await ctl.get(f"/v1/runs/{RUN}/approvals")).json()["data"]["items"]
    return d["plan_digest"], items[0]["approval_id"]


def _decide(aid, digest, extra=None):
    return dict(
        url=f"/v1/approvals/{aid}/decision",
        json=body({"decision": "approve", "plan_digest": digest, "reason_code": "ok_x"}),
        headers={**idem(), **(extra or {})},
    )


@pytest.mark.anyio
async def test_reviewer_relay_is_disabled_by_default(env_vuln):
    p = plan(capability="cap.read_booking_high", plan_id="plan-relay-0")
    async with env_vuln.client("ctl") as ctl:
        digest, aid = await _pending(env_vuln, ctl, p)
        tok = {"X-Reviewer-Authorization": f"Bearer {env_vuln.tokens['reviewer-1']}"}
        r = await ctl.post(**_decide(aid, digest, tok))
        assert r.status_code == 403 and "RELAY_DISABLED" in r.text
        ex = await ctl.post("/v1/execute", headers=idem(), json=req(RUN, p))
        assert ex.status_code == 409  # still awaiting approval


@pytest.mark.anyio
async def test_reviewer_identity_comes_from_the_relayed_credential_not_a_claim(tmp_path, lab_vuln):
    lab_vuln.reset()
    env = Env(tmp_path, lab_vuln, relay=True)
    try:
        p = plan(capability="cap.read_booking_high", plan_id="plan-relay-1")
        async with env.client("ctl") as ctl, env.client("disc") as disc:
            digest, aid = await _pending(env, ctl, p)
            rev_tok = f"Bearer {env.tokens['reviewer-1']}"
            # only the controller role may relay; a discovery principal may not
            r = await disc.post(**_decide(aid, digest, {"X-Reviewer-Authorization": rev_tok}))
            assert r.status_code == 403
            # the relayed credential must itself be a reviewer credential
            op_tok = {"X-Reviewer-Authorization": f"Bearer {env.tokens['operator-1']}"}
            assert (await ctl.post(**_decide(aid, digest, op_tok))).status_code == 403
            # garbage credential
            junk = {"X-Reviewer-Authorization": "Bearer not-a-real-token"}
            assert (await ctl.post(**_decide(aid, digest, junk))).status_code == 401
            # the requester (controller) can never approve its own request, even by relaying
            self_tok = {"X-Reviewer-Authorization": f"Bearer {env.tokens['ctl']}"}
            assert (await ctl.post(**_decide(aid, digest, self_tok))).status_code == 403
            # a real reviewer credential relayed by the controller is accepted
            ok = await ctl.post(**_decide(aid, digest, {"X-Reviewer-Authorization": rev_tok}))
            assert ok.status_code == 200, ok.text
            rec = ok.json()["data"]
            assert rec["reviewer_ref"] == "reviewer-1" and rec["decision"] == "approve"
            audit = (await ctl.get(f"/v1/runs/{RUN}/audit")).json()["data"]["items"]
            assert "approval_approve_relayed" in [a["decision"] for a in audit]
            ex = await ctl.post("/v1/execute", headers=idem(), json=req(RUN, p))
            assert ex.status_code == 200
    finally:
        env.close()


# ------------------------------------------------------- D04 uncertain receipts
@pytest.mark.anyio
async def test_transport_failure_is_uncertain_and_blocks_replay_after_restart(
    env_vuln, monkeypatch
):
    import httpx

    run = "run-transport-uncertain"
    p = plan(plan_id="plan-transport-uncertain")
    calls = []

    class FailedStream:
        async def __aenter__(self):
            calls.append("request_started")
            raise httpx.ReadError("connection lost after request")

        async def __aexit__(self, *_args):
            return False

    class FailedClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        def stream(self, *_args, **_kwargs):
            return FailedStream()

    async with env_vuln.client("ctl") as ctl:
        with monkeypatch.context() as patch:
            patch.setattr("warden.gateway.httpx.AsyncClient", FailedClient)
            failed = await ctl.post("/v1/execute", headers=idem(), json=req(run, p))
        assert failed.status_code == 502 and "transport_error" in failed.text
        receipts = (await ctl.get(f"/v1/runs/{run}/receipts")).json()["data"]["items"]
        assert len(receipts) == 1
        assert receipts[0]["outcome"] == "uncertain" and receipts[0]["replay_blocked"] is True
    env_vuln.restart()
    async with env_vuln.client("ctl") as ctl:
        retry = await ctl.post("/v1/execute", headers=idem(), json=req(run, p))
        assert retry.status_code == 403 and "uncertain_prior_outcome" in retry.text
        assert (await ctl.get(f"/v1/runs/{run}/receipts")).json()["data"]["items"][0][
            "replay_blocked"
        ] is True
    assert calls == ["request_started"]


async def _cancel_in_flight(env, run, p):
    async with env.client("ctl") as ctl, env.client("operator-1") as op:
        t = asyncio.create_task(ctl.post("/v1/execute", headers=idem(), json=req(run, p)))
        for _ in range(100):
            if gw(env.lab, run) == 1:
                break
            await asyncio.sleep(0.05)
        assert gw(env.lab, run) == 1
        await op.post(f"/v1/runs/{run}/halt", headers=idem(), json=body({"reason_code": "stop_x"}))
        r = await t
        assert r.status_code == 409 and "cancelled_in_flight" in r.text


@pytest.mark.anyio
async def test_uncertain_outcome_is_listed_blocks_replay_and_needs_operator_reconcile(env_vuln):
    run = "run-uncertain"
    env_vuln.write_policy(rate=20.0, limits_over={"request_timeout_s": 8.0})
    slow = plan(capability="cap.read_slow", fixture="fx-alice-booking", plan_id="plan-slow-1")
    await _cancel_in_flight(env_vuln, run, slow)
    # the halt is per-run, so use a second run to prove the receipt/replay semantics separately
    run2 = "run-uncertain-2"
    env_vuln.write_policy(rate=20.0, limits_over={"request_timeout_s": 0.5})
    async with env_vuln.client("ctl") as ctl, env_vuln.client("operator-1") as op:
        r = await ctl.post("/v1/execute", headers=idem(), json=req(run2, slow))
        assert (
            r.status_code == 502 and "timeout" in r.text
        )  # outcome unknown: the target may have acted
        rec = (await ctl.get(f"/v1/runs/{run2}/receipts")).json()["data"]["items"]
        assert [x["outcome"] for x in rec] == ["uncertain"] and rec[0]["replay_blocked"] is True
        before = gw(env_vuln.lab, run2)
        # replay with a brand-new idempotency key is refused without reaching the target
        again = await ctl.post("/v1/execute", headers=idem(), json=req(run2, slow))
        assert again.status_code == 403 and "uncertain_prior_outcome" in again.text
        assert gw(env_vuln.lab, run2) == before
        rid = rec[0]["receipt_id"]
        rec_body = body({"resolution": "no_effect_confirmed", "reason_code": "checked_by_human"})
        path = f"/v1/runs/{run2}/receipts/{rid}/reconcile"
        # only an operator may reconcile; not the controller, not a reviewer
        assert (await ctl.post(path, headers=idem(), json=rec_body)).status_code == 403
        done = await op.post(path, headers=idem(), json=rec_body)
        assert (
            done.status_code == 200
            and done.json()["data"]["outcome"] == "reconciled_no_effect_confirmed"
        )
        assert done.json()["data"]["replay_blocked"] is False
        # a receipt can only be reconciled once
        assert (await op.post(path, headers=idem(), json=rec_body)).status_code == 409
        ok = await ctl.post(
            "/v1/execute",
            headers=idem(),
            json=req(
                run2,
                plan(plan_id="plan-slow-1", capability="cap.read_slow", fixture="fx-alice-booking"),
            ),
        )
        assert ok.status_code in (200, 502)  # allowed to dispatch again (it times out again here)
        assert gw(env_vuln.lab, run2) == before + 1


@pytest.mark.anyio
async def test_confirmed_effect_keeps_replay_blocked(env_vuln):
    run = "run-effect"
    env_vuln.write_policy(rate=20.0, limits_over={"request_timeout_s": 0.5})
    slow = plan(capability="cap.read_slow", fixture="fx-alice-booking", plan_id="plan-eff-1")
    async with env_vuln.client("ctl") as ctl, env_vuln.client("operator-1") as op:
        await ctl.post("/v1/execute", headers=idem(), json=req(run, slow))
        rid = (await ctl.get(f"/v1/runs/{run}/receipts")).json()["data"]["items"][0]["receipt_id"]
        rb = body({"resolution": "effect_confirmed", "reason_code": "effect_seen"})
        done = await op.post(f"/v1/runs/{run}/receipts/{rid}/reconcile", headers=idem(), json=rb)
        assert done.json()["data"]["replay_blocked"] is True
        n = gw(env_vuln.lab, run)
        again = await ctl.post("/v1/execute", headers=idem(), json=req(run, slow))
        assert again.status_code == 403 and "uncertain_prior_outcome" in again.text
        assert gw(env_vuln.lab, run) == n


@pytest.mark.anyio
async def test_restart_marks_in_flight_uncertain_and_blocks_replay(env_vuln):
    import sqlite3

    run = "run-restart-u"
    p = plan(plan_id="plan-rs-1")
    async with env_vuln.client("ctl") as ctl:
        ok = await ctl.post("/v1/execute", headers=idem(), json=req(run, p))
        assert ok.status_code == 200
    # simulate a crash while a dispatch was in flight
    digest = await _authorize_digest(env_vuln, run, p)
    db = sqlite3.connect(env_vuln.state / "warden.db")
    db.execute(
        "INSERT INTO dispatches(run_id,target_ref,plan_id,started_ms,state,op_key) "
        "VALUES(?,?,?,?, 'in_flight', ?)",
        (run, "tgt-synthetic-lab", p["plan_id"], 1, digest),
    )
    db.commit()
    db.close()
    env_vuln.restart()
    async with env_vuln.client("ctl") as ctl:
        items = (await ctl.get(f"/v1/runs/{run}/receipts")).json()["data"]["items"]
        assert "uncertain" in [i["outcome"] for i in items]
        n = gw(env_vuln.lab, run)
        r = await ctl.post("/v1/execute", headers=idem(), json=req(run, p))
        assert r.status_code == 403 and "uncertain_prior_outcome" in r.text
        assert gw(env_vuln.lab, run) == n


async def _authorize_digest(env, run, p):
    async with env.client("ctl") as c:
        return (await c.post("/v1/authorize", headers=idem(), json=req(run, p))).json()["data"][
            "plan_digest"
        ]


@pytest.mark.anyio
async def test_receipts_are_scoped_to_the_callers_target(env_vuln):
    run = "run-scope-r"
    async with env_vuln.client("ctl") as ctl, env_vuln.client("foreign") as foreign:
        await ctl.post("/v1/execute", headers=idem(), json=req(run, plan(plan_id="plan-sc-1")))
        assert (await foreign.get(f"/v1/runs/{run}/receipts")).status_code == 404
