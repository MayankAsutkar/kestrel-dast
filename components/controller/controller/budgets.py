"""Transactional, conservative accounting for explicitly configured prices.

This module does not dispatch requests or imply that any provider is authorized.
Amounts are integer minor units; one database represents one currency and UTC day
budget. Pending and uncertain reservations remain fully charged against limits.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

MAX_INTEGER = 2**63 - 1


class BudgetError(ValueError):
    """Invalid request, conflicting replay, or exhausted budget."""


def _integer(value: int) -> int:
    if type(value) is not int or not 0 <= value <= MAX_INTEGER:
        raise BudgetError("amount must be a nonnegative signed 64-bit integer")
    return value


def _text(value: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 256:
        raise BudgetError("invalid identifier")
    return value


def conservative_cost(
    input_tokens: int,
    output_tokens: int,
    input_rate: int,
    output_rate: int,
    rate_denominator: int,
) -> int:
    """Round an explicitly supplied token price upward to whole minor units.

    Rates are minor units per ``rate_denominator`` tokens. This is arithmetic
    only: callers must independently verify prices and authorize dispatch.
    """
    values = tuple(
        _integer(value)
        for value in (
            input_tokens,
            output_tokens,
            input_rate,
            output_rate,
            rate_denominator,
        )
    )
    if not values[-1]:
        raise BudgetError("rate denominator must be positive")
    numerator = values[0] * values[2] + values[1] * values[3]
    result = (numerator + values[4] - 1) // values[4]
    return _integer(result)


class BudgetGovernor:
    """SQLite ledger. Limits and immutable reservation inputs survive restarts."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        with self._transaction() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS budget_config (
                singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
                currency TEXT NOT NULL, daily_cap INTEGER NOT NULL,
                max_concurrent INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS budget_runs (
                run_id TEXT PRIMARY KEY, cost_cap INTEGER NOT NULL,
                call_cap INTEGER NOT NULL, token_cap INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS budget_prices (
                pricing_ref TEXT PRIMARY KEY, provider_ref TEXT NOT NULL,
                currency TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS budget_reservations (
                reservation_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES budget_runs(run_id),
                idempotency_key TEXT NOT NULL, provider_ref TEXT NOT NULL,
                pricing_ref TEXT NOT NULL REFERENCES budget_prices(pricing_ref),
                reserved_minor INTEGER NOT NULL, reserved_tokens INTEGER NOT NULL,
                utc_day TEXT NOT NULL, status TEXT NOT NULL,
                actual_minor INTEGER, actual_tokens INTEGER, provider_request_ref TEXT,
                UNIQUE(run_id, idempotency_key)
            );
            CREATE INDEX IF NOT EXISTS budget_day_idx ON budget_reservations(utc_day, status);
            CREATE INDEX IF NOT EXISTS budget_run_idx ON budget_reservations(run_id, status);
            CREATE TABLE IF NOT EXISTS budget_token_details (
                reservation_id TEXT PRIMARY KEY REFERENCES budget_reservations(reservation_id),
                input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL
            );
            """)

    @contextmanager
    def _transaction(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            if db.in_transaction:
                db.commit()
        except BaseException:
            if db.in_transaction:
                db.rollback()
            raise
        finally:
            db.close()

    def configure(self, currency: str, daily_cap: int, max_concurrent: int) -> None:
        values = (_text(currency), _integer(daily_cap), _integer(max_concurrent))
        with self._transaction() as db:
            row = db.execute(
                "SELECT currency,daily_cap,max_concurrent FROM budget_config"
            ).fetchone()
            if row is None:
                db.execute("INSERT INTO budget_config VALUES (1,?,?,?)", values)
            elif tuple(row) != values:
                raise BudgetError("budget configuration is immutable")

    def register_run(
        self, run_id: str, cost_cap: int, call_cap: int, token_cap: int
    ) -> None:
        values = (
            _text(run_id),
            _integer(cost_cap),
            _integer(call_cap),
            _integer(token_cap),
        )
        with self._transaction() as db:
            row = db.execute(
                "SELECT run_id,cost_cap,call_cap,token_cap FROM budget_runs WHERE run_id=?",
                (run_id,),
            ).fetchone()
            if row is None:
                db.execute("INSERT INTO budget_runs VALUES (?,?,?,?)", values)
            elif tuple(row) != values:
                raise BudgetError("run limits conflict")

    def register_price(
        self, pricing_ref: str, provider_ref: str, currency: str
    ) -> None:
        values = (_text(pricing_ref), _text(provider_ref), _text(currency))
        with self._transaction() as db:
            config = db.execute("SELECT currency FROM budget_config").fetchone()
            if config is None or config[0] != currency:
                raise BudgetError("currency mismatch or missing configuration")
            row = db.execute(
                "SELECT pricing_ref,provider_ref,currency FROM budget_prices WHERE pricing_ref=?",
                (pricing_ref,),
            ).fetchone()
            if row is None:
                db.execute("INSERT INTO budget_prices VALUES (?,?,?)", values)
            elif tuple(row) != values:
                raise BudgetError("price reference conflict")

    def reserve(
        self,
        reservation_id: str,
        run_id: str,
        idempotency_key: str,
        provider_ref: str,
        pricing_ref: str,
        reserved_minor: int,
        reserved_tokens: int,
    ) -> dict:
        values = (
            _text(reservation_id),
            _text(run_id),
            _text(idempotency_key),
            _text(provider_ref),
            _text(pricing_ref),
            _integer(reserved_minor),
            _integer(reserved_tokens),
        )
        # Clock is controlled by the service host, never by an API caller.
        day = datetime.now(UTC).date().isoformat()
        with self._transaction() as db:
            old = db.execute(
                "SELECT * FROM budget_reservations WHERE run_id=? AND idempotency_key=?",
                (run_id, idempotency_key),
            ).fetchone()
            if old:
                if (
                    tuple(
                        old[k]
                        for k in (
                            "reservation_id",
                            "run_id",
                            "idempotency_key",
                            "provider_ref",
                            "pricing_ref",
                            "reserved_minor",
                            "reserved_tokens",
                        )
                    )
                    != values
                ):
                    raise BudgetError("reservation replay conflict")
                return dict(old)
            config = db.execute("SELECT * FROM budget_config").fetchone()
            run = db.execute(
                "SELECT * FROM budget_runs WHERE run_id=?", (run_id,)
            ).fetchone()
            price = db.execute(
                "SELECT * FROM budget_prices WHERE pricing_ref=?", (pricing_ref,)
            ).fetchone()
            if (
                not config
                or not run
                or not price
                or price["provider_ref"] != provider_ref
                or price["currency"] != config["currency"]
            ):
                raise BudgetError("unknown run, provider, or price")
            # Sum in Python to avoid SQLite integer SUM overflow.
            rows = db.execute(
                "SELECT * FROM budget_reservations WHERE status != 'released'"
            ).fetchall()
            active = sum(r["status"] in ("reserved", "uncertain") for r in rows)
            run_rows = [r for r in rows if r["run_id"] == run_id]
            charge = lambda r: (
                r["actual_minor"]
                if r["status"] == "reconciled"
                else r["reserved_minor"]
            )
            tokens = lambda r: (
                r["actual_tokens"]
                if r["status"] == "reconciled"
                else r["reserved_tokens"]
            )
            if (
                active >= config["max_concurrent"]
                or len(run_rows) >= run["call_cap"]
                or sum(charge(r) for r in run_rows) + reserved_minor > run["cost_cap"]
                or sum(tokens(r) for r in run_rows) + reserved_tokens > run["token_cap"]
                or sum(charge(r) for r in rows if r["utc_day"] == day) + reserved_minor
                > config["daily_cap"]
            ):
                raise BudgetError("budget exhausted")
            try:
                db.execute(
                    "INSERT INTO budget_reservations VALUES (?,?,?,?,?,?,?,?, 'reserved',NULL,NULL,NULL)",
                    (*values, day),
                )
            except sqlite3.IntegrityError as exc:
                raise BudgetError("reservation identifier conflict") from exc
            return dict(
                db.execute(
                    "SELECT * FROM budget_reservations WHERE reservation_id=?",
                    (reservation_id,),
                ).fetchone()
            )

    def uncertain(self, reservation_id: str, provider_request_ref: str) -> None:
        _text(provider_request_ref)
        with self._transaction() as db:
            row = db.execute(
                "SELECT * FROM budget_reservations WHERE reservation_id=?",
                (_text(reservation_id),),
            ).fetchone()
            if (
                not row
                or row["status"] not in ("reserved", "uncertain")
                or (
                    row["provider_request_ref"]
                    and row["provider_request_ref"] != provider_request_ref
                )
            ):
                raise BudgetError("cannot mark reservation uncertain")
            db.execute(
                "UPDATE budget_reservations SET status='uncertain',provider_request_ref=? WHERE reservation_id=?",
                (provider_request_ref, reservation_id),
            )

    def settle(
        self,
        reservation_id: str,
        actual_minor: int,
        actual_tokens: int,
        pricing_ref: str,
        provider_request_ref: str,
        *,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None:
        actual_minor, actual_tokens = _integer(actual_minor), _integer(actual_tokens)
        if (input_tokens is None) != (output_tokens is None):
            raise BudgetError("incomplete token usage")
        if input_tokens is not None and output_tokens is not None:
            input_tokens, output_tokens = (
                _integer(input_tokens),
                _integer(output_tokens),
            )
            if input_tokens + output_tokens != actual_tokens:
                raise BudgetError("token usage mismatch")
        _text(pricing_ref)
        _text(provider_request_ref)
        with self._transaction() as db:
            row = db.execute(
                "SELECT * FROM budget_reservations WHERE reservation_id=?",
                (_text(reservation_id),),
            ).fetchone()
            if (
                not row
                or row["pricing_ref"] != pricing_ref
                or (
                    row["provider_request_ref"]
                    and row["provider_request_ref"] != provider_request_ref
                )
            ):
                raise BudgetError("settlement reference mismatch")
            if row["status"] == "reconciled":
                if (
                    row["actual_minor"],
                    row["actual_tokens"],
                    row["provider_request_ref"],
                ) != (actual_minor, actual_tokens, provider_request_ref):
                    raise BudgetError("settlement replay conflict")
                details = db.execute(
                    "SELECT input_tokens,output_tokens FROM budget_token_details WHERE reservation_id=?",
                    (reservation_id,),
                ).fetchone()
                if input_tokens is not None and (
                    details is None or tuple(details) != (input_tokens, output_tokens)
                ):
                    raise BudgetError("settlement token replay conflict")
                return
            if (
                row["status"] not in ("reserved", "uncertain")
                or actual_minor > row["reserved_minor"]
                or actual_tokens > row["reserved_tokens"]
            ):
                raise BudgetError("settlement exceeds reservation or invalid state")
            db.execute(
                "UPDATE budget_reservations SET status='reconciled',actual_minor=?,actual_tokens=?,provider_request_ref=? WHERE reservation_id=?",
                (actual_minor, actual_tokens, provider_request_ref, reservation_id),
            )
            if input_tokens is not None:
                db.execute(
                    "INSERT INTO budget_token_details VALUES (?,?,?)",
                    (reservation_id, input_tokens, output_tokens),
                )

    def token_usage(self, run_id: str) -> dict[str, int]:
        with self._transaction() as db:
            rows = db.execute(
                "SELECT d.input_tokens,d.output_tokens FROM budget_token_details d JOIN budget_reservations r USING(reservation_id) WHERE r.run_id=? AND r.status='reconciled'",
                (_text(run_id),),
            ).fetchall()
            return {
                "input_tokens": sum(r[0] for r in rows),
                "output_tokens": sum(r[1] for r in rows),
            }

    def usage(self, run_id: str) -> dict:
        with self._transaction() as db:
            rows = db.execute(
                "SELECT * FROM budget_reservations WHERE run_id=?", (_text(run_id),)
            ).fetchall()
            return {
                "model_calls": len([r for r in rows if r["status"] != "released"]),
                "actual_minor": sum(
                    r["actual_minor"] for r in rows if r["status"] == "reconciled"
                ),
                "reserved_minor": sum(
                    r["reserved_minor"] for r in rows if r["status"] == "reserved"
                ),
                "uncertain_minor": sum(
                    r["reserved_minor"] for r in rows if r["status"] == "uncertain"
                ),
            }
