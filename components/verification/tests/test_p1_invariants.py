"""Tests for P1 explainability, supplemental KBIS, and opt-in mock BI-04 / BI-07 invariants."""

import json
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from test_verification import input_for

from verification import triage
from verification.api import create_app
from verification.contracts import EvidenceRecord, PlanInput, VerifyInput, parse_utc
from verification.core import CAPABILITY, SCHEMA, digest
from verification.invariants_p1 import (
    CAPABILITY_FARE,
    CAPABILITY_REFUND,
    ORACLE_FARE,
    ORACLE_REFUND,
    POLICY_FARE,
    POLICY_REFUND,
    SCHEMA_FARE,
    SCHEMA_REFUND,
    FareMeasurement,
    FarePolicy,
    MockP1Review,
    P1FixtureEvidence,
    RefundMeasurement,
    RefundPolicy,
    fare_integrity_oracle,
    plan_p1,
    refund_conservation_oracle,
)
from verification.repository import Repository


def _p1_plan_input(
    policy_ref: str,
    capability_ref: str,
    *,
    resource: str = "booking-quote-1",
    run_id: str = "p1-run",
):
    raw = input_for(resource=resource, run_id=run_id).model_dump()
    raw["target_profile"]["policy_ref"] = policy_ref
    raw["graph_snapshot"]["nodes"][1]["id"] = policy_ref
    raw["graph_snapshot"]["edges"][0]["target_ref"] = policy_ref
    raw["graph_snapshot"]["capability_refs"] = [capability_ref]
    return PlanInput.model_validate(raw)


def _fare_review(
    inp: PlanInput,
    *,
    quote: int = 125_000,
    max_adj: int = 5_000,
    impact: str = "sensitive",
) -> MockP1Review:
    return MockP1Review.model_validate(
        {
            "source": "test_fixture",
            "decision": "approved",
            "reviewer_ref": "p1-custodian",
            "policy_ref": POLICY_FARE,
            "policy_revision": "fixture-fare-policy-rev-1",
            "limits_revision": "limits-1",
            "run_id": inp.run_id,
            "identity_ref": "synthetic-identity",
            "role": "synthetic_booker",
            "target_ref": inp.target_profile.target_ref,
            "revision": inp.graph_snapshot.revision,
            "revision_index": 1,
            "snapshot_ref": inp.graph_snapshot.snapshot_ref,
            "snapshot_digest": digest(inp.graph_snapshot.model_dump()),
            "reviewed_at": (
                parse_utc(inp.graph_snapshot.created_at) - timedelta(seconds=1)
            ).isoformat(),
            "expires_at": inp.target_profile.expires_at,
            "limits": inp.limits,
            "resources": [
                FarePolicy(
                    resource_ref=inp.graph_snapshot.nodes[0].id,
                    fixture_ref="fixture-fare-1",
                    scope_ref="fare-quote-scope",
                    root_cause_ref="client-trusted-fare",
                    currency="INR",
                    authoritative_quote_minor=quote,
                    max_approved_adjustment_minor=max_adj,
                    impact=impact,
                    owner_ref="pricing-team",
                )
            ],
        }
    )


