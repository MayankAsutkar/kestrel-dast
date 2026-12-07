"""Fixture-only finding projections and append-only decisions in the caller's transaction."""

import json
import re
import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .contracts import Finding, RetestResult, now_utc
from .planning import Binding, digest

if TYPE_CHECKING:
    from .core import Verdict


class RevisionConflict(ValueError):
    """A different lineage already occupies this revision or supplied predecessor."""


@dataclass(frozen=True)
class Head:
    finding: Finding
    plan_id: str
    revision_index: int


def install_schema(db: sqlite3.Connection):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS triage_revision_ids (
            target TEXT NOT NULL, revision TEXT NOT NULL, position INTEGER NOT NULL,
            PRIMARY KEY(target,revision), UNIQUE(target,position));
        CREATE TABLE IF NOT EXISTS finding_versions (
            finding_id TEXT NOT NULL, position INTEGER NOT NULL, plan_id TEXT NOT NULL,
            body TEXT NOT NULL, PRIMARY KEY(finding_id,position));
        CREATE TABLE IF NOT EXISTS triage_decisions (
            decision_id TEXT PRIMARY KEY, finding_id TEXT NOT NULL, revision TEXT NOT NULL,
            body TEXT NOT NULL, finding_body TEXT);
        CREATE INDEX IF NOT EXISTS decisions_by_finding ON triage_decisions(finding_id,revision);
    """)


def fingerprint(binding: Binding) -> str:
    return digest(
        [
            binding.plan.target_ref,
            binding.plan.invariant_ref,
            binding.resource.scope_ref,
            binding.resource.root_cause_ref,
        ]
    )


# Ordinal fixture methodology. No probabilities, CVSS vectors or financial estimates.
METHODOLOGY = "fixture-ownership-impact-v1"
KBIS_METHODOLOGY = "kbis-synthetic-ordinal-v1"
CLASSIFICATION = {
    "ordinary": ("medium", "The reviewed fixture models private record access."),
    "sensitive": (
        "high",
        "The reviewed fixture models access to a sensitive private record. Independent severity review is required.",
    ),
    "unknown": ("unknown", "The reviewed fixture has no impact classification."),
}
_IMPACT_WEIGHTS = {"sensitive": 0.9, "ordinary": 0.6, "unknown": 0.0}
_SECRET_PATTERNS = (
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{4,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b"),
    re.compile(
        r"(?i)\b(api[_-]?key|token|secret|password|authorization)\s*[:=]\s*['\"]?([^\s'\",;]+)"
    ),
)


def redact_bounded(value: str, *, limit: int = 500) -> str:
    """Redact credential/token patterns and strip control newlines within fixed length."""
    cleaned = " ".join(value.replace("\r", " ").replace("\n", " ").split())
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub(
            lambda m: f"{m.group(1)}=[REDACTED]" if m.lastindex else "[REDACTED]",
            cleaned,
        )
    if len(cleaned) > limit:
        return cleaned[: limit - 3] + "..."
    return cleaned


def synthetic_kbis(
    impact: str,
    *,
    exposure_factor: float = 0.5,
    business_factor: float = 1.0,
) -> dict[str, object]:
    """Master Plan V3 §8.3 formula: min(10 * I * (0.5 + 0.5 * E) * B, 10) rounded to 1 decimal."""
    weight = _IMPACT_WEIGHTS.get(impact, 0.0)
    clamped_e = min(max(float(exposure_factor), 0.0), 1.0)
    clamped_b = min(max(float(business_factor), 0.0), 1.0)
    score = round(min(10.0 * weight * (0.5 + 0.5 * clamped_e) * clamped_b, 10.0), 1)
    return {
        "methodology": KBIS_METHODOLOGY,
        "supplemental_score": score,
        "inputs": {
            "impact_weight": weight,
            "exposure_factor": clamped_e,
            "business_factor": clamped_b,
        },
        "disclaimer": (
            "Supplemental synthetic ordinal score only; not a CVSS score and not real financial loss."
        ),
    }


def explain_decision(
    binding,
    refs: list[str],
    outcome: str,
    reason: str,
    grade: str | None,
    *,
    impact: str | None = None,
    relationship: str | None = None,
    provenance_source_count: int | None = None,
    audit_ref_count: int | None = None,
    distinct_readback: bool | None = None,
) -> dict[str, object]:
    """Structured proof-carrying explanation stored in append-only triage decision logs."""
    resolved_impact = impact or getattr(binding.resource, "impact", "unknown")
    resolved_rel = relationship or getattr(binding.resource, "relationship", None)
    safe_reason = redact_bounded(reason, limit=200)
    unique_refs = sorted(set(refs))
    exceptions = (
        ["shared_booking", "delegated_access"]
        if binding.plan.invariant_ref == "ownership-v1"
        else ["approved_policy_adjustments"]
    )
    uncertainty = (
        "Confirmed-grade synthetic fixture check only; live target validation and human review remain pending."
        if grade == "corroborated"
        else f"Evidence incomplete or inconclusive ({safe_reason}); no finding escalation permitted."
    )
    controls: dict[str, object] = {
        "outcome": outcome,
        "reason_code": safe_reason,
        "evidence_grade": grade,
        "evidence_refs": unique_refs,
        "evidence_count": len(unique_refs),
    }
    if provenance_source_count is not None:
        controls["provenance_source_count"] = provenance_source_count
    if audit_ref_count is not None:
        controls["audit_ref_count"] = audit_ref_count
    if distinct_readback is not None:
        controls["distinct_readback"] = distinct_readback
    return {
        "rule_evaluated": {
            "invariant_ref": binding.plan.invariant_ref,
            "policy_ref": binding.plan.policy_ref,
            "policy_revision": binding.policy_revision,
            "oracle_ref": binding.plan.oracle_ref,
            "schema_ref": binding.plan.evidence_requirements_ref,
        },
        "why_relevant": {
            "target_ref": binding.plan.target_ref,
            "resource_ref": binding.resource_ref,
            "actor_ref": binding.identity_ref,
            "snapshot_ref": binding.plan.snapshot_ref,
            "revision": binding.revision,
        },
        "controls_and_corroboration": controls,
        "exceptions_considered": exceptions,
        "reviewed_relationship": resolved_rel,
        "uncertainty": redact_bounded(uncertainty, limit=500),
        "supplemental_kbis": synthetic_kbis(resolved_impact),
    }


def candidate(
    binding,
    refs: list[str],
    *,
    title: str = "Synthetic ownership policy violation",
    suggested_fix: str = "Review the server-side ownership check and its permitted sharing rules.",
) -> Finding:
    ident = fingerprint(binding)
    severity, rationale = CLASSIFICATION[binding.resource.impact]
    return Finding(
        finding_id=ident,
        fingerprint=ident,
        target_ref=binding.plan.target_ref,
        revision=binding.revision,
        invariant_ref=binding.plan.invariant_ref,
        title=title,
        status="review_required" if severity == "high" else "candidate",
        severity=severity,
        confidence=None,
        owner_ref=binding.resource.owner_ref,
        business_impact=rationale,
        suggested_fix=suggested_fix,
        updated_at=now_utc(),
        evidence_refs=sorted(set(refs)),
    )


def current_head(db, finding_id: str) -> Head | None:
    row = db.execute(
        """SELECT body,plan_id,position FROM finding_versions WHERE finding_id=?
                        ORDER BY position DESC LIMIT 1""",
        (finding_id,),
    ).fetchone()
    return Head(Finding.model_validate_json(row[0]), row[1], row[2]) if row else None


def _check_revision(db, b):
    matches = db.execute(
        """SELECT revision,position FROM triage_revision_ids
        WHERE target=? AND (revision=? OR position=?)""",
        (b.plan.target_ref, b.revision, b.revision_index),
    ).fetchall()
    if matches and matches != [(b.revision, b.revision_index)]:
        raise RevisionConflict("inconsistent reviewed revision order")
    if not matches:
        db.execute(
            "INSERT INTO triage_revision_ids VALUES (?,?,?)",
            (b.plan.target_ref, b.revision, b.revision_index),
        )


def _decision(binding, operation, refs, outcome, reason, grade):
    return {
        "operation": operation,
        "source": "test_fixture",
        "run_id": binding.run_id,
        "target_ref": binding.plan.target_ref,
        "identity_ref": binding.identity_ref,
        "snapshot_ref": binding.plan.snapshot_ref,
        "revision": binding.revision,
        "revision_index": binding.revision_index,
        "plan_id": binding.plan.plan_id,
        "plan_digest": binding.plan_digest,
        "review_digest": binding.review_digest,
        "policy_revision": binding.policy_revision,
        "oracle_ref": binding.plan.oracle_ref,
        "schema_ref": binding.plan.evidence_requirements_ref,
        "evidence_refs": sorted(set(refs)),
        "outcome": outcome,
        "reason_code": reason,
        "grade": grade,
        "methodology": METHODOLOGY,
        "impact": binding.resource.impact,
        "proof_explanation": explain_decision(
            binding, refs, outcome, reason, grade, impact=binding.resource.impact
        ),
    }


def _previous_decision(db, key):
    return db.execute(
        "SELECT finding_body FROM triage_decisions WHERE decision_id=?", (key,)
    ).fetchone()


def _append(db, key, finding_id, event, finding):
    db.execute(
        "INSERT INTO triage_decisions VALUES (?,?,?,?,?)",
        (
            key,
            finding_id,
            event["revision"],
            json.dumps({**event, "recorded_at": now_utc()}),
            finding.model_dump_json() if finding else None,
        ),
    )


def _save_version(db, b, finding):
    db.execute(
        """INSERT INTO finding_versions VALUES (?,?,?,?)
                  ON CONFLICT(finding_id,position) DO UPDATE
                  SET plan_id=excluded.plan_id,body=excluded.body""",
        (
            finding.finding_id,
            b.revision_index,
            b.plan.plan_id,
            finding.model_dump_json(),
        ),
    )


def record_verification(
    db,
    binding,
    evidence_refs: list[str],
    verdict: "Verdict",
    *,
    title: str = "Synthetic ownership policy violation",
    suggested_fix: str = "Review the server-side ownership check and its permitted sharing rules.",
) -> Finding | None:
    """All evaluated decisions are logged. Only corroborated violations create candidates."""
    ident = fingerprint(binding)
    event = _decision(
        binding, "verify", evidence_refs, verdict.outcome, verdict.reason, verdict.grade
    )
    key = digest(event)
    duplicate = _previous_decision(db, key)
    if duplicate:
        return Finding.model_validate_json(duplicate[0]) if duplicate[0] else None
    _check_revision(db, binding)
    finding = None
    if verdict.outcome == "violation":
        if verdict.grade != "corroborated" or not evidence_refs:
            raise ValueError("violation requires corroborated evidence")
        head = current_head(db, ident)
        row = db.execute(
            "SELECT body FROM finding_versions WHERE finding_id=? AND position=?",
            (ident, binding.revision_index),
        ).fetchone()
        prior = Finding.model_validate_json(row[0]) if row else None
        if prior and prior.status == "resolved":
            raise RevisionConflict(
                "a resolved revision requires a newer proof to reopen"
            )
        finding = candidate(
            binding, evidence_refs, title=title, suggested_fix=suggested_fix
        )
        if prior:
            if prior.severity != finding.severity:
                raise RevisionConflict(
                    "conflicting impact classification for the same revision"
                )
            refs = sorted(set(prior.evidence_refs) | set(evidence_refs))
            finding = finding.model_copy(
                update={"evidence_refs": refs, "status": prior.status}
            )
        elif (
            head
            and head.revision_index < binding.revision_index
            and head.finding.status == "resolved"
            and finding.status != "review_required"
        ):
            finding = finding.model_copy(update={"status": "reopened"})
        _save_version(db, binding, finding)
    _append(db, key, ident, event, finding)
    return finding


def record_retest(
    db,
    binding: Binding,
    original: Finding,
    result: RetestResult,
    verdict: "Verdict | None" = None,
) -> Finding:
    """The API validates the fresh retest grant and evidence. Recheck lineage on write."""
    ident = fingerprint(binding)
    if (ident, result.finding_id, result.plan_id, result.revision) != (
        original.finding_id,
        original.finding_id,
        binding.plan.plan_id,
        binding.revision,
    ):
        raise RevisionConflict("retest scope differs from the original finding")
    event = _decision(
        binding,
        "retest",
        result.evidence_refs,
        result.outcome,
        result.reason_code,
        verdict.grade if verdict else None,
    )
    event["original"] = original.model_dump()
    event["retest_id"] = result.retest_id
    key = digest(event)
    duplicate = _previous_decision(db, key)
    if duplicate:
        return Finding.model_validate_json(duplicate[0])
    head = current_head(db, ident)
    if not head or head.finding != original:
        raise RevisionConflict("retest predecessor changed")
    _check_revision(db, binding)
    current = original
    event["original_plan_id"] = head.plan_id
    expected = {"fixed": "secure", "still_present": "violation"}.get(result.outcome)
    if expected:
        if binding.revision_index <= head.revision_index:
            raise RevisionConflict("retest requires a newer reviewed revision")
        if (
            not verdict
            or verdict.outcome != expected
            or verdict.grade != "corroborated"
            or not result.evidence_refs
        ):
            raise ValueError("decisive retest requires matching corroborated proof")
        current = candidate(binding, result.evidence_refs)
        status = current.status
        if result.outcome == "fixed":
            status = "resolved"
        elif original.status == "resolved" and status != "review_required":
            status = "reopened"
        current = current.model_copy(
            update={"status": status, "updated_at": result.evaluated_at}
        )
        _save_version(db, binding, current)
    _append(db, key, ident, event, current)
    return current
