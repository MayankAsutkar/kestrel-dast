"""Authenticated Verification service adhering to Kestrel v1.0."""

import hashlib
import json
import logging
import os
import secrets
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import TypeAdapter, ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import retest, triage
from .contracts import (
    Capabilities,
    Envelope,
    Health,
    PlanInput,
    PlanResponse,
    Ref,
    RetestPlanInput,
    RetestResult,
    RetestResultInput,
    VerifyInput,
    VerifyResponse,
)
from .core import CAPABILITY, SCHEMA, digest, plan
from .repository import Repository
from .warden_client import WardenClient

MAX_BODY_BYTES = 262_144
_REF_ADAPTER = TypeAdapter(Ref)
_LOG = logging.getLogger("verification.api")


@dataclass(frozen=True)
class _Caller:
    principal: str
    targets: frozenset[str] | None = None
    runs: frozenset[str] | None = None

    def allows(
        self, *, target_ref: str | None = None, run_id: str | None = None
    ) -> bool:
        if (
            self.targets is not None
            and target_ref is not None
            and target_ref not in self.targets
        ):
            return False
        return not (
            self.runs is not None and run_id is not None and run_id not in self.runs
        )


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def invalid_constant(value):
    raise ValueError("non-finite JSON number")


def _build_principals(
    token: str | None,
    tokens: Mapping[str, Mapping[str, object]] | None,
) -> list[tuple[bytes, _Caller]]:
    entries: list[tuple[bytes, _Caller]] = []
    if tokens is not None:
        for secret, meta in tokens.items():
            if not secret:
                continue
            principal = str(
                meta.get("principal")
                or f"caller-{hashlib.sha256(secret.encode()).hexdigest()[:12]}"
            )
            raw_targets = meta.get("targets")
            raw_runs = meta.get("runs")
            targets = (
                frozenset(str(item) for item in raw_targets)
                if raw_targets is not None
                else None
            )
            runs = (
                frozenset(str(item) for item in raw_runs)
                if raw_runs is not None
                else None
            )
            entries.append(
                (f"Bearer {secret}".encode(), _Caller(principal, targets, runs))
            )
        return entries
    if token:
        principal = f"caller-{hashlib.sha256(token.encode('utf-8')).hexdigest()[:12]}"
        entries.append((f"Bearer {token}".encode(), _Caller(principal)))
    return entries


def _authenticate(
    header_value: str, entries: list[tuple[bytes, _Caller]]
) -> _Caller | None:
    if not entries:
        return None
    supplied = header_value.encode("utf-8")
    matched: _Caller | None = None
    for expected, caller in entries:
        if secrets.compare_digest(supplied, expected):
            matched = caller
    return matched


