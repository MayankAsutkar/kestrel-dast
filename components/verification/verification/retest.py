"""Issue and assess revision-bound retests in the caller's SQLite transaction."""

from datetime import UTC, datetime

from . import triage
from .contracts import Finding, PlanInput, RetestResult, VerifyInput, now_utc, parse_utc
from .planning import digest, plan, unsupported


class RetestConflict(ValueError):
    """The submitted record does not match its durable predecessor or issued retest."""


class RetestScopeDenied(PermissionError):
    """The credential does not cover both runs in this retest."""


def require_run(allowed_runs, run_id):
    if allowed_runs is not None and run_id not in allowed_runs:
        raise RetestScopeDenied()


def install_schema(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS retest_plans (
            plan_id TEXT PRIMARY KEY, finding_id TEXT NOT NULL, original_plan_id TEXT NOT NULL,
            original_finding TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS retest_results (
            plan_id TEXT PRIMARY KEY REFERENCES retest_plans(plan_id),
            input_digest TEXT NOT NULL, body TEXT NOT NULL);
    """)


def _original(db, finding):
    head = triage.current_head(db, finding.finding_id)
    if head is None or head.finding != finding:
        raise RetestConflict("Original finding is unknown or stale.")
    return head


def _same_property(old, current):
    return (
        triage.fingerprint(old) == triage.fingerprint(current)
        and old.plan.invariant_ref == current.plan.invariant_ref
        and old.plan.policy_ref == current.plan.policy_ref
        and old.policy_revision == current.policy_revision
        and old.plan.capability_ref == current.plan.capability_ref
        and old.plan.oracle_ref == current.plan.oracle_ref
        and old.plan.evidence_requirements_ref == current.plan.evidence_requirements_ref
        and old.resource_ref == current.resource_ref
        and old.plan.fixture_ref == current.plan.fixture_ref
        and old.identity_ref == current.identity_ref
        and old.resource.relationship == current.resource.relationship
    )


def plan_retest(repo, db, payload, *, allowed_runs=None):
    finding = payload.finding
    head = _original(db, finding)
    old = repo.binding(db, head.plan_id)
    if old is None or triage.fingerprint(old) != finding.finding_id:
        raise RetestConflict("Original reviewed binding is unavailable.")
    require_run(allowed_runs, old.run_id)
    graph = payload.graph_snapshot
    if graph.target_ref != finding.target_ref:
        return unsupported("retest_scope_mismatch")[0]
    if (
        graph.revision == finding.revision
        or graph.snapshot_ref == old.plan.snapshot_ref
        or parse_utc(graph.created_at) <= parse_utc(old.snapshot_at)
    ):
        return unsupported("stale_revision")[0]
    now = datetime.now(UTC)
    reviews = [
        review
        for review in repo.retest_reviews(
            db, finding.finding_id, graph.target_ref, graph.revision, graph.snapshot_ref
        )
        if review.decision == "approved"
        and parse_utc(review.reviewed_at)
        <= now
        < min(parse_utc(review.expires_at), parse_utc(review.limits.deadline_at))
    ]
    if len(reviews) != 1:
        return unsupported("ambiguous_review" if reviews else "retest_review_required")[
            0
        ]
    review = reviews[0]
    require_run(allowed_runs, review.run_id)
    if (
        review.retest_finding_id != finding.finding_id
        or review.run_id == old.run_id
        or review.revision_index <= head.revision_index
        or parse_utc(review.reviewed_at) < parse_utc(finding.updated_at)
    ):
        return unsupported("stale_retest_review")[0]
    request = PlanInput(
        run_id=review.run_id,
        target_profile=payload.target_profile,
        graph_snapshot=graph,
        limits=payload.limits,
    )
    result, bindings = plan(request, review, now, eligible={old.resource_ref})
    if not bindings:
        return result
    current = bindings[0]
    if not _same_property(old, current):
        return unsupported("retest_scope_mismatch")[0]
    result = repo.store_plans(db, result, bindings, payload.limits)
    if result["plans"]:
        plan_id = current.plan.plan_id
        existing = db.execute(
            "SELECT original_plan_id, original_finding FROM retest_plans WHERE plan_id=?",
            (plan_id,),
        ).fetchone()
        if existing is None:
            db.execute(
                "INSERT INTO retest_plans VALUES (?,?,?,?)",
                (plan_id, finding.finding_id, head.plan_id, finding.model_dump_json()),
            )
        elif (
            existing[0] != head.plan_id
            or Finding.model_validate_json(existing[1]) != finding
        ):
            raise RetestConflict("Retest plan already binds a different original.")
    return result


def finish_retest(repo, db, payload, *, evidence_loader=None, allowed_runs=None):
    plan_id, original = payload.test_plan.plan_id, payload.finding
    issued = db.execute(
        "SELECT original_plan_id, original_finding FROM retest_plans WHERE plan_id=?",
        (plan_id,),
    ).fetchone()
    if issued is None or original != Finding.model_validate_json(issued[1]):
        raise RetestConflict("The issued retest and original finding must match.")
    binding = repo.binding(db, plan_id)
    if (
        binding is None
        or binding.plan != payload.test_plan
        or binding.revision != payload.revision
    ):
        raise RetestConflict(
            "The submitted plan and revision must match the issued retest."
        )

    if allowed_runs is not None:
        original_binding = repo.binding(db, issued[0])
        if original_binding is None:
            raise RetestConflict("Original reviewed binding is unavailable.")
        require_run(allowed_runs, original_binding.run_id)
        require_run(allowed_runs, binding.run_id)

    request_digest = digest(payload.model_dump())
    completed = db.execute(
        "SELECT input_digest,body FROM retest_results WHERE plan_id=?", (plan_id,)
    ).fetchone()
    active = repo.active_binding(db, plan_id)
    head = triage.current_head(db, original.finding_id)
    if completed:
        if request_digest != completed[0]:
            raise RetestConflict("A completed retest requires identical inputs.")
        result = RetestResult.model_validate_json(completed[1])
        if active is None and result.outcome != "blocked":
            raise RetestConflict("Retest authorization is no longer current.")
        expected_head = (
            plan_id if result.outcome in ("fixed", "still_present") else issued[0]
        )
        if (
            head is None
            or head.plan_id != expected_head
            or result.outcome in ("blocked", "inconclusive")
            and head.finding != original
        ):
            raise RetestConflict("Retest result has been superseded.")
        return result.model_dump()
    if head is None or head.finding != original or head.plan_id != issued[0]:
        raise RetestConflict("Original finding changed after retest planning.")

    verdict = None
    if active is None:
        outcome, reason = "blocked", "retest_authorization_unavailable"
    else:
        request = VerifyInput(
            run_id=binding.run_id,
            test_plan=binding.plan,
            evidence_refs=payload.evidence_refs,
            revision=binding.revision,
        )
        verdict = repo.assess(db, request, binding, evidence_loader=evidence_loader)
        if verdict.outcome == "secure" and verdict.grade == "corroborated":
            outcome, reason = "fixed", "fixed_for_this_test"
        elif verdict.outcome == "violation" and verdict.grade == "corroborated":
            outcome, reason = "still_present", verdict.reason
        else:
            outcome, reason = "inconclusive", verdict.reason
    result = RetestResult(
        retest_id=digest([plan_id, request_digest]),
        finding_id=original.finding_id,
        revision=binding.revision,
        plan_id=plan_id,
        outcome=outcome,
        evidence_refs=payload.evidence_refs,
        evaluated_at=now_utc(),
        reason_code=reason,
    )
    triage.record_retest(db, binding, original, result, verdict=verdict)
    db.execute(
        "INSERT INTO retest_results VALUES (?,?,?)",
        (plan_id, request_digest, result.model_dump_json()),
    )
    return result.model_dump()
