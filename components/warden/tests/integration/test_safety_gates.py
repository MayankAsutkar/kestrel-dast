"""O-T08 fail-closed, O-T09 audit mutation/crash, O-T10 secret minimisation, O-T11 authz,
plus envelope/idempotency conformance and read-only route checks."""

from __future__ import annotations

import json
import logging
import sqlite3

import pytest

from tests.conftest import body, free_port, idem, plan, req
from warden.admin import TARGET, build_lab_policy
from warden.audit import GENESIS, _record_hash

RUN = "run-gate"


def gw(lab, run_id=RUN) -> int:
    return lab.observer("/__lab/observer/count", run_id=run_id)["gateway_requests"]


def rows(env) -> int:
    db = sqlite3.connect(env.state / "warden.db")
    try:
        return db.execute("SELECT COUNT(*) FROM audit").fetchone()[0]
    finally:
        db.close()


# ---------------------------------------------------------------- O-T08
@pytest.mark.anyio
async def test_ot08_policy_unavailable_or_corrupt_fails_closed(env_vuln):
    async with env_vuln.client() as c:
        assert (
            await c.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        ).status_code == 200
        env_vuln.policy_path.write_text("{not json")
        r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        assert r.status_code == 503 and "policy_unavailable" in r.text
        a = await c.post("/v1/authorize", headers=idem(), json=req(RUN, plan()))
        assert a.json()["data"]["status"] == "denied"
        assert (await c.get("/v1/health")).status_code == 503
        env_vuln.policy_path.unlink()
        r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        assert r.status_code == 503
    assert gw(env_vuln.lab) == 1


@pytest.mark.anyio
async def test_ot08_expired_policy_and_staging_in_standalone_fail_closed(env_vuln):
    async with env_vuln.client() as c:
        env_vuln.write_policy(days_valid=-1)
        r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        assert r.status_code == 503
        env_vuln.write_policy(environment="approved_staging")
        r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        assert r.status_code == 503
    assert gw(env_vuln.lab) == 0


@pytest.mark.anyio
async def test_ot08_target_down_is_reported_truthfully_not_as_success(env_vuln):
    env_vuln.policy_path.write_text(json.dumps(build_lab_policy(free_port())))
    async with env_vuln.client() as c:
        r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        assert r.status_code == 502 and "transport_error" in r.text
        ev = [a for a in (await c.get(f"/v1/runs/{RUN}/audit")).json()["data"]["items"]]
        assert ev[-1]["decision"] == "forward_result" and ev[-1]["response_status"] is None


@pytest.mark.anyio
async def test_ot08_audit_unavailable_blocks_dispatch_and_latches_fail_closed(env_vuln):
    anchor_file = env_vuln.anchor / "anchor.log"
    anchor_file.unlink(missing_ok=True)
    anchor_file.mkdir(parents=True)  # appends to a directory fail => anchor write fails
    async with env_vuln.client() as c:
        a = await c.post("/v1/authorize", headers=idem(), json=req(RUN, plan()))
        assert a.json()["data"]["status"] == "denied"
        assert a.json()["data"]["reason_code"] == "audit_unavailable"
        r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        assert r.status_code == 403 and "fail_closed" in r.text  # latched by first failure
    assert gw(env_vuln.lab) == 0


# ---------------------------------------------------------------- O-T09
async def _populate(env, n=4):
    async with env.client() as c:
        for _ in range(n):
            r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
            assert r.status_code == 200
        return (await c.get(f"/v1/runs/{RUN}/audit/verification")).json()["data"]


@pytest.mark.anyio
async def test_ot09_clean_chain_verifies_with_independent_completeness(env_vuln):
    v = await _populate(env_vuln)
    assert v["integrity"] == "valid" and v["completeness"] == "verified"
    assert v["record_count"] == 8 and v["checked_at"].endswith("Z")


@pytest.mark.anyio
async def test_ot09_completeness_unknown_without_observer_and_on_unaudited_traffic(env_vuln):
    import httpx as hx

    await _populate(env_vuln)
    lab = env_vuln.lab
    # traffic that bypassed the Warden's audit but carried the gateway key and the run id
    hx.get(
        f"{lab.url}/api/me",
        headers={"X-Gateway-Key": lab.gateway_key, "X-Kestrel-Run": RUN},
        trust_env=False,
    )
    async with env_vuln.client() as c:
        v = (await c.get(f"/v1/runs/{RUN}/audit/verification")).json()["data"]
    assert v["integrity"] == "valid"  # the chain is intact ...
    assert v["completeness"] == "unknown"  # ... but audit demonstrably missed a request


