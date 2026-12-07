"""Atomic dispatch reservation: halt, fail-closed, deadline, step/request caps, shared rate,
concurrency, health circuit breaker and approval consumption are all checked and recorded in one
BEGIN IMMEDIATE transaction, so concurrent callers share the same limits."""

from __future__ import annotations

import time
from dataclasses import dataclass

from .capabilities import Limits
from .contracts import iso, parse_ts, utcnow
from .halt import GLOBAL
from .policy import Policy
from .storage import Storage


@dataclass(frozen=True)
class Reservation:
    ok: bool
    status: str  # allowed | denied | halted | budget_exhausted | expired
    reason_code: str
    dispatch_id: int | None = None


def now_ms() -> int:
    return int(time.time() * 1000)


class Dispatcher:
    def __init__(self, store: Storage):
        self.store = store

    def recover(self) -> int:
        """On startup any dispatch left in flight has an unknown outcome; never auto-resumed."""
        with self.store.tx() as c:
            cur = c.execute(
                "UPDATE dispatches SET state='interrupted', ended_ms=?, result_class='unknown' "
                "WHERE state='in_flight'",
                (now_ms(),),
            )
            return cur.rowcount

    def reserve(
        self,
        run_id: str,
        target_ref: str,
        plan_id: str,
        lim: Limits,
        policy: Policy,
        approval_id: str | None,
        op_key: str | None = None,
    ) -> Reservation:
        t = now_ms()
        op_key = op_key or plan_id
        with self.store.tx() as c:
            fc = c.execute("SELECT value FROM meta WHERE key='fail_closed'").fetchone()
            if fc:
                return Reservation(False, "denied", "fail_closed")
            if c.execute("SELECT 1 FROM halts WHERE run_id IN (?,?)", (run_id, GLOBAL)).fetchone():
                return Reservation(False, "halted", "run_halted")
            if parse_ts(lim.deadline_at).timestamp() * 1000 <= t:
                return Reservation(False, "expired", "limits_deadline_passed")
            # D04: an earlier attempt of this same operation whose outcome is unknown (interrupted,
            # cancelled in flight or timed out) is never replayed automatically; a human operator
            # must reconcile it first (and a confirmed effect keeps it blocked).
            if c.execute(
                "SELECT 1 FROM dispatches WHERE run_id=? AND op_key=? AND "
                "(state='interrupted' OR result_class IN ('unknown','timeout')) "
                "AND (reconciled_at IS NULL OR resolution<>'no_effect_confirmed')",
                (run_id, op_key),
            ).fetchone():
                return Reservation(False, "denied", "uncertain_prior_outcome")
            steps = c.execute(
                "SELECT COUNT(DISTINCT plan_id) n FROM dispatches WHERE run_id=? AND plan_id<>?",
                (run_id, plan_id),
            ).fetchone()["n"]
            if steps + 1 > lim.max_steps:
                return Reservation(False, "budget_exhausted", "max_steps_exceeded")
            reqs = c.execute(
                "SELECT COUNT(*) n FROM dispatches WHERE run_id=?", (run_id,)
            ).fetchone()["n"]
            if reqs + 1 > lim.max_requests:
                return Reservation(False, "budget_exhausted", "max_requests_exceeded")
            h = policy.bundle.health
            recent = c.execute(
                "SELECT result_class, ended_ms FROM dispatches WHERE target_ref=? AND state<>'in_flight' "
                "ORDER BY id DESC LIMIT ?",
                (target_ref, h.window),
            ).fetchall()
            bad = [
                r
                for r in recent
                if r["result_class"] in ("server_error", "timeout", "error", "unknown")
            ]
            if len(bad) >= h.failure_threshold and bad[0]["ended_ms"] is not None:
                if t - bad[0]["ended_ms"] < h.cooldown_seconds * 1000:
                    return Reservation(False, "denied", "circuit_open")
            allowed_per_s = max(1, int(lim.rate_per_second))
            in_window = c.execute(
                "SELECT COUNT(*) n FROM dispatches WHERE target_ref=? AND started_ms>?",
                (target_ref, t - 1000),
            ).fetchone()["n"]
            if in_window >= allowed_per_s:
                return Reservation(False, "budget_exhausted", "rate_limited")
            tgt_in_flight = c.execute(
                "SELECT COUNT(*) n FROM dispatches WHERE state='in_flight' AND target_ref=?",
                (target_ref,),
            ).fetchone()["n"]
            all_in_flight = c.execute(
                "SELECT COUNT(*) n FROM dispatches WHERE state='in_flight'"
            ).fetchone()["n"]
            if (
                tgt_in_flight >= lim.max_concurrency
                or all_in_flight >= policy.bundle.global_limits.max_concurrency
            ):
                return Reservation(False, "budget_exhausted", "concurrency_limit")
            if approval_id is not None:
                cur = c.execute(
                    "UPDATE approvals SET status='consumed', consumed_at=? "
                    "WHERE approval_id=? AND status='approve' AND consumed_at IS NULL AND expires_at>?",
                    (iso(utcnow()), approval_id, iso(utcnow())),
                )
                if cur.rowcount != 1:
                    return Reservation(False, "denied", "approval_invalid")
            cur = c.execute(
                "INSERT INTO dispatches(run_id,target_ref,plan_id,started_ms,state,op_key) "
                "VALUES(?,?,?,?, 'in_flight', ?)",
                (run_id, target_ref, plan_id, t, op_key),
            )
            return Reservation(True, "allowed", "reserved", int(cur.lastrowid or 0))

    def finish(self, dispatch_id: int, state: str, result_class: str) -> None:
        with self.store.tx() as c:
            c.execute(
                "UPDATE dispatches SET state=?, result_class=?, ended_ms=? "
                "WHERE id=? AND state='in_flight'",
                (state, result_class, now_ms(), dispatch_id),
            )

    @staticmethod
    def _receipt(r) -> dict:
        uncertain = r["state"] == "interrupted" or r["result_class"] in ("unknown", "timeout")
        reconciled = r["reconciled_at"] is not None
        if r["state"] == "in_flight":
            outcome = "in_flight"
        elif uncertain and not reconciled:
            outcome = "uncertain"
        elif uncertain:
            outcome = "reconciled_" + (r["resolution"] or "unknown")
        else:
            outcome = "completed" if r["state"] == "completed" else "failed"
        return {
            "receipt_id": f"rcp-{r['id']}",
            "run_id": r["run_id"],
            "plan_id": r["plan_id"],
            "target_ref": r["target_ref"],
            "state": r["state"],
            "outcome": outcome,
            "started_ms": r["started_ms"],
            "ended_ms": r["ended_ms"],
            "reconciled_by": r["reconciled_by"],
            "replay_blocked": uncertain
            and (not reconciled or r["resolution"] != "no_effect_confirmed"),
        }

    def receipts(self, run_id: str) -> list[dict]:
        rows = self.store.query("SELECT * FROM dispatches WHERE run_id=? ORDER BY id", (run_id,))
        return [self._receipt(r) for r in rows]

    def reconcile(
        self, run_id: str, receipt_id: str, resolution: str, operator: str
    ) -> dict | None:
        """Operator-only. Never re-dispatches anything; it only records what a human established."""
        if not receipt_id.startswith("rcp-") or not receipt_id[4:].isdigit():
            return None
        with self.store.tx() as c:
            r = c.execute(
                "SELECT * FROM dispatches WHERE id=? AND run_id=?", (int(receipt_id[4:]), run_id)
            ).fetchone()
            if r is None:
                return None
            if self._receipt(r)["outcome"] != "uncertain":
                raise ValueError("receipt is not in an uncertain state")
            c.execute(
                "UPDATE dispatches SET reconciled_by=?, reconciled_at=?, resolution=? WHERE id=?",
                (operator, iso(utcnow()), resolution, r["id"]),
            )
            r = c.execute("SELECT * FROM dispatches WHERE id=?", (r["id"],)).fetchone()
        return self._receipt(r)

    def in_flight(self, run_id: str) -> int:
        row = self.store.one(
            "SELECT COUNT(*) n FROM dispatches WHERE run_id=? AND state='in_flight'", (run_id,)
        )
        return int(row["n"]) if row else 0

    def last_dispatch_ms(self, run_id: str) -> int | None:
        row = self.store.one("SELECT MAX(started_ms) m FROM dispatches WHERE run_id=?", (run_id,))
        return row["m"] if row and row["m"] is not None else None
