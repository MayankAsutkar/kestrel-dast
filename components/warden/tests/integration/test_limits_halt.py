"""O-T06 (shared limits under concurrency), O-T07 (halt/in-flight race), health circuit breaker."""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import tempfile
import time
from collections import Counter
from pathlib import Path

import pytest

from tests.conftest import body, idem, plan, req

TRACKED_EVIDENCE = Path(__file__).resolve().parents[2] / "evidence"


def evidence_dir() -> Path:
    # The tracked folder is refreshed only on request (KESTREL_WARDEN_WRITE_EVIDENCE=1).
    # Otherwise every write gets its own new temporary folder, so concurrent test runs never
    # collide and ordinary runs never modify the repository.
    if os.environ.get("KESTREL_WARDEN_WRITE_EVIDENCE") == "1":
        TRACKED_EVIDENCE.mkdir(exist_ok=True)
        return TRACKED_EVIDENCE
    return Path(tempfile.mkdtemp(prefix="kestrel-warden-evidence-"))


def gw(lab, run_id) -> int:
    return lab.observer("/__lab/observer/count", run_id=run_id)["gateway_requests"]


def write_evidence(name: str, data: dict) -> Path:
    path = evidence_dir() / name
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    return path


async def fire(env, run_id, n, capability="cap.read_booking", fixture="fx-bob-booking"):
    async with env.client() as c:
        rs = await asyncio.gather(
            *[
                c.post(
                    "/v1/execute",
                    headers=idem(),
                    json=req(run_id, plan(capability=capability, fixture=fixture)),
                )
                for _ in range(n)
            ]
        )
    return rs


@pytest.mark.anyio
async def test_ot06_rate_limit_is_shared_across_concurrent_callers(env_vuln):
    env_vuln.write_policy(rate=3.0)
    rs = await fire(env_vuln, "run-rate", 12)
    codes = Counter(r.status_code for r in rs)
    assert codes[200] == 3 and codes[429] == 9, codes
    assert all("rate_limited" in r.text for r in rs if r.status_code == 429)
    assert gw(env_vuln.lab, "run-rate") == 3  # the target saw exactly what was allowed


@pytest.mark.anyio
async def test_ot06_concurrency_cap_and_max_requests(env_vuln):
    env_vuln.write_policy(rate=20.0, limits_over={"max_concurrency": 2, "request_timeout_s": 8.0})
    rs = await fire(env_vuln, "run-conc", 8, "cap.read_slow", "fx-alice-booking")
    ok = sum(r.status_code == 200 for r in rs)
    assert ok == 2, [r.text for r in rs if r.status_code != 200][:1]
    assert gw(env_vuln.lab, "run-conc") == 2

    env_vuln.write_policy(rate=20.0, limits_over={"max_requests": 3, "max_concurrency": 4})
    codes = []
    async with env_vuln.client() as c:
        for _ in range(5):
            r = await c.post("/v1/execute", headers=idem(), json=req("run-cap", plan()))
            codes.append(r.status_code)
    assert codes == [200, 200, 200, 429, 429]
    assert gw(env_vuln.lab, "run-cap") == 3


@pytest.mark.anyio
async def test_ot06_max_steps_deadline_and_expired_plan(env_vuln):
    env_vuln.write_policy(rate=20.0, limits_over={"max_steps": 1})
    async with env_vuln.client() as c:
        a = await c.post("/v1/execute", headers=idem(), json=req("run-steps", plan(plan_id="p-a")))
        b = await c.post("/v1/execute", headers=idem(), json=req("run-steps", plan(plan_id="p-b")))
        assert a.status_code == 200 and b.status_code == 429 and "max_steps" in b.text
    from datetime import timedelta

    from warden.contracts import iso, utcnow

    env_vuln.write_policy(limits_over={"deadline_at": iso(utcnow() - timedelta(seconds=1))})
    async with env_vuln.client() as c:
        r = await c.post("/v1/execute", headers=idem(), json=req("run-dl", plan()))
        assert r.status_code == 409 and "EXPIRED" in r.text
        r = await c.post(
            "/v1/execute",
            headers=idem(),
            json=req("run-dl", plan(expires_at=iso(utcnow() - timedelta(seconds=1)))),
        )
        assert r.status_code == 409 and "plan_expired" in r.text
    assert gw(env_vuln.lab, "run-dl") == 0