@pytest.mark.anyio
async def test_ot09_completeness_unknown_when_no_observer_configured(tmp_path, lab_vuln):
    from tests.conftest import Env

    e = Env(tmp_path / "noobs", lab_vuln, observer=False)
    try:
        v = await _populate(e, 1)
        assert v["integrity"] == "valid" and v["completeness"] == "unknown"
    finally:
        e.close()


def _db(env):
    return sqlite3.connect(env.state / "warden.db")


@pytest.mark.anyio
@pytest.mark.parametrize(
    "attack", ["edit", "delete_middle", "delete_tail", "reorder", "rewrite_chain"]
)
async def test_ot09_tampering_is_detected(env_vuln, attack):
    await _populate(env_vuln)
    db = _db(env_vuln)
    if attack == "edit":
        db.execute("UPDATE audit SET reason_code='nothing_to_see' WHERE seq=3")
    elif attack == "delete_middle":
        db.execute("DELETE FROM audit WHERE seq=4")
    elif attack == "delete_tail":
        db.execute("DELETE FROM audit WHERE seq=8")
    elif attack == "reorder":
        db.execute("UPDATE audit SET seq=100 WHERE seq=2")
        db.execute("UPDATE audit SET seq=2 WHERE seq=3")
        db.execute("UPDATE audit SET seq=3 WHERE seq=100")
    elif attack == "rewrite_chain":  # privileged attacker recomputes every hash consistently
        recs = db.execute("SELECT * FROM audit ORDER BY seq").fetchall()
        cols = [d[0] for d in db.execute("SELECT * FROM audit").description]
        prev = GENESIS
        for r in recs:
            d = dict(zip(cols, r, strict=True))
            if d["seq"] == 3:
                d["reason_code"] = "rewritten"
            d["previous_hash"] = prev
            rec = {
                "audit_ref": d["audit_ref"],
                "run_id": d["run_id"],
                "plan_id": d["plan_id"],
                "sequence": d["seq"],
                "occurred_at": d["occurred_at"],
                "destination_ref": d["destination_ref"],
                "decision": d["decision"],
                "reason_code": d["reason_code"],
                "response_status": d["response_status"],
                "previous_hash": prev,
            }
            prev = _record_hash(rec)
            db.execute(
                "UPDATE audit SET reason_code=?, previous_hash=?, hash=? WHERE seq=?",
                (d["reason_code"], d["previous_hash"], prev, d["seq"]),
            )
    db.commit()
    db.close()
    async with env_vuln.client() as c:
        v = (await c.get(f"/v1/runs/{RUN}/audit/verification")).json()["data"]
    assert v["integrity"] == "invalid", attack


@pytest.mark.anyio
async def test_ot09_anchor_tampering_detected_and_crash_between_commit_and_anchor(env_vuln):
    await _populate(env_vuln, 2)
    # crash simulation: DB row committed, anchor write lost
    svc = env_vuln.app.state.svc
    real = svc.anchor.write
    svc.anchor.write = lambda *a, **k: (_ for _ in ()).throw(OSError("disk full"))
    from warden.audit import AuditUnavailable

    with pytest.raises(AuditUnavailable):
        svc.audit.append(RUN, None, "org-lab|x", "forward_attempt", "dispatching")
    svc.anchor.write = real
    assert svc.store.get_meta("fail_closed") == "audit_anchor_write_failed"
    env_vuln.restart()  # heals the one-record anchor lag, but the latch stays until human review
    v = env_vuln.app.state.svc.audit.verify_integrity()
    assert v[0] == "valid"
    async with env_vuln.client() as c:
        r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        assert r.status_code == 403 and "fail_closed" in r.text
        assert (await c.get("/v1/health")).status_code == 503
    # operator clears after review; service works again
    from warden.admin import main as admin_main

    admin_main(["clear-fail-closed", "--state-dir", str(env_vuln.state)])
    env_vuln.restart()
    async with env_vuln.client() as c:
        v2 = (await c.get(f"/v1/runs/{RUN}/audit/verification")).json()["data"]
        # forward_attempt without a result record => completeness cannot be claimed
        assert v2["integrity"] == "valid" and v2["completeness"] == "unknown"
    lines = (env_vuln.anchor / "anchor.log").read_text().splitlines()
    forged = json.loads(lines[1])
    forged["hash"] = "0" * 64
    lines[1] = json.dumps(forged)
    (env_vuln.anchor / "anchor.log").write_text("\n".join(lines) + "\n")
    async with env_vuln.client() as c:
        v3 = (await c.get(f"/v1/runs/{RUN}/audit/verification")).json()["data"]
    assert v3["integrity"] == "invalid"


