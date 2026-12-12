"""Issue #7: correlation ids, immutable idempotency (authorize/halt never grant authority on
replay), strict JSON (duplicate keys / NaN) and bounded streaming bodies. Real Warden logic."""

from __future__ import annotations

import json

import pytest

from tests.conftest import body, idem, plan, req
from tests.contract.peer_mirrors import C_ExecutionResult

RUN = "run-integrity"


def with_rid(payload: dict, rid: str) -> dict:
    return {**payload, "request_id": rid}


@pytest.mark.anyio
async def test_envelope_request_id_is_echoed_on_success_and_on_rejections(env_vuln):
    p = plan(plan_id="plan-rid-1")
    async with env_vuln.client("ctl") as ctl, env_vuln.client(None) as anon:
        ok = await ctl.post("/v1/execute", headers=idem(), json=with_rid(req(RUN, p), "corr-ok-1"))
        assert ok.json()["request_id"] == "corr-ok-1"
        bad_schema = body({"run_id": RUN})
        r = await ctl.post("/v1/execute", headers=idem(), json=with_rid(bad_schema, "corr-bad-2"))
        assert r.status_code == 400 and r.json()["request_id"] == "corr-bad-2"
        r = await anon.post("/v1/execute", headers=idem(), json=with_rid(req(RUN, p), "corr-401-3"))
        assert r.status_code == 401 and r.json()["request_id"] == "corr-401-3"
        r = await ctl.post(
            "/v1/execute",
            headers={**idem(), "X-Request-ID": "hdr-only-4"},
            content=b"{not json",
        )
        assert r.status_code == 400 and r.json()["request_id"] == "hdr-only-4"


@pytest.mark.anyio
async def test_replayed_response_carries_the_current_request_id_and_does_not_redispatch(env_vuln):
    p = plan(plan_id="plan-rid-2")
    h = idem()
    async with env_vuln.client("ctl") as ctl:
        a = await ctl.post("/v1/execute", headers=h, json=with_rid(req(RUN, p), "corr-first"))
        n = env_vuln.lab.observer("/__lab/observer/count", run_id=RUN)["gateway_requests"]
        b = await ctl.post("/v1/execute", headers=h, json=with_rid(req(RUN, p), "corr-second"))
        assert a.status_code == b.status_code == 200
        assert a.json()["request_id"] == "corr-first" and b.json()["request_id"] == "corr-second"
        assert a.json()["data"] == b.json()["data"]
        C_ExecutionResult.model_validate(b.json()["data"])
        assert env_vuln.lab.observer("/__lab/observer/count", run_id=RUN)["gateway_requests"] == n


@pytest.mark.anyio
async def test_interrupted_pending_execute_replays_as_a_proper_error_envelope(env_vuln):
    p = plan(plan_id="plan-rid-3")
    h = idem()
    data = req(RUN, p)["data"]
    # a crash left this idempotent execute 'pending' (outcome unknown)
    env_vuln.app.state.svc.idem_begin("ctl", "execute", h["Idempotency-Key"], data)
    env_vuln.restart()
    async with env_vuln.client("ctl") as ctl:
        r = await ctl.post("/v1/execute", headers=h, json=with_rid(req(RUN, p), "corr-after-crash"))
    j = r.json()
    assert r.status_code == 502
    assert j["schema_version"] == "1.0" and j["request_id"] == "corr-after-crash"
    assert set(j) == {"schema_version", "request_id", "error"}
    assert set(j["error"]) == {"code", "message", "retryable"} and j["error"]["retryable"] is False
    assert "interrupted_outcome_unknown" in j["error"]["message"]
    assert env_vuln.lab.observer("/__lab/observer/count", run_id=RUN)["gateway_requests"] == 0


