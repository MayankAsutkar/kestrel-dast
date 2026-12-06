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
    ) -> Reservation:
        t = now_ms()
        with self.store.tx() as c:
            fc = c.execute("SELECT value FROM meta WHERE key='fail_closed'").fetchone()
            if fc:
                return Reservation(False, "denied", "fail_closed")
            if c.execute("SELECT 1 FROM halts WHERE run_id IN (?,?)", (run_id, GLOBAL)).fetchone():
                return Reservation(False, "halted", "run_halted")
            if parse_ts(lim.deadline_at).timestamp() * 1000 <= t:
                return Reservation(False, "expired", "limits_deadline_passed")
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
            bad = [r for r in recent if r["result_class"] in ("server_error", "timeout", "error")]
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
                "INSERT INTO dispatches(run_id,target_ref,plan_id,started_ms,state) "
                "VALUES(?,?,?,?, 'in_flight')",
                (run_id, target_ref, plan_id, t),
            )
            return Reservation(True, "allowed", "reserved", int(cur.lastrowid or 0))

    def finish(self, dispatch_id: int, state: str, result_class: str) -> None:
        with self.store.tx() as c:
            c.execute(
                "UPDATE dispatches SET state=?, result_class=?, ended_ms=? "
                "WHERE id=? AND state='in_flight'",
                (state, result_class, now_ms(), dispatch_id),
            )

    def in_flight(self, run_id: str) -> int:
        row = self.store.one(
            "SELECT COUNT(*) n FROM dispatches WHERE run_id=? AND state='in_flight'", (run_id,)
        )
        return int(row["n"]) if row else 0

    def last_dispatch_ms(self, run_id: str) -> int | None:
        row = self.store.one("SELECT MAX(started_ms) m FROM dispatches WHERE run_id=?", (run_id,))
        return row["m"] if row and row["m"] is not None else None