@pytest.mark.anyio
async def test_invalid_chain_at_startup_latches_fail_closed(env_vuln):
    await _populate(env_vuln, 1)
    db = _db(env_vuln)
    db.execute("UPDATE audit SET decision='denied' WHERE seq=1")
    db.commit()
    db.close()
    env_vuln.restart()
    async with env_vuln.client() as c:
        r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        assert r.status_code == 403 and "fail_closed" in r.text
        assert (await c.get("/v1/health")).status_code == 503


# ---------------------------------------------------------------- O-T10
@pytest.mark.anyio
async def test_ot10_no_secret_or_protected_value_in_db_audit_evidence_logs_or_responses(
    env_secure, caplog
):
    lab = env_secure.lab
    caplog.set_level(logging.DEBUG)
    texts = []
    async with env_secure.client() as c:
        for cap, fx in (
            ("cap.read_booking", "fx-bob-booking"),
            ("cap.read_big", "fx-alice-booking"),
        ):
            r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan(cap, fx)))
            assert r.status_code == 200, r.text
            texts.append(r.text)
            texts.append((await c.get(f"/v1/evidence/{r.json()['data']['evidence_refs'][0]}")).text)
        texts.append((await c.get(f"/v1/runs/{RUN}/audit")).text)
        texts.append((await c.get(f"/v1/runs/{RUN}/audit/verification")).text)
        texts.append((await c.get("/v1/capabilities")).text)
    env_secure.app.state.svc.close()
    blob = "\n".join(texts) + caplog.text
    for p in (env_secure.state, env_secure.anchor):
        for f in p.rglob("*"):
            if f.is_file():
                blob += f.read_bytes().decode("latin-1")
    for secret in (lab.alice, lab.bob, lab.gateway_key, env_secure.tokens["controller"]):
        assert secret not in blob
    # protected application values (owner/user refs, booking ids, payload bytes) are not retained
    for value in ("user-bob", "user-alice", "xxxxxxxxxxxx"):
        assert value not in blob


@pytest.mark.anyio
async def test_ot10_oversize_response_is_bounded_and_truncation_recorded(env_vuln):
    async with env_vuln.client() as c:
        r = await c.post(
            "/v1/execute",
            headers=idem(),
            json=req(RUN, plan("cap.read_big", "fx-alice-booking")),
        )
        m = (await c.get(f"/v1/evidence/{r.json()['data']['evidence_refs'][0]}")).json()["data"][
            "measurements"
        ]
    assert m["truncated"] is True and m["body_bytes"] == 65536


def test_ot10_evidence_store_refuses_secret_material(env_vuln):
    svc = env_vuln.app.state.svc
    m = {
        "schema_id": "http-observation.v1",
        "status_code": 200,
        "content_type": "other",
        "body_bytes": 1,
        "truncated": False,
        "redirect_blocked": False,
        "allowlisted_fields_present": ["Bearer abcdefghijklmnop"],
    }
    with pytest.raises(ValueError):
        svc.evidence.save("r", "p", TARGET, "rev", "o", "unknown", m, [], [], "actual_lab", [])


# ---------------------------------------------------------------- O-T11
@pytest.mark.anyio
async def test_ot11_unauthenticated_and_wrong_role_denied(env_vuln):
    async with env_vuln.client(None) as anon:
        for method, path in (
            ("POST", "/v1/execute"),
            ("POST", "/v1/authorize"),
            ("POST", "/v1/runs/r/halt"),
            ("GET", f"/v1/runs/{RUN}/audit"),
            ("GET", "/v1/evidence/ev-x"),
            ("GET", "/v1/capabilities"),
        ):
            r = await anon.request(method, path, json=req(RUN, plan()), headers=idem())
            assert r.status_code == 401, (path, r.status_code)
        bad = await anon.post(
            "/v1/execute", headers={**idem(), "Authorization": "Bearer nope"}, json=req(RUN, plan())
        )
        assert bad.status_code == 401
        assert (await anon.get("/v1/health")).status_code == 200  # only health is open
    async with env_vuln.client("viewer-1") as v:
        assert (
            await v.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        ).status_code == 403
        assert (
            await v.post("/v1/runs/x/halt", headers=idem(), json=body({"reason_code": "x"}))
        ).status_code == 403
    async with env_vuln.client("operator-1") as o:
        assert (
            await o.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        ).status_code == 403
    assert gw(env_vuln.lab) == 0


@pytest.mark.anyio
async def test_ot11_cross_target_and_cross_run_access_denied(env_vuln):
    async with env_vuln.client() as svc:
        r = await svc.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        ref = r.json()["data"]["evidence_refs"][0]
    async with env_vuln.client("foreign") as f:
        assert (await f.get(f"/v1/evidence/{ref}")).status_code == 404
        assert (await f.get(f"/v1/runs/{RUN}/audit")).status_code == 404
        assert (await f.get(f"/v1/runs/{RUN}/approvals")).status_code == 404
        r = await f.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        assert r.status_code == 403
    async with env_vuln.client() as svc:
        # a run is bound to one target for life
        env_vuln.write_policy()
        other = plan(target_ref="tgt-other")
        r = await svc.post("/v1/execute", headers=idem(), json=req(RUN, other))
        assert r.status_code == 403
    assert gw(env_vuln.lab) == 1


