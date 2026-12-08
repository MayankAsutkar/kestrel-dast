"""Tests of the unratified offline DTOs; these do not approve live evidence."""

import json
from copy import deepcopy
from datetime import UTC
from pathlib import Path

import pytest
from pydantic import ValidationError

from verification.contracts import VerifyInput
from verification.review_v11 import ReviewEvidence, ReviewVerifyInput

PLAN = {
    "schema_version": "1.0",
    "plan_id": "plan-1",
    "target_ref": "target-1",
    "snapshot_ref": "snapshot-1",
    "policy_ref": "policy-1",
    "invariant_ref": "invariant-1",
    "capability_ref": "capability-1",
    "fixture_ref": "fixture-1",
    "oracle_ref": "oracle-1",
    "limits_ref": "limits-1",
    "expires_at": "2099-01-01T00:00:00Z",
    "evidence_requirements_ref": "ownership-corroborated.v1",
}
INPUT = {"run_id": "run-1", "test_plan": PLAN, "evidence_refs": [], "revision": "rev-1"}
MEASUREMENT = {
    "schema_ref": "ownership-corroborated.v1",
    "resource_ref": "resource-1",
    "identity_ref": "identity-1",
    "snapshot_ref": "snapshot-1",
    "authorization_digest": "a" * 64,
    "positive_control_passed": True,
    "negative_control_passed": True,
    "authentication_valid": True,
    "observation_complete": True,
    "primary_source_ref": "source-1",
    "primary_observed_at": "2026-01-01T00:00:00Z",
    "observed_access": False,
    "readback_source_ref": "source-2",
    "readback_observed_at": "2026-01-01T00:00:01Z",
    "readback_access": False,
}
RECORD = {
    "evidence_ref": "ev-1",
    "run_id": "run-1",
    "target_ref": "target-1",
    "revision": "rev-1",
    "plan_id": "plan-1",
    "oracle_ref": "oracle-1",
    "observed_at": "2026-01-01T00:00:02Z",
    "control_outcome": "pass",
    "result_summary": "synthetic shape only",
    "provenance_refs": ["source-1", "source-2"],
    "audit_refs": ["audit-1"],
    "artifact_digest": "b" * 64,
    "source": "actual_lab",
}


def test_candidate_field_names_match_review_schema():
    path = (
        Path(__file__).resolve().parents[3]
        / "contracts/v1_1_option_b.candidate.schema.json"
    )
    schema = json.loads(path.read_text(encoding="utf-8"))["$defs"]
    assert set(ReviewVerifyInput.model_fields) == set(
        schema["verify_input_v11"]["properties"]
    )
    assert set(
        ReviewEvidence.model_fields["measurement"].annotation.model_fields
    ) == set(schema["ownership_measurement"]["properties"])


def test_candidate_binding_validation_abstains_and_rejects_tamper():
    import hashlib
    from datetime import datetime

    from verification.review_v11 import validate_candidate_evidence

    record = {
        **RECORD,
        "artifact_digest": hashlib.sha256(
            json.dumps(
                MEASUREMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ).encode()
        ).hexdigest(),
    }
    expected = {
        **{
            key: record[key]
            for key in ("run_id", "target_ref", "revision", "plan_id", "oracle_ref")
        },
        **{
            key: MEASUREMENT[key]
            for key in (
                "resource_ref",
                "identity_ref",
                "snapshot_ref",
                "authorization_digest",
            )
        },
        "issued_at": "2026-01-01T00:00:00Z",
        "expires_at": "2027-01-01T00:00:00Z",
    }
    now = datetime(2026, 2, 1, tzinfo=UTC)
    assert (
        validate_candidate_evidence(
            {"record": record, "measurement": MEASUREMENT}, expected=expected, now=now
        )
        == "eligible_for_review"
    )
    with pytest.raises(ValueError, match="digest"):
        validate_candidate_evidence(
            {
                "record": record,
                "measurement": {**MEASUREMENT, "authentication_valid": False},
            },
            expected=expected,
            now=now,
        )
    with pytest.raises(ValueError, match="binding"):
        validate_candidate_evidence(
            {"record": record, "measurement": MEASUREMENT},
            expected={**expected, "revision": "other"},
            now=now,
        )