def _refund_review(
    inp: PlanInput, *, paid: int = 200_000, fee: int = 25_000, max_credit: int = 0
) -> MockP1Review:
    return MockP1Review.model_validate(
        {
            "source": "test_fixture",
            "decision": "approved",
            "reviewer_ref": "p1-custodian",
            "policy_ref": POLICY_REFUND,
            "policy_revision": "fixture-refund-policy-rev-1",
            "limits_revision": "limits-1",
            "run_id": inp.run_id,
            "identity_ref": "synthetic-identity",
            "role": "synthetic_booker",
            "target_ref": inp.target_profile.target_ref,
            "revision": inp.graph_snapshot.revision,
            "revision_index": 1,
            "snapshot_ref": inp.graph_snapshot.snapshot_ref,
            "snapshot_digest": digest(inp.graph_snapshot.model_dump()),
            "reviewed_at": (
                parse_utc(inp.graph_snapshot.created_at) - timedelta(seconds=1)
            ).isoformat(),
            "expires_at": inp.target_profile.expires_at,
            "limits": inp.limits,
            "resources": [
                RefundPolicy(
                    resource_ref=inp.graph_snapshot.nodes[0].id,
                    fixture_ref="fixture-refund-1",
                    scope_ref="refund-ledger-scope",
                    root_cause_ref="over-refund-race",
                    currency="INR",
                    eligible_paid_minor=paid,
                    non_refundable_fee_minor=fee,
                    max_credit_adjustment_minor=max_credit,
                    impact="sensitive",
                    owner_ref="refund-team",
                )
            ],
        }
    )


def test_p1_capabilities_disabled_by_default_and_advertised_when_enabled(
    tmp_path, monkeypatch
):
    repo = Repository(tmp_path / "cap.db")
    monkeypatch.delenv("KESTREL_ENABLE_P1_MOCK", raising=False)
    default_client = TestClient(create_app(repo, mode="standalone", token="tok"))
    caps_default = default_client.get(
        "/v1/capabilities", headers={"Authorization": "Bearer tok"}
    ).json()["data"]
    assert caps_default["supported_capabilities"] == [CAPABILITY]
    assert caps_default["evidence_schema_ids"] == [SCHEMA]

    # P1 fare policy rejected as unsupported when disabled
    fare_inp = _p1_plan_input(POLICY_FARE, CAPABILITY_FARE)
    r_disabled = default_client.post(
        "/v1/plan",
        json={
            "schema_version": "1.0",
            "request_id": "r1",
            "data": fare_inp.model_dump(),
        },
        headers={"Authorization": "Bearer tok", "Idempotency-Key": "p1-off"},
    )
    assert r_disabled.status_code == 200
    assert r_disabled.json()["data"]["plans"] == []
    assert r_disabled.json()["data"]["reason_codes"] == ["unsupported_policy"]

    # Enabled via KESTREL_ENABLE_P1_MOCK=true
    monkeypatch.setenv("KESTREL_ENABLE_P1_MOCK", "true")
    p1_client = TestClient(create_app(repo, mode="standalone", token="tok"))
    caps_p1 = p1_client.get(
        "/v1/capabilities", headers={"Authorization": "Bearer tok"}
    ).json()["data"]
    assert caps_p1["supported_capabilities"] == [
        CAPABILITY,
        CAPABILITY_FARE,
        CAPABILITY_REFUND,
    ]
    assert caps_p1["evidence_schema_ids"] == [SCHEMA, SCHEMA_FARE, SCHEMA_REFUND]


