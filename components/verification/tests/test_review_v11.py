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