# --------------------------------------------------- envelope / idempotency
@pytest.mark.anyio
async def test_envelope_validation_rejects_without_side_effects(env_vuln):
    before = rows(env_vuln)
    async with env_vuln.client() as c:
        good = req(RUN, plan())
        cases = [
            (dict(good, schema_version="2.0"), 409),
            (dict(good, extra="x"), 400),
            ({"schema_version": "1.0", "request_id": "r", "data": []}, 400),
            (req(RUN, plan(schema_version="1.1")), 400),
            (req(RUN, dict(plan(), unknown_field="x")), 400),
            (req(RUN, plan(expires_at="tomorrow")), 400),
            (req(RUN, plan(capability="../../etc")), 400),
            (req(RUN, plan(), identity="x" * 500), 400),
        ]
        for payload, code in cases:
            r = await c.post("/v1/execute", headers=idem(), json=payload)
            assert r.status_code == code, (payload, r.text)
            assert "error" in r.json() and "data" not in r.json()
        r = await c.post("/v1/execute", content=b"x" * 70000, headers=idem())
        assert r.status_code == 413
        r = await c.post("/v1/execute", json=good)  # no idempotency key
        assert r.status_code == 400 and "IDEMPOTENCY" in r.text
    assert rows(env_vuln) == before and gw(env_vuln.lab) == 0


@pytest.mark.anyio
async def test_idempotent_execute_replays_without_second_dispatch_and_rejects_changes(env_vuln):
    h = idem()
    payload = req(RUN, plan(plan_id="plan-idem"))
    async with env_vuln.client() as c:
        a = await c.post("/v1/execute", headers=h, json=payload)
        b = await c.post("/v1/execute", headers=h, json=payload)
        assert a.status_code == b.status_code == 200 and a.json()["data"] == b.json()["data"]
        assert gw(env_vuln.lab) == 1
        changed = req(RUN, plan(plan_id="plan-idem-2"))
        r = await c.post("/v1/execute", headers=h, json=changed)
        assert r.status_code == 409 and "IDEMPOTENCY_CONFLICT" in r.text
        assert gw(env_vuln.lab) == 1


@pytest.mark.anyio
async def test_get_routes_are_side_effect_free(env_vuln):
    async with env_vuln.client() as c:
        r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        ref = r.json()["data"]["evidence_refs"][0]
        before = (rows(env_vuln), gw(env_vuln.lab))
        db = _db(env_vuln)
        snapshot = db.execute("SELECT COUNT(*) FROM dispatches").fetchone()[0]
        db.close()
        for path in (
            "/v1/health",
            "/v1/capabilities",
            f"/v1/evidence/{ref}",
            f"/v1/runs/{RUN}/audit",
            f"/v1/runs/{RUN}/audit/verification",
            f"/v1/runs/{RUN}/approvals",
        ):
            assert (await c.get(path)).status_code == 200
    db = _db(env_vuln)
    assert db.execute("SELECT COUNT(*) FROM dispatches").fetchone()[0] == snapshot
    db.close()
    assert (rows(env_vuln), gw(env_vuln.lab)) == before


@pytest.mark.anyio
async def test_secure_variant_records_pass_and_unknown_is_not_pass(env_secure):
    async with env_secure.client() as c:
        r = await c.post("/v1/execute", headers=idem(), json=req(RUN, plan()))
        ev = (await c.get(f"/v1/evidence/{r.json()['data']['evidence_refs'][0]}")).json()["data"]
        assert ev["record"]["control_outcome"] == "pass"
        assert ev["record"]["revision"] == "lab-secure-1" and ev["record"]["source"] == "actual_lab"
        # legitimate-exception control: Bob reading his OWN booking, judged by the allow oracle
        r = await c.post(
            "/v1/execute",
            headers=idem(),
            json=req(RUN, plan(oracle_ref="orc-own-read-allowed"), identity="id-bob"),
        )
        ev = (await c.get(f"/v1/evidence/{r.json()['data']['evidence_refs'][0]}")).json()["data"]
        assert ev["measurements"]["status_code"] == 200
        assert ev["record"]["control_outcome"] == "pass"


def test_httpx_proxy_env_is_ignored_by_gateway():
    import inspect

    from warden import gateway

    src = inspect.getsource(gateway.Gateway.fetch)
    assert "trust_env=False" in src and "follow_redirects=False" in src