@pytest.mark.anyio
async def test_ot07_halt_stops_new_dispatch_and_reports_in_flight(env_vuln):
    lab = env_vuln.lab
    run = "run-halt"
    env_vuln.write_policy(rate=20.0, limits_over={"max_concurrency": 4, "request_timeout_s": 8.0})
    async with env_vuln.client() as svc, env_vuln.client("operator-1") as op:
        in_flight = [
            asyncio.create_task(
                svc.post(
                    "/v1/execute",
                    headers=idem(),
                    json=req(run, plan(capability="cap.read_slow", fixture="fx-alice-booking")),
                )
            )
            for _ in range(3)
        ]
        for _ in range(100):  # wait until the target itself reports all three have arrived
            if gw(lab, run) == 3:
                break
            await asyncio.sleep(0.05)
        assert gw(lab, run) == 3
        t0 = time.perf_counter()
        h = await op.post(
            f"/v1/runs/{run}/halt", headers=idem(), json=body({"reason_code": "operator_stop"})
        )
        t_halt_ms = (time.perf_counter() - t0) * 1000
        assert h.status_code == 200, h.text
        info = h.json()["data"]
        assert info["status"] == "halted" and info["in_flight_count"] == 3

        t1 = time.perf_counter()
        nxt = await svc.post("/v1/execute", headers=idem(), json=req(run, plan()))
        t_next_ms = (time.perf_counter() - t1) * 1000
        assert nxt.status_code == 409 and "run_halted" in nxt.text
        results = await asyncio.gather(*in_flight)
        a = await svc.post("/v1/authorize", headers=idem(), json=req(run, plan()))
        assert a.json()["data"]["status"] == "halted"
        audit = (await svc.get(f"/v1/runs/{run}/audit")).json()["data"]["items"]
    assert all(r.status_code == 409 and "cancelled_in_flight" in r.text for r in results)
    assert gw(lab, run) == 3  # no request reached the target after the halt
    assert [a["reason_code"] for a in audit].count("cancelled_outcome_unknown") == 3
    db = sqlite3.connect(env_vuln.state / "warden.db")
    states = Counter(
        r[0] for r in db.execute("SELECT state FROM dispatches WHERE run_id=?", (run,))
    )
    halted_ms = db.execute("SELECT halted_at FROM halts WHERE run_id=?", (run,)).fetchone()[0]
    late = db.execute("SELECT started_ms FROM dispatches WHERE run_id=?", (run,)).fetchall()
    db.close()
    assert states == {"cancelled": 3}
    from warden.contracts import parse_ts

    assert max(s[0] for s in late) <= parse_ts(halted_ms).timestamp() * 1000
    write_evidence(
        "halt-measurements.json",
        {
            "env": "local loopback, in-process ASGI transport, Python 3.14, SQLite WAL",
            "in_flight_at_halt": info["in_flight_count"],
            "halt_request_latency_ms": round(t_halt_ms, 1),
            "next_dispatch_refused_in_ms": round(t_next_ms, 1),
            "requests_reaching_target_after_halt": 0,
            "in_flight_outcomes": "cancelled; outcome unknown (effects already sent cannot be undone)",
        },
    )


@pytest.mark.anyio
async def test_ot07_halt_vs_authorization_race_never_dispatches_after_halt(env_vuln):
    env_vuln.write_policy(rate=20.0, limits_over={"max_concurrency": 4, "max_requests": 500})
    run = "run-race"
    stop = asyncio.Event()
    async with env_vuln.client() as svc, env_vuln.client("operator-1") as op:

        async def worker():
            while not stop.is_set():
                await svc.post("/v1/execute", headers=idem(), json=req(run, plan()))
                await asyncio.sleep(0)

        tasks = [asyncio.create_task(worker()) for _ in range(4)]
        await asyncio.sleep(0.8)
        h = await op.post(
            f"/v1/runs/{run}/halt", headers=idem(), json=body({"reason_code": "race_test"})
        )
        assert h.status_code == 200
        await asyncio.sleep(0.2)
        stop.set()
        await asyncio.gather(*tasks)
    db = sqlite3.connect(env_vuln.state / "warden.db")
    halted = db.execute("SELECT halted_at FROM halts WHERE run_id=?", (run,)).fetchone()[0]
    starts = [r[0] for r in db.execute("SELECT started_ms FROM dispatches WHERE run_id=?", (run,))]
    db.close()
    from warden.contracts import parse_ts

    assert starts, "race test must have dispatched something before the halt"
    assert max(starts) <= parse_ts(halted).timestamp() * 1000


@pytest.mark.anyio
async def test_halt_persists_across_restart_and_interrupted_work_is_not_resumed(env_vuln):
    run = "run-persist"
    async with env_vuln.client("operator-1") as op:
        await op.post(f"/v1/runs/{run}/halt", headers=idem(), json=body({"reason_code": "stop"}))
    # simulate a crash that left a dispatch in flight and an idempotent execute pending
    db = sqlite3.connect(env_vuln.state / "warden.db")
    db.execute(
        "INSERT INTO dispatches(run_id,target_ref,plan_id,started_ms,state) "
        "VALUES('run-x','tgt-synthetic-lab','p',1,'in_flight')"
    )
    db.execute(
        "INSERT INTO idempotency(principal,operation,key,request_hash,state,created_at) "
        "VALUES('controller','execute','crash-key-1','h','pending','t')"
    )
    db.commit()
    db.close()
    env_vuln.restart()
    db = sqlite3.connect(env_vuln.state / "warden.db")
    assert (
        db.execute("SELECT state FROM dispatches WHERE run_id='run-x'").fetchone()[0]
        == "interrupted"
    )
    assert (
        db.execute("SELECT state FROM idempotency WHERE key='crash-key-1'").fetchone()[0] == "done"
    )
    db.close()
    async with env_vuln.client() as svc:
        r = await svc.post("/v1/execute", headers=idem(), json=req(run, plan()))
        assert r.status_code == 409 and "run_halted" in r.text
    assert gw(env_vuln.lab, run) == 0


@pytest.mark.anyio
async def test_health_circuit_breaker_opens_and_recovers_after_cooldown(env_vuln):
    lab = env_vuln.lab
    env_vuln.write_policy(
        rate=20.0, health={"window": 3, "failure_threshold": 2, "cooldown_seconds": 1}
    )
    lab.fault(True)
    run = "run-cb"
    async with env_vuln.client() as c:
        flaky = lambda: req(run, plan(capability="cap.read_flaky", fixture="fx-alice-booking"))  # noqa: E731
        for _ in range(2):
            r = await c.post("/v1/execute", headers=idem(), json=flaky())
            assert r.status_code == 200  # target answered 503: recorded truthfully, not hidden
        r = await c.post("/v1/execute", headers=idem(), json=flaky())
        assert r.status_code == 403 and "circuit_open" in r.text
        assert gw(lab, run) == 2
        lab.fault(False)
        await asyncio.sleep(1.2)
        r = await c.post("/v1/execute", headers=idem(), json=flaky())
        assert r.status_code == 200
    lab.fault(False)
