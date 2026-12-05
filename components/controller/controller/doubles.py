"""Offline synthetic peers for standalone development; Warden never forwards."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictStr, ValidationError


class Envelope(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: StrictStr
    request_id: StrictStr
    data: dict[str, Any]


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _ref(prefix: str, value: str) -> str:
    return f"fixture-{prefix}-{hashlib.sha256(value.encode()).hexdigest()[:16]}"


def make_double(
    service: str, scenario: str = "success", state_path: str | None = None
) -> FastAPI:
    """Create isolated synthetic in-memory peer with injectable failure modes.

    No fixture accepts destination URLs or performs any outbound request.
    Scenario selection is server configuration and never request controlled.
    """
    if service not in {"discovery", "verification", "warden"} or scenario not in {
        "success",
        "denied",
        "pending",
        "incompatible",
        "invalid",
        "timeout",
        "unavailable",
        "model",
    }:
        raise ValueError("invalid fixture configuration")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    replay: dict[str, tuple[str, dict[str, Any]]] = {}
    snapshots: dict[str, dict[str, Any]] = {}
    findings: dict[str, dict[str, Any]] = {}
    halted: set[str] = set()
    approvals: dict[str, dict[str, Any]] = {}
    if state_path is not None:
        with closing(sqlite3.connect(state_path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS fixture_state (service TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )

    def fail(rid: str, status: int, code: str) -> JSONResponse:
        return JSONResponse(
            status_code=status,
            content={
                "schema_version": "1.0",
                "request_id": rid,
                "error": {
                    "code": code,
                    "message": "Synthetic peer rejected the request",
                    "retryable": status == 503,
                },
            },
        )

    @app.api_route("/v1/{path:path}", methods=["GET", "POST"])
    async def route(path: str, request: Request) -> JSONResponse:
        rid = str(uuid.uuid4())
        if scenario == "timeout":
            raise httpx.ReadTimeout("synthetic timeout")
        body: dict[str, Any] = {}
        key = None
        fingerprint = ""
        if request.method == "POST":
            try:
                envelope = Envelope.model_validate_json(await request.body())
                rid = envelope.request_id
                if envelope.schema_version != "1.0":
                    return fail(rid, 409, "INCOMPATIBLE_CONTRACT")
                body = envelope.data
                key = request.headers.get("Idempotency-Key")
                if not key or len(key) > 256:
                    return fail(rid, 400, "INVALID_REQUEST")
                fingerprint = json.dumps(
                    [path, body], sort_keys=True, separators=(",", ":"), allow_nan=False
                )
            except (ValidationError, ValueError, UnicodeError):
                return fail(rid, 400, "INVALID_SCHEMA")
        if scenario == "unavailable":
            return fail(rid, 503, "DEPENDENCY_UNAVAILABLE")
        if scenario == "incompatible":
            return JSONResponse(
                {"schema_version": "2.0", "request_id": rid, "data": {}}
            )
        if scenario == "invalid":
            return JSONResponse(
                {
                    "schema_version": "1.0",
                    "request_id": rid,
                    "data": [],
                    "unexpected": True,
                }
            )

        def apply(
            state_replay,
            state_snapshots,
            state_findings,
            state_halted,
            state_approvals,
            state_registry,
        ):
            if key is not None and key in state_replay:
                old, old_data = state_replay[key]
                if old != fingerprint:
                    return fail(rid, 409, "CONFLICT")
                return JSONResponse(
                    {"schema_version": "1.0", "request_id": rid, "data": old_data}
                )
            try:
                data = _dispatch(
                    service,
                    path,
                    request.method,
                    body,
                    state_snapshots,
                    state_findings,
                    state_halted,
                    scenario,
                    state_approvals,
                    request.headers.get("X-Local-Reviewer"),
                    state_registry,
                )
            except (KeyError, TypeError, ValueError):
                return fail(rid, 422, "INVALID_SCHEMA")
            if data is None:
                return fail(rid, 404, "NOT_FOUND")
            if key is not None:
                state_replay[key] = (fingerprint, data)
            return JSONResponse(
                {"schema_version": "1.0", "request_id": rid, "data": data}
            )

        if state_path is None:
            return apply(replay, snapshots, findings, halted, approvals, {})
        with closing(
            sqlite3.connect(state_path, timeout=10, isolation_level=None)
        ) as db:
            db.execute("BEGIN IMMEDIATE")
            stored = db.execute(
                "SELECT value FROM fixture_state WHERE service=?", (service,)
            ).fetchone()
            state = (
                json.loads(stored[0])
                if stored
                else {
                    "replay": {},
                    "snapshots": {},
                    "findings": {},
                    "halted": [],
                    "approvals": {},
                }
            )
            stored_registry = db.execute(
                "SELECT value FROM fixture_state WHERE service='registry'"
            ).fetchone()
            registry = json.loads(stored_registry[0]) if stored_registry else {}
            if (
                service == "discovery"
                and path == "discover"
                and request.method == "POST"
            ):
                run_id = body.get("run_id")
                if (
                    not isinstance(run_id, str)
                    or not isinstance(body.get("target_profile"), dict)
                    or not isinstance(body.get("limits"), dict)
                ):
                    return fail(rid, 422, "INVALID_SCHEMA")
                binding = {
                    "target_profile": body["target_profile"],
                    "limits": body["limits"],
                }
                if run_id in registry and registry[run_id] != binding:
                    return fail(rid, 409, "CONFLICT")
                registry[run_id] = binding
            state_halted = set(state["halted"])
            result = apply(
                state["replay"],
                state["snapshots"],
                state["findings"],
                state_halted,
                state["approvals"],
                registry,
            )
            state["halted"] = sorted(state_halted)
            db.execute(
                "INSERT INTO fixture_state(service,value) VALUES (?,?) ON CONFLICT(service) DO UPDATE SET value=excluded.value",
                (service, json.dumps(state, sort_keys=True, separators=(",", ":"))),
            )
            db.execute(
                "INSERT INTO fixture_state(service,value) VALUES ('registry',?) ON CONFLICT(service) DO UPDATE SET value=excluded.value",
                (json.dumps(registry, sort_keys=True, separators=(",", ":")),),
            )
            db.commit()
            return result

    return app


def _required(
    body: dict[str, Any],
    required: set[str],
    optional: set[str] | frozenset[str] = frozenset(),
) -> None:
    if not required <= set(body) or set(body) - required - optional:
        raise ValueError("invalid fields")


def _dispatch(
    service: str,
    path: str,
    method: str,
    body: dict[str, Any],
    snapshots: dict[str, dict[str, Any]],
    findings: dict[str, dict[str, Any]],
    halted: set[str],
    scenario: str,
    approvals: dict[str, dict[str, Any]],
    reviewer: str | None,
    registry: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    parts = path.split("/")
    if method == "GET" and path in {"health", "capabilities"}:
        return {
            "mode": "standalone",
            "revision": "synthetic-fixture",
            "contract_version": "1.0",
            "ready": True,
            "capabilities": [service + "-fixture"],
        }
    if service == "discovery" and method == "POST" and path == "discover":
        _required(
            body,
            {"run_id", "target_profile", "limits", "approved_observation_refs"},
            {"change_event"},
        )
        target = body["target_profile"]
        if (
            not isinstance(body["run_id"], str)
            or not isinstance(target, dict)
            or not isinstance(body["limits"], dict)
            or not isinstance(body["approved_observation_refs"], list)
        ):
            raise ValueError("invalid discovery input")
        snapshot_ref = _ref("snapshot", body["run_id"])
        snapshot = {
            "snapshot_ref": snapshot_ref,
            "target_ref": target["target_ref"],
            "revision": target["revision"],
            "created_at": _now(),
            "endpoints": [],
            "nodes": [],
            "edges": [],
            "capability_refs": ["fixture-capability"] if scenario == "model" else [],
            "observation_refs": [],
        }
        snapshots[snapshot_ref] = snapshot
        return snapshot
    if (
        service == "discovery"
        and method == "GET"
        and len(parts) == 2
        and parts[0] == "snapshots"
    ):
        return snapshots.get(parts[1])
    if service == "discovery" and method == "POST" and path == "impact":
        _required(body, {"previous_snapshot_ref", "snapshot_ref", "change_event"})
        snapshot = snapshots[body["snapshot_ref"]]
        return {
            "target_ref": snapshot["target_ref"],
            "previous_snapshot_ref": body["previous_snapshot_ref"],
            "snapshot_ref": snapshot["snapshot_ref"],
            "affected_refs": [],
            "evidence_refs": [],
            "completeness": "unknown",
        }
    if (
        service == "verification"
        and method == "POST"
        and path in {"plan", "retest-plan"}
    ):
        if path == "plan":
            _required(
                body,
                {"run_id", "target_profile", "graph_snapshot", "limits"},
                {"impact_set", "suggestion_refs"},
            )
        else:
            _required(body, {"finding", "graph_snapshot", "target_profile", "limits"})
        target, graph, limits = (
            body["target_profile"],
            body["graph_snapshot"],
            body["limits"],
        )
        if (
            graph["target_ref"] != target["target_ref"]
            or graph["revision"] != target["revision"]
        ):
            raise ValueError("snapshot mismatch")
        plan = {
            "schema_version": "1.0",
            "plan_id": _ref("plan", graph["snapshot_ref"]),
            "target_ref": target["target_ref"],
            "snapshot_ref": graph["snapshot_ref"],
            "policy_ref": target["policy_ref"],
            "invariant_ref": "fixture-invariant",
            "capability_ref": "fixture-capability",
            "fixture_ref": "fixture-only",
            "oracle_ref": "fixture-oracle",
            "limits_ref": limits["limits_ref"],
            "expires_at": limits["deadline_at"],
            "evidence_requirements_ref": "fixture-evidence-v1",
        }
        return {"plans": [plan], "unsupported_refs": [], "reason_codes": []}
    if service == "warden" and method == "POST" and path in {"authorize", "execute"}:
        _required(body, {"run_id", "plan", "identity_ref"})
        plan, run = body["plan"], body["run_id"]
        if (
            not isinstance(plan, dict)
            or plan.get("fixture_ref") != "fixture-only"
            or not isinstance(run, str)
            or not isinstance(body["identity_ref"], str)
        ):
            raise ValueError("fixture-only plan required")
        bound = registry.get(run)
        if bound is not None:
            target, limits = bound["target_profile"], bound["limits"]
            if (
                plan["target_ref"] != target["target_ref"]
                or plan["policy_ref"] != target["policy_ref"]
                or plan["limits_ref"] != limits["limits_ref"]
                or body["identity_ref"] not in target["identity_refs"]
                or plan["snapshot_ref"] != _ref("snapshot", run)
                or datetime.fromisoformat(target["expires_at"]) <= datetime.now(UTC)
                or datetime.fromisoformat(limits["deadline_at"]) <= datetime.now(UTC)
                or datetime.fromisoformat(plan["expires_at"]) <= datetime.now(UTC)
            ):
                raise ValueError("fixture binding invalid or expired")
        binding = {
            "run_id": run,
            "identity_ref": body["identity_ref"],
            "plan": plan,
            "resolved": bound,
        }
        digest = hashlib.sha256(
            json.dumps(
                binding, sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode()
        ).hexdigest()
        approval_id = _ref("approval", run + ":" + plan["plan_id"])
        existing = approvals.get(approval_id)
        if existing and existing["plan_digest"] != digest:
            raise ValueError("fixture approval binding changed")
        if path == "authorize":
            status = (
                "halted"
                if run in halted
                else {"denied": "denied", "pending": "awaiting_approval"}.get(
                    scenario, "allowed"
                )
            )
            if status == "awaiting_approval" and existing:
                if existing["status"] == "approve":
                    status = "allowed"
                elif existing["status"] != "awaiting_approval":
                    status = "denied"
            if status == "awaiting_approval" and not existing:
                approvals[approval_id] = {
                    "approval_id": approval_id,
                    "plan_digest": digest,
                    "target_ref": plan["target_ref"],
                    "policy_ref": plan["policy_ref"],
                    "expires_at": plan["expires_at"],
                    "status": "awaiting_approval",
                    "run_id": run,
                }
            return {
                "decision_id": _ref("decision", run),
                "plan_id": plan["plan_id"],
                "plan_digest": digest,
                "allowed": status == "allowed",
                "status": status,
                "reason_code": "fixture_" + status,
                "audit_ref": _ref("audit", run),
                "evaluated_at": _now(),
            }
        approved_pending = (
            scenario == "pending"
            and existing
            and existing["status"] == "approve"
            and existing["plan_digest"] == digest
            and datetime.fromisoformat(existing["expires_at"]) > datetime.now(UTC)
        )
        if (
            run in halted
            or scenario == "denied"
            or (scenario == "pending" and not approved_pending)
        ):
            return {
                "status": "halted" if run in halted else "denied",
                "reason_code": "fixture_not_executed",
                "evidence_refs": [],
                "audit_refs": [],
            }
        if approved_pending and existing is not None:
            existing["status"] = "consumed"
        # This returns synthetic references only. It has no transport or target access.
        return {
            "status": "completed",
            "reason_code": "fixture_only",
            "evidence_refs": [_ref("evidence", run)],
            "audit_refs": [_ref("audit", run)],
        }
    if service == "verification" and method == "POST" and path == "verify":
        _required(body, {"run_id", "plan", "evidence_refs", "revision"})
        plan = body["plan"]
        if not body["evidence_refs"] or not all(
            isinstance(e, str) and e.startswith("fixture-evidence-")
            for e in body["evidence_refs"]
        ):
            return {
                "finding": None,
                "status": "inconclusive",
                "reason_code": "insufficient_evidence",
            }
        fid = _ref("finding", body["run_id"])
        finding = {
            "finding_id": fid,
            "fingerprint": fid,
            "target_ref": plan["target_ref"],
            "revision": body["revision"],
            "invariant_ref": plan["invariant_ref"],
            "title": "Synthetic fixture candidate",
            "status": "inconclusive",
            "severity": "unknown",
            "confidence": None,
            "evidence_refs": body["evidence_refs"],
            "owner_ref": None,
            "business_impact": "Synthetic fixture only",
            "suggested_fix": "Review only",
            "updated_at": _now(),
        }
        findings[fid] = finding
        return {
            "finding": finding,
            "status": "inconclusive",
            "reason_code": "fixture_only",
        }
    if (
        service == "verification"
        and method == "GET"
        and len(parts) == 2
        and parts[0] == "findings"
    ):
        return findings.get(parts[1])
    if service == "verification" and method == "POST" and path == "retest-result":
        _required(body, {"finding", "plan", "evidence_refs", "revision"})
        return {
            "retest_id": _ref(
                "retest", body["finding"]["finding_id"] + body["revision"]
            ),
            "finding_id": body["finding"]["finding_id"],
            "revision": body["revision"],
            "plan_id": body["plan"]["plan_id"],
            "outcome": "inconclusive",
            "evidence_refs": body["evidence_refs"],
            "evaluated_at": _now(),
            "reason_code": "fixture_only",
        }
    if service == "warden" and len(parts) == 3 and parts[0] == "runs":
        run = parts[1]
        if method == "POST" and parts[2] == "halt":
            _required(body, {"reason_code"})
            halted.add(run)
            return {
                "halt_ref": _ref("halt", run),
                "status": "halted",
                "in_flight_count": 0,
            }
        if method == "GET" and parts[2] == "approvals":
            items = [
                {k: v for k, v in item.items() if k != "run_id"}
                for item in approvals.values()
                if item["run_id"] == run
            ]
            return {"items": items, "next_cursor": None}
        if method == "GET" and parts[2] == "audit":
            return {"items": [], "next_cursor": None}
    if (
        service == "warden"
        and method == "POST"
        and len(parts) == 3
        and parts[0] == "approvals"
        and parts[2] == "decision"
    ):
        _required(body, {"decision", "plan_digest", "reason_code"})
        approval = approvals[parts[1]]
        if (
            not reviewer
            or len(reviewer) > 256
            or body["decision"] not in {"approve", "deny"}
            or body["plan_digest"] != approval["plan_digest"]
            or approval["status"] != "awaiting_approval"
        ):
            raise ValueError("fixture approval rejected")
        if datetime.fromisoformat(approval["expires_at"]) <= datetime.now(UTC):
            raise ValueError("fixture approval expired")
        approval["status"] = body["decision"]
        return {
            "approval_id": approval["approval_id"],
            "plan_digest": approval["plan_digest"],
            "target_ref": approval["target_ref"],
            "policy_ref": approval["policy_ref"],
            "reviewer_ref": reviewer,
            "decision": body["decision"],
            "expires_at": approval["expires_at"],
            "reason_code": body["reason_code"],
        }
    if (
        service == "warden"
        and method == "GET"
        and len(parts) == 4
        and parts[0] == "runs"
        and parts[2:] == ["audit", "verification"]
    ):
        return {
            "integrity": "unknown",
            "record_count": 0,
            "checked_at": _now(),
            "completeness": "unknown",
        }
    return None
