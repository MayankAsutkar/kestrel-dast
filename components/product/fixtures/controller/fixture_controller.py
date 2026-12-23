"""STANDALONE FIXTURE — NOT LIVE.

A local, loopback-only double of the Controller operator API (Contract V1)
used to develop and test the product without a running Controller. It:

* returns deterministic synthetic records only (IDs prefixed ``fx-``, events
  ``source="fixture"``, usage ``measurement_source="fixture"``);
* reports ``mode="standalone_fixture"`` so an integrated product refuses it;
* never forwards traffic anywhere and has no network client at all;
* supports the scenarios ``valid``, ``empty``, ``delayed``, ``denied``,
  ``malformed``, ``unavailable`` and ``stale_version``.

It is a development test double, not a completed upstream service. Nothing it
returns is evidence of a security assessment.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

SCENARIOS = {"valid", "empty", "delayed", "denied", "malformed", "unavailable", "stale_version", "not_ready"}
STAGES = [
    ("DETECT", "pending", "run_accepted", "Run accepted by fixture controller"),
    ("DISCOVER", "running", "snapshot_received", "Fixture discovery snapshot received"),
    ("PLAN", "running", "plan_received", "Fixture verification plan received"),
    ("POLICY_CHECK", "awaiting_approval", "awaiting_approval", "Fixture Warden requires review"),
    ("EXECUTE", "running", "execution_returned", "Fixture execution returned"),
    ("VERIFY", "running", "verification_received", "Fixture verifier result recorded"),
    ("TRIAGE", "running", "triage_complete", "Fixture findings triaged"),
    ("REPORT", "completed", "run_complete", "Fixture run complete"),
]
APPROVAL_STAGE = 3
SESSION_ADMISSION_LIMIT = 60
SESSION_ADMISSION_WINDOW_SECONDS = 60
TERMINAL = {"completed", "halted", "denied", "uncertain", "failed"}


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def now() -> str:
    return iso(datetime.now(UTC))


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass
class FixtureRun:
    run_id: str
    target_ref: str
    revision: str
    limits_ref: str
    created: float
    kind: str = "scan"
    retest: dict | None = None
    step: int = 0
    status: str = "pending"
    events: list[dict] = field(default_factory=list)
    approval_decided: str | None = None
    halted: bool = False
    started_at: str | None = None
    ended_at: str | None = None
    stage_at: dict[str, str] = field(default_factory=dict)


class FixtureState:
    def __init__(self, scenario: str, tokens: dict, step_seconds: float, delay: float):
        if scenario not in SCENARIOS:
            raise ValueError("unknown fixture scenario")
        self.scenario = scenario
        self.tokens = tokens
        self.step_seconds = step_seconds
        self.delay = delay
        self.targets: dict[str, dict] = {}
        self.runs: dict[str, FixtureRun] = {}
        self.deployments: dict[str, dict] = {}
        self.idempotency: dict[tuple, tuple[str, dict]] = {}
        self.mutations = 0
        self.reads = 0
        self.counter = 0
        self.lock = threading.Lock()
        self.admission_started = time.monotonic()
        self.admission_attempts = 0


def _error(
    request_id: str, status: int, code: str, message: str, version: str = "1.0", retryable: bool | None = None
):
    return JSONResponse(
        {
            "schema_version": version,
            "request_id": request_id,
            "error": {
                "code": code,
                "message": message,
                "retryable": status >= 500 if retryable is None else retryable,
            },
        },
        status_code=status,
    )


def create_fixture_app(
    scenario: str = "valid",
    tokens: dict | None = None,
    step_seconds: float = 1.5,
    delay: float = 2.0,
    retest_outcome: str = "fixed",
    *,
    simulate_revision: bool = False,
) -> FastAPI:
    if retest_outcome not in {"fixed", "still_present", "inconclusive"}:
        raise ValueError("unknown synthetic retest outcome")
    state = FixtureState(scenario, tokens or {}, step_seconds, delay)
    app = FastAPI(title="Kestrel fixture controller (NOT LIVE)", docs_url=None, redoc_url=None)
    app.state.fixture = state

    def version() -> str:
        return "0.9" if state.scenario == "stale_version" else "1.0"

    def ok(request: Request, data) -> JSONResponse:
        rid = request.headers.get("x-request-id", "fixture")[:128] or "fixture"
        return JSONResponse({"schema_version": version(), "request_id": rid, "data": data})

    def fail(
        request: Request, status: int, code: str, message: str, retryable: bool | None = None
    ) -> JSONResponse:
        rid = request.headers.get("x-request-id", "fixture")[:128] or "fixture"
        return _error(rid, status, code, message, version(), retryable)

    def principal(request: Request) -> dict | None:
        auth = request.headers.get("authorization", "")
        if not auth.startswith("Bearer "):
            return None
        return state.tokens.get(auth[7:])

    async def gate(request: Request, role: str | None):
        """Common scenario behaviour. Returns a response to short-circuit."""
        if state.scenario == "delayed":
            await asyncio.sleep(state.delay)
        if state.scenario == "unavailable":
            return fail(request, 503, "dependency_unavailable", "Fixture controller unavailable")
        if role is None:
            return None
        who = principal(request)
        if who is None:
            return fail(request, 401, "unauthenticated", "Authentication required")
        if state.scenario == "denied" or role not in who["roles"]:
            return fail(request, 403, "denied", "Role or target not permitted")
        return None

    # ------------------------------------------------------------- data

    def endpoints(target_ref: str) -> list[dict]:
        base = datetime(2026, 11, 20, tzinfo=UTC)
        return [
            {
                "endpoint_ref": "fx-ep-bookings-read",
                "method": "GET",
                "route_template": "/api/bookings/{booking_id}",
                "roles": ["agency_admin", "agent"],
                "first_seen": iso(base),
                "last_seen": iso(base + timedelta(days=15)),
                "sources": ["browser", "har"],
                "classification": "active",
                "evidence_refs": ["fx-evidence-obs-1", "fx-evidence-obs-2"],
                "traffic_window_days": 30,
                "reachable": True,
                "auth_exposure": "required",
                "data_categories": ["booking_reference", "synthetic_traveller_name"],
                "version_risk": "known",
                "owner_ref": "fx-owner-booking-svc",
                "recommendation": "Keep; covered by agency-isolation invariant (synthetic).",
            },
            {
                "endpoint_ref": "fx-ep-quotes-create",
                "method": "POST",
                "route_template": "/api/quotes",
                "roles": ["agent"],
                "first_seen": iso(base),
                "last_seen": iso(base + timedelta(days=15)),
                "sources": ["browser"],
                "classification": "active",
                "evidence_refs": ["fx-evidence-obs-3"],
                "traffic_window_days": 30,
                "reachable": True,
                "auth_exposure": "required",
                "data_categories": ["synthetic_fare"],
                "version_risk": "known",
                "owner_ref": "fx-owner-pricing-svc",
                "recommendation": "Keep; bind price integrity invariant when approved.",
            },
            {
                "endpoint_ref": "fx-ep-v1-bookings",
                "method": "GET",
                "route_template": "/api/v1/bookings/{booking_id}",
                "roles": [],
                "first_seen": iso(base - timedelta(days=200)),
                "last_seen": iso(base - timedelta(days=95)),
                "sources": ["traffic"],
                "classification": "zombie",
                "evidence_refs": ["fx-evidence-log-window-30d"],
                "traffic_window_days": 30,
                "reachable": True,
                "auth_exposure": "not_required",
                "data_categories": ["booking_reference"],
                "version_risk": "known",
                "owner_ref": None,
                "recommendation": "Restrict or decommission after owner review (synthetic).",
            },
            {
                "endpoint_ref": "fx-ep-debug-config",
                "method": "GET",
                "route_template": "/api/internal/debug/config",
                "roles": ["agent"],
                "first_seen": iso(base + timedelta(days=10)),
                "last_seen": iso(base + timedelta(days=14)),
                "sources": ["js", "traffic"],
                "classification": "shadow",
                "evidence_refs": ["fx-evidence-bundle-diff"],
                "traffic_window_days": 30,
                "reachable": None,
                "auth_exposure": "unknown",
                "data_categories": [],
                "version_risk": "unknown",
                "owner_ref": None,
                "recommendation": "Identify owner; assess before any use (synthetic).",
            },
            {
                "endpoint_ref": "fx-ep-refunds",
                "method": "POST",
                "route_template": "/api/refunds",
                "roles": ["agency_admin"],
                "first_seen": iso(base + timedelta(days=12)),
                "last_seen": None,
                "sources": ["js"],
                "classification": "unknown",
                "evidence_refs": ["fx-evidence-bundle-diff"],
                "traffic_window_days": None,
                "reachable": None,
                "auth_exposure": "unknown",
                "data_categories": [],
                "version_risk": "unknown",
                "owner_ref": None,
                "recommendation": "No traffic history supplied; classification unknown.",
            },
        ]

    def snapshot(run: FixtureRun) -> dict:
        eps = endpoints(run.target_ref)
        return {
            "snapshot_ref": f"fx-snapshot-{run.run_id}",
            "target_ref": run.target_ref,
            "revision": run.revision,
            "created_at": run.stage_at.get("DISCOVER", now()),
            "endpoints": eps,
            "nodes": [
                {
                    "id": "fx-agency-a",
                    "kind": "agency",
                    "evidence_refs": ["fx-evidence-obs-1"],
                    "confidence": 1.0,
                },
                {
                    "id": "fx-agency-b",
                    "kind": "agency",
                    "evidence_refs": ["fx-evidence-obs-2"],
                    "confidence": 1.0,
                },
                {
                    "id": "fx-role-agent",
                    "kind": "role",
                    "evidence_refs": ["fx-evidence-obs-1"],
                    "confidence": 0.9,
                },
                {
                    "id": "fx-resource-booking",
                    "kind": "resource",
                    "evidence_refs": ["fx-evidence-obs-1"],
                    "confidence": 0.8,
                },
            ]
            + [
                {
                    "id": e["endpoint_ref"],
                    "kind": "endpoint",
                    "evidence_refs": e["evidence_refs"],
                    "confidence": None,
                }
                for e in eps
            ],
            "edges": [
                {
                    "source_ref": "fx-agency-a",
                    "target_ref": "fx-resource-booking",
                    "relation": "owns",
                    "evidence_refs": ["fx-evidence-obs-1"],
                    "confidence": 0.95,
                },
                {
                    "source_ref": "fx-role-agent",
                    "target_ref": "fx-ep-bookings-read",
                    "relation": "calls",
                    "evidence_refs": ["fx-evidence-obs-2"],
                    "confidence": 0.9,
                },
                {
                    "source_ref": "fx-ep-quotes-create",
                    "target_ref": "fx-ep-bookings-read",
                    "relation": "precedes",
                    "evidence_refs": [],
                    "confidence": None,
                },
                {
                    "source_ref": "fx-ep-bookings-read",
                    "target_ref": "fx-resource-booking",
                    "relation": "reads",
                    "evidence_refs": ["fx-evidence-obs-1"],
                    "confidence": 0.85,
                },
            ],
            "capability_refs": ["fx-capability-ownership-check"],
            "observation_refs": ["fx-evidence-obs-1", "fx-evidence-obs-2", "fx-evidence-obs-3"],
        }

    def findings(run: FixtureRun) -> list[dict]:
        if state.scenario == "empty" or "VERIFY" not in run.stage_at:
            return []
        stamp = run.stage_at["VERIFY"]
        if run.kind == "retest":
            return []
        base = {
            "target_ref": run.target_ref,
            "revision": run.revision,
            "updated_at": stamp,
        }
        return [
            {
                **base,
                "finding_id": f"fx-finding-{run.run_id}-1",
                "fingerprint": "fx-fp-agency-isolation-bookings",
                "invariant_ref": "BI-01-agency-isolation",
                "title": "Cross-agency booking read violates agency isolation (synthetic fixture)",
                "status": "confirmed",
                "severity": "high",
                "confidence": 0.95,
                "evidence_refs": [
                    "fx-evidence-exec-1",
                    "fx-evidence-control-owner",
                    "fx-evidence-control-negative",
                ],
                "owner_ref": "fx-owner-booking-svc",
                "business_impact": "Synthetic: agency B's marked booking was visible to an agency A identity in the fixture lab.",
                "suggested_fix": "Resolve bookings by (booking_id, caller agency); return 404 for foreign IDs; add a two-agency regression test.",
            },
            {
                **base,
                "finding_id": f"fx-finding-{run.run_id}-2",
                "fingerprint": "fx-fp-quote-total",
                "invariant_ref": "BI-04-authoritative-price",
                "title": "Quote total mismatch <img src=x onerror=alert('fixture-xss')> (synthetic untrusted text)",
                "status": "candidate",
                "severity": "unknown",
                "confidence": None,
                "evidence_refs": ["fx-evidence-exec-2"],
                "owner_ref": None,
                "business_impact": "Candidate only; no deterministic oracle result. <script>alert(1)</script>",
                "suggested_fix": "Await verification. Authorization: Bearer fixture-should-be-redacted",
            },
            {
                **base,
                "finding_id": f"fx-finding-{run.run_id}-3",
                "fingerprint": "fx-fp-refund-conservation",
                "invariant_ref": "BI-07-refund-conservation",
                "title": "Refund conservation check inconclusive — mock ledger unavailable (synthetic)",
                "status": "inconclusive",
                "severity": "unknown",
                "confidence": None,
                "evidence_refs": [],
                "owner_ref": None,
                "business_impact": "Not assessed; inconclusive is not evidence of security.",
                "suggested_fix": "Provide the approved mock ledger fixture and retest.",
            },
            {
                **base,
                "finding_id": f"fx-finding-{run.run_id}-4",
                "fingerprint": "fx-fp-role-escalation",
                "invariant_ref": "BI-02-role-hierarchy",
                "title": "Sub-agent identity reached admin-only route (synthetic, awaiting human review)",
                "status": "review_required",
                "severity": "high",
                "confidence": 0.7,
                "evidence_refs": ["fx-evidence-exec-3"],
                "owner_ref": "fx-owner-identity-svc",
                "business_impact": "Synthetic: high-severity escalation requires reviewer sign-off before reporting.",
                "suggested_fix": "Enforce role hierarchy server-side on the admin route.",
            },
        ]

    def audit_records(run: FixtureRun) -> list[dict]:
        if state.scenario == "empty" or "EXECUTE" not in run.stage_at:
            return []
        stamp = run.stage_at["EXECUTE"]
        raw = [
            ("fx-dest-out-of-scope", "denied", "out_of_scope", None),
            ("fx-dest-lab-target", "forwarded", "allowed", 200),
            ("fx-dest-lab-target", "forwarded", "allowed", 404),
            ("fx-dest-lab-payments", "denied", "prohibited_side_effect", None),
        ]
        records, previous = [], "0" * 64
        for i, (dest, decision, reason, status) in enumerate(raw, start=1):
            rec = {
                "audit_ref": f"fx-audit-{run.run_id}-{i}",
                "run_id": run.run_id,
                "plan_id": f"fx-plan-{run.run_id}",
                "sequence": i,
                "occurred_at": stamp,
                "destination_ref": dest,
                "decision": decision,
                "reason_code": reason,
                "response_status": status,
                "previous_hash": previous,
            }
            rec["hash"] = digest(rec)
            previous = rec["hash"]
            records.append(rec)
        return records

    def verify_chain(records: list[dict]) -> str:
        if not records:
            return "unknown"
        previous = "0" * 64
        for rec in records:
            body = {k: v for k, v in rec.items() if k != "hash"}
            if rec["previous_hash"] != previous or digest(body) != rec["hash"]:
                return "invalid"
            previous = rec["hash"]
        return "valid"

    def usage(run: FixtureRun) -> dict:
        if run.limits_ref == "fixture-model-limits" and state.scenario != "empty":
            return {
                "run_id": run.run_id,
                "model_calls": 3,
                "input_tokens": 1800,
                "output_tokens": 240,
                "cached_tokens": 0,
                "actual_minor": 120,
                "reserved_minor": 40,
                "uncertain_minor": 15,
                "currency": "INR",
                "pricing_ref": "fx-pricing-synthetic-v1",
                "mode": "cloud",
                "measurement_source": "fixture",
            }
        return {
            "run_id": run.run_id,
            "model_calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "cached_tokens": 0,
            "actual_minor": 0,
            "reserved_minor": 0,
            "uncertain_minor": 0,
            "currency": "INR",
            "pricing_ref": None,
            "mode": "rule_only",
            "measurement_source": "fixture",
        }

    # ------------------------------------------------------ progression

    def emit(run: FixtureRun, stage: str, status: str, reason: str, summary: str, refs=()):
        run.events.append(
            {
                "event_id": f"fx-event-{run.run_id}-{len(run.events) + 1}",
                "run_id": run.run_id,
                "seq": len(run.events) + 1,
                "occurred_at": now(),
                "stage": stage,
                "status": status,
                "reason_code": reason,
                "evidence_refs": list(refs),
                "source": "fixture",
                "summary": summary,
            }
        )

    def progress(run: FixtureRun) -> None:
        """Advance by elapsed fixture time only (reads never cause a step)."""
        if run.status in TERMINAL or run.halted:
            return
        limit = 1 if state.scenario == "empty" else len(STAGES)
        if state.step_seconds <= 0:
            due = limit
        else:
            due = min(limit, 1 + int((time.monotonic() - run.created) / state.step_seconds))
        while run.step < due:
            if run.step == APPROVAL_STAGE + 1 and run.approval_decided is None:
                return
            stage, status, reason, summary = STAGES[run.step]
            refs = []
            if run.retest and stage == "REPORT":
                # A scripted example only. Never infer a fix from an empty findings list.
                result = run.retest
                outcome = (
                    retest_outcome if result["invariant_ref"] == "BI-01-agency-isolation" else "inconclusive"
                )
                if outcome != "inconclusive":
                    refs = [f"fx-evidence-retest-{run.run_id}"]
                result.update(outcome=outcome, evidence_refs=refs)
                reason = f"fixture_retest_{outcome}"
                summary = (
                    f"Synthetic retest of {result['finding_id']}: {outcome.replace('_', ' ')} "
                    f"({result['previous_revision'][:128]} → {run.revision[:128]}). "
                    "Scripted fixture outcome only."
                )
            if stage == "POLICY_CHECK" and run.kind == "retest":
                run.approval_decided = "approve"
                status, reason, summary = "running", "policy_allowed", "Fixture Warden allowed retest plan"
            emit(run, stage, status, reason, summary, refs)
            run.stage_at[stage] = run.events[-1]["occurred_at"]
            run.status = status
            run.step += 1
            if run.step == 1:
                run.started_at = run.events[0]["occurred_at"]
            if status == "awaiting_approval":
                return
        if run.step >= len(STAGES):
            run.status = "completed"
            run.ended_at = run.events[-1]["occurred_at"]
            # The hosted fixture has no CI publisher. Simulate one transition
            # without granting the browser a deployer role or changing retest checks.
            if simulate_revision and run.kind == "scan" and run.revision == "r1":
                target = state.targets[run.target_ref]
                if target["revision"] == "r1":
                    event_id = f"fx-deploy-{run.run_id}"
                    state.deployments[event_id] = {
                        "event_id": event_id,
                        "source": "deploy",
                        "target_ref": run.target_ref,
                        "previous_revision": "r1",
                        "revision": "r2",
                    }
                    target["revision"] = "r2"
                    emit(
                        run,
                        "REPORT",
                        "completed",
                        "synthetic_deploy",
                        "Synthetic deployment advanced this lab to r2. Request a retest against r2.",
                    )

    def malformed(kind: str):
        return {
            "run": {"run_id": 7, "status": None},
            "events": {"items": [{"seq": "one", "summary": None}], "next_cursor": None},
            "findings": {
                "items": [{"finding_id": "fx-bad", "severity": "catastrophic"}],
                "next_cursor": None,
            },
            "inventory": {"snapshot_ref": "fx-bad", "endpoints": "not-a-list"},
            "usage": {"run_id": "fx-bad", "actual_minor": -5},
            "audit": {"items": [], "next_cursor": None},
            "approvals": {"items": [{"approval_id": "fx", "plan_digest": "nothex"}], "next_cursor": None},
            "retest": {"items": [{"outcome": "invalid"}]},
            "post": {"unexpected": True},
        }[kind]

    def get_run(run_id: str) -> FixtureRun | None:
        run = state.runs.get(run_id)
        if run:
            progress(run)
        return run

    # ------------------------------------------------------------ routes

    @app.get("/v1/health")
    async def health(request: Request):
        if (resp := await gate(request, None)) is not None:
            return resp
        return ok(
            request,
            {
                "mode": "standalone_fixture",
                "revision": "fixture",
                "contract_version": "1.0",
                "ready": state.scenario != "not_ready",
            },
        )

    @app.get("/v1/capabilities")
    async def capabilities(request: Request):
        if (resp := await gate(request, None)) is not None:
            return resp
        return ok(
            request,
            {
                "mode": "standalone_fixture",
                "revision": "fixture",
                "contract_version": "1.0",
                "ready": state.scenario != "not_ready",
                "capabilities": ["fixture_controller", "synthetic_data_only"],
            },
        )

    @app.get("/v1/session")
    @app.get("/v1/auth/session")
    async def validate_session(request: Request):
        # Fixture-only process-local budget; no operational credentials here.
        with state.lock:
            current = time.monotonic()
            if current - state.admission_started >= SESSION_ADMISSION_WINDOW_SECONDS:
                state.admission_started = current
                state.admission_attempts = 0
            if state.admission_attempts >= SESSION_ADMISSION_LIMIT:
                response = fail(request, 429, "rate_limited", "Sign-in temporarily limited", retryable=True)
                response.headers["Retry-After"] = str(SESSION_ADMISSION_WINDOW_SECONDS)
                return response
            state.admission_attempts += 1
        if (resp := await gate(request, None)) is not None:
            return resp
        who = principal(request)
        if who is None or not any(role in {"viewer", "operator", "reviewer"} for role in who["roles"]):
            return fail(request, 401, "unauthenticated", "Authentication required")
        data = {"authenticated": True}
        if request.url.path == "/v1/auth/session":
            data["mode"] = "standalone_fixture"
        response = ok(request, data)
        response.headers["Cache-Control"] = "no-store"
        return response

    if simulate_revision:

        @app.get("/v1/fixture/workspace")
        async def demo_workspace(request: Request):
            if (resp := await gate(request, "viewer")) is not None:
                return resp
            # One hosted operator, one in-memory fixture. Do not advance runs on this read.
            with state.lock:
                revisions = {ref: item["revision"] for ref, item in state.targets.items()}
                return ok(request, {"revisions": revisions, "run_ids": list(state.runs)[-50:][::-1]})

    @app.get("/v1/candidate/runs/{run_id}")
    async def candidate_unavailable(request: Request, run_id: str):
        if (resp := await gate(request, "viewer")) is not None:
            return resp
        return fail(
            request,
            501,
            "unsupported_feature",
            "Candidate V1.1 projection is unavailable in the standalone V1 fixture",
            retryable=False,
        )

    async def read_body(request: Request) -> dict | None:
        try:
            body = json.loads(await request.body())
        except ValueError:
            return None
        if (
            not isinstance(body, dict)
            or body.get("schema_version") != "1.0"
            or not isinstance(body.get("data"), dict)
        ):
            return None
        return body["data"]

    def idempotent(request: Request, who: dict, op: str, data: dict):
        key = request.headers.get("idempotency-key")
        if not key:
            return None, fail(request, 400, "invalid_request", "Idempotency-Key required")
        slot = (who["identity_ref"], op, key)
        prior = state.idempotency.get(slot)
        if prior:
            if prior[0] != digest(data):
                return None, fail(request, 409, "conflict", "Idempotency key reused with different input")
            return prior[1], None
        return slot, None

    async def mutation(request: Request, role: str, op: str, handler):
        if (resp := await gate(request, role)) is not None:
            return resp
        if state.scenario == "malformed":
            return ok(request, malformed("post"))
        who = principal(request)
        data = await read_body(request)
        if data is None:
            return fail(request, 400, "invalid_schema", "Invalid envelope")
        with state.lock:
            slot, resp = idempotent(request, who, op, data)
            if resp is not None:
                return resp
            if isinstance(slot, dict):
                return ok(request, slot)
            result = handler(data, who)
            if isinstance(result, JSONResponse):
                return result
            state.idempotency[slot] = (digest(data), result)
            state.mutations += 1
            return ok(request, result)

    @app.post("/v1/targets")
    async def targets(request: Request):
        def handle(data, who):
            required = {
                "target_ref",
                "policy_ref",
                "revision",
                "identity_refs",
                "expires_at",
                "environment",
                "authorized",
            }
            if set(data) != required:
                return fail(request, 400, "invalid_schema", "TargetProfile fields mismatch")
            if data["environment"] != "synthetic_lab":
                return fail(request, 403, "denied", "Fixture accepts synthetic labs only")
            if not data["authorized"]:
                return fail(request, 422, "expired", "Target authorization invalid")
            existing = state.targets.get(data["target_ref"])
            if existing and existing != data:
                return fail(request, 409, "conflict", "Target already registered")
            state.targets[data["target_ref"]] = dict(data)
            return {"target_ref": data["target_ref"], "readiness": "registered"}

        return await mutation(request, "operator", "targets", handle)

    @app.post("/v1/events/deploy")
    async def deploy(request: Request):
        def handle(data, who):
            target = state.targets.get(data.get("target_ref", ""))
            if target is None:
                return fail(request, 404, "not_found", "Target not registered")
            if data.get("source") != "deploy" or data.get("previous_revision") != target["revision"]:
                return fail(request, 409, "conflict", "Stale target revision")
            if data.get("event_id") in state.deployments:
                return {"event_id": data["event_id"], "duplicate": True}
            target["revision"] = data["revision"]
            state.deployments[data["event_id"]] = data
            return {"event_id": data["event_id"], "duplicate": False}

        return await mutation(request, "deployer", "deploy", handle)

    def new_run(target_ref: str, revision: str, limits_ref: str, finding: dict | None = None) -> FixtureRun:
        state.counter += 1
        run = FixtureRun(
            run_id=f"fx-run-{state.counter:04d}",
            target_ref=target_ref,
            revision=revision,
            limits_ref=limits_ref,
            created=time.monotonic(),
            kind="retest" if finding else "scan",
        )
        if finding:
            run.retest = {
                "source": "fixture",
                "finding_id": finding["finding_id"],
                "invariant_ref": finding["invariant_ref"],
                "target_ref": target_ref,
                "previous_revision": finding["revision"],
                "revision": revision,
                "outcome": "unavailable",
                "evidence_refs": [],
            }
        state.runs[run.run_id] = run
        progress(run)
        return run

    @app.post("/v1/runs")
    async def start_run(request: Request):
        def handle(data, who):
            if set(data) - {"target_ref", "revision", "limits_ref", "event_id"}:
                return fail(request, 400, "invalid_schema", "Unknown run field")
            target = state.targets.get(data.get("target_ref", ""))
            if target is None:
                return fail(request, 404, "not_found", "Target not registered")
            if target["revision"] != data.get("revision"):
                return fail(request, 409, "conflict", "Revision mismatch")
            run = new_run(data["target_ref"], data["revision"], data["limits_ref"])
            return {"run_id": run.run_id, "status": run.status}

        return await mutation(request, "operator", "runs", handle)

    async def read(request: Request, kind: str, run_id: str | None = None):
        if (resp := await gate(request, "viewer")) is not None:
            return None, resp
        state.reads += 1
        if state.scenario == "malformed":
            return None, ok(request, malformed(kind))
        if run_id is None:
            return None, None
        run = get_run(run_id)
        if run is None:
            return None, fail(request, 404, "not_found", "Run not found")
        return run, None

    def run_view(run: FixtureRun) -> dict:
        return {
            "run_id": run.run_id,
            "target_ref": run.target_ref,
            "revision": run.revision,
            "status": run.status,
            "stage": STAGES[max(run.step - 1, 0)][0],
            "started_at": run.started_at,
            "ended_at": run.ended_at,
        }

    @app.get("/v1/runs/{run_id}")
    async def run_read(request: Request, run_id: str):
        run, resp = await read(request, "run", run_id)
        return resp or ok(request, run_view(run))

    @app.get("/v1/runs/{run_id}/events")
    async def run_events(request: Request, run_id: str, after_seq: int = 0):
        run, resp = await read(request, "events", run_id)
        if resp:
            return resp
        items = [e for e in run.events if e["seq"] > after_seq][:100]
        more = len([e for e in run.events if e["seq"] > after_seq]) > 100
        return ok(request, {"items": items, "next_cursor": str(items[-1]["seq"]) if more else None})

    @app.get("/v1/runs/{run_id}/inventory")
    async def run_inventory(request: Request, run_id: str):
        run, resp = await read(request, "inventory", run_id)
        if resp:
            return resp
        if state.scenario == "empty" or "DISCOVER" not in run.stage_at:
            return fail(request, 404, "not_found", "Snapshot unavailable")
        return ok(request, snapshot(run))

    @app.get("/v1/runs/{run_id}/findings")
    async def run_findings(request: Request, run_id: str, cursor: str | None = None):
        run, resp = await read(request, "findings", run_id)
        if resp:
            return resp
        if cursor is not None and not cursor.isdigit():
            return fail(request, 400, "invalid_request", "Invalid cursor")
        items = findings(run)
        start = int(cursor or 0)
        page = items[start : start + 2]
        nxt = str(start + len(page)) if start + len(page) < len(items) else None
        return ok(request, {"items": page, "next_cursor": nxt})

    def all_findings() -> dict:
        out = {}
        for run in state.runs.values():
            progress(run)
            for f in findings(run):
                out[f["finding_id"]] = f
        return out

    @app.get("/v1/findings/{finding_id}")
    async def finding_read(request: Request, finding_id: str):
        _, resp = await read(request, "findings")
        if resp:
            return resp
        found = all_findings().get(finding_id)
        if found is None:
            return fail(request, 404, "not_found", "Finding not found")
        return ok(request, found)

    @app.post("/v1/findings/{finding_id}/retest")
    async def retest(request: Request, finding_id: str):
        def handle(data, who):
            found = all_findings().get(finding_id)
            if found is None:
                return fail(request, 404, "not_found", "Finding not found")
            target = state.targets.get(found["target_ref"])
            if (
                target is None
                or data.get("revision") == found["revision"]
                or target["revision"] != data.get("revision")
            ):
                return fail(request, 409, "conflict", "Current target authorization or revision unavailable")
            run = new_run(found["target_ref"], data["revision"], data["limits_ref"], finding=found)
            return {"run_id": run.run_id, "status": run.status}

        return await mutation(request, "operator", f"retest:{finding_id}", handle)

    @app.get("/v1/fixture/runs/{run_id}/retest")
    async def fixture_retest(request: Request, run_id: str):
        """Fixture-only extension, separate from the strict V1 Run and Finding shapes."""
        run, resp = await read(request, "retest", run_id)
        if resp:
            return resp
        return ok(request, {"run_id": run_id, "items": [run.retest] if run.retest else []})

    @app.get("/v1/runs/{run_id}/usage")
    async def run_usage(request: Request, run_id: str):
        run, resp = await read(request, "usage", run_id)
        return resp or ok(request, usage(run))

    @app.get("/v1/runs/{run_id}/audit")
    async def run_audit(request: Request, run_id: str, cursor: str | None = None):
        run, resp = await read(request, "audit", run_id)
        if resp:
            return resp
        records = audit_records(run)
        return ok(
            request,
            {
                "items": records,
                "next_cursor": None,
                "verification": {
                    "integrity": verify_chain(records),
                    "record_count": len(records),
                    "checked_at": now(),
                    "completeness": "unknown",
                },
            },
        )

    def approval_for(run: FixtureRun) -> dict | None:
        if state.scenario == "empty" or run.kind == "retest" or run.step < APPROVAL_STAGE + 1:
            return None
        return {
            "approval_id": f"fx-approval-{run.run_id}",
            "plan_digest": digest({"fixture_plan": run.run_id, "revision": run.revision}),
            "target_ref": run.target_ref,
            "policy_ref": "fx-policy-lab-v1",
            "expires_at": iso(datetime.now(UTC) + timedelta(hours=1)),
            "status": run.approval_decided or "pending",
        }

    @app.get("/v1/runs/{run_id}/approvals")
    async def run_approvals(request: Request, run_id: str, cursor: str | None = None):
        run, resp = await read(request, "approvals", run_id)
        if resp:
            return resp
        approval = approval_for(run)
        return ok(request, {"items": [approval] if approval else [], "next_cursor": None})

    @app.post("/v1/approvals/{approval_id}/decision")
    async def decide(request: Request, approval_id: str):
        def handle(data, who):
            run = next((r for r in state.runs.values() if f"fx-approval-{r.run_id}" == approval_id), None)
            approval = approval_for(run) if run else None
            if approval is None:
                return fail(request, 404, "not_found", "Approval not found")
            if approval["plan_digest"] != data.get("plan_digest"):
                return fail(request, 409, "conflict", "Approval digest mismatch")
            if run.approval_decided is not None or run.halted:
                return fail(request, 409, "conflict", "Approval already decided or run halted")
            if data.get("decision") not in {"approve", "deny"}:
                return fail(request, 400, "invalid_schema", "Invalid decision")
            run.approval_decided = data["decision"]
            if data["decision"] == "deny":
                run.status = "denied"
                run.ended_at = now()
                emit(run, "POLICY_CHECK", "denied", "reviewer_denied", "Fixture reviewer denied plan")
            else:
                emit(run, "POLICY_CHECK", "running", "reviewer_approved", "Fixture reviewer approved plan")
                run.status = "running"
                run.created = time.monotonic() - state.step_seconds * run.step
            return {
                "approval_id": approval_id,
                "plan_digest": approval["plan_digest"],
                "target_ref": run.target_ref,
                "policy_ref": approval["policy_ref"],
                "reviewer_ref": who["identity_ref"],
                "decision": data["decision"],
                "expires_at": approval["expires_at"],
                "reason_code": data.get("reason_code", "unspecified"),
            }

        return await mutation(request, "reviewer", f"approval:{approval_id}", handle)

    @app.post("/v1/runs/{run_id}/halt")
    async def halt(request: Request, run_id: str):
        def handle(data, who):
            run = get_run(run_id)
            if run is None:
                return fail(request, 404, "not_found", "Run not found")
            stage = STAGES[max(run.step - 1, 0)][0]
            if run.status in TERMINAL:
                return {"status": run.status, "halt_ref": f"fx-halt-{run.run_id}"}
            emit(run, stage, "halt_requested", data.get("reason_code", "operator"), "Fixture halt requested")
            in_flight = stage in {"EXECUTE", "VERIFY"}
            run.halted = True
            run.status = "uncertain" if in_flight else "halted"
            run.ended_at = now()
            emit(
                run,
                stage,
                run.status,
                "warden_halt_response",
                "Fixture Warden reports in-flight work; halt not confirmed"
                if in_flight
                else "Fixture Warden confirmed halt; no in-flight work",
            )
            return {"status": run.status, "halt_ref": f"fx-halt-{run.run_id}"}

        return await mutation(request, "operator", f"halt:{run_id}", handle)

    # ------------------------------------------ fixture-only test hooks

    def fixture_control(request: Request, roles: set[str]):
        who = principal(request)
        if who is None:
            return fail(request, 401, "unauthenticated", "Authentication required")
        if not roles.intersection(who.get("roles", [])):
            return fail(request, 403, "denied", "Role not permitted")
        return None

    @app.get("/fixture/state")
    async def fixture_state(request: Request):
        if denied := fixture_control(request, {"operator", "viewer"}):
            return denied
        return {
            "scenario": state.scenario,
            "mutations": state.mutations,
            "reads": state.reads,
            "runs": len(state.runs),
        }

    @app.post("/fixture/scenario/{name}")
    async def fixture_scenario(name: str, request: Request):
        if denied := fixture_control(request, {"operator"}):
            return denied
        if name not in SCENARIOS:
            return JSONResponse({"error": "unknown scenario"}, status_code=400)
        state.scenario = name
        return {"scenario": name}

    @app.middleware("http")
    async def label(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Kestrel-Fixture"] = "STANDALONE FIXTURE - NOT LIVE"
        return response

    return app


def main() -> None:  # pragma: no cover - process entry point
    import uvicorn

    raw = os.environ.get("KESTREL_FIXTURE_TOKENS")
    if not raw:
        raise SystemExit("Set KESTREL_FIXTURE_TOKENS (see .env.example); no default credentials")
    tokens = json.loads(raw)
    app = create_fixture_app(
        scenario=os.environ.get("KESTREL_FIXTURE_SCENARIO", "valid"),
        tokens=tokens,
        step_seconds=float(os.environ.get("KESTREL_FIXTURE_STEP_SECONDS", "1.5")),
        delay=float(os.environ.get("KESTREL_FIXTURE_DELAY_SECONDS", "2.0")),
        retest_outcome=os.environ.get("KESTREL_FIXTURE_RETEST_OUTCOME", "fixed"),
    )
    port = int(os.environ.get("KESTREL_FIXTURE_PORT", "8195"))
    uvicorn.run(app, host="127.0.0.1", port=port)


if __name__ == "__main__":  # pragma: no cover
    main()
