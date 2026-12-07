"""Issue #6 producer-consumer compatibility tests with Warden (567bad9) & Controller (492dfab) mirrors."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from policy_support import review_for
from test_verification import fixture, input_for, inputs, measurement

from verification.api import create_app
from verification.contracts import (
    Capabilities,
    GraphSnapshot,
    Health,
    Limits,
    PlanInput,
    RetestPlanInput,
    RetestResult,
    RetestResultInput,
    VerifyInput,
    parse_utc,
)
from verification.core import plan
from verification.repository import Repository, UnknownEvidenceSchema
from verification.warden_client import AsyncWardenClient, WardenClient


def _utc(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _asgi_sync_transport(app: FastAPI) -> httpx.MockTransport:
    tc = TestClient(app)

    def handle(req: httpx.Request) -> httpx.Response:
        r = tc.request(req.method, req.url.path, headers=dict(req.headers))
        return httpx.Response(r.status_code, headers=r.headers, content=r.content)

    return httpx.MockTransport(handle)


def _warden_567bad9_app(
    *,
    ready: bool = True,
    evidence_items: dict[str, dict] | None = None,
    verifier_token: str = "warden-verif-tok",
) -> FastAPI:
    """Strict local ASGI mirror of Warden commit 567bad9 / aeda8ac wire shapes."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    store = evidence_items or {}

    def _err(status: int, code: str) -> JSONResponse:
        return JSONResponse(
            status_code=status,
            content={
                "schema_version": "1.0",
                "request_id": "w-req",
                "error": {"code": code, "message": code, "retryable": False},
            },
        )

    @app.get("/v1/health")
    def health():
        payload = {
            "mode": "integrated",
            "revision": "warden-v4-567bad9",
            "contract_version": "1.0",
            "readiness": ready,
            "supported_capabilities": ["cap.read_booking"] if ready else [],
        }
        return JSONResponse(
            status_code=200 if ready else 503,
            content={"schema_version": "1.0", "request_id": "w-h", "data": payload},
        )

    @app.get("/v1/capabilities")
    def capabilities(request: Request):
        if request.headers.get("authorization") != f"Bearer {verifier_token}":
            return _err(401, "UNAUTHENTICATED")
        return {
            "schema_version": "1.0",
            "request_id": "w-c",
            "data": {
                "mode": "integrated",
                "revision": "warden-v4-567bad9",
                "contract_version": "1.0",
                "readiness": ready,
                "supported_capabilities": ["cap.read_booking"] if ready else [],
                "evidence_schema_ids": ["http-observation.v1"] if ready else [],
            },
        }

    @app.get("/v1/health/details")
    def health_details(request: Request):
        # Verifier role does not get internal diagnostics (403).
        if request.headers.get("authorization") == f"Bearer {verifier_token}":
            return _err(403, "FORBIDDEN_ROLE")
        return _err(401, "UNAUTHENTICATED")

    @app.get("/v1/evidence/{ref}")
    def get_evidence(ref: str, request: Request):
        if request.headers.get("authorization") != f"Bearer {verifier_token}":
            return _err(401, "UNAUTHENTICATED")
        item = store.get(ref)
        if item is None:
            return _err(404, "UNKNOWN_EVIDENCE")
        return {"schema_version": "1.0", "request_id": "w-e", "data": item}

    return app


def _canonical_json_bytes(obj: object) -> bytes:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def _warden_http_obs_payload(
    *,
    evidence_ref: str,
    run_id: str,
    target_ref: str,
    plan_id: str,
    oracle_ref: str,
    snapshot_ref: str,
    status_code: int = 200,
    app_revision: str = "unknown",
    source: str = "actual_lab",
) -> dict:
    """Exact singular `measurement` (`http-observation.v1`) payload produced by Warden 567bad9."""
    meas = {
        "schema_ref": "http-observation.v1",
        "status_code": status_code,
        "content_type": "application/json",
        "body_bytes": 128,
        "truncated": False,
        "redirect_blocked": False,
        "allowlisted_fields_present": ["booking_id", "owner_id"],
    }
    blob = _canonical_json_bytes(meas)
    return {
        "record": {
            "evidence_ref": evidence_ref,
            "run_id": run_id,
            "target_ref": target_ref,
            "revision": app_revision,
            "plan_id": plan_id,
            "oracle_ref": oracle_ref,
            "observed_at": _utc(datetime.now(UTC)),
            "control_outcome": "pass" if status_code == 200 else "fail",
            "result_summary": f"status={status_code} bytes=128 fields=booking_id,owner_id outcome=pass",
            "provenance_refs": [
                f"snapshot:{snapshot_ref}",
                "policy:fixture-ownership-policy-v1:rev1",
                "capability:cap.read_booking",
            ],
            "audit_refs": ["aud-attempt-1", "aud-result-1"],
            "artifact_digest": hashlib.sha256(blob).hexdigest(),
            "source": source,
        },
        "measurement": meas,
    }