def create_app(
    repo=None,
    *,
    mode=None,
    token=None,
    tokens: Mapping[str, Mapping[str, object]] | None = None,
    warden_client: WardenClient | None = None,
    integrated_policy_approved: bool | None = None,
    enable_p1_mock: bool | None = None,
):
    mode = mode or os.getenv("KESTREL_MODE", "standalone")
    token = token if token is not None else os.getenv("KESTREL_SERVICE_TOKEN", "")
    version = os.getenv("KESTREL_CONTRACT_VERSION", "1.0")
    auth_entries = _build_principals(token, tokens)

    p1_enabled = (
        enable_p1_mock
        if enable_p1_mock is not None
        else os.getenv("KESTREL_ENABLE_P1_MOCK", "").strip().lower() == "true"
    )
    integrated_approved = (
        integrated_policy_approved
        if integrated_policy_approved is not None
        else os.getenv("KESTREL_INTEGRATED_POLICY_APPROVED", "").strip().lower()
        == "true"
    )
    if warden_client is None and mode == "integrated":
        warden_url = os.getenv("KESTREL_WARDEN_URL", "").strip()
        warden_token = os.getenv("KESTREL_WARDEN_TOKEN", "").strip()
        if warden_url and warden_token:
            try:
                warden_client = WardenClient(warden_url, warden_token)
            except ValueError:
                warden_client = None

    if repo is None:
        path = Path(os.getenv("KESTREL_STATE_DIR", ".state"))
        path.mkdir(parents=True, exist_ok=True)
        repo = Repository(path / "verification.sqlite3")

    app = FastAPI(
        title="Kestrel Verification",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.repo = repo
    app.state.p1_enabled = p1_enabled

    def error(rid, code, message, status):
        return JSONResponse(
            status_code=status,
            content={
                "schema_version": "1.0",
                "request_id": rid,
                "error": {"code": code, "message": message, "retryable": False},
            },
        )

    def success(rid, data):
        return {"schema_version": "1.0", "request_id": rid, "data": data}

    def ready():
        if version != "1.0" or not auth_entries or not repo.available():
            return False
        if mode == "standalone":
            return True
        if mode == "integrated":
            return bool(
                integrated_approved
                and warden_client is not None
                and warden_client.verify_ready()
            )
        return False

    @app.middleware("http")
    async def gate(request: Request, call_next):
        rid = str(uuid4())
        request.state.rid = rid
        caller = _authenticate(request.headers.get("authorization", ""), auth_entries)
        if caller is None:
            return error(
                rid, "unauthenticated", "Service authentication required.", 401
            )
        request.state.caller = caller
        if request.url.path not in ("/v1/health", "/v1/capabilities") and not ready():
            return error(
                rid,
                "dependency_unavailable",
                "Integrated verification is not enabled.",
                503,
            )
        if request.method == "POST":
            try:
                length = request.headers.get("content-length")
                if length is not None and not 0 <= int(length) <= MAX_BODY_BYTES:
                    raise ValueError("invalid length")
                body = bytearray()
                async for chunk in request.stream():
                    if len(body) + len(chunk) > MAX_BODY_BYTES:
                        raise ValueError("body too large")
                    body.extend(chunk)
                raw = json.loads(
                    body.decode("utf-8"),
                    object_pairs_hook=unique_object,
                    parse_constant=invalid_constant,
                )
                request.state.envelope = Envelope.model_validate(raw)
                rid = request.state.envelope.request_id
                request.state.rid = rid
            except (ValueError, RecursionError):
                return error(rid, "invalid_schema", "Invalid request envelope.", 400)
        try:
            return await call_next(request)
        except (triage.RevisionConflict, retest.RetestConflict):
            return error(rid, "conflict", "Conflicting finding revision.", 409)
        except (TimeoutError, ConnectionError, sqlite3.OperationalError):
            return error(rid, "dependency_unavailable", "Evidence is unavailable.", 503)
        except Exception:  # noqa: BLE001 - top-level JSON safety envelope hides internals.
            _LOG.exception("Unhandled verification service error request_id=%s", rid)
            return error(rid, "failed", "Internal verification error.", 500)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return error(request.state.rid, "invalid_schema", "Invalid request.", 400)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        return error(
            request.state.rid,
            "not_found" if exc.status_code == 404 else "invalid_request",
            "Request could not be served.",
            exc.status_code,
        )

    def _capabilities_lists(available: bool) -> tuple[list[str], list[str]]:
        if not available:
            return [], []
        caps = [CAPABILITY]
        schemas = [SCHEMA]
        if p1_enabled:
            from .invariants_p1 import P1_CAPABILITIES, P1_SCHEMAS

            caps.extend(P1_CAPABILITIES)
            schemas.extend(P1_SCHEMAS)
        return caps, schemas

    def health_data():
        available = ready()
        caps, _ = _capabilities_lists(available)
        return Health(
            mode=mode if mode in ("standalone", "integrated") else "unknown",
            revision="verification-fixture-p0",
            contract_version="1.0",
            readiness=available,
            supported_capabilities=caps,
        )

    @app.get("/v1/health")
    def health(request: Request):
        return success(request.state.rid, health_data().model_dump())

    @app.get("/v1/capabilities")
    def capabilities(request: Request):
        state = health_data()
        _, schemas = _capabilities_lists(state.readiness)
        manifest = Capabilities(**state.model_dump(), evidence_schema_ids=schemas)
        return success(request.state.rid, manifest.model_dump())

    def mutation(request, dto, response_type, operation, scope_fn, handler):
        envelope = request.state.envelope
        rid = envelope.request_id
        caller: _Caller = request.state.caller
        key = request.headers.get("idempotency-key", "")
        if not key.strip() or len(key) > 200:
            return error(rid, "invalid_schema", "Idempotency-Key required.", 400)
        try:
            payload = dto.model_validate(envelope.data)
        except ValidationError:
            return error(rid, "invalid_schema", "Invalid request data.", 400)
        target_ref, run_id = scope_fn(payload)
        if not caller.allows(target_ref=target_ref, run_id=run_id):
            return error(
                rid, "denied", "Caller is not authorized for target or run.", 403
            )
        namespace = f"fixture-v1/{caller.principal}/{operation}"
        hashed = digest(payload.model_dump())
        with repo.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT digest,response FROM requests WHERE operation=? AND key=?",
                (namespace, key),
            ).fetchone()
            if row:
                if row[0] != hashed:
                    return error(
                        rid,
                        "conflict",
                        "Idempotency key reused with changed inputs.",
                        409,
                    )
                if operation in {"retest-plan", "retest-result"}:
                    # Recheck the current head and authorization even for an exact retry.
                    return success(
                        rid,
                        response_type.model_validate(handler(db, payload)).model_dump(),
                    )
                result = json.loads(row[1])
                plan_ids = [item["plan_id"] for item in result.get("plans", [])]
                if hasattr(payload, "test_plan"):
                    plan_ids.append(payload.test_plan.plan_id)
                if any(
                    not repo.active_any_binding(db, plan_id, allow_p1=p1_enabled)
                    for plan_id in plan_ids
                ):
                    return error(
                        rid, "expired", "Fixture binding is no longer current.", 409
                    )
                return success(rid, response_type.model_validate(result).model_dump())
            result = response_type.model_validate(handler(db, payload)).model_dump()
            db.execute(
                "INSERT INTO requests VALUES (?,?,?,?)",
                (namespace, key, hashed, json.dumps(result)),
            )
            return success(rid, result)

    @app.post("/v1/plan")
    def planning(request: Request):
        def scope(payload: PlanInput):
            return payload.target_profile.target_ref, payload.run_id

        def handler(db, payload: PlanInput):
            if p1_enabled:
                from .invariants_p1 import P1_POLICIES, plan_p1

                if payload.target_profile.policy_ref in P1_POLICIES:
                    p1_review = repo.p1_review(db, payload.run_id)
                    result, bindings = plan_p1(payload, p1_review)
                    return repo.store_plans(db, result, bindings, payload.limits)
            review = repo.review(db, payload.run_id)
            if review and review.retest_finding_id:
                raise retest.RetestConflict("Retest review requires original finding")
            result, bindings = plan(payload, review)
            return repo.store_plans(db, result, bindings, payload.limits)

        return mutation(request, PlanInput, PlanResponse, "plan", scope, handler)

    def _verify_outcome_payload(finding, result):
        if finding:
            status = finding.status
        elif result.outcome == "secure":
            status = "not_observed"
        elif result.reason in {"unsupported_evidence_schema", "unsupported_schema"}:
            status = "unsupported"
        else:
            status = "inconclusive"
        return {
            "finding": finding.model_dump() if finding else None,
            "status": status,
            "reason_code": result.reason,
        }

    @app.post("/v1/verify")
    def verification(request: Request):
        def scope(payload: VerifyInput):
            return payload.test_plan.target_ref, payload.run_id

        def handler(db, payload: VerifyInput):
            if p1_enabled:
                from .invariants_p1 import P1_POLICIES, p1_finding_metadata

                if payload.test_plan.policy_ref in P1_POLICIES:
                    stored_p1 = repo.p1_binding(db, payload.test_plan.plan_id)
                    if stored_p1 is None:
                        return {
                            "finding": None,
                            "status": "inconclusive",
                            "reason_code": "unknown_plan",
                        }
                    p1_rev = repo.p1_review(db, stored_p1.run_id)
                    if (
                        p1_rev is None
                        or p1_rev.decision != "approved"
                        or stored_p1.review_digest != digest(p1_rev.model_dump())
                    ):
                        return {
                            "finding": None,
                            "status": "blocked",
                            "reason_code": "revoked",
                        }
                    if (payload.run_id, payload.revision, payload.test_plan) != (
                        stored_p1.run_id,
                        stored_p1.revision,
                        stored_p1.plan,
                    ):
                        return {
                            "finding": None,
                            "status": "inconclusive",
                            "reason_code": "binding_mismatch",
                        }
                    if not stored_p1.current(p1_rev):
                        return {
                            "finding": None,
                            "status": "inconclusive",
                            "reason_code": "expired",
                        }
                    result = repo.assess_p1(db, payload, stored_p1)
                    title, suggested_fix = p1_finding_metadata(
                        stored_p1.plan.policy_ref
                    )
                    finding = triage.record_verification(
                        db,
                        stored_p1,
                        payload.evidence_refs,
                        result,
                        title=title,
                        suggested_fix=suggested_fix,
                    )
                    return _verify_outcome_payload(finding, result)

            stored = repo.binding(db, payload.test_plan.plan_id)
            if stored is None:
                return {
                    "finding": None,
                    "status": "inconclusive",
                    "reason_code": "unknown_plan",
                }
            review = repo.review(db, stored.run_id)
            if (
                review is None
                or review.decision != "approved"
                or stored.review_digest != digest(review.model_dump())
            ):
                return {"finding": None, "status": "blocked", "reason_code": "revoked"}
            if review.retest_finding_id:
                raise retest.RetestConflict("Retest plan requires result endpoint")
            if (payload.run_id, payload.revision, payload.test_plan) != (
                stored.run_id,
                stored.revision,
                stored.plan,
            ):
                return {
                    "finding": None,
                    "status": "inconclusive",
                    "reason_code": "binding_mismatch",
                }
            if not stored.current(review):
                return {
                    "finding": None,
                    "status": "inconclusive",
                    "reason_code": "expired",
                }
            result = repo.assess(db, payload, stored)
            finding = triage.record_verification(
                db, stored, payload.evidence_refs, result
            )
            return _verify_outcome_payload(finding, result)

        return mutation(request, VerifyInput, VerifyResponse, "verify", scope, handler)

    @app.post("/v1/retest-plan")
    def retest_planning(request: Request):
        def scope(payload: RetestPlanInput):
            return payload.finding.target_ref, None

        return mutation(
            request,
            RetestPlanInput,
            PlanResponse,
            "retest-plan",
            scope,
            lambda db, payload: retest.plan_retest(repo, db, payload),
        )

    @app.post("/v1/retest-result")
    def retest_result(request: Request):
        def scope(payload: RetestResultInput):
            return payload.finding.target_ref, None

        return mutation(
            request,
            RetestResultInput,
            RetestResult,
            "retest-result",
            scope,
            lambda db, payload: retest.finish_retest(repo, db, payload),
        )

    @app.get("/v1/findings/{finding_id}")
    def finding(request: Request, finding_id: str):
        try:
            safe_id = _REF_ADAPTER.validate_python(finding_id)
        except ValidationError:
            return error(
                request.state.rid, "invalid_schema", "Invalid finding identifier.", 400
            )
        caller: _Caller = request.state.caller
        with repo.connect() as db:
            head, binding = repo.authorized_head(db, safe_id, allow_p1=p1_enabled)
        if not head or not binding:
            return error(request.state.rid, "not_found", "Finding not found.", 404)
        if not caller.allows(target_ref=head.finding.target_ref, run_id=binding.run_id):
            return error(
                request.state.rid,
                "denied",
                "Caller is not authorized for finding.",
                403,
            )
        return success(request.state.rid, head.finding.model_dump())

    return app


def main():
    import uvicorn

    uvicorn.run(
        create_app(), host="127.0.0.1", port=int(os.getenv("KESTREL_PORT", "8103"))
    )


if __name__ == "__main__":
    main()