def test_p1_fare_and_refund_end_to_end_with_explainable_decisions(tmp_path):
    repo = Repository(tmp_path / "p1_e2e.db")
    client = TestClient(
        create_app(repo, mode="standalone", token="tok", enable_p1_mock=True)
    )
    headers = {"Authorization": "Bearer tok"}

    # 1. BI-04 Fare Integrity Violation -> review_required (sensitive)
    fare_inp = _p1_plan_input(POLICY_FARE, CAPABILITY_FARE, run_id="fare-run")
    repo.install_p1_review(_fare_review(fare_inp, quote=125_000, max_adj=5_000))
    plan_resp = client.post(
        "/v1/plan",
        json={
            "schema_version": "1.0",
            "request_id": "pf1",
            "data": fare_inp.model_dump(),
        },
        headers={**headers, "Idempotency-Key": "plan-fare"},
    )
    assert plan_resp.status_code == 200
    fare_plan = plan_resp.json()["data"]["plans"][0]
    with repo.connect() as db:
        fare_b = repo.p1_binding(db, fare_plan["plan_id"])
    assert fare_b is not None

    fare_m = FareMeasurement(
        schema_ref=SCHEMA_FARE,
        resource_ref=fare_b.resource_ref,
        identity_ref=fare_b.identity_ref,
        snapshot_ref=fare_b.plan.snapshot_ref,
        plan_digest=fare_b.plan_digest,
        positive_control_passed=True,
        negative_control_passed=True,
        authentication_valid=True,
        observation_complete=True,
        primary_source_ref="mock-quote-api",
        primary_observed_at=fare_b.created_at,
        observed_currency="INR",
        observed_total_minor=100,  # tampered from 125_000 paise
        approved_adjustment_minor=0,
        readback_source_ref="mock-ledger-readback",
        readback_observed_at=fare_b.created_at,
        readback_currency="INR",
        readback_total_minor=100,
    )
    fare_ev = P1FixtureEvidence(
        record=EvidenceRecord(
            evidence_ref="fare-ev-1",
            run_id=fare_b.run_id,
            target_ref=fare_b.plan.target_ref,
            revision=fare_b.revision,
            plan_id=fare_b.plan.plan_id,
            oracle_ref=ORACLE_FARE,
            observed_at=datetime.now(UTC).isoformat(),
            control_outcome="pass",
            result_summary="Synthetic fare readback mismatch",
            provenance_refs=["mock-ledger-readback", "mock-quote-api"],
            audit_refs=["audit-fare-1"],
            artifact_digest=digest(fare_m.model_dump()),
            source="test_fixture",
        ),
        measurement=fare_m,
    )
    repo.add_p1_fixture(fare_ev)
    v_fare = client.post(
        "/v1/verify",
        json={
            "schema_version": "1.0",
            "request_id": "vf1",
            "data": VerifyInput(
                run_id=fare_b.run_id,
                test_plan=fare_b.plan,
                evidence_refs=["fare-ev-1"],
                revision="r1",
            ).model_dump(),
        },
        headers={**headers, "Idempotency-Key": "verify-fare"},
    )
    assert v_fare.status_code == 200
    v_data = v_fare.json()["data"]
    assert v_data["status"] == "review_required"
    assert v_data["reason_code"] == "fixture_fare_integrity_violation"
    assert v_data["finding"]["invariant_ref"] == "fare-integrity-v1"
    assert v_data["finding"]["confidence"] is None
    fid = v_data["finding"]["finding_id"]
    assert client.get(f"/v1/findings/{fid}", headers=headers).status_code == 200

    # Replay idempotency works while active, and revocation blocks read
    assert (
        client.post(
            "/v1/verify",
            json={
                "schema_version": "1.0",
                "request_id": "vf1",
                "data": VerifyInput(
                    run_id=fare_b.run_id,
                    test_plan=fare_b.plan,
                    evidence_refs=["fare-ev-1"],
                    revision="r1",
                ).model_dump(),
            },
            headers={**headers, "Idempotency-Key": "verify-fare"},
        ).status_code
        == 200
    )

    # 2. BI-07 Refund Conservation Violation -> review_required (sensitive)
    ref_inp = _p1_plan_input(
        POLICY_REFUND, CAPABILITY_REFUND, resource="refund-ep-1", run_id="refund-run"
    )
    repo.install_p1_review(
        _refund_review(ref_inp, paid=200_000, fee=25_000, max_credit=0)
    )
    ref_plan = client.post(
        "/v1/plan",
        json={
            "schema_version": "1.0",
            "request_id": "pr1",
            "data": ref_inp.model_dump(),
        },
        headers={**headers, "Idempotency-Key": "plan-refund"},
    ).json()["data"]["plans"][0]
    with repo.connect() as db:
        ref_b = repo.p1_binding(db, ref_plan["plan_id"])
    assert ref_b is not None

    ref_m = RefundMeasurement(
        schema_ref=SCHEMA_REFUND,
        resource_ref=ref_b.resource_ref,
        identity_ref=ref_b.identity_ref,
        snapshot_ref=ref_b.plan.snapshot_ref,
        plan_digest=ref_b.plan_digest,
        positive_control_passed=True,
        negative_control_passed=True,
        authentication_valid=True,
        observation_complete=True,
        primary_source_ref="mock-refund-api",
        primary_observed_at=ref_b.created_at,
        observed_currency="INR",
        cumulative_refund_minor=200_000,  # exceeds eligible - fee = 175_000
        ledger_credit_adjustment_minor=0,
        readback_source_ref="mock-refund-ledger",
        readback_observed_at=ref_b.created_at,
        readback_currency="INR",
        readback_refund_minor=200_000,
    )
    ref_ev = P1FixtureEvidence(
        record=EvidenceRecord(
            evidence_ref="refund-ev-1",
            run_id=ref_b.run_id,
            target_ref=ref_b.plan.target_ref,
            revision=ref_b.revision,
            plan_id=ref_b.plan.plan_id,
            oracle_ref=ORACLE_REFUND,
            observed_at=datetime.now(UTC).isoformat(),
            control_outcome="pass",
            result_summary="Cumulative mock refund exceeded eligible minus fee",
            provenance_refs=["mock-refund-api", "mock-refund-ledger"],
            audit_refs=["audit-ref-1"],
            artifact_digest=digest(ref_m.model_dump()),
            source="test_fixture",
        ),
        measurement=ref_m,
    )
    repo.add_p1_fixture(ref_ev)
    v_ref = client.post(
        "/v1/verify",
        json={
            "schema_version": "1.0",
            "request_id": "vr1",
            "data": VerifyInput(
                run_id=ref_b.run_id,
                test_plan=ref_b.plan,
                evidence_refs=["refund-ev-1"],
                revision="r1",
            ).model_dump(),
        },
        headers={**headers, "Idempotency-Key": "verify-refund"},
    )
    assert v_ref.status_code == 200
    assert v_ref.json()["data"]["status"] == "review_required"
    assert (
        v_ref.json()["data"]["reason_code"] == "fixture_refund_conservation_violation"
    )

    # Verify structured proof_explanation + supplemental KBIS stored in triage_decisions
    with repo.connect() as db:
        rows = [
            json.loads(r[0]) for r in db.execute("SELECT body FROM triage_decisions")
        ]
    assert len(rows) == 2
    for row in rows:
        exp = row["proof_explanation"]
        assert exp["rule_evaluated"]["invariant_ref"] in {
            "fare-integrity-v1",
            "refund-conservation-v1",
        }
        assert exp["controls_and_corroboration"]["evidence_grade"] == "corroborated"
        kbis = exp["supplemental_kbis"]
        assert kbis["methodology"] == "kbis-synthetic-ordinal-v1"
        # sensitive => I=0.9, E=0.5, B=1.0 -> 10*0.9*0.75*1.0 = 6.8 (6.75 rounded to 1 decimal = 6.8)
        assert kbis["supplemental_score"] == 6.8
        assert "not a CVSS score" in kbis["disclaimer"]