def _controller_wire_payload(service: str, path: str, data: dict) -> dict:
    """Mirror of Controller 492dfab `controller/compatibility.py:wire_payload`."""
    mapping = {}
    if service == "verification":
        if path in {"/v1/verify", "/v1/retest-result"}:
            mapping = {"plan": "test_plan"}
        elif path == "/v1/plan":
            mapping = {"suggestion_refs": "model_suggestion_refs"}
    res = dict(data)
    for src, dst in mapping.items():
        if src in res:
            res[dst] = res.pop(src)
    return res


def test_warden_567bad9_health_capabilities_and_fail_closed_http_observation(
    tmp_path,
):
    """Warden 567bad9 health/caps shapes validate, but http-observation.v1 fails closed everywhere."""
    inp = input_for()
    review = review_for(inp)
    _, (binding,) = plan(inp, review)
    obs = _warden_http_obs_payload(
        evidence_ref="ev-http-obs-1",
        run_id=binding.run_id,
        target_ref=binding.plan.target_ref,
        plan_id=binding.plan.plan_id,
        oracle_ref=binding.plan.oracle_ref,
        snapshot_ref=binding.plan.snapshot_ref,
    )

    warden_ready_app = _warden_567bad9_app(
        ready=True, evidence_items={"ev-http-obs-1": obs}
    )
    sync_client = WardenClient(
        "http://warden.internal",
        "warden-verif-tok",
        transport=_asgi_sync_transport(warden_ready_app),
    )
    h = sync_client.check_health()
    assert isinstance(h, Health) and h.readiness is True
    caps = sync_client.check_capabilities()
    assert isinstance(caps, Capabilities)
    assert caps.evidence_schema_ids == ["http-observation.v1"]

    # Even when Warden itself is ready, its capabilities do not provide an approved ownership schema,
    # so Verification.verify_ready() MUST return False (config flag alone cannot enable integrated mode).
    assert sync_client.verify_ready() is False

    # Reading http-observation.v1 singular `measurement` from Warden must fail closed with UnknownEvidenceSchema.
    with pytest.raises(UnknownEvidenceSchema):
        sync_client.read_evidence(["ev-http-obs-1"], allow_fixture_source=False)

    # Unready Warden (HTTP 503 with readiness=false) parses cleanly without crash.
    warden_down_app = _warden_567bad9_app(ready=False)
    down_client = WardenClient(
        "http://warden.internal",
        "warden-verif-tok",
        transport=_asgi_sync_transport(warden_down_app),
    )
    assert down_client.check_health().readiness is False
    assert down_client.verify_ready() is False

    # Integrated Verification with KESTREL_INTEGRATED_POLICY_APPROVED=True + scoped principals
    # STILL remains unready (readiness=false, 503 on /v1/verify) against Warden 567bad9.
    repo = Repository(tmp_path / "integrated_real_warden.db")
    repo.install_review(review)
    v_app = create_app(
        repo,
        mode="integrated",
        tokens={
            "ctrl-tok": {
                "principal": "controller",
                "targets": [inp.target_profile.target_ref],
                "runs": [inp.run_id],
            }
        },
        warden_client=sync_client,
        integrated_policy_approved=True,
    )
    vc = TestClient(v_app)
    vc_hdr = {"Authorization": "Bearer ctrl-tok"}
    v_health = vc.get("/v1/health", headers=vc_hdr).json()["data"]
    assert v_health["readiness"] is False
    blocked_verify = vc.post(
        "/v1/verify",
        headers={**vc_hdr, "Idempotency-Key": "int-blocked-1"},
        json={
            "schema_version": "1.0",
            "request_id": "req-int-1",
            "data": inputs(
                binding, fixture(binding, measurement(binding))
            ).model_dump(),
        },
    )
    assert blocked_verify.status_code == 503
    assert blocked_verify.json()["error"]["code"] == "dependency_unavailable"


