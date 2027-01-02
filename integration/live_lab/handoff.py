"""Local case references and per-observation reviewer decisions for the synthetic lab.

Keep one ticket per stable finding. The evidence ledger remains authoritative.
One decision governs the finding and its draft, never the verdict, run or release gates.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Literal
from uuid import uuid4

from fastapi import Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .common import TARGET, timestamp
from .run_review import (
    LINKED_PARTS,
    RULE_FIELDS,
    audit_summary,
    combined_verdict,
    consistent_rules,
    proof_complete,
)


class TicketAction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    run_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    action: Literal["draft", "approve", "reject"]


def _snapshot(db, finding_id, finding, operator):
    ticket = db.execute(
        "SELECT ticket_id, created_at FROM lab_tickets WHERE finding_id=?",
        (finding_id,),
    ).fetchone()
    decisions = []
    if ticket:
        decisions = [
            {
                "run_id": run_id,
                "decision": action,
                "reviewed_at": at,
                "reviewer_role": "lab operator",
            }
            for run_id, action, at in db.execute(
                "SELECT run_id, decision, reviewed_at FROM lab_ticket_reviews "
                "WHERE ticket_id=? ORDER BY rowid DESC LIMIT 30",
                (ticket[0],),
            )
        ]
    run_id = finding["run_id"]
    current = next((d for d in decisions if d["run_id"] == run_id), None)
    needs_review = finding.get("severity") in ("high", "critical")
    status = "awaiting_review" if needs_review else "draft"
    if current:
        status = current["decision"]
    return {
        "finding_id": finding_id,
        "run_id": run_id,
        "ticket_id": ticket[0] if ticket else None,
        "created_at": ticket[1] if ticket else None,
        "status": status if ticket else "not_created",
        "decisions": decisions,
        "can_review": operator,
        "reviewable": needs_review
        and _trusted(db, finding)
        and _coherent(finding, current),
    }


def _bound_receipts(detail, finding):
    """Recheck the retained snapshot on each review. No new requests to Warden."""
    audit = audit_summary(detail.get("warden_audit"))
    reconciliation = detail["receipt_reconciliation"]
    receipts = detail["receipts"]
    measured = detail["metrics"]["request_count"]
    cap = detail["warden_policy"]["max_requests_per_run"]
    checks = detail["tests"]
    discovery = detail["discovery_evidence_refs"]
    if not (
        audit["integrity"] == "valid"
        and audit["completeness"] == "verified"
        and audit["checked_at"]
        and type(measured) is int
        and type(cap) is int
        and 0 < measured <= cap
        and audit["record_count"] is not None
        and audit["record_count"] >= 2 * measured
        and isinstance(receipts, list)
        and len(receipts) == measured
        and reconciliation["matched"] is True
        and all(
            type(reconciliation[k]) is int and reconciliation[k] == measured
            for k in ("expected", "received", "attempts", "results")
        )
        and isinstance(discovery, list)
        and discovery
        and isinstance(checks, list)
        and type(detail["planned_checks"]) is int
        and len(checks) == detail["planned_checks"]
        and len(discovery) + len(checks) == measured
    ):
        return False
    start = datetime.fromisoformat(detail["timestamps"]["T0"])
    checked = datetime.fromisoformat(audit["checked_at"])
    end = datetime.fromisoformat(detail["timestamps"]["completed_at"])
    # Warden truncates its timestamps to milliseconds.
    start_ms = int(start.timestamp() * 1000)
    checked_ms = round(checked.timestamp() * 1_000_000) // 1000
    if (
        start.tzinfo is None
        or end.tzinfo is None
        or checked > end
        or checked_ms < start_ms
    ):
        return False
    run_id = finding["run_id"]
    by_id = {}
    for row in receipts:
        rid = row["receipt_id"]
        if not (
            isinstance(rid, str)
            and rid.strip()
            and rid not in by_id
            and row["run_id"] == run_id
            and row["target_ref"] == TARGET
            and row["state"] == row["outcome"] == "completed"
            and row["replay_blocked"] is False
            and type(row["started_ms"]) is int
            and type(row["ended_ms"]) is int
            and start_ms <= row["started_ms"] <= row["ended_ms"] <= checked_ms
        ):
            return False
        by_id[rid] = row["plan_id"]
    verified = detail["verification"]
    refs = [check["evidence_ref"] for check in checks]
    if not (
        all(isinstance(ref, str) and ref.strip() for ref in discovery + refs)
        and len(set(discovery + refs)) == measured
        and isinstance(verified["evidence_refs"], list)
        and sorted(verified["evidence_refs"]) == sorted(refs)
        and set(finding["evidence_refs"]) <= set(refs)
        and isinstance(verified["receipt_ids"], dict)
        and len(verified["receipt_ids"]) == len(checks)
    ):
        return False
    for check in checks:
        name = check["name"]
        rid = verified["receipt_ids"][name]
        if by_id.pop(rid) != check["plan_id"] or check["plan_id"] != f"{run_id}-{name}":
            return False
    return all(plan == f"obs-{run_id}-cap.observe_dynamic" for plan in by_id.values())


def _trusted(db, finding) -> bool:
    row = db.execute(
        "SELECT status, detail, revision FROM runs WHERE run_id=?", (finding["run_id"],)
    ).fetchone()
    if not row or row[0] != "completed":
        return False
    try:
        detail = json.loads(row[1])
    except (TypeError, ValueError, RecursionError):
        return False
    if not isinstance(detail, dict):
        return False
    cases = detail.get("findings")
    if (
        finding.get("status") != "open"
        or finding.get("latest_run_id", finding["run_id"]) != finding["run_id"]
    ):
        return False
    if not (
        isinstance(finding.get("severity"), str)
        and finding.get("severity") in ("critical", "high", "medium", "low")
        and finding.get("accepted", True) is True
        and finding.get("review_required", False) is False
        and finding.get("evidence_complete", True) is True
        and finding.get("audit_integrity", "valid") == "valid"
    ):
        return False
    rules = detail.get("rules")
    if not isinstance(cases, list) or not isinstance(rules, list):
        return False
    if not (
        len(rules) == len(RULE_FIELDS)
        and isinstance(detail.get("verification"), dict)
        and all(
            isinstance(row, dict)
            and isinstance(row.get("category"), str)
            and row["category"] in RULE_FIELDS
            and row.get("outcome") in ("secure", "violation")
            and row["outcome"]
            == detail["verification"].get(RULE_FIELDS[row["category"]])
            for row in rules
        )
        and {r["category"] for r in rules} == set(RULE_FIELDS)
        and combined_verdict(detail) == "violation"
    ):
        return False
    linked = any(key in detail for key in LINKED_PARTS) or "booking_views" in detail
    # Earlier accepted drafts predate the full status projection. Keep their
    # original receipt checks, never fall back after a modern proof fails.
    modern = (
        linked
        or "observations" in detail
        or "statuses" in detail["verification"]
        or "discovery_audit_refs" in detail
    )
    if modern and not (consistent_rules(detail) and proof_complete(detail)):
        return False
    all_rules = list(rules)
    if linked:
        for key in LINKED_PARTS:
            all_rules.extend(detail[key]["rules"])
    matching = [
        item for item in all_rules if item.get("finding_id") == finding["finding_id"]
    ]
    # A legacy finding without acceptance proof remains readable, not deliverable.
    if not (
        detail.get("accepted") is True
        and detail.get("state") == "completed"
        and detail.get("overall_verdict") == "violation"
        and detail.get("target_ref") == TARGET
        and detail.get("revision") == row[2] == finding.get("revision")
        and detail.get("execution_complete") is True
        and detail.get("review_required") is False
        and detail.get("evidence_complete") is True
        and detail.get("audit_integrity") == "valid"
        and detail.get("run_id") == finding["run_id"]
        and isinstance(finding.get("evidence_refs"), list)
        and bool(finding.get("evidence_refs"))
        and len(matching) == 1
        and matching[0].get("outcome") == "violation"
        and matching[0].get("severity") == finding.get("severity")
        and matching[0].get("evidence_run_id") == finding.get("evidence_run_id")
        and sum(
            isinstance(case, dict) and case.get("finding_id") == finding["finding_id"]
            for case in cases
        )
        == 1
        and any(
            isinstance(case, dict)
            and case.get("finding_id") == finding["finding_id"]
            and case.get("status") == "open"
            and case.get("severity") == finding["severity"]
            and case.get("evidence_run_id") == finding.get("evidence_run_id")
            and case.get("run_id") == finding["run_id"]
            and case.get("revision") == finding["revision"]
            and case.get("evidence_refs") == finding["evidence_refs"]
            for case in cases
        )
    ):
        return False
    try:
        if finding.get("evidence_run_id"):
            return matching[0].get("evidence_refs") == finding["evidence_refs"]
        return _bound_receipts(detail, finding)
    except (KeyError, TypeError, ValueError, OverflowError, OSError, AttributeError):
        return False


def _finding(db, finding_id):
    row = db.execute(
        "SELECT evidence FROM findings WHERE finding_id=?", (finding_id,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "No recorded finding")
    try:
        finding = json.loads(row[0])
    except (TypeError, ValueError, RecursionError):
        finding = None
    if (
        not isinstance(finding, dict)
        or finding.get("finding_id") != finding_id
        or not isinstance(finding.get("run_id"), str)
        or not finding["run_id"]
    ):
        raise HTTPException(409, "Finding record is inconsistent")
    return finding


def _coherent(finding, current):
    """Existing contradictory journals stay readable but cannot authorize delivery."""
    review = finding.get("review")
    if "review" not in finding:
        # A legacy ticket-only approval cannot be upgraded to a finding confirmation.
        return current is None
    if not isinstance(review, dict) or not isinstance(review.get("history"), list):
        return False
    history = review["history"]
    if not all(isinstance(row, dict) for row in history):
        return False
    latest = [row for row in history if row.get("run_id") == finding["run_id"]]
    if not current:
        return not latest and review.get("status") == "waiting"
    action = "confirm" if current["decision"] == "approved" else "dismiss"
    return (
        review.get("status") == {"confirm": "confirmed", "dismiss": "dismissed"}[action]
        and len(latest) == 1
        and latest[-1] is history[-1]
        and latest[-1].get("decision") == action
        and latest[-1].get("at") == current["reviewed_at"]
    )


def current_cases(db, cases):
    """Bind exports to the same snapshot that checked the evidence and journal."""
    for finding in cases:
        ticket = db.execute(
            "SELECT t.ticket_id, r.decision, r.reviewed_at FROM lab_tickets t "
            "LEFT JOIN lab_ticket_reviews r ON t.ticket_id=r.ticket_id AND r.run_id=? "
            "WHERE t.finding_id=?",
            (finding["run_id"], finding["finding_id"]),
        ).fetchone()
        current = None
        if ticket:
            finding["ticket_id"] = ticket[0]
            if ticket[1]:
                current = {"decision": ticket[1], "reviewed_at": ticket[2]}
        eligible = _trusted(db, finding)
        if finding.get("status") == "open":
            finding["accepted"] = eligible
        finding["reviewable"] = (
            eligible
            and finding.get("severity") in ("critical", "high")
            and _coherent(finding, current)
        )
    return cases


def _draft(db, finding_id):
    db.execute(
        "INSERT INTO lab_tickets(finding_id,ticket_id,created_at) "
        "VALUES (?,?,?) ON CONFLICT(finding_id) DO NOTHING",
        (finding_id, "KT-" + uuid4().hex, timestamp()),
    )


def decide_finding(db, finding_id, run_id, decision, note="", *, via_ticket=False):
    """Both API contracts share one immediate transaction and immutable decision."""
    finding = _finding(db, finding_id)
    if finding["run_id"] != run_id:
        raise HTTPException(409, "newer evidence exists; review it first")
    if finding.get("status") != "open" or finding.get("severity") not in (
        "high",
        "critical",
    ):
        raise HTTPException(409, "No eligible open finding")
    if not via_ticket:
        _draft(db, finding_id)
    snapshot = _snapshot(db, finding_id, finding, True)
    if not snapshot["ticket_id"] or not snapshot["reviewable"]:
        raise HTTPException(409, "No eligible verified draft")
    action = "approved" if decision == "confirm" else "rejected"
    if via_ticket and snapshot["status"] == action:
        return finding
    if snapshot["status"] != "awaiting_review":
        raise HTTPException(409, "Decision already recorded")
    if decision == "dismiss" and not note and (not via_ticket or "review" in finding):
        raise HTTPException(422, "Use the finding decision with a dismissal reason")
    at = timestamp()
    review = finding.setdefault("review", {"history": []})
    review["history"].append(
        {"decision": decision, "note": note, "at": at, "run_id": run_id}
    )
    review["status"] = {"confirm": "confirmed", "dismiss": "dismissed"}[decision]
    db.execute(
        "INSERT INTO lab_ticket_reviews VALUES(?,?,?,?)",
        (snapshot["ticket_id"], run_id, action, at),
    )
    db.execute(
        "UPDATE findings SET evidence=? WHERE finding_id=?",
        (json.dumps(finding), finding_id),
    )
    return finding


def initialize_tickets(db):
    """Upgrade any older private database even when reopening it without a router."""
    db.executescript("""
        CREATE TABLE IF NOT EXISTS lab_tickets (
            finding_id TEXT PRIMARY KEY, ticket_id TEXT UNIQUE NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS lab_ticket_reviews (
            ticket_id TEXT NOT NULL, run_id TEXT NOT NULL,
            decision TEXT NOT NULL CHECK (decision IN ('approved','rejected')),
            reviewed_at TEXT NOT NULL, PRIMARY KEY (ticket_id, run_id)
        );
    """)


def install_tickets(app, connection, require_reader, require_operator):
    @app.get("/tickets/{finding_id}")
    def read_ticket(finding_id: str, authorization: str = Header(default="")):
        require_reader(authorization)
        try:
            require_operator(authorization)
            operator = True
        except HTTPException:
            operator = False
        with connection() as db:
            db.execute("BEGIN")
            finding = _finding(db, finding_id)
            return _snapshot(db, finding_id, finding, operator)

    @app.post("/tickets/{finding_id}")
    def update_ticket(
        finding_id: str, command: TicketAction, authorization: str = Header(default="")
    ):
        require_operator(authorization)
        with connection() as db:
            db.execute("BEGIN IMMEDIATE")
            finding = _finding(db, finding_id)
            if finding["run_id"] != command.run_id:
                raise HTTPException(
                    409, "The observation changed. Reload before review."
                )
            if command.action == "draft":
                snapshot = _snapshot(db, finding_id, finding, True)
                if (
                    not snapshot["ticket_id"]
                    and finding.get("review")
                    and not _coherent(finding, None)
                    and finding.get("severity") in ("critical", "high")
                ):
                    raise HTTPException(
                        409, "Historical review requires reconciliation"
                    )
                _draft(db, finding_id)
            else:
                finding = decide_finding(
                    db,
                    finding_id,
                    command.run_id,
                    "confirm" if command.action == "approve" else "dismiss",
                    via_ticket=True,
                )
            return _snapshot(db, finding_id, finding, True)