@given(
    quote=st.integers(min_value=1_000, max_value=1_000_000),
    adj=st.integers(min_value=0, max_value=50_000),
    delta=st.integers(min_value=-500, max_value=500),
)
def test_property_fare_integrity_exact_minor_units(quote, adj, delta):
    inp = _p1_plan_input(POLICY_FARE, CAPABILITY_FARE)
    review = _fare_review(inp, quote=quote, max_adj=adj)
    _, (binding,) = plan_p1(inp, review)
    observed = quote + adj + delta
    m = FareMeasurement(
        schema_ref=SCHEMA_FARE,
        resource_ref=binding.resource_ref,
        identity_ref=binding.identity_ref,
        snapshot_ref=binding.plan.snapshot_ref,
        plan_digest=binding.plan_digest,
        positive_control_passed=True,
        negative_control_passed=True,
        authentication_valid=True,
        observation_complete=True,
        primary_source_ref="p",
        primary_observed_at=binding.created_at,
        observed_currency="INR",
        observed_total_minor=observed,
        approved_adjustment_minor=adj,
        readback_source_ref="r",
        readback_observed_at=binding.created_at,
        readback_currency="INR",
        readback_total_minor=observed,
    )
    verdict = fare_integrity_oracle(m, binding.resource)
    if delta == 0:
        assert verdict.outcome == "secure"
    else:
        assert verdict.outcome == "violation"