def test_integrated_verify_never_falls_back_to_fixtures_and_rejects_unreviewed_schemas(
    tmp_path,
):
    """When WardenClient operates in integrated mode, SQLite fixtures are ignored and http-observation.v1 returns unsupported."""
    repo = Repository(tmp_path / "integrated_verify.db")
    inp = input_for()
    review = review_for(inp)
    repo.install_review(review)
    _, (binding,) = plan(inp, review)
    local_item = fixture(binding, measurement(binding))
    # Even if a test fixture happens to sit in SQLite, integrated mode MUST NOT read it!
    repo.add_fixture(local_item)

    obs = _warden_http_obs_payload(
        evidence_ref=local_item.record.evidence_ref,
        run_id=binding.run_id,
        target_ref=binding.plan.target_ref,
        plan_id=binding.plan.plan_id,
        oracle_ref=binding.plan.oracle_ref,
        snapshot_ref=binding.plan.snapshot_ref,
    )
    fixture_disguised = json.loads(local_item.model_dump_json())

    class _RatifiedReadyClient(WardenClient):
        def __init__(self, payload: dict):
            self._payload = payload
            super().__init__("http://warden.internal", "tok")

        def verify_ready(self, **kwargs) -> bool:
            return True

        def _get_envelope_with_status(
            self, path: str, *, allow_not_found: bool = False, allowed_statuses=(200,)
        ):
            from verification.contracts import Envelope

            return (
                Envelope(schema_version="1.0", request_id="w-e", data=self._payload),
                200,
            )

    tokens = {
        "ctrl-tok": {
            "principal": "controller",
            "targets": [inp.target_profile.target_ref],
            "runs": [inp.run_id],
        }
    }
    hdr = {"Authorization": "Bearer ctrl-tok"}

    # 1. Warden serving singular http-observation.v1 -> /v1/verify returns status=unsupported (no finding!)
    app_http = create_app(
        repo,
        mode="integrated",
        tokens=tokens,
        warden_client=_RatifiedReadyClient(obs),
        integrated_policy_approved=True,
    )
    c_http = TestClient(app_http)
    with repo.connect() as db:
        repo.store_plans(
            db,
            {
                "plans": [binding.plan.model_dump()],
                "unsupported_refs": [],
                "reason_codes": [],
            },
            [binding],
            Limits.model_validate(inp.limits.model_dump()),
        )
    resp_unsupp = c_http.post(
        "/v1/verify",
        headers={**hdr, "Idempotency-Key": "int-unsupp"},
        json={
            "schema_version": "1.0",
            "request_id": "v-unsupp",
            "data": inputs(binding, local_item).model_dump(),
        },
    )
    assert resp_unsupp.status_code == 200
    assert resp_unsupp.json()["data"] == {
        "finding": None,
        "status": "unsupported",
        "reason_code": "unsupported_evidence_schema",
    }

    # 2. Warden serving source="test_fixture" in integrated mode is rejected (503 dependency_unavailable)
    app_fix = create_app(
        repo,
        mode="integrated",
        tokens=tokens,
        warden_client=_RatifiedReadyClient(fixture_disguised),
        integrated_policy_approved=True,
    )
    c_fix = TestClient(app_fix)
    resp_fix = c_fix.post(
        "/v1/verify",
        headers={**hdr, "Idempotency-Key": "int-fix-reject"},
        json={
            "schema_version": "1.0",
            "request_id": "v-fix",
            "data": inputs(binding, local_item).model_dump(),
        },
    )
    assert resp_fix.status_code == 503
    assert resp_fix.json()["error"]["code"] == "dependency_unavailable"


