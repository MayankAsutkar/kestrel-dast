import json
import sqlite3

import pytest
from policy_support import review_for
from test_verification import input_for

from verification.contracts import PlanInput, RetestResult, now_utc
from verification.core import Verdict
from verification.planning import plan
from verification.triage import (
    RevisionConflict,
    candidate,
    current_head,
    fingerprint,
    install_schema,
    record_retest,
    record_verification,
)

VIOLATION = Verdict("violation", "fixture_ownership_violation", "corroborated")
SECURE = Verdict("secure", "fixture_expected_behavior", "corroborated")


def binding(revision="r1", *, position=None, target="synthetic-a", **resource_fields):
    body = input_for(target=target).model_dump()
    body["target_profile"]["revision"] = body["graph_snapshot"]["revision"] = revision
    body["graph_snapshot"]["snapshot_ref"] = "snapshot-" + revision
    body["run_id"] = "run-" + revision
    inp = PlanInput.model_validate(body)
    review = review_for(inp)
    resource = review.resources[0].model_copy(update=resource_fields)
    review = review_for(
        inp, resources=[resource], revision_index=position or review.revision_index
    )
    return plan(inp, review)[1][0]


@pytest.fixture
def db(tmp_path):
    with sqlite3.connect(tmp_path / "test.db") as conn:
        install_schema(conn)
        yield conn


def result(original, b, outcome):
    return RetestResult(
        retest_id="retest-" + b.revision,
        finding_id=original.finding_id,
        revision=b.revision,
        plan_id=b.plan.plan_id,
        outcome=outcome,
        evidence_refs=["current-" + b.revision],
        evaluated_at=now_utc(),
        reason_code="fixture-result",
    )


@pytest.mark.parametrize(
    "impact,severity,status",
    [
        ("ordinary", "medium", "candidate"),
        ("sensitive", "high", "review_required"),
        ("unknown", "unknown", "candidate"),
    ],
)
def test_fixture_severity_and_review_gate(impact, severity, status):
    b = binding(impact=impact)
    f = candidate(b, ["fixture-e"])
    assert (f.severity, f.status, f.confidence, f.owner_ref) == (
        severity,
        status,
        None,
        None,
    )
    assert f.business_impact and f.suggested_fix
    assert candidate(binding(owner_ref="fixture-team"), []).owner_ref == "fixture-team"


def test_fingerprint_uses_reviewed_scope_root_cause_and_target():
    a = binding()
    assert fingerprint(a) == fingerprint(binding("r2"))
    assert (
        len(
            {
                fingerprint(a),
                fingerprint(binding(scope_ref="other")),
                fingerprint(binding(root_cause_ref="other")),
                fingerprint(binding(target="other")),
            }
        )
        == 4
    )


def test_same_revision_dedup_and_decision_idempotency(db):
    b = binding()
    first = record_verification(db, b, ["a"], VIOLATION)
    assert record_verification(db, b, ["a"], VIOLATION) == first
    second = record_verification(db, b, ["b", "a"], VIOLATION)
    assert first.finding_id == second.finding_id
    assert second.evidence_refs == ["a", "b"]
    assert record_verification(db, b, ["a", "b"], VIOLATION) == second
    assert current_head(db, first.finding_id).finding == second
    decisions = [
        json.loads(row[0]) for row in db.execute("SELECT body FROM triage_decisions")
    ]
    assert len(decisions) == 2
    assert all(
        d["grade"] == "corroborated"
        and d["review_digest"] == b.review_digest
        and d["plan_digest"] == b.plan_digest
        and d["source"] == "test_fixture"
        for d in decisions
    )


def test_stale_arrival_retained_without_moving_head_and_revision_conflicts(db):
    first, second = binding(), binding("r2")
    record_verification(db, first, ["a"], VIOLATION)
    current = record_verification(db, second, ["b"], VIOLATION)
    historical = record_verification(db, first, ["c"], VIOLATION)
    assert historical.evidence_refs == ["a", "c"]
    assert current_head(db, current.finding_id).finding == current
    assert current_head(db, current.finding_id).plan_id == second.plan.plan_id
    with pytest.raises(RevisionConflict):
        record_verification(db, binding("r3", position=2), ["d"], VIOLATION)
    with pytest.raises(RevisionConflict):
        record_verification(db, binding("r2", position=3), ["d"], VIOLATION)


@pytest.mark.parametrize("outcome", ["blocked", "inconclusive"])
def test_uncertain_retests_preserve_head_and_evidence_links(db, outcome):
    b1, b2 = binding(), binding("r2")
    f = record_verification(db, b1, ["old"], VIOLATION)
    r = result(f, b2, outcome)
    assert record_retest(db, b2, f, r) == f
    assert current_head(db, f.finding_id).revision_index == 1
    evt = json.loads(
        db.execute("SELECT body FROM triage_decisions WHERE revision='r2'").fetchone()[
            0
        ]
    )
    assert evt["original"]["evidence_refs"] == ["old"]
    assert evt["evidence_refs"] == ["current-r2"]


@pytest.mark.parametrize(
    "impact,status", [("sensitive", "review_required"), ("ordinary", "reopened")]
)
def test_resolved_requires_newer_corroborated_proof_to_reopen(db, impact, status):
    first, second, third = [binding(r, impact=impact) for r in ["r1", "r2", "r3"]]
    f = record_verification(db, first, ["old"], VIOLATION)
    fixed = result(f, second, "fixed")
    with pytest.raises(ValueError):
        record_retest(db, second, f, fixed, verdict=VIOLATION)
    resolved = record_retest(db, second, f, fixed, verdict=SECURE)
    assert resolved.status == "resolved"
    assert record_retest(db, second, f, fixed, verdict=SECURE) == resolved
    with pytest.raises(RevisionConflict):
        record_verification(db, second, ["late"], VIOLATION)
    with pytest.raises(RevisionConflict):
        record_retest(
            db, third, f, result(f, third, "still_present"), verdict=VIOLATION
        )
    reopened = record_retest(
        db, third, resolved, result(resolved, third, "still_present"), verdict=VIOLATION
    )
    assert reopened.status == status
    assert current_head(db, f.finding_id).plan_id == third.plan.plan_id


def test_inconclusive_decision_never_creates_finding(db):
    b = binding()
    assert (
        record_verification(
            db, b, ["attempt"], Verdict("inconclusive", "failed_control")
        )
        is None
    )
    assert current_head(db, fingerprint(b)) is None
    assert db.execute("SELECT count(*) FROM triage_decisions").fetchone()[0] == 1
