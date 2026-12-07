"""Human approval bound to the exact canonical plan digest. Reviewer identity is server-derived
from authentication; approvals are single-use (consumed atomically at dispatch reservation)."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from .contracts import iso, parse_ts, utcnow
from .storage import Storage


class ApprovalError(Exception):
    def __init__(self, http: int, code: str):
        super().__init__(code)
        self.http = http
        self.code = code


class Approvals:
    def __init__(self, store: Storage):
        self.store = store

    def request(
        self,
        run_id: str,
        plan_id: str,
        digest: str,
        target_ref: str,
        policy_ref: str,
        requester: str,
        ttl_seconds: int,
        plan_expires_at: str,
    ) -> dict[str, Any]:
        now = utcnow()
        expires = min(now + timedelta(seconds=ttl_seconds), parse_ts(plan_expires_at))
        with self.store.tx() as c:
            c.execute(
                "INSERT OR IGNORE INTO approvals(approval_id,run_id,plan_id,plan_digest,target_ref,"
                "policy_ref,requester,requested_at,status,expires_at) VALUES(?,?,?,?,?,?,?,?,'pending',?)",
                (
                    f"appr-{uuid.uuid4().hex}",
                    run_id,
                    plan_id,
                    digest,
                    target_ref,
                    policy_ref,
                    requester,
                    iso(now),
                    iso(expires),
                ),
            )
            row = c.execute("SELECT * FROM approvals WHERE plan_digest=?", (digest,)).fetchone()
        return dict(row)

    def by_digest(self, digest: str) -> dict[str, Any] | None:
        row = self.store.one("SELECT * FROM approvals WHERE plan_digest=?", (digest,))
        return dict(row) if row else None

    def get(self, approval_id: str) -> dict[str, Any] | None:
        row = self.store.one("SELECT * FROM approvals WHERE approval_id=?", (approval_id,))
        return dict(row) if row else None

    def for_run(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.store.query(
            "SELECT * FROM approvals WHERE run_id=? ORDER BY requested_at", (run_id,)
        )
        return [dict(r) for r in rows]

    def decide(
        self, approval_id: str, decision: str, plan_digest: str, reason_code: str, reviewer: str
    ) -> dict[str, Any]:
        now = iso(utcnow())
        with self.store.tx() as c:
            row = c.execute(
                "SELECT * FROM approvals WHERE approval_id=?", (approval_id,)
            ).fetchone()
            if row is None:
                raise ApprovalError(404, "UNKNOWN_APPROVAL")
            if row["plan_digest"] != plan_digest:
                raise ApprovalError(409, "PLAN_DIGEST_MISMATCH")
            if row["status"] != "pending":
                raise ApprovalError(409, "APPROVAL_ALREADY_DECIDED")
            if row["requester"] == reviewer:
                raise ApprovalError(403, "SEPARATION_OF_DUTIES")
            if row["expires_at"] <= now:
                raise ApprovalError(409, "APPROVAL_EXPIRED")
            c.execute(
                "UPDATE approvals SET status=?, reviewer_ref=?, decided_at=?, reason_code=? "
                "WHERE approval_id=? AND status='pending'",
                (decision, reviewer, now, reason_code, approval_id),
            )
            row = c.execute(
                "SELECT * FROM approvals WHERE approval_id=?", (approval_id,)
            ).fetchone()
        return dict(row)


def to_status(row: dict[str, Any]) -> str:
    if row["status"] == "pending" and row["expires_at"] <= iso(utcnow()):
        return "expired"
    if row["status"] == "approve" and row["expires_at"] <= iso(utcnow()):
        return "expired"
    return row["status"]


def to_contract(row: dict[str, Any]) -> dict[str, Any]:
    dec = row["status"] if row["status"] in ("approve", "deny") else None
    if row["status"] == "consumed":
        dec = "approve"
    return {
        "approval_id": row["approval_id"],
        "plan_digest": row["plan_digest"],
        "target_ref": row["target_ref"],
        "policy_ref": row["policy_ref"],
        "reviewer_ref": row["reviewer_ref"],
        "decision": dec,
        "expires_at": row["expires_at"],
        "reason_code": row["reason_code"],
    }


VIEW_STATUS = {
    "pending": "awaiting_approval",  # the Controller matches on this exact value (W-D10)
    "approve": "approved",
    "deny": "denied",
    "consumed": "consumed",
    "expired": "expired",
}


def to_pending_view(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "approval_id": row["approval_id"],
        "plan_digest": row["plan_digest"],
        "target_ref": row["target_ref"],
        "policy_ref": row["policy_ref"],
        "expires_at": row["expires_at"],
        "status": VIEW_STATUS[to_status(row)],
    }
