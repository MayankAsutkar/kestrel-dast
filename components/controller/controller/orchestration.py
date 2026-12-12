"""Durable, bounded orchestration. Only configured peer services are contacted.

An execute call is marked in flight *before* transport. If the result is lost,
the run is uncertain and must be reconciled externally; it is never replayed.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from controller.compatibility import dispatch_allowed
from controller.reconciliation import (
    initialize_operations,
    record_dispatch,
    record_response,
)


class PeerDTO(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Endpoint(PeerDTO):
    endpoint_ref: str
    method: str
    route_template: str
    roles: list[str]
    first_seen: str
    last_seen: str | None
    sources: list[str]
    classification: Literal["active", "zombie", "shadow", "unknown"]
    evidence_refs: list[str]
    traffic_window_days: int | None = Field(ge=0)
    reachable: bool | None
    auth_exposure: Literal["required", "not_required", "unknown"]
    data_categories: list[str]
    version_risk: Literal["known", "unknown"]
    owner_ref: str | None
    recommendation: str


class GraphNode(PeerDTO):
    id: str
    kind: str
    evidence_refs: list[str]
    confidence: float | None = Field(ge=0, le=1)


class GraphEdge(PeerDTO):
    source_ref: str
    target_ref: str
    relation: str
    evidence_refs: list[str]
    confidence: float | None = Field(ge=0, le=1)


class GraphSnapshot(PeerDTO):
    snapshot_ref: str = Field(min_length=1, max_length=256)
    target_ref: str
    revision: str
    created_at: str
    endpoints: list[Endpoint] = Field(max_length=10000)
    nodes: list[GraphNode] = Field(max_length=10000)
    edges: list[GraphEdge] = Field(max_length=10000)
    capability_refs: list[str] = Field(max_length=10000)
    observation_refs: list[str] = Field(max_length=10000)


class ImpactSet(PeerDTO):
    target_ref: str
    previous_snapshot_ref: str | None
    snapshot_ref: str
    affected_refs: list[str] = Field(max_length=10000)
    evidence_refs: list[str] = Field(max_length=10000)
    completeness: Literal["complete", "partial", "unknown"]


class PolicyDecision(PeerDTO):
    decision_id: str = Field(min_length=1, max_length=256)
    plan_id: str = Field(min_length=1, max_length=256)
    plan_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    allowed: bool
    status: Literal["allowed", "denied", "awaiting_approval", "halted", "expired"]
    reason_code: str = Field(min_length=1, max_length=256)
    audit_ref: str = Field(min_length=1, max_length=256)
    evaluated_at: str


class ExecutionResult(PeerDTO):
    status: str = Field(min_length=1, max_length=128)
    reason_code: str = Field(min_length=1, max_length=256)
    evidence_refs: list[str] = Field(max_length=128)
    audit_refs: list[str] = Field(max_length=128)


class Finding(PeerDTO):
    finding_id: str = Field(min_length=1, max_length=256)
    fingerprint: str = Field(min_length=1, max_length=256)
    target_ref: str
    revision: str
    invariant_ref: str
    title: str = Field(max_length=512)
    status: Literal[
        "candidate",
        "inconclusive",
        "confirmed",
        "review_required",
        "resolved",
        "reopened",
    ]
    severity: Literal["critical", "high", "medium", "low", "unknown"]
    confidence: float | None = Field(ge=0, le=1)
    evidence_refs: list[str] = Field(max_length=128)
    owner_ref: str | None
    business_impact: str = Field(max_length=2048)
    suggested_fix: str = Field(max_length=2048)
    updated_at: str


class VerifyResult(PeerDTO):
    finding: Finding | None
    status: str = Field(min_length=1, max_length=128)
    reason_code: str = Field(min_length=1, max_length=256)


class RetestResult(PeerDTO):
    retest_id: str
    finding_id: str
    revision: str
    plan_id: str
    outcome: Literal["fixed", "still_present", "inconclusive", "blocked"]
    evidence_refs: list[str] = Field(max_length=128)
    evaluated_at: str
    reason_code: str


def now() -> str:
    return datetime.now(UTC).isoformat()


def parse_time(value: str) -> datetime:
    result = datetime.fromisoformat(value)
    if result.tzinfo is None or result.utcoffset() != timedelta(0):
        raise ValueError("UTC timestamp required")
    return result


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


class OrchestrationError(ValueError):
    pass


class Orchestrator:
    """One database per controller. Auth and configured limits are API concerns."""

    def __init__(
        self,
        path: str | Path,
        peers,
        mode: str = "standalone",
        max_concurrency: int = 4,
        max_queued: int = 1000,
        model_runtime=None,
    ):
        if mode not in {"standalone", "integrated"}:
            raise ValueError("unknown mode")
        if (
            type(max_concurrency) is not int
            or not 1 <= max_concurrency <= 64
            or type(max_queued) is not int
            or not 1 <= max_queued <= 10000
        ):
            raise ValueError("invalid scheduler bounds")
        self.path, self.peers, self.mode = str(path), peers, mode
        self.max_concurrency, self.max_queued = max_concurrency, max_queued
        if model_runtime is not None and mode != "standalone":
            raise ValueError("fixture model requires standalone mode")
        self.model_runtime = model_runtime
        with self._db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS controller_runs (
              run_id TEXT PRIMARY KEY, target_ref TEXT NOT NULL, revision TEXT NOT NULL,
              target_json TEXT NOT NULL, limits_json TEXT NOT NULL, event_json TEXT,
              finding_json TEXT, caller TEXT NOT NULL, idem TEXT NOT NULL,
              input_json TEXT NOT NULL, status TEXT NOT NULL, stage TEXT NOT NULL,
              started_at TEXT, ended_at TEXT, halt_requested INTEGER NOT NULL DEFAULT 0,
              inflight INTEGER NOT NULL DEFAULT 0, snapshot_json TEXT,
              results_json TEXT NOT NULL DEFAULT '[]', UNIQUE(caller, idem)
            );
            CREATE TABLE IF NOT EXISTS controller_jobs (
              run_id TEXT PRIMARY KEY REFERENCES controller_runs(run_id),
              state TEXT NOT NULL, lease_until TEXT, attempts INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS controller_events (
              run_id TEXT NOT NULL REFERENCES controller_runs(run_id), seq INTEGER NOT NULL,
              event_json TEXT NOT NULL, PRIMARY KEY(run_id, seq)
            );
            CREATE TABLE IF NOT EXISTS controller_halts (
              caller TEXT NOT NULL, idem TEXT NOT NULL, run_id TEXT NOT NULL,
              reason_code TEXT NOT NULL, halt_ref TEXT NOT NULL, status TEXT NOT NULL,
              PRIMARY KEY(caller, idem)
            );
            CREATE TABLE IF NOT EXISTS controller_event_runs (
              event_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES controller_runs(run_id)
            );
            CREATE TABLE IF NOT EXISTS controller_approval_checkpoints (
              run_id TEXT PRIMARY KEY REFERENCES controller_runs(run_id),
              plan_digest TEXT NOT NULL, state_json TEXT NOT NULL, decision_json TEXT,
              approval_id TEXT
            );
            CREATE INDEX IF NOT EXISTS controller_jobs_state ON controller_jobs(state,lease_until);
            """)
            columns = {
                row[1]
                for row in db.execute(
                    "PRAGMA table_info(controller_approval_checkpoints)"
                )
            }
            if "approval_id" not in columns:
                db.execute(
                    "ALTER TABLE controller_approval_checkpoints ADD COLUMN approval_id TEXT"
                )
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS controller_approval_id ON controller_approval_checkpoints(approval_id) WHERE approval_id IS NOT NULL"
            )
            initialize_operations(db)

    @contextmanager
    def _db(self, readonly=False):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            db.execute("BEGIN" if readonly else "BEGIN IMMEDIATE")
            yield db
            if db.in_transaction:
                db.commit()
        except BaseException:
            if db.in_transaction:
                db.rollback()
            raise
        finally:
            db.close()

    def _event(self, db, run_id, stage, status, reason, summary, refs=()):
        seq = db.execute(
            "SELECT COALESCE(MAX(seq),0)+1 FROM controller_events WHERE run_id=?",
            (run_id,),
        ).fetchone()[0]
        event = {
            "event_id": str(uuid.uuid4()),
            "run_id": run_id,
            "seq": seq,
            "occurred_at": now(),
            "stage": stage,
            "status": status,
            "reason_code": reason,
            "evidence_refs": list(refs),
            "source": (
                "fixture"
                if self.mode == "standalone"
                and reason
                in {"snapshot_received", "execution_returned", "verification_received"}
                else "actual"
            ),
            "summary": summary,
        }
        db.execute(
            "INSERT INTO controller_events VALUES (?,?,?)",
            (run_id, seq, canonical(event)),
        )

    def create_run(
        self,
        target: dict,
        limits: dict,
        idempotency_key: str,
        caller: str,
        event: dict | None = None,
        original_finding: dict | None = None,
    ) -> dict:
        try:
            if not all(
                isinstance(x, str) and 0 < len(x) <= 256
                for x in (
                    idempotency_key,
                    caller,
                    target["target_ref"],
                    target["revision"],
                    limits["limits_ref"],
                )
            ):
                raise ValueError()
            if (
                target["authorized"] is not True
                or target["environment"] not in {"synthetic_lab", "approved_staging"}
                or not isinstance(target["identity_refs"], list)
                or not target["identity_refs"]
                or any(
                    not isinstance(ref, str) or not ref
                    for ref in target["identity_refs"]
                )
            ):
                raise ValueError()
            if parse_time(target["expires_at"]) <= datetime.now(UTC) or parse_time(
                limits["deadline_at"]
            ) <= datetime.now(UTC):
                raise ValueError()
            for key in (
                "max_steps",
                "max_requests",
                "max_retries",
                "max_model_calls",
                "max_cost_minor",
            ):
                maximum = 2**63 - 1 if key == "max_cost_minor" else 10000
                if type(limits[key]) is not int or not 0 <= limits[key] <= maximum:
                    raise ValueError()
            if not limits["max_steps"] or not limits["max_requests"]:
                raise ValueError()
            if (
                original_finding
                and original_finding["target_ref"] != target["target_ref"]
            ):
                raise ValueError()
            if event and (
                event["target_ref"] != target["target_ref"]
                or event["revision"] != target["revision"]
                or not isinstance(event.get("event_id"), str)
                or not event["event_id"]
            ):
                raise ValueError()
        except (KeyError, TypeError, ValueError) as exc:
            raise OrchestrationError(
                "invalid target, event, finding, or limits"
            ) from exc
        inputs = canonical(
            {
                "target": target,
                "limits": limits,
                "event": event,
                "finding": original_finding,
            }
        )
        with self._db() as db:
            old = db.execute(
                "SELECT * FROM controller_runs WHERE caller=? AND idem=?",
                (caller, idempotency_key),
            ).fetchone()
            if old:
                if old["input_json"] != inputs:
                    raise OrchestrationError("idempotency conflict")
                return self._public(old)
            if event and not original_finding:
                existing = db.execute(
                    "SELECT r.* FROM controller_event_runs e JOIN controller_runs r USING(run_id) WHERE e.event_id=?",
                    (event["event_id"],),
                ).fetchone()
                if existing:
                    if existing["input_json"] != inputs:
                        raise OrchestrationError(
                            "deployment already bound to different run inputs"
                        )
                    return self._public(existing)
            if db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='targets'"
            ).fetchone():
                current = db.execute(
                    "SELECT profile FROM targets WHERE target_ref=?",
                    (target["target_ref"],),
                ).fetchone()
                if not current or canonical(json.loads(current[0])) != canonical(
                    target
                ):
                    raise OrchestrationError("target authorization or revision changed")
            if (
                db.execute(
                    "SELECT COUNT(*) FROM controller_jobs WHERE state IN ('queued','leased')"
                ).fetchone()[0]
                >= self.max_queued
            ):
                raise OrchestrationError("queue exhausted")
            run_id = str(uuid.uuid4())
            db.execute(
                """INSERT INTO controller_runs
              (run_id,target_ref,revision,target_json,limits_json,event_json,finding_json,caller,idem,input_json,status,stage)
              VALUES (?,?,?,?,?,?,?,?,?,?,'pending','DETECT')""",
                (
                    run_id,
                    target["target_ref"],
                    target["revision"],
                    canonical(target),
                    canonical(limits),
                    canonical(event) if event else None,
                    canonical(original_finding) if original_finding else None,
                    caller,
                    idempotency_key,
                    inputs,
                ),
            )
            db.execute(
                "INSERT INTO controller_jobs(run_id,state) VALUES (?,'queued')",
                (run_id,),
            )
            if event and not original_finding:
                db.execute(
                    "INSERT INTO controller_event_runs VALUES (?,?)",
                    (event["event_id"], run_id),
                )
            self._event(
                db,
                run_id,
                "DETECT",
                "pending",
                "run_created",
                "Run recorded and queued",
            )
            return self._public(
                db.execute(
                    "SELECT * FROM controller_runs WHERE run_id=?", (run_id,)
                ).fetchone()
            )

    @staticmethod
    def _public(row):
        return {
            k: row[k]
            for k in (
                "run_id",
                "target_ref",
                "revision",
                "status",
                "stage",
                "started_at",
                "ended_at",
            )
        }

    def get_run(self, run_id: str) -> dict | None:
        with self._db(readonly=True) as db:
            row = db.execute(
                "SELECT * FROM controller_runs WHERE run_id=?", (run_id,)
            ).fetchone()
            return self._public(row) if row else None

    def queued_run_ids(self, limit: int = 100) -> list[str]:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise OrchestrationError("invalid queue limit")
        with self._db(readonly=True) as db:
            rows = db.execute(
                "SELECT j.run_id FROM controller_jobs j JOIN controller_runs r USING(run_id) "
                "WHERE j.state='queued' AND r.status='pending' AND r.halt_requested=0 "
                "ORDER BY j.rowid LIMIT ?",
                (limit,),
            ).fetchall()
            return [row[0] for row in rows]

    def list_events(self, run_id: str, after_seq: int = 0, limit: int = 100) -> dict:
        if (
            type(after_seq) is not int
            or after_seq < 0
            or type(limit) is not int
            or not 1 <= limit <= 100
        ):
            raise OrchestrationError("invalid cursor")
        with self._db(readonly=True) as db:
            rows = db.execute(
                "SELECT event_json FROM controller_events WHERE run_id=? AND seq>? ORDER BY seq LIMIT ?",
                (run_id, after_seq, limit + 1),
            ).fetchall()
            items = [json.loads(r[0]) for r in rows[:limit]]
            return {
                "items": items,
                "next_cursor": str(items[-1]["seq"]) if len(rows) > limit else None,
            }

    def snapshot(self, run_id: str):
        with self._db(readonly=True) as db:
            row = db.execute(
                "SELECT snapshot_json FROM controller_runs WHERE run_id=?", (run_id,)
            ).fetchone()
            return json.loads(row[0]) if row and row[0] else None

    def findings(self, run_id: str):
        with self._db(readonly=True) as db:
            row = db.execute(
                "SELECT results_json FROM controller_runs WHERE run_id=?", (run_id,)
            ).fetchone()
            return (
                [item for item in json.loads(row[0]) if "fingerprint" in item]
                if row
                else None
            )

    def retest_results(self, run_id: str):
        with self._db(readonly=True) as db:
            row = db.execute(
                "SELECT results_json FROM controller_runs WHERE run_id=?", (run_id,)
            ).fetchone()
            return (
                [item for item in json.loads(row[0]) if "retest_id" in item]
                if row
                else None
            )

    def recover_stale(self):
        """Requeue only work with no Warden execution history or halt request."""
        with self._db() as db:
            rows = db.execute(
                "SELECT r.* FROM controller_runs r JOIN controller_jobs j USING(run_id) WHERE j.state='leased' AND j.lease_until<=?",
                (now(),),
            ).fetchall()
            for row in rows:
                executed = db.execute(
                    "SELECT 1 FROM controller_operations WHERE run_id=? LIMIT 1",
                    (row["run_id"],),
                ).fetchone()
                if row["inflight"] or executed:
                    status, job_state = "uncertain", "stopped"
                    summary = "Execution may have occurred; authoritative reconciliation required"
                elif row["halt_requested"]:
                    status, job_state = "halted", "stopped"
                    summary = "Halt persisted after lease expiry"
                else:
                    status, job_state = "pending", "queued"
                    summary = "Expired pre-execution lease safely requeued"
                db.execute(
                    "UPDATE controller_runs SET status=?,ended_at=? WHERE run_id=?",
                    (status, now() if job_state == "stopped" else None, row["run_id"]),
                )
                db.execute(
                    "UPDATE controller_jobs SET state=?,lease_until=NULL WHERE run_id=?",
                    (job_state, row["run_id"]),
                )
                self._event(
                    db,
                    row["run_id"],
                    row["stage"],
                    status,
                    "lease_lost",
                    summary,
                )
            return len(rows)

    def _finish(self, run_id, status, stage, reason, summary):
        with self._db() as db:
            row = db.execute(
                "SELECT * FROM controller_runs WHERE run_id=?", (run_id,)
            ).fetchone()
            if not row or row["status"] != "running":
                return
            if row["halt_requested"]:
                confirmation = db.execute(
                    "SELECT status FROM controller_halts WHERE run_id=? ORDER BY rowid DESC LIMIT 1",
                    (run_id,),
                ).fetchone()
                status = (
                    "uncertain"
                    if row["inflight"]
                    else (confirmation[0] if confirmation else "halt_requested")
                )
            db.execute(
                "UPDATE controller_runs SET status=?,stage=?,ended_at=? WHERE run_id=?",
                (status, stage, now(), run_id),
            )
            db.execute(
                "UPDATE controller_jobs SET state='stopped' WHERE run_id=?", (run_id,)
            )
            self._event(db, run_id, stage, status, reason, summary)

    def _await_approval(
        self, run_id: str, digest: str, approval_id: str, state: dict
    ) -> None:
        with self._db() as db:
            row = db.execute(
                "SELECT * FROM controller_runs WHERE run_id=?", (run_id,)
            ).fetchone()
            if (
                not row
                or row["status"] != "running"
                or row["halt_requested"]
                or row["inflight"]
            ):
                raise OrchestrationError("cannot await approval")
            db.execute(
                "INSERT INTO controller_approval_checkpoints(run_id,plan_digest,state_json,decision_json,approval_id) VALUES (?,?,?,NULL,?) ON CONFLICT(run_id) DO UPDATE SET plan_digest=excluded.plan_digest,state_json=excluded.state_json,decision_json=NULL,approval_id=excluded.approval_id",
                (run_id, digest, canonical(state), approval_id),
            )
            db.execute(
                "UPDATE controller_runs SET status='awaiting_approval',stage='EXECUTE',ended_at=NULL WHERE run_id=?",
                (run_id,),
            )
            db.execute(
                "UPDATE controller_jobs SET state='stopped',lease_until=NULL WHERE run_id=?",
                (run_id,),
            )
            self._event(
                db,
                run_id,
                "EXECUTE",
                "awaiting_approval",
                "awaiting_approval",
                "Warden requested reviewer approval",
            )

    def resume_after_approval(self, run_id: str, approval: dict) -> None:
        """Queue a checkpoint only after an authenticated Warden decision.

        This never authorizes execution: the resumed job asks Warden again with
        the immutable plan and actor, and Warden must independently revalidate.
        """
        with self._db() as db:
            row = db.execute(
                "SELECT * FROM controller_runs WHERE run_id=?", (run_id,)
            ).fetchone()
            checkpoint = db.execute(
                "SELECT * FROM controller_approval_checkpoints WHERE run_id=?",
                (run_id,),
            ).fetchone()
            if not row or not checkpoint:
                raise OrchestrationError("unknown approval checkpoint")
            encoded = canonical(approval)
            if checkpoint["decision_json"]:
                if checkpoint["decision_json"] != encoded:
                    raise OrchestrationError("approval decision conflict")
                return
            target, limits = (
                json.loads(row["target_json"]),
                json.loads(row["limits_json"]),
            )
            state = json.loads(checkpoint["state_json"])
            plan = state["plans"][state["index"]]
            if (
                row["status"] != "awaiting_approval"
                or row["halt_requested"]
                or row["inflight"]
                or approval.get("plan_digest") != checkpoint["plan_digest"]
                or approval.get("target_ref") != row["target_ref"]
                or approval.get("policy_ref") != target["policy_ref"]
                or approval.get("decision") not in {"approve", "deny"}
                or not isinstance(approval.get("reviewer_ref"), str)
                or not approval["reviewer_ref"]
                or parse_time(approval["expires_at"]) <= datetime.now(UTC)
                or parse_time(plan["expires_at"]) <= datetime.now(UTC)
                or parse_time(limits["deadline_at"]) <= datetime.now(UTC)
                or parse_time(target["expires_at"]) <= datetime.now(UTC)
            ):
                raise OrchestrationError("stale or mismatched approval")
            if db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='targets'"
            ).fetchone():
                current = db.execute(
                    "SELECT profile FROM targets WHERE target_ref=?",
                    (row["target_ref"],),
                ).fetchone()
                if (
                    not current
                    or canonical(json.loads(current[0])) != row["target_json"]
                ):
                    raise OrchestrationError("target authorization or revision changed")
            db.execute(
                "UPDATE controller_approval_checkpoints SET decision_json=? WHERE run_id=?",
                (encoded, run_id),
            )
            if approval["decision"] == "deny":
                db.execute(
                    "UPDATE controller_runs SET status='denied',ended_at=? WHERE run_id=?",
                    (now(), run_id),
                )
                self._event(
                    db,
                    run_id,
                    "EXECUTE",
                    "denied",
                    "reviewer_denied",
                    "Warden recorded a denial",
                )
            else:
                db.execute(
                    "UPDATE controller_runs SET status='pending',ended_at=NULL WHERE run_id=?",
                    (run_id,),
                )
                db.execute(
                    "UPDATE controller_jobs SET state='queued',lease_until=NULL WHERE run_id=?",
                    (run_id,),
                )
                self._event(
                    db,
                    run_id,
                    "EXECUTE",
                    "pending",
                    "approval_recorded",
                    "Warden approval recorded; reauthorization queued",
                )

    def _step(self, run_id, stage, reason, summary, operation=None, refs=(), **fields):
        if fields.keys() - {"inflight", "snapshot_json", "results_json"}:
            raise OrchestrationError("invalid run update field")
        with self._db() as db:
            row = db.execute(
                "SELECT * FROM controller_runs WHERE run_id=?", (run_id,)
            ).fetchone()
            job = db.execute(
                "SELECT state,lease_until FROM controller_jobs WHERE run_id=?",
                (run_id,),
            ).fetchone()
            if (
                not row
                or row["status"] != "running"
                or row["halt_requested"]
                or not job
                or job["state"] != "leased"
                or job["lease_until"] <= now()
            ):
                raise OrchestrationError("run halted")
            if db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='targets'"
            ).fetchone():
                current = db.execute(
                    "SELECT profile FROM targets WHERE target_ref=?",
                    (row["target_ref"],),
                ).fetchone()
                if (
                    not current
                    or canonical(json.loads(current[0])) != row["target_json"]
                    or parse_time(json.loads(current[0])["expires_at"])
                    <= datetime.now(UTC)
                ):
                    raise OrchestrationError("target authorization or revision changed")
            allowed = {"snapshot_json", "results_json", "inflight"}
            if not set(fields) <= allowed:
                raise OrchestrationError("invalid state update")
            if operation is not None:
                if fields.get("inflight") != 1 or row["inflight"]:
                    raise OrchestrationError("invalid execution marker")
                record_dispatch(
                    db,
                    run_id,
                    operation["plan"],
                    operation["identity_ref"],
                    row["revision"],
                    operation["idempotency_key"],
                )
            elif fields.get("inflight") == 0:
                record_response(db, run_id)
            assignments = ["stage=?"] + [f"{key}=?" for key in fields]
            db.execute(
                "UPDATE controller_runs SET "
                + ",".join(assignments)
                + " WHERE run_id=?",
                (stage, *fields.values(), run_id),
            )
            self._event(db, run_id, stage, "running", reason, summary, refs=refs)

    def previous_snapshot(self, target: dict, event: dict, caller: str) -> str | None:
        """Reuse only completed context for the exact prior revision and scope."""
        if not event.get("previous_revision"):
            return None
        with self._db(readonly=True) as db:
            rows = db.execute(
                "SELECT target_json,snapshot_json FROM controller_runs "
                "WHERE target_ref=? AND revision=? AND caller=? AND status='completed' "
                "AND snapshot_json IS NOT NULL ORDER BY ended_at DESC LIMIT 100",
                (target["target_ref"], event["previous_revision"], caller),
            ).fetchall()
        for row in rows:
            old = json.loads(row["target_json"])
            if (old["policy_ref"], old["identity_refs"], old["environment"]) == (
                target["policy_ref"],
                target["identity_refs"],
                target["environment"],
            ):
                return json.loads(row["snapshot_json"])["snapshot_ref"]
        return None

    async def halt(
        self, run_id: str, reason_code: str, idempotency_key: str, caller: str
    ) -> dict:
        if any(
            not isinstance(value, str) or not value or len(value) > 256
            for value in (run_id, reason_code, idempotency_key, caller)
        ):
            raise OrchestrationError("invalid halt request")
        halt_ref = str(uuid.uuid4())
        with self._db() as db:
            old = db.execute(
                "SELECT * FROM controller_halts WHERE caller=? AND idem=?",
                (caller, idempotency_key),
            ).fetchone()
            if old:
                if old["run_id"] != run_id or old["reason_code"] != reason_code:
                    raise OrchestrationError("idempotency conflict")
                return {"status": old["status"], "halt_ref": old["halt_ref"]}
            row = db.execute(
                "SELECT * FROM controller_runs WHERE run_id=?", (run_id,)
            ).fetchone()
            if not row:
                raise OrchestrationError("unknown run")
            # Persist uncertainty before the remote operation; a duplicate never redispatches.
            db.execute(
                "INSERT INTO controller_halts VALUES (?,?,?,?,?,'uncertain')",
                (caller, idempotency_key, run_id, reason_code, halt_ref),
            )
            db.execute(
                "UPDATE controller_runs SET halt_requested=1 WHERE run_id=?", (run_id,)
            )
            if row["status"] in {"pending", "awaiting_approval"}:
                db.execute(
                    "UPDATE controller_runs SET status='halt_requested',ended_at=? WHERE run_id=?",
                    (now(), run_id),
                )
                db.execute(
                    "UPDATE controller_jobs SET state='stopped' WHERE run_id=?",
                    (run_id,),
                )
            self._event(
                db,
                run_id,
                row["stage"],
                "halt_requested",
                reason_code,
                "Local halt requested",
            )
        try:
            data = await self.peers.call(
                "warden",
                "POST",
                f"/v1/runs/{run_id}/halt",
                {"reason_code": reason_code},
                idempotency_key=halt_ref,
            )
            if (
                data.get("status") not in {"halted", "halt_requested"}
                or not isinstance(data.get("halt_ref"), str)
                or not data["halt_ref"]
                or type(data.get("in_flight_count")) is not int
                or data["in_flight_count"] < 0
            ):
                raise ValueError("invalid Warden halt result")
            effective_status = (
                "uncertain" if data["in_flight_count"] else data["status"]
            )
            with self._db() as db:
                db.execute(
                    "UPDATE controller_halts SET status=?,halt_ref=? WHERE caller=? AND idem=?",
                    (effective_status, data["halt_ref"], caller, idempotency_key),
                )
                db.execute(
                    "UPDATE controller_runs SET status=? WHERE run_id=? AND status='halt_requested'",
                    (effective_status, run_id),
                )
                self._event(
                    db,
                    run_id,
                    row["stage"],
                    effective_status,
                    "warden_halt_response",
                    "Warden halt response received",
                )
            return {"status": effective_status, "halt_ref": data["halt_ref"]}
        except Exception:  # noqa: BLE001 - transport failure leaves halt uncertain
            return {"status": "uncertain", "halt_ref": halt_ref}

    async def advance(self, run_id: str):
        """Execute a queued job at most once. External work is bounded by limits."""
        if not dispatch_allowed(self.mode):
            return
        with self._db() as db:
            row = db.execute(
                "SELECT r.* FROM controller_runs r JOIN controller_jobs j USING(run_id) WHERE r.run_id=? AND r.status='pending' AND j.state='queued' AND r.halt_requested=0",
                (run_id,),
            ).fetchone()
            if not row:
                return
            if (
                db.execute(
                    "SELECT COUNT(*) FROM controller_jobs WHERE state='leased'"
                ).fetchone()[0]
                >= self.max_concurrency
            ):
                return
            # Long enough for the bounded request deadline; stale jobs never auto-resume.
            lease_until = min(
                datetime.now(UTC) + timedelta(minutes=10),
                parse_time(json.loads(row["limits_json"])["deadline_at"]),
                parse_time(json.loads(row["target_json"])["expires_at"]),
            ).isoformat()
            db.execute(
                "UPDATE controller_jobs SET state='leased',lease_until=?,attempts=attempts+1 WHERE run_id=?",
                (lease_until, run_id),
            )
            db.execute(
                "UPDATE controller_runs SET status='running',started_at=? WHERE run_id=?",
                (now(), run_id),
            )
            self._event(
                db, run_id, "DETECT", "running", "job_claimed", "Durable job claimed"
            )
        target, limits = json.loads(row["target_json"]), json.loads(row["limits_json"])
        event = json.loads(row["event_json"]) if row["event_json"] else None
        finding = json.loads(row["finding_json"]) if row["finding_json"] else None
        with self._db(readonly=True) as db:
            saved = db.execute(
                "SELECT * FROM controller_approval_checkpoints WHERE run_id=?",
                (run_id,),
            ).fetchone()
        checkpoint = (
            json.loads(saved["state_json"])
            if saved and saved["decision_json"]
            else None
        )
        requests = checkpoint["requests"] if checkpoint else 0
        deadline = min(
            parse_time(limits["deadline_at"]),
            parse_time(target["expires_at"]),
            parse_time(lease_until),
        )
        retries = checkpoint["retries"] if checkpoint else 0

        async def call(service, path, payload, suffix, executable=False):
            nonlocal requests, retries
            while True:
                if (
                    requests >= limits["max_requests"]
                    or requests >= limits["max_steps"]
                    or datetime.now(UTC) >= deadline
                ):
                    raise OrchestrationError("request limit or deadline reached")
                # Check halt and lease before each request. Mark execute in-flight first.
                self._step(
                    run_id,
                    "EXECUTE" if executable else self.get_run(run_id)["stage"],
                    "dispatch_prepared",
                    "Peer request prepared",
                    operation=(
                        {
                            "plan": payload["plan"],
                            "identity_ref": payload["identity_ref"],
                            "idempotency_key": run_id + ":" + suffix,
                        }
                        if executable
                        else None
                    ),
                    **({"inflight": 1} if executable else {}),
                )
                requests += 1
                remaining = (deadline - datetime.now(UTC)).total_seconds()
                if remaining <= 0:
                    raise OrchestrationError("deadline reached")
                try:
                    return await asyncio.wait_for(
                        self.peers.call(
                            service,
                            "POST",
                            path,
                            payload,
                            idempotency_key=run_id + ":" + suffix,
                        ),
                        timeout=remaining,
                    )
                except Exception as exc:
                    if (
                        executable
                        or not getattr(exc, "retryable", False)
                        or retries >= limits["max_retries"]
                    ):
                        raise
                    retries += 1

        try:
            if checkpoint:
                graph = checkpoint["graph"]
                plans = checkpoint["plans"]
                results = checkpoint["results"]
                start_index = checkpoint["index"]
            else:
                self._step(run_id, "LEARN", "discover_started", "Discovery requested")
                graph = GraphSnapshot.model_validate(
                    await call(
                        "discovery",
                        "/v1/discover",
                        {
                            "run_id": run_id,
                            "target_profile": target,
                            "limits": limits,
                            "approved_observation_refs": [],
                            **({"change_event": event} if event else {}),
                        },
                        "discover",
                    )
                ).model_dump()
                parse_time(graph["created_at"])
                if (
                    graph.get("target_ref") != target["target_ref"]
                    or graph.get("revision") != target["revision"]
                ):
                    raise OrchestrationError("invalid snapshot binding")
                self._step(
                    run_id,
                    "PLAN",
                    "snapshot_received",
                    "Discovery snapshot received",
                    refs=sorted(
                        {
                            ref
                            for endpoint in graph["endpoints"]
                            for ref in endpoint["evidence_refs"]
                        }
                    )[:128],
                    snapshot_json=canonical(graph),
                )
                plan_data = {
                    "run_id": run_id,
                    "target_profile": target,
                    "graph_snapshot": graph,
                    "limits": limits,
                }
                if event:
                    previous_snapshot_ref = self.previous_snapshot(
                        target, event, row["caller"]
                    )
                    impact = ImpactSet.model_validate(
                        await call(
                            "discovery",
                            "/v1/impact",
                            {
                                "previous_snapshot_ref": previous_snapshot_ref,
                                "snapshot_ref": graph["snapshot_ref"],
                                "change_event": event,
                            },
                            "impact",
                        )
                    ).model_dump()
                    if (
                        impact["target_ref"] != target["target_ref"]
                        or impact["snapshot_ref"] != graph["snapshot_ref"]
                        or impact["previous_snapshot_ref"] != previous_snapshot_ref
                    ):
                        raise OrchestrationError("invalid impact binding")
                    plan_data["impact_set"] = impact
                if finding:
                    plan_data.pop("run_id")
                    plan_data.pop("impact_set", None)
                    plan_data["finding"] = finding
                elif self.model_runtime is not None:
                    # Model output is only a bounded reference hint for Verification.
                    # Verification and Warden retain all planning and execution authority.
                    suggestion = await self.model_runtime.suggest(
                        run_id,
                        limits,
                        graph["capability_refs"],
                        stage="plan",
                        key="planner",
                    )
                    self._step(
                        run_id,
                        "PLAN",
                        "model_" + suggestion.status,
                        "Fixture model suggestion evaluated",
                    )
                    if suggestion.suggestions:
                        plan_data["suggestion_refs"] = list(suggestion.suggestions)
                response = await call(
                    "verification",
                    "/v1/retest-plan" if finding else "/v1/plan",
                    plan_data,
                    "plan",
                )
                if (
                    not isinstance(response, dict)
                    or set(response) != {"plans", "unsupported_refs", "reason_codes"}
                    or any(
                        not isinstance(response[key], list)
                        or any(not isinstance(item, str) for item in response[key])
                        for key in ("unsupported_refs", "reason_codes")
                    )
                ):
                    raise OrchestrationError("invalid plan response")
                plans = response.get("plans")
                if not isinstance(plans, list) or len(plans) > limits["max_steps"]:
                    raise OrchestrationError("invalid plan list")
                if not plans:
                    self._finish(
                        run_id,
                        "partial",
                        "PLAN",
                        "unsupported",
                        "No executable plan returned",
                    )
                    return
                results = []
                start_index = 0
            plan_ids = [plan.get("plan_id") for plan in plans if isinstance(plan, dict)]
            if len(plan_ids) != len(plans) or len(set(plan_ids)) != len(plan_ids):
                raise OrchestrationError("duplicate or invalid plan IDs")
            for plan in plans:
                required = {
                    "schema_version",
                    "plan_id",
                    "target_ref",
                    "snapshot_ref",
                    "policy_ref",
                    "invariant_ref",
                    "capability_ref",
                    "fixture_ref",
                    "oracle_ref",
                    "limits_ref",
                    "expires_at",
                    "evidence_requirements_ref",
                }
                if (
                    not isinstance(plan, dict)
                    or set(plan) != required
                    or any(not isinstance(x, str) or not x for x in plan.values())
                    or plan["schema_version"] != "1.0"
                    or plan["target_ref"] != target["target_ref"]
                    or plan["snapshot_ref"] != graph["snapshot_ref"]
                    or plan["policy_ref"] != target["policy_ref"]
                    or plan["limits_ref"] != limits["limits_ref"]
                    or parse_time(plan["expires_at"]) <= datetime.now(UTC)
                ):
                    raise OrchestrationError("invalid plan or binding")
            for index, plan in enumerate(plans):
                if index < start_index:
                    continue
                identity = target["identity_refs"][0]
                payload = {"run_id": run_id, "plan": plan, "identity_ref": identity}
                self._step(
                    run_id,
                    "EXECUTE",
                    "authorization_requested",
                    "Warden authorization requested",
                )
                decision = PolicyDecision.model_validate(
                    await call(
                        "warden",
                        "/v1/authorize",
                        payload,
                        f"authorize:{index}:resumed"
                        if checkpoint and index == start_index
                        else f"authorize:{index}",
                    )
                ).model_dump()
                parse_time(decision["evaluated_at"])
                status = decision.get("status")
                if decision.get("plan_id") != plan["plan_id"] or (
                    checkpoint
                    and index == start_index
                    and decision["plan_digest"] != saved["plan_digest"]
                ):
                    raise OrchestrationError("invalid policy decision binding")
                if status != "allowed" or decision.get("allowed") is not True:
                    if status not in {
                        "denied",
                        "awaiting_approval",
                        "halted",
                        "expired",
                    }:
                        raise OrchestrationError("invalid policy decision")
                    if status == "awaiting_approval":
                        pending = await self.peers.call(
                            "warden", "GET", f"/v1/runs/{run_id}/approvals"
                        )
                        items = pending.get("items")
                        if not isinstance(items, list) or len(items) > 100:
                            raise OrchestrationError("invalid approval list")
                        matches = [
                            item
                            for item in items
                            if isinstance(item, dict)
                            and item.get("plan_digest") == decision["plan_digest"]
                            and item.get("target_ref") == target["target_ref"]
                            and item.get("policy_ref") == target["policy_ref"]
                            and item.get("status") == "awaiting_approval"
                        ]
                        if len(matches) != 1 or not isinstance(
                            matches[0].get("approval_id"), str
                        ):
                            raise OrchestrationError("invalid pending approval binding")
                        self._await_approval(
                            run_id,
                            decision["plan_digest"],
                            matches[0]["approval_id"],
                            {
                                "graph": graph,
                                "plans": plans,
                                "index": index,
                                "results": results,
                                "requests": requests,
                                "retries": retries,
                            },
                        )
                    else:
                        self._finish(
                            run_id,
                            status,
                            "EXECUTE",
                            status,
                            "Warden did not authorize execution",
                        )
                    return
                execution = ExecutionResult.model_validate(
                    await call(
                        "warden",
                        "/v1/execute",
                        payload,
                        f"execute:{index}",
                        executable=True,
                    )
                ).model_dump()
                self._step(
                    run_id,
                    "VERIFY",
                    "execution_returned",
                    "Warden execution returned",
                    refs=execution["evidence_refs"],
                    inflight=0,
                )
                if execution.get("status") not in {"completed", "success"}:
                    self._finish(
                        run_id,
                        "partial",
                        "EXECUTE",
                        "execution_incomplete",
                        "Warden did not complete execution",
                    )
                    return
                verify_data = {
                    "run_id": run_id,
                    "plan": plan,
                    "evidence_refs": execution["evidence_refs"],
                    "revision": target["revision"],
                }
                if finding:
                    verify_data.pop("run_id")
                    verify_data["finding"] = finding
                verified = await call(
                    "verification",
                    "/v1/retest-result" if finding else "/v1/verify",
                    verify_data,
                    f"verify:{index}",
                )
                if finding:
                    result = RetestResult.model_validate(verified).model_dump()
                    parse_time(result["evaluated_at"])
                    if (
                        result["finding_id"] != finding["finding_id"]
                        or result["plan_id"] != plan["plan_id"]
                        or result["revision"] != target["revision"]
                        or not set(result["evidence_refs"])
                        <= set(execution["evidence_refs"])
                        or (
                            result["outcome"] in {"fixed", "still_present"}
                            and not result["evidence_refs"]
                        )
                    ):
                        raise OrchestrationError("invalid retest binding")
                else:
                    checked = VerifyResult.model_validate(verified).model_dump()
                    result = checked["finding"]
                    if (
                        result
                        and result["status"] == "confirmed"
                        and (
                            checked["status"] not in {"confirmed", "verified_violation"}
                            or not result["evidence_refs"]
                        )
                    ):
                        raise OrchestrationError("unsupported confirmed finding")
                if result is not None:
                    if not finding and (
                        result.get("target_ref") != target["target_ref"]
                        or result.get("revision") != target["revision"]
                        or result.get("invariant_ref") != plan["invariant_ref"]
                        or not set(result["evidence_refs"])
                        <= set(execution["evidence_refs"])
                    ):
                        raise OrchestrationError("invalid verifier result binding")
                    if not finding:
                        parse_time(result["updated_at"])
                    results.append(result)
                self._step(
                    run_id,
                    "TRIAGE",
                    "verification_received",
                    "Verifier result recorded",
                    refs=result["evidence_refs"] if result else (),
                    results_json=canonical(results),
                )
            self._step(
                run_id,
                "RETEST" if finding else "REPORT",
                "results_recorded",
                "Verified peer results persisted",
            )
            self._finish(
                run_id,
                "completed",
                "RETEST" if finding else "REPORT",
                "completed",
                "Run completed",
            )
        except asyncio.CancelledError:
            run = self.get_run(run_id)
            self._finish(
                run_id,
                "uncertain",
                run["stage"] if run else "DETECT",
                "cancelled",
                "Worker cancelled; recovery required",
            )
            raise
        except Exception:  # noqa: BLE001 - persist a safe terminal state for any failure
            with self._db() as db:
                current = db.execute(
                    "SELECT * FROM controller_runs WHERE run_id=?", (run_id,)
                ).fetchone()
                uncertain = bool(current and current["inflight"])
            run = self.get_run(run_id)
            self._finish(
                run_id,
                "uncertain" if uncertain else "failed",
                run["stage"] if run else "DETECT",
                "operation_uncertain"
                if uncertain
                else "dependency_or_validation_failure",
                "Work stopped safely",
            )