@pytest.mark.anyio
async def test_authorize_key_is_immutable_and_a_replay_never_grants_authority(env_vuln):
    p = plan(plan_id="plan-auth-1")
    h = idem()
    async with env_vuln.client("ctl") as ctl, env_vuln.client("operator-1") as op:
        a = await ctl.post("/v1/authorize", headers=h, json=req(RUN, p))
        assert a.json()["data"]["status"] == "allowed"
        # same key, different body -> conflict (not a silent second decision)
        other = plan(plan_id="plan-auth-2")
        c = await ctl.post("/v1/authorize", headers=h, json=req(RUN, other))
        assert c.status_code == 409 and "IDEMPOTENCY_CONFLICT" in c.text
        # the run is halted; replaying the SAME authorize must re-evaluate, not return the old allow
        halt = await op.post(
            f"/v1/runs/{RUN}/halt", headers=idem(), json=body({"reason_code": "stop_x"})
        )
        assert halt.status_code == 200
        b = await ctl.post("/v1/authorize", headers=h, json=req(RUN, p))
        assert b.status_code == 200
        assert b.json()["data"]["status"] == "halted" and b.json()["data"]["allowed"] is False
        assert b.json()["data"]["decision_id"] != a.json()["data"]["decision_id"]


@pytest.mark.anyio
async def test_halt_key_is_immutable_and_halt_is_idempotent(env_vuln):
    h = idem()
    async with env_vuln.client("operator-1") as op:
        a = await op.post("/v1/runs/run-h1/halt", headers=h, json=body({"reason_code": "stop_a"}))
        b = await op.post("/v1/runs/run-h1/halt", headers=h, json=body({"reason_code": "stop_a"}))
        assert a.status_code == b.status_code == 200
        assert a.json()["data"]["halt_ref"] == b.json()["data"]["halt_ref"]
        c = await op.post("/v1/runs/run-h1/halt", headers=h, json=body({"reason_code": "stop_b"}))
        assert c.status_code == 409 and "IDEMPOTENCY_CONFLICT" in c.text


@pytest.mark.anyio
async def test_duplicate_json_keys_and_nan_are_rejected_without_side_effects(env_vuln):
    p = plan(plan_id="plan-dup-1")
    good = json.dumps(req(RUN, p))
    dup = good[:-1] + ', "request_id": "other"}'  # second request_id key
    dup_inner = good.replace(
        '"identity_ref": "id-alice"', '"identity_ref": "id-bob", "identity_ref": "id-alice"'
    )
    nan = good.replace('"request_id"', '"x": NaN, "request_id"', 1)
    async with env_vuln.client("ctl") as ctl:
        for payload in (dup, dup_inner, nan):
            r = await ctl.post(
                "/v1/execute",
                headers={**idem(), "Content-Type": "application/json"},
                content=payload.encode(),
            )
            assert r.status_code == 400, (payload[:60], r.text)
    assert env_vuln.lab.observer("/__lab/observer/count", run_id=RUN)["gateway_requests"] == 0


@pytest.mark.anyio
async def test_body_size_is_bounded_while_streaming_not_after_buffering(env_vuln):
    async def chunks():
        for _ in range(200):  # 200 x 1 KiB, no Content-Length (chunked)
            yield b"x" * 1024

    async with env_vuln.client("ctl") as ctl:
        streamed = await ctl.post("/v1/execute", headers=idem(), content=chunks())
        assert streamed.status_code == 413
        declared = await ctl.post(
            "/v1/execute",
            headers={**idem(), "Content-Length": str(10**9)},
            content=b"{}",
        )
        assert declared.status_code == 413
        junk = await ctl.post(
            "/v1/execute", headers={**idem(), "Content-Length": "abc"}, content=b"{}"
        )
        assert junk.status_code in (400, 413)
        enormous = await ctl.post(
            "/v1/execute", headers={**idem(), "Content-Length": "9" * 5000}, content=b"{}"
        )
        assert enormous.status_code == 413


@pytest.mark.anyio
async def test_openapi_schema_is_not_exposed(env_vuln):
    async with env_vuln.client(None) as anon:
        for path in ("/openapi.json", "/docs", "/redoc"):
            assert (await anon.get(path)).status_code == 404