def test_optional_digest_requires_negotiation_and_is_not_an_authority():
    assert ReviewVerifyInput.model_validate(INPUT).authorization_digest is None
    candidate = {**INPUT, "authorization_digest": "a" * 64}
    assert ReviewVerifyInput.model_validate(candidate).authorization_digest == "a" * 64
    with pytest.raises(ValidationError):
        VerifyInput.model_validate(candidate)
    for bad in (None, "a" * 63, "A" * 64, 1):
        with pytest.raises(ValidationError):
            ReviewVerifyInput.model_validate({**INPUT, "authorization_digest": bad})


def test_offline_evidence_rejects_unreviewed_shapes_and_fixture_source():
    item = {"record": RECORD, "measurement": MEASUREMENT}
    # Shape acceptance is deliberately not provenance, digest or finding validation.
    assert (
        ReviewEvidence.model_validate(item).measurement.authorization_digest == "a" * 64
    )
    for mutated in (
        {
            **item,
            "measurement": {"schema_ref": "http-observation.v1", "status_code": 200},
        },
        {**item, "record": {**RECORD, "source": "test_fixture"}},
        {**item, "measurement": {**MEASUREMENT, "authentication_valid": "true"}},
        {
            **item,
            "measurement": {**MEASUREMENT, "authorization_digest": "not-a-digest"},
        },
        {**item, "measurement": {**MEASUREMENT, "unreviewed": True}},
    ):
        with pytest.raises(ValidationError):
            ReviewEvidence.model_validate(mutated)
    missing = deepcopy(item)
    del missing["measurement"]["negative_control_passed"]
    with pytest.raises(ValidationError):
        ReviewEvidence.model_validate(missing)