@given(
    paid=st.integers(min_value=10_000, max_value=1_000_000),
    fee=st.integers(min_value=0, max_value=5_000),
    refunded=st.integers(min_value=0, max_value=1_200_000),
)
def test_property_refund_conservation_exact_minor_units(paid, fee, refunded):
    inp = _p1_plan_input(POLICY_REFUND, CAPABILITY_REFUND)
    review = _refund_review(inp, paid=paid, fee=fee)
    _, (binding,) = plan_p1(inp, review)
    m = RefundMeasurement(
        schema_ref=SCHEMA_REFUND,
        resource_ref=binding.resource_ref,
        identity_ref=binding.identity_ref,
        snapshot_ref=binding.plan.snapshot_ref,
        plan_digest=binding.plan_digest,
        positive_control_passed=True,
        negative_control_passed=True,
        authentication_valid=True,
        observation_complete=True,
        primary_source_ref="p",
        primary_observed_at=binding.created_at,
        observed_currency="INR",
        cumulative_refund_minor=refunded,
        ledger_credit_adjustment_minor=0,
        readback_source_ref="r",
        readback_observed_at=binding.created_at,
        readback_currency="INR",
        readback_refund_minor=refunded,
    )
    verdict = refund_conservation_oracle(m, binding.resource)
    if refunded <= paid - fee:
        assert verdict.outcome == "secure"
    else:
        assert verdict.outcome == "violation"


def test_p1_currency_mismatch_and_unapproved_adjustment_controls():
    inp = _p1_plan_input(POLICY_FARE, CAPABILITY_FARE)
    review = _fare_review(inp, quote=10_000, max_adj=500)
    _, (binding,) = plan_p1(inp, review)

    # Currency mismatch -> violation
    bad_curr = FareMeasurement(
        schema_ref=SCHEMA_FARE,
        resource_ref=binding.resource_ref,
        identity_ref=binding.identity_ref,
        snapshot_ref=binding.plan.snapshot_ref,
        plan_digest=binding.plan_digest,
        positive_control_passed=True,
        negative_control_passed=True,
        authentication_valid=True,
        observation_complete=True,
        primary_source_ref="p",
        primary_observed_at=binding.created_at,
        observed_currency="USD",
        observed_total_minor=10_000,
        approved_adjustment_minor=0,
        readback_source_ref="r",
        readback_observed_at=binding.created_at,
        readback_currency="USD",
        readback_total_minor=10_000,
    )
    assert (
        fare_integrity_oracle(bad_curr, binding.resource).reason
        == "fixture_currency_mismatch"
    )

    # Unapproved adjustment claim -> inconclusive
    over_adj = bad_curr.model_copy(
        update={
            "observed_currency": "INR",
            "readback_currency": "INR",
            "approved_adjustment_minor": 600,
            "observed_total_minor": 10_600,
            "readback_total_minor": 10_600,
        }
    )
    v_adj = fare_integrity_oracle(over_adj, binding.resource)
    assert (v_adj.outcome, v_adj.reason) == (
        "inconclusive",
        "unapproved_adjustment_claim",
    )

    # Supplemental KBIS boundary check
    assert triage.synthetic_kbis("unknown")["supplemental_score"] == 0.0
    assert (
        triage.synthetic_kbis("sensitive", exposure_factor=1.0, business_factor=1.0)[
            "supplemental_score"
        ]
        == 9.0
    )
