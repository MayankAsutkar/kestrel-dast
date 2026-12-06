"""Persistent halt state. A halt row is committed inside the same serialised transaction that
guards dispatch reservation, so no dispatch can be reserved after the halt commits."""

from __future__ import annotations

import uuid
from typing import Any

from .contracts import iso, utcnow
from .storage import Storage

GLOBAL = "*"


class HaltRegistry:
    def __init__(self, store: Storage):
        self.store = store

    def halt(self, run_id: str, reason_code: str, principal: str) -> dict[str, Any]:
        with self.store.tx() as c:
            row = c.execute("SELECT halt_ref FROM halts WHERE run_id=?", (run_id,)).fetchone()
            if row is None:
                halt_ref = f"halt-{uuid.uuid4().hex}"
                c.execute(
                    "INSERT INTO halts(run_id,halt_ref,reason_code,halted_at,principal) "
                    "VALUES(?,?,?,?,?)",
                    (run_id, halt_ref, reason_code, iso(utcnow()), principal),
                )
            else:
                halt_ref = row["halt_ref"]
            in_flight = c.execute(
                "SELECT COUNT(*) n FROM dispatches WHERE state='in_flight' AND run_id=?",
                (run_id,),
            ).fetchone()["n"]
        return {"halt_ref": halt_ref, "status": "halted", "in_flight_count": in_flight}

    def is_halted(self, run_id: str) -> bool:
        return (
            self.store.one("SELECT 1 FROM halts WHERE run_id IN (?,?)", (run_id, GLOBAL))
            is not None
        )