def test_evaluate_candidate_verification_states_and_store_persistence(tmp_path):
    import hashlib
    import hmac
    from datetime import datetime

    from verification.review_v11 import (
        CandidateVerificationStore,
        ReviewResourcePolicy,
        evaluate_candidate_verification,
    )

    def sign_acq(body, acq_key):
        encoded = json.dumps(
            body, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        return hmac.new(acq_key, encoded, hashlib.sha256).hexdigest()

    acq_key = b"w" * 32
    violating_measurement = {
        **MEASUREMENT,
        "observed_access": True,
        "readback_access": True,
    }
    record = {
        **RECORD,
        "artifact_digest": hashlib.sha256(
            json.dumps(
                violating_measurement,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode()
        ).hexdigest(),
    }
    expected = {
        **{
            key: record[key]
            for key in ("run_id", "target_ref", "revision", "plan_id", "oracle_ref")
        },
        **{
            key: violating_measurement[key]
            for key in (
                "resource_ref",
                "identity_ref",
                "snapshot_ref",
                "authorization_digest",
            )
        },
        "issued_at": "2026-01-01T00:00:00Z",
        "expires_at": "2027-01-01T00:00:00Z",
        "revision_index": 1,
    }
    acq_meta = {
        "producer": "warden",
        "schema_version": "1.1",
        "source": "actual_lab",
        "context_digest": "c" * 64,
        "operation_id": "op-1",
        "authorization_digest": "a" * 64,
    }
    body = {
        "record": record,
        "measurement": violating_measurement,
        "acquisition_meta": acq_meta,
    }
    package = {**body, "signature": sign_acq(body, acq_key)}
    policy = ReviewResourcePolicy(
        resource_ref="resource-1",
        fixture_ref="fx-1",
        scope_ref="scope-1",
        root_cause_ref="rc-1",
        relationship="private",
        impact="sensitive",
        policy_ref="pol-1",
        policy_revision="rev-1",
    )
    now = datetime(2026, 2, 1, tzinfo=UTC)
    store = CandidateVerificationStore(tmp_path / "candidate-verify.db")

    assessed = evaluate_candidate_verification(
        package,
        expected=expected,
        resource_policy=policy,
        now=now,
        synthetic_only=False,
        acquisition_key=acq_key,
        require_acquisition_signature=True,
        store=store,
    )
    assert assessed["status"] == "review_required"
    assert assessed["outcome"] == "violation"
    assert assessed["verified_live_finding"] is False
    assert assessed["evidence_grade"] == "corroborated"
    assert assessed["finding"]["status"] == "review_required"
    assert assessed["finding"]["verified_live_finding"] is False

    # Re-evaluating identical input is idempotent; conflicting evidence replay fails closed.
    assert (
        evaluate_candidate_verification(
            package,
            expected=expected,
            resource_policy=policy,
            now=now,
            synthetic_only=False,
            acquisition_key=acq_key,
            require_acquisition_signature=True,
            store=store,
        )["finding"]["finding_id"]
        == assessed["finding"]["finding_id"]
    )
    with pytest.raises(ValueError, match="replay"):
        secure_m = {**MEASUREMENT, "observed_access": False, "readback_access": False}
        sec_rec = {
            **record,
            "run_id": "run-2",
            "revision": "rev-2",
            "artifact_digest": hashlib.sha256(
                json.dumps(
                    secure_m, sort_keys=True, separators=(",", ":"), ensure_ascii=False
                ).encode()
            ).hexdigest(),
        }
        alt_body = {
            "record": sec_rec,
            "measurement": secure_m,
            "acquisition_meta": acq_meta,
        }
        evaluate_candidate_verification(
            {**alt_body, "signature": sign_acq(alt_body, acq_key)},
            expected={**expected, "run_id": "run-2", "revision": "rev-2"},
            resource_policy=policy,
            now=now,
            synthetic_only=False,
            acquisition_key=acq_key,
            require_acquisition_signature=True,
            store=store,
        )

    # Unsupported schema returns explicit unsupported verdict without crash or promotion.
    unsupp = evaluate_candidate_verification(
        {
            "record": record,
            "measurement": {**MEASUREMENT, "schema_ref": "http-observation.v1"},
        },
        expected=expected,
        resource_policy=policy,
        now=now,
        synthetic_only=False,
    )
    assert unsupp["status"] == "unsupported"
    assert unsupp["reason_code"] == "unsupported_schema"
    assert unsupp["verified_live_finding"] is False

    # Contradictory readback degrades to inconclusive.
    conflict_m = {**MEASUREMENT, "observed_access": True, "readback_access": False}
    conflict_rec = {
        **record,
        "evidence_ref": "ev-conflict",
        "artifact_digest": hashlib.sha256(
            json.dumps(
                conflict_m, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ).encode()
        ).hexdigest(),
    }
    conflict_body = {
        "record": conflict_rec,
        "measurement": conflict_m,
        "acquisition_meta": acq_meta,
    }
    conflict = evaluate_candidate_verification(
        {**conflict_body, "signature": sign_acq(conflict_body, acq_key)},
        expected=expected,
        resource_policy=policy,
        now=now,
        synthetic_only=False,
        acquisition_key=acq_key,
        require_acquisition_signature=True,
    )
    assert conflict["status"] == "inconclusive"
    assert conflict["reason_code"] == "conflicting_observations"
    assert conflict["finding"] is None

    # Stale retest and valid fixed retest lifecycle.
    stale = evaluate_candidate_verification(
        package,
        expected=expected,
        resource_policy=policy,
        now=now,
        synthetic_only=False,
        acquisition_key=acq_key,
        retest={
            "finding_id": assessed["finding"]["finding_id"],
            "previous_revision": "rev-1",
            "previous_revision_index": 1,
            "previous_run_id": "run-1",
            "same_scope": True,
        },
    )
    assert stale["status"] == "unsupported"
    assert stale["reason_code"] == "stale_retest_review"

    fixed_m = {**MEASUREMENT, "observed_access": False, "readback_access": False}
    fixed_rec = {
        **record,
        "evidence_ref": "ev-fixed-2",
        "run_id": "run-2",
        "revision": "rev-2",
        "artifact_digest": hashlib.sha256(
            json.dumps(
                fixed_m, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ).encode()
        ).hexdigest(),
    }
    fixed_body = {
        "record": fixed_rec,
        "measurement": fixed_m,
        "acquisition_meta": acq_meta,
    }
    resolved = evaluate_candidate_verification(
        {**fixed_body, "signature": sign_acq(fixed_body, acq_key)},
        expected={
            **expected,
            "run_id": "run-2",
            "revision": "rev-2",
            "revision_index": 2,
        },
        resource_policy=policy,
        now=now,
        synthetic_only=False,
        acquisition_key=acq_key,
        require_acquisition_signature=True,
        retest={
            "finding_id": assessed["finding"]["finding_id"],
            "previous_revision": "rev-1",
            "previous_revision_index": 1,
            "previous_run_id": "run-1",
            "same_scope": True,
        },
        store=store,
    )
    assert resolved["status"] == "resolved"
    assert resolved["retest"]["outcome"] == "fixed"
    assert resolved["verified_live_finding"] is False
