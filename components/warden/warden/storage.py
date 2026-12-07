"""Transactional SQLite storage. All state-changing checks run inside BEGIN IMMEDIATE so that
halt, limits and approval consumption are atomic across threads and processes."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 2

DDL = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs(
  run_id TEXT PRIMARY KEY, target_ref TEXT NOT NULL, principal TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit(
  seq INTEGER PRIMARY KEY, audit_ref TEXT UNIQUE NOT NULL, run_id TEXT NOT NULL, plan_id TEXT,
  occurred_at TEXT NOT NULL, destination_ref TEXT NOT NULL, decision TEXT NOT NULL,
  reason_code TEXT NOT NULL, response_status INTEGER, previous_hash TEXT NOT NULL, hash TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS audit_run ON audit(run_id);
CREATE TABLE IF NOT EXISTS halts(
  run_id TEXT PRIMARY KEY, halt_ref TEXT NOT NULL, reason_code TEXT NOT NULL,
  halted_at TEXT NOT NULL, principal TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dispatches(
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, target_ref TEXT NOT NULL,
  plan_id TEXT NOT NULL, started_ms INTEGER NOT NULL, ended_ms INTEGER,
  state TEXT NOT NULL, result_class TEXT);
CREATE INDEX IF NOT EXISTS disp_run ON dispatches(run_id);
CREATE INDEX IF NOT EXISTS disp_target ON dispatches(target_ref, started_ms);
CREATE TABLE IF NOT EXISTS approvals(
  approval_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, plan_id TEXT NOT NULL,
  plan_digest TEXT NOT NULL, target_ref TEXT NOT NULL, policy_ref TEXT NOT NULL,
  requester TEXT NOT NULL, requested_at TEXT NOT NULL, status TEXT NOT NULL,
  reviewer_ref TEXT, decided_at TEXT, expires_at TEXT NOT NULL, reason_code TEXT,
  consumed_at TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS appr_digest ON approvals(plan_digest);
CREATE TABLE IF NOT EXISTS idempotency(
  principal TEXT NOT NULL, operation TEXT NOT NULL, key TEXT NOT NULL,
  request_hash TEXT NOT NULL, state TEXT NOT NULL, response_json TEXT, status_code INTEGER,
  created_at TEXT NOT NULL, PRIMARY KEY(principal, operation, key));
CREATE TABLE IF NOT EXISTS policy_revisions(
  policy_ref TEXT NOT NULL, revision INTEGER NOT NULL, digest TEXT NOT NULL,
  first_seen_at TEXT NOT NULL, PRIMARY KEY(policy_ref, revision));
CREATE TABLE IF NOT EXISTS evidence(
  evidence_ref TEXT PRIMARY KEY, run_id TEXT NOT NULL, target_ref TEXT NOT NULL,
  created_at TEXT NOT NULL, record_json TEXT NOT NULL, measurements_json TEXT NOT NULL);
"""


class Storage:
    def __init__(self, state_dir: str | Path):
        self.dir = Path(state_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "warden.db"
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            self.path, isolation_level=None, check_same_thread=False, timeout=10.0
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=FULL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._migrate()

    def _migrate(self) -> None:
        for stmt in [s.strip() for s in DDL.split(";") if s.strip()]:
            self._conn.execute(stmt)
        row = self._conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if row is None:
            self._add_receipt_columns()
            self._conn.execute(
                "INSERT INTO meta(key,value) VALUES('schema_version', ?)", (str(SCHEMA_VERSION),)
            )
        elif int(row["value"]) == 1:  # v1 -> v2: receipt columns + policy revision history
            self._add_receipt_columns()
            self._conn.execute(
                "UPDATE meta SET value=? WHERE key='schema_version'", (str(SCHEMA_VERSION),)
            )
        elif int(row["value"]) != SCHEMA_VERSION:
            raise RuntimeError("unsupported storage schema version")

    def _add_receipt_columns(self) -> None:
        have = {r["name"] for r in self._conn.execute("PRAGMA table_info(dispatches)")}
        for col in ("op_key", "reconciled_by", "reconciled_at", "resolution"):
            if col not in have:
                self._conn.execute(f"ALTER TABLE dispatches ADD COLUMN {col} TEXT")

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """Serialised write transaction (BEGIN IMMEDIATE); rolls back on any exception."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def one(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def get_meta(self, key: str) -> str | None:
        row = self.one("SELECT value FROM meta WHERE key=?", (key,))
        return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO meta(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def close(self) -> None:
        with self._lock:
            self._conn.close()