@pytest.mark.parametrize(
    ("case_name", "meas_patch", "rec_patch", "expected_status", "expected_reason"),
    [
        ("valid_violation", {}, {}, "candidate", "fixture_ownership_violation"),
        (
            "missing_negative_control",
            {"negative_control_passed": False},
            {},
            "inconclusive",
            "failed_control",
        ),
        (
            "missing_positive_control",
            {"positive_control_passed": False},
            {},
            "inconclusive",
            "failed_control",
        ),
        (
            "auth_invalid",
            {"authentication_valid": False},
            {},
            "inconclusive",
            "authentication_failed",
        ),
        (
            "missing_corroboration_same_source",
            {"readback_source_ref": "fixture-primary"},
            {},
            "inconclusive",
            "missing_corroboration",
        ),
        (
            "conflicting_corroboration",
            {"readback_access": False},
            {},
            "inconclusive",
            "conflicting_observations",
        ),
        (
            "wrong_app_revision_provenance",
            {},
            {"revision": "unknown"},
            "inconclusive",
            "provenance_mismatch",
        ),
        (
            "wrong_target",
            {},
            {"target_ref": "other-target"},
            "inconclusive",
            "provenance_mismatch",
        ),
        (
            "wrong_run",
            {},
            {"run_id": "other-run"},
            "inconclusive",
            "provenance_mismatch",
        ),
        (
            "mismatched_plan_digest",
            {"plan_digest": "0" * 64},
            {},
            "inconclusive",
            "provenance_mismatch",
        ),
        (
            "stale_observation",
            {"primary_observed_at": "2000-01-01T00:00:00Z"},
            {},
            "inconclusive",
            "stale_or_future_evidence",
        ),
        (
            "tampered_digest",
            {"body_tamper": True},
            {},
            "inconclusive",
            "artifact_digest_mismatch",
        ),
    ],
)
def test_comprehensive_issue6_evidence_and_provenance_matrix(
    tmp_path, case_name, meas_patch, rec_patch, expected_status, expected_reason
):
    """Covers valid, missing controls/corroboration, provenance/digest/revision mismatch, and stale evidence via Controller aliases."""
    repo = Repository(tmp_path / f"{case_name}.db")
    inp = input_for()
    repo.install_review(review_for(inp))
    app = create_app(repo, mode="standalone", token="tok")
    client = TestClient(app)
    hdr = {"Authorization": "Bearer tok"}

    ctl_plan_req = _controller_wire_payload(
        "verification",
        "/v1/plan",
        {
            "run_id": inp.run_id,
            "target_profile": inp.target_profile.model_dump(),
            "graph_snapshot": inp.graph_snapshot.model_dump(),
            "limits": inp.limits.model_dump(),
            "suggestion_refs": [],
        },
    )
    planned = client.post(
        "/v1/plan",
        headers={**hdr, "Idempotency-Key": f"plan-{case_name}"},
        json={"schema_version": "1.0", "request_id": "r-p", "data": ctl_plan_req},
    )
    assert planned.status_code == 200
    plan_id = planned.json()["data"]["plans"][0]["plan_id"]
    with repo.connect() as db:
        binding = repo.binding(db, plan_id)
    assert binding is not None

    meas = measurement(binding)
    tamper = (
        meas_patch.pop("body_tamper", False) if "body_tamper" in meas_patch else False
    )
    if meas_patch:
        meas = meas.model_copy(update=meas_patch)
    item = fixture(binding, meas)
    if tamper:
        item = item.model_copy(
            update={
                "record": item.record.model_copy(update={"artifact_digest": "f" * 64})
            }
        )
    elif rec_patch:
        item = item.model_copy(
            update={"record": item.record.model_copy(update=rec_patch)}
        )
    repo.add_fixture(item)

    ctl_verify_req = _controller_wire_payload(
        "verification",
        "/v1/verify",
        {
            "run_id": binding.run_id,
            "plan": binding.plan.model_dump(),
            "evidence_refs": [item.record.evidence_ref],
            "revision": binding.revision,
        },
    )
    VerifyInput.model_validate(ctl_verify_req)
    res = client.post(
        "/v1/verify",
        headers={**hdr, "Idempotency-Key": f"verify-{case_name}"},
        json={"schema_version": "1.0", "request_id": "r-v", "data": ctl_verify_req},
    )
    assert res.status_code == 200
    body = res.json()["data"]
    assert body["status"] == expected_status
    assert body["reason_code"] == expected_reason
    assert (body["finding"] is not None) == (expected_status == "candidate")


