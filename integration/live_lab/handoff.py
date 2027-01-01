"""Local case references and per-observation reviewer decisions for the synthetic lab.

Keep one ticket per stable finding. The evidence ledger remains authoritative.
A decision affects only the draft, never the verdict, run, evidence or release gates.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Literal
from uuid import uuid4

from fastapi import Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .common import TARGET, timestamp
from .run_review import audit_summary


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
    needs_review = finding.get("severity") == "critical"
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
        "reviewable": needs_review and _trusted(db, finding),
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
    rules = detail.get("rules")
    if not isinstance(cases, list) or not isinstance(rules, list):
        return False
    matching = [
        item
        for item in rules
        if isinstance(item, dict) and item.get("finding_id") == finding["finding_id"]
    ]
    # Legacy records lack acceptance proof. They can still be exported as drafts.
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
        and any(
            isinstance(case, dict)
            and case.get("finding_id") == finding["finding_id"]
            and case.get("severity") == finding["severity"]
            and case.get("run_id") == finding["run_id"]
            and case.get("revision") == finding["revision"]
            and case.get("evidence_refs") == finding["evidence_refs"]
            for case in cases
        )
    ):
        return False
    try:
        return _bound_receipts(detail, finding)
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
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


def install_tickets(app, connection, require_reader, require_operator):
    with connection() as db:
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
                db.execute(
                    "INSERT INTO lab_tickets(finding_id,ticket_id,created_at) "
                    "VALUES (?,?,?) ON CONFLICT(finding_id) DO NOTHING",
                    (finding_id, "KT-" + uuid4().hex, timestamp()),
                )
            else:
                snapshot = _snapshot(db, finding_id, finding, True)
                if not snapshot["ticket_id"] or not snapshot["reviewable"]:
                    raise HTTPException(409, "No eligible critical draft")
                decision = "approved" if command.action == "approve" else "rejected"
                if snapshot["status"] not in {"awaiting_review", decision}:
                    raise HTTPException(409, "Decision already recorded")
                db.execute(
                    "INSERT INTO lab_ticket_reviews VALUES(?,?,?,?) "
                    "ON CONFLICT(ticket_id,run_id) DO NOTHING",
                    (snapshot["ticket_id"], command.run_id, decision, timestamp()),
                )
            return _snapshot(db, finding_id, finding, True)
