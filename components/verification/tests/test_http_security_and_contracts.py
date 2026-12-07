"""HTTP boundary, contract v1.0, caller authorization, concurrency, and suggestion tests."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from policy_support import review_for
from test_verification import fixture, input_for, inputs, measurement

from verification.api import MAX_BODY_BYTES, create_app
from verification.contracts import PlanInput, parse_utc
from verification.planning import plan as raw_plan
from verification.repository import Repository


def _envelope(data: dict, rid: str = "req-1") -> dict:
    return {"schema_version": "1.0", "request_id": rid, "data": data}


def test_http_envelope_rejects_malformed_json_oversized_and_missing_idempotency(
    tmp_path,
):
    repo = Repository(tmp_path / "env.db")
    client = TestClient(create_app(repo, mode="standalone", token="svc-token"))
    headers = {"Authorization": "Bearer svc-token", "Idempotency-Key": "k1"}

    # Duplicate JSON keys rejected
    dup = b'{"schema_version":"1.0","request_id":"r1","data":{},"data":{}}'
    r_dup = client.post(
        "/v1/plan", content=dup, headers={**headers, "content-type": "application/json"}
    )
    assert r_dup.status_code == 400
    assert r_dup.json()["error"]["code"] == "invalid_schema"

    # Non-finite JSON constants rejected
    nan_body = b'{"schema_version":"1.0","request_id":"r1","data":{"x":NaN}}'
    r_nan = client.post(
        "/v1/plan",
        content=nan_body,
        headers={**headers, "content-type": "application/json"},
    )
    assert r_nan.status_code == 400
    assert r_nan.json()["error"]["code"] == "invalid_schema"

    # Invalid UTF-8 rejected
    r_utf8 = client.post("/v1/plan", content=b"\xff\xfe", headers=headers)
    assert r_utf8.status_code == 400

    # Oversized body rejected
    huge = (
        b'{"schema_version":"1.0","request_id":"r1","data":{"pad":"'
        + b"a" * MAX_BODY_BYTES
        + b'"}}'
    )
    r_big = client.post("/v1/plan", content=huge, headers=headers)
    assert r_big.status_code == 400

    # Missing or invalid Idempotency-Key rejected
    valid_env = _envelope(input_for().model_dump())
    assert (
        client.post(
            "/v1/plan", json=valid_env, headers={"Authorization": "Bearer svc-token"}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/v1/plan",
            json=valid_env,
            headers={"Authorization": "Bearer svc-token", "Idempotency-Key": "   "},
        ).status_code
        == 400
    )

    # Method not allowed & malformed finding_id
    assert (
        client.delete(
            "/v1/plan", headers={"Authorization": "Bearer svc-token"}
        ).status_code
        == 405
    )
    bad_find = client.get(
        "/v1/findings/invalid id!", headers={"Authorization": "Bearer svc-token"}
    )
    assert bad_find.status_code == 400
    assert bad_find.json()["error"]["code"] == "invalid_schema"


def test_caller_scoped_idempotency_and_run_target_authorization(tmp_path):
    repo = Repository(tmp_path / "auth.db")
    inp_a = input_for(resource="res-a", target="target-a")
    inp_b = input_for(resource="res-b", target="target-b", run_id="run-b")
    repo.install_review(review_for(inp_a))
    repo.install_review(review_for(inp_b))

    tokens = {
        "tok-a": {
            "principal": "controller-a",
            "targets": ["target-a"],
            "runs": ["run-a"],
        },
        "tok-b": {
            "principal": "controller-b",
            "targets": ["target-b"],
            "runs": ["run-b"],
        },
    }
    client = TestClient(create_app(repo, mode="standalone", tokens=tokens))

    # Same Idempotency-Key isolated per authenticated caller
    r_a = client.post(
        "/v1/plan",
        json=_envelope(inp_a.model_dump(), "req-a"),
        headers={"Authorization": "Bearer tok-a", "Idempotency-Key": "shared-key"},
    )
    r_b = client.post(
        "/v1/plan",
        json=_envelope(inp_b.model_dump(), "req-b"),
        headers={"Authorization": "Bearer tok-b", "Idempotency-Key": "shared-key"},
    )
    assert r_a.status_code == 200
    assert r_b.status_code == 200
    assert r_a.json()["data"]["plans"][0]["target_ref"] == "target-a"
    assert r_b.json()["data"]["plans"][0]["target_ref"] == "target-b"

    # Cross-target/run plan attempt denied with 403
    denied = client.post(
        "/v1/plan",
        json=_envelope(inp_b.model_dump(), "req-denied"),
        headers={"Authorization": "Bearer tok-a", "Idempotency-Key": "cross-target"},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "denied"

    # Create finding for target-a and verify caller-b cannot read it
    with repo.connect() as db:
        b_a = repo.binding(db, r_a.json()["data"]["plans"][0]["plan_id"])
    item_a = fixture(b_a, measurement(b_a))
    repo.add_fixture(item_a)
    v_a = client.post(
        "/v1/verify",
        json=_envelope(inputs(b_a, item_a).model_dump()),
        headers={"Authorization": "Bearer tok-a", "Idempotency-Key": "v-a"},
    )
    assert v_a.status_code == 200
    fid = v_a.json()["data"]["finding"]["finding_id"]
    assert (
        client.get(
            f"/v1/findings/{fid}", headers={"Authorization": "Bearer tok-a"}
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/v1/findings/{fid}", headers={"Authorization": "Bearer tok-b"}
        ).status_code
        == 403
    )


def test_verify_distinguishes_unknown_revoked_and_expired_plans(tmp_path):
    repo = Repository(tmp_path / "verify_states.db")
    client = TestClient(create_app(repo, mode="standalone", token="svc"))
    headers = {"Authorization": "Bearer svc"}

    inp = input_for()
    repo.install_review(review_for(inp))
    planned = client.post(
        "/v1/plan",
        json=_envelope(inp.model_dump()),
        headers={**headers, "Idempotency-Key": "p1"},
    ).json()["data"]["plans"][0]
    with repo.connect() as db:
        b = repo.binding(db, planned["plan_id"])
    item = fixture(b, measurement(b))
    repo.add_fixture(item)

    # 1. Unknown plan ID
    unknown_plan = {**planned, "plan_id": "missing-plan"}
    r_unk = client.post(
        "/v1/verify",
        json=_envelope(
            {
                "run_id": b.run_id,
                "test_plan": unknown_plan,
                "evidence_refs": [item.record.evidence_ref],
                "revision": b.revision,
            }
        ),
        headers={**headers, "Idempotency-Key": "v-unk"},
    )
    assert r_unk.status_code == 200
    assert r_unk.json()["data"]["status"] == "inconclusive"
    assert r_unk.json()["data"]["reason_code"] == "unknown_plan"

    # 2. Revoked review on a known plan (fresh idempotency key) -> blocked / revoked
    repo.revoke(b.run_id)
    r_rev = client.post(
        "/v1/verify",
        json=_envelope(inputs(b, item).model_dump()),
        headers={**headers, "Idempotency-Key": "v-revoked"},
    )
    assert r_rev.status_code == 200
    assert r_rev.json()["data"] == {
        "finding": None,
        "status": "blocked",
        "reason_code": "revoked",
    }

    # 3. Expired plan (created in past, now past expiry) -> inconclusive / expired
    past = datetime.now(UTC) - timedelta(hours=2)
    past_exp = (past + timedelta(minutes=10)).isoformat()
    exp_raw = input_for(run_id="run-exp").model_dump()
    exp_raw["target_profile"]["expires_at"] = past_exp
    exp_raw["limits"]["deadline_at"] = past_exp
    exp_raw["graph_snapshot"]["created_at"] = past.isoformat()
    exp_inp = PlanInput.model_validate(exp_raw)
    exp_review = review_for(exp_inp)
    repo.install_review(exp_review)
    exp_res, (exp_b,) = raw_plan(exp_inp, exp_review, now=past + timedelta(minutes=1))
    with repo.connect() as db:
        repo.store_plans(db, exp_res, [exp_b], exp_inp.limits)
    exp_item = fixture(
        exp_b,
        measurement(
            exp_b,
            primary_observed_at=(past + timedelta(minutes=2)).isoformat(),
            readback_observed_at=(past + timedelta(minutes=2)).isoformat(),
        ),
        evidence_ref="ev-exp",
        observed_at=(past + timedelta(minutes=3)).isoformat(),
    )
    repo.add_fixture(exp_item)
    r_exp = client.post(
        "/v1/verify",
        json=_envelope(inputs(exp_b, exp_item).model_dump()),
        headers={**headers, "Idempotency-Key": "v-exp"},
    )
    assert r_exp.status_code == 200
    assert r_exp.json()["data"] == {
        "finding": None,
        "status": "inconclusive",
        "reason_code": "expired",
    }


def test_model_suggestion_refs_are_bounded_tie_breakers_only():
    inp = input_for()
    g = inp.graph_snapshot.model_dump()
    g["nodes"].extend(
        [
            {
                "id": "ordinary-b",
                "kind": "protected_resource",
                "evidence_refs": ["obs-a"],
                "confidence": 1.0,
            },
            {
                "id": "ordinary-c",
                "kind": "protected_resource",
                "evidence_refs": ["obs-a"],
                "confidence": 1.0,
            },
            {
                "id": "booking-a",
                "kind": "protected_resource",
                "evidence_refs": ["obs-a"],
                "confidence": 1.0,
            },
        ]
    )
    g["edges"].extend(
        [
            {
                "source_ref": "ordinary-b",
                "target_ref": g["edges"][0]["target_ref"],
                "relation": "governed_by",
                "evidence_refs": ["obs-a"],
                "confidence": 1.0,
            },
            {
                "source_ref": "ordinary-c",
                "target_ref": g["edges"][0]["target_ref"],
                "relation": "governed_by",
                "evidence_refs": ["obs-a"],
                "confidence": 1.0,
            },
            {
                "source_ref": "booking-a",
                "target_ref": g["edges"][0]["target_ref"],
                "relation": "governed_by",
                "evidence_refs": ["obs-a"],
                "confidence": 1.0,
            },
        ]
    )
    base = PlanInput.model_validate(
        {
            **inp.model_dump(),
            "graph_snapshot": g,
            "limits": {**inp.limits.model_dump(), "max_steps": 2, "max_requests": 2},
            "model_suggestion_refs": [
                "ordinary-c",
                "unreviewed-invented-ref",
                "ordinary-c",
            ],
        }
    )
    review = review_for(base)
    resp, bindings = raw_plan(base, review)

    # booking-a (sensitive) MUST still beat ordinary-c, while ordinary-c beats resource-a/ordinary-b.
    assert [b.resource_ref for b in bindings] == ["booking-a", "ordinary-c"]
    assert resp["unsupported_refs"] == ["unreviewed-invented-ref"]
    assert "bounded_model_hints_applied" in resp["reason_codes"]
    assert "unapproved_model_suggestion" in resp["reason_codes"]

    # Confirm expiry timestamp validity not broken
    assert parse_utc(bindings[0].plan.expires_at) > datetime.now(UTC)


def test_concurrent_plan_idempotency_consistency(tmp_path):
    repo = Repository(tmp_path / "concurrent.db")
    inp = input_for()
    repo.install_review(review_for(inp))
    app = create_app(repo, mode="standalone", token="conc-tok")
    env = _envelope(inp.model_dump())

    def send_same(idx: int):
        with TestClient(app) as client:
            return client.post(
                "/v1/plan",
                json=env,
                headers={
                    "Authorization": "Bearer conc-tok",
                    "Idempotency-Key": "conc-key",
                },
            )

    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(send_same, range(6)))

    assert all(r.status_code == 200 for r in responses)
    plan_ids = {r.json()["data"]["plans"][0]["plan_id"] for r in responses}
    assert len(plan_ids) == 1


def test_v4_scoped_principals_file_wildcard_rejection_and_integrated_gate(
    tmp_path, monkeypatch
):
    import hashlib
    import json

    import pytest

    from verification import triage
    from verification.api import load_service_principals
    from verification.contracts import now_utc

    assert now_utc().endswith("Z")

    # 1. Wildcard targets/runs rejected strictly
    with pytest.raises(ValueError, match="Wildcard"):
        load_service_principals(
            {
                "principals": [
                    {
                        "principal_id": "ctrl-bad",
                        "token_sha256": hashlib.sha256(b"tok").hexdigest(),
                        "targets": ["*"],
                    }
                ]
            }
        )

    with pytest.raises(ValueError, match="Wildcard"):
        create_app(
            Repository(tmp_path / "wc.db"),
            tokens={"t1": {"principal": "ctrl", "targets": ["*"], "runs": ["r1"]}},
        )

    # 2. Valid SHA-256 KESTREL_SERVICE_PRINCIPALS_FILE enforces target & run scope
    secret_a = "ctrl-a-secret-v4"
    secret_b = "ctrl-b-secret-v4"
    principals_path = tmp_path / "principals.json"
    principals_path.write_text(
        json.dumps(
            {
                "principals": [
                    {
                        "principal_id": "controller-a",
                        "token_sha256": hashlib.sha256(secret_a.encode()).hexdigest(),
                        "targets": ["target-a"],
                        "runs": ["run-a"],
                    },
                    {
                        "principal_id": "controller-b",
                        "token_sha256": hashlib.sha256(secret_b.encode()).hexdigest(),
                        "targets": ["target-b"],
                        "runs": ["run-b"],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    repo = Repository(tmp_path / "principals.db")
    inp_a = input_for(resource="res-a", target="target-a")
    repo.install_review(review_for(inp_a))

    class ReadyWarden:
        def verify_ready(self) -> bool:
            return True

        def read_evidence(self, refs, *, allow_fixture_source=False):
            return []

    # Unscoped single token cannot satisfy integrated readiness even if approved + Warden ready
    unscoped_integrated = TestClient(
        create_app(
            repo,
            mode="integrated",
            token="unscoped-tok",
            warden_client=ReadyWarden(),  # type: ignore[arg-type]
            integrated_policy_approved=True,
        )
    )
    assert (
        unscoped_integrated.get(
            "/v1/health", headers={"Authorization": "Bearer unscoped-tok"}
        ).json()["data"]["readiness"]
        is False
    )

    # Scoped principals file + approved + ready Warden grants integrated readiness with scope enforcement
    monkeypatch.setenv("KESTREL_SERVICE_PRINCIPALS_FILE", str(principals_path))
    scoped_integrated = TestClient(
        create_app(
            repo,
            mode="integrated",
            warden_client=ReadyWarden(),  # type: ignore[arg-type]
            integrated_policy_approved=True,
        )
    )
    assert (
        scoped_integrated.get(
            "/v1/health", headers={"Authorization": f"Bearer {secret_a}"}
        ).json()["data"]["readiness"]
        is True
    )
    ok_plan = scoped_integrated.post(
        "/v1/plan",
        json=_envelope(inp_a.model_dump()),
        headers={"Authorization": f"Bearer {secret_a}", "Idempotency-Key": "p-ok"},
    )
    assert ok_plan.status_code == 200
    denied_plan = scoped_integrated.post(
        "/v1/plan",
        json=_envelope(inp_a.model_dump()),
        headers={"Authorization": f"Bearer {secret_b}", "Idempotency-Key": "p-deny"},
    )
    assert denied_plan.status_code == 403
    assert denied_plan.json()["error"]["code"] == "denied"

    # 3. Context-aware endpoint tie-breaking & secret redaction check
    g = inp_a.graph_snapshot.model_dump()
    g["nodes"].append(
        {
            "id": "res-unauth",
            "kind": "protected_resource",
            "evidence_refs": ["obs-a"],
            "confidence": 1.0,
        }
    )
    g["edges"].extend(
        [
            {
                "source_ref": "res-unauth",
                "target_ref": g["edges"][0]["target_ref"],
                "relation": "governed_by",
                "evidence_refs": ["obs-a"],
                "confidence": 1.0,
            },
            {
                "source_ref": "ep-unauth",
                "target_ref": "res-unauth",
                "relation": "exposes",
                "evidence_refs": ["obs-a"],
                "confidence": 1.0,
            },
        ]
    )
    now_iso = now_utc()
    g["endpoints"] = [
        {
            "endpoint_ref": "ep-unauth",
            "method": "GET",
            "route_template": "/api/public-ish/{id}",
            "roles": ["user-a"],
            "first_seen": now_iso,
            "last_seen": now_iso,
            "sources": ["discovery_static"],
            "classification": "shadow",
            "evidence_refs": ["obs-a"],
            "traffic_window_days": 7,
            "reachable": True,
            "auth_exposure": "not_required",
            "data_categories": ["profile"],
            "version_risk": "unknown",
            "owner_ref": "owner-a",
            "recommendation": "Review",
        }
    ]
    ctx_inp = PlanInput.model_validate(
        {
            **inp_a.model_dump(),
            "graph_snapshot": g,
            "limits": {**inp_a.limits.model_dump(), "max_steps": 1, "max_requests": 1},
        }
    )
    ctx_review = review_for(ctx_inp)
    _resp, ctx_bindings = raw_plan(ctx_inp, ctx_review)
    assert [b.resource_ref for b in ctx_bindings] == ["res-unauth"]

    redacted = triage.redact_bounded(
        "Failed with Authorization: Bearer supersecret123 and token=abc999"
    )
    assert "supersecret123" not in redacted
    assert "abc999" not in redacted
    assert "[REDACTED]" in redacted
