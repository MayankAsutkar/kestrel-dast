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
        "context_digest": "c" * 64,
        "operation_id": "op-1",
        "policy_digest": "b" * 64,
        "limits_digest": "d" * 64,
    }
    acq_meta = {
        "producer": "warden",
        "schema_version": "1.1",
        "source": "actual_lab",
        "context_digest": "c" * 64,
        "operation_id": "op-1",
        "authorization_digest": "a" * 64,
        "policy_digest": "b" * 64,
        "limits_digest": "d" * 64,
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


def test_e01_acquisition_metadata_binding_rejects_mismatched_and_missing_context():
    import hashlib
    import hmac
    from datetime import datetime

    from verification.review_v11 import validate_candidate_evidence

    def sign_acq(body, acq_key):
        encoded = json.dumps(
            body, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        return hmac.new(acq_key, encoded, hashlib.sha256).hexdigest()

    acq_key = b"w" * 32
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
        "context_digest": "c" * 64,
        "operation_id": "op-1",
        "policy_digest": "b" * 64,
        "limits_digest": "d" * 64,
    }
    good_meta = {
        "producer": "warden",
        "schema_version": "1.1",
        "source": "actual_lab",
        "context_digest": "c" * 64,
        "operation_id": "op-1",
        "authorization_digest": "a" * 64,
        "policy_digest": "b" * 64,
        "limits_digest": "d" * 64,
    }
    now = datetime(2026, 2, 1, tzinfo=UTC)
    good_body = {
        "record": record,
        "measurement": MEASUREMENT,
        "acquisition_meta": good_meta,
    }
    assert (
        validate_candidate_evidence(
            {**good_body, "signature": sign_acq(good_body, acq_key)},
            expected=expected,
            now=now,
            acquisition_key=acq_key,
            require_acquisition_signature=True,
        )
        == "eligible_for_review"
    )

    for field, bad_val in (
        ("schema_version", "2.0"),
        ("context_digest", "e" * 64),
        ("operation_id", "op-other"),
        ("policy_digest", "e" * 64),
        ("limits_digest", "e" * 64),
    ):
        bad_meta = {**good_meta, field: bad_val}
        bad_body = {
            "record": record,
            "measurement": MEASUREMENT,
            "acquisition_meta": bad_meta,
        }
        with pytest.raises(ValueError, match="mismatch"):
            validate_candidate_evidence(
                {**bad_body, "signature": sign_acq(bad_body, acq_key)},
                expected=expected,
                now=now,
                acquisition_key=acq_key,
                require_acquisition_signature=True,
            )

    missing_field_meta = {k: v for k, v in good_meta.items() if k != "limits_digest"}
    missing_body = {
        "record": record,
        "measurement": MEASUREMENT,
        "acquisition_meta": missing_field_meta,
    }
    with pytest.raises(ValueError, match="unsupported acquisition metadata"):
        validate_candidate_evidence(
            {**missing_body, "signature": sign_acq(missing_body, acq_key)},
            expected=expected,
            now=now,
            acquisition_key=acq_key,
            require_acquisition_signature=True,
        )

    incomplete_expected = {k: v for k, v in expected.items() if k != "policy_digest"}
    with pytest.raises(ValueError, match="missing expected acquisition context"):
        validate_candidate_evidence(
            {**good_body, "signature": sign_acq(good_body, acq_key)},
            expected=incomplete_expected,
            now=now,
            acquisition_key=acq_key,
            require_acquisition_signature=True,
        )


def test_e02_candidate_verification_store_preserves_monotonic_heads_and_handles_concurrency(
    tmp_path,
):
    from concurrent.futures import ThreadPoolExecutor

    from verification.review_v11 import CandidateVerificationStore

    db_path = tmp_path / "e02-store.db"
    store = CandidateVerificationStore(db_path)

    # Deliberately choose opaque revision names that sort in opposite lexicographic order:
    # "rev-z-first" has revision_index=1; "rev-a-second" has revision_index=2.
    head_v2 = {
        "finding_id": "finding-e02",
        "target_ref": "target-1",
        "revision": "rev-a-second",
        "status": "resolved",
        "verified_live_finding": False,
        "updated_at": "2026-02-02T00:00:00Z",
    }
    store.record_assessment(
        assessment_key="run-2:target-1:plan-1",
        run_id="run-2",
        target_ref="target-1",
        plan_id="plan-1",
        revision="rev-a-second",
        revision_index=2,
        evidence_ref="ev-rev2",
        record_digest="d" * 64,
        outcome_body={"status": "resolved", "finding": head_v2},
        finding=head_v2,
    )

    # Stale out-of-order revision_index=1 arrives after revision_index=2.
    stale_v1 = {
        "finding_id": "finding-e02",
        "target_ref": "target-1",
        "revision": "rev-z-first",
        "status": "review_required",
        "verified_live_finding": False,
        "updated_at": "2026-02-01T00:00:00Z",
    }
    store.record_assessment(
        assessment_key="run-1:target-1:plan-1",
        run_id="run-1",
        target_ref="target-1",
        plan_id="plan-1",
        revision="rev-z-first",
        revision_index=1,
        evidence_ref="ev-rev1",
        record_digest="e" * 64,
        outcome_body={"status": "review_required", "finding": stale_v1},
        finding=stale_v1,
    )

    # Inconclusive uncertainty on run-3 does not wipe out prior head, and stays recorded.
    store.record_assessment(
        assessment_key="run-3:target-1:plan-1",
        run_id="run-3",
        target_ref="target-1",
        plan_id="plan-1",
        revision="rev-c-uncertain",
        revision_index=3,
        evidence_ref="ev-rev3",
        record_digest="f" * 64,
        outcome_body={
            "status": "inconclusive",
            "retest": {"finding_id": "finding-e02", "outcome": "inconclusive"},
        },
        finding=None,
    )

    # Same-revision conflicting status or conflicting revision ordering rejects fail-closed.
    with pytest.raises(ValueError, match="conflicting candidate revision ordering"):
        store.record_assessment(
            assessment_key="run-bad-ord:target-1:plan-1",
            run_id="run-bad-ord",
            target_ref="target-1",
            plan_id="plan-1",
            revision="rev-unexpected",
            revision_index=2,
            evidence_ref="ev-bad-ord",
            record_digest="1" * 64,
            outcome_body={"status": "resolved"},
            finding=None,
        )
    with pytest.raises(ValueError, match="conflicting candidate finding head"):
        store.record_assessment(
            assessment_key="run-2b:target-1:plan-2",
            run_id="run-2b",
            target_ref="target-1",
            plan_id="plan-2",
            revision="rev-a-second",
            revision_index=2,
            evidence_ref="ev-conflict-head",
            record_digest="2" * 64,
            outcome_body={"status": "reopened"},
            finding={**head_v2, "status": "reopened"},
        )

    # Restart persistence preserves rev-a-second head and all historical assessments.
    restarted = CandidateVerificationStore(db_path)
    persisted_head = restarted.get_finding_head("finding-e02")
    assert persisted_head is not None
    assert persisted_head["revision_index"] == 2
    assert persisted_head["revision"] == "rev-a-second"
    assert persisted_head["finding"]["status"] == "resolved"
    history = restarted.list_assessments(target_ref="target-1")
    assert [row["revision_index"] for row in history] == [1, 2, 3]

    # Concurrent mixed-order writes serialize cleanly and keep highest revision_index=5 head.
    def write_rev(idx: int) -> None:
        rev_name = f"rev-concurrent-{10 - idx}"
        f_doc = {
            "finding_id": "finding-concurrent",
            "target_ref": "target-conc",
            "revision": rev_name,
            "status": "resolved" if idx == 5 else "reopened",
            "verified_live_finding": False,
        }
        CandidateVerificationStore(db_path).record_assessment(
            assessment_key=f"conc-{idx}",
            run_id=f"run-conc-{idx}",
            target_ref="target-conc",
            plan_id="plan-conc",
            revision=rev_name,
            revision_index=idx,
            evidence_ref=f"ev-conc-{idx}",
            record_digest=f"{idx}" * 64,
            outcome_body={"status": f_doc["status"], "finding": f_doc},
            finding=f_doc,
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(write_rev, [4, 1, 5, 2, 3]))
    conc_head = restarted.get_finding_head("finding-concurrent")
    assert conc_head is not None
    assert conc_head["revision_index"] == 5
    assert conc_head["finding"]["status"] == "resolved"