def test_legitimate_exception_retest_blocked_and_async_warden_567bad9(tmp_path):
    """Covers legitimate shared exception, retest inconclusive/blocked, and AsyncWardenClient against 567bad9."""
    import asyncio

    repo = Repository(tmp_path / "exceptions_and_retest.db")
    inp = input_for()
    base_review = review_for(inp)
    shared_res = base_review.resources[0].model_copy(update={"relationship": "shared"})
    shared_review = base_review.model_copy(update={"resources": (shared_res,)})
    repo.install_review(shared_review)
    client = TestClient(create_app(repo, mode="standalone", token="tok"))
    hdr = {"Authorization": "Bearer tok"}

    planned = client.post(
        "/v1/plan",
        headers={**hdr, "Idempotency-Key": "p-shared"},
        json={
            "schema_version": "1.0",
            "request_id": "r-ps",
            "data": inp.model_dump(),
        },
    ).json()["data"]["plans"][0]
    with repo.connect() as db:
        b = repo.binding(db, planned["plan_id"])
    assert b is not None
    ev = fixture(b, measurement(b, observed_access=True, readback_access=True))
    repo.add_fixture(ev)
    res_shared = client.post(
        "/v1/verify",
        headers={**hdr, "Idempotency-Key": "v-shared"},
        json={
            "schema_version": "1.0",
            "request_id": "r-vs",
            "data": inputs(b, ev).model_dump(),
        },
    ).json()["data"]
    assert res_shared == {
        "finding": None,
        "status": "not_observed",
        "reason_code": "fixture_expected_behavior",
    }

    # Now test private violation -> fresh retest -> inconclusive & blocked outcomes
    repo_rt = Repository(tmp_path / "retest_v4.db")
    repo_rt.install_review(review_for(inp))
    c_rt = TestClient(create_app(repo_rt, mode="standalone", token="tok"))
    p1 = c_rt.post(
        "/v1/plan",
        headers={**hdr, "Idempotency-Key": "rt-p1"},
        json={"schema_version": "1.0", "request_id": "r1", "data": inp.model_dump()},
    ).json()["data"]["plans"][0]
    with repo_rt.connect() as db:
        b1 = repo_rt.binding(db, p1["plan_id"])
    assert b1 is not None
    ev1 = fixture(b1, measurement(b1, observed_access=True, readback_access=True))
    repo_rt.add_fixture(ev1)
    finding = c_rt.post(
        "/v1/verify",
        headers={**hdr, "Idempotency-Key": "rt-v1"},
        json={
            "schema_version": "1.0",
            "request_id": "r2",
            "data": inputs(b1, ev1).model_dump(),
        },
    ).json()["data"]["finding"]
    assert finding["status"] == "candidate"

    # Retest plan on rev-2
    future = datetime.now(UTC) + timedelta(minutes=20)
    t_retest = max(
        parse_utc(finding["updated_at"]),
        parse_utc(b1.snapshot_at) + timedelta(microseconds=1),
    )
    time.sleep(0.01)
    g2 = GraphSnapshot.model_validate(
        {
            **inp.graph_snapshot.model_dump(),
            "revision": "rev-2",
            "snapshot_ref": "snap-2",
            "created_at": _utc(t_retest),
        }
    )
    tp2 = inp.target_profile.model_copy(
        update={"revision": "rev-2", "expires_at": _utc(future)}
    )
    rt_inp = PlanInput(
        run_id="run-retest-2",
        target_profile=tp2,
        graph_snapshot=g2,
        limits=inp.limits.model_copy(update={"deadline_at": _utc(future)}),
    )
    rt_review = review_for(
        rt_inp,
        reviewed_at=_utc(t_retest),
        retest_finding_id=finding["finding_id"],
    ).model_copy(update={"revision_index": 2})
    repo_rt.install_review(rt_review)
    rp_req = RetestPlanInput(
        finding=finding,
        graph_snapshot=g2,
        target_profile=tp2,
        limits=rt_inp.limits,
    )
    rp_resp = c_rt.post(
        "/v1/retest-plan",
        headers={**hdr, "Idempotency-Key": "rt-plan"},
        json={"schema_version": "1.0", "request_id": "r3", "data": rp_req.model_dump()},
    ).json()["data"]
    rt_plan = rp_resp["plans"][0]

    # Revoke retest review before submitting result -> outcome="blocked"
    repo_rt.revoke("run-retest-2")
    rr_req = _controller_wire_payload(
        "verification",
        "/v1/retest-result",
        {
            "finding": finding,
            "plan": rt_plan,
            "evidence_refs": [],
            "revision": "rev-2",
        },
    )
    RetestResultInput.model_validate(rr_req)
    rr_resp = c_rt.post(
        "/v1/retest-result",
        headers={**hdr, "Idempotency-Key": "rt-res-revoked"},
        json={"schema_version": "1.0", "request_id": "r4", "data": rr_req},
    ).json()["data"]
    rt_out = RetestResult.model_validate(rr_resp)
    assert rt_out.outcome == "blocked"
    assert rt_out.reason_code == "retest_authorization_unavailable"

    # AsyncWardenClient against 567bad9 ASGI transport
    async def check_async():
        obs = _warden_http_obs_payload(
            evidence_ref="ev-async-1",
            run_id="run-1",
            target_ref="target-a",
            plan_id="plan-1",
            oracle_ref="ownership-oracle-v1",
            snapshot_ref="snap-1",
        )
        ac = AsyncWardenClient(
            "http://warden.internal",
            "warden-verif-tok",
            transport=httpx.ASGITransport(
                app=_warden_567bad9_app(ready=True, evidence_items={"ev-async-1": obs})
            ),
        )
        assert await ac.verify_ready() is False
        with pytest.raises(UnknownEvidenceSchema):
            await ac.read_evidence(["ev-async-1"], allow_fixture_source=False)

    asyncio.run(check_async())
