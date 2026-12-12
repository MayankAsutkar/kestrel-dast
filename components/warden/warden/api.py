"""FastAPI surface for the Warden (contract v1.0). Envelope handling, auth, idempotency and safe
error mapping live here; decisions live in service.py."""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from .approvals import ApprovalError
from .auth import AuthError, Principal, require
from .contracts import (
    SCHEMA_VERSION,
    ApprovalDecisionRequest,
    AuthorizeRequest,
    HaltRequest,
    ObserveRequest,
    ReconcileRequest,
    envelope_err,
    envelope_ok,
)
from .service import Outcome, Settings, WardenService

log = logging.getLogger("warden.api")
MAX_BODY = 64 * 1024
REQ_ID_RE = re.compile(r"^[A-Za-z0-9._:\-]{1,64}$")


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate JSON key")  # a duplicate field could smuggle a value
        out[k] = v
    return out


def _no_constant(name: str) -> None:
    raise ValueError(f"non-finite JSON constant {name}")


class ApiError(Exception):
    def __init__(self, http: int, code: str, message: str, retryable: bool = False):
        super().__init__(code)
        self.http, self.code, self.message, self.retryable = http, code, message, retryable


def _json(status: int, body: dict[str, Any]) -> JSONResponse:
    return JSONResponse(status_code=status, content=body, headers={"Cache-Control": "no-store"})


def create_app(settings: Settings | None = None, candidate_backend=None) -> FastAPI:
    svc = WardenService(settings or Settings.from_env())
    app = FastAPI(
        title="Kestrel Warden", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None
    )
    app.state.svc = svc

    def rid(request: Request) -> str:
        """Correlation id: the envelope request_id (what peers compare), else X-Request-ID."""
        return (
            getattr(request.state, "rid", None)
            or request.headers.get("x-request-id", "")[:64]
            or f"r-{uuid.uuid4().hex[:16]}"
        )

    async def pre(request: Request) -> None:
        """Bounded STREAMING read of a POST body (never buffers more than MAX_BODY), strict JSON
        (duplicate keys / NaN rejected). Runs before authentication so even rejections echo the
        caller's request_id; nothing from the body is acted on until the caller is authenticated."""
        cl = request.headers.get("content-length")
        if cl is not None and (
            not cl.isascii()
            or not cl.isdecimal()
            or len(cl.lstrip("0")) > len(str(MAX_BODY))
            or int(cl.lstrip("0") or "0") > MAX_BODY
        ):
            raise ApiError(413, "REQUEST_TOO_LARGE", "request body too large")
        buf = bytearray()
        async for chunk in request.stream():
            if len(buf) + len(chunk) > MAX_BODY:
                raise ApiError(413, "REQUEST_TOO_LARGE", "request body too large")
            buf.extend(chunk)
        request.state.env = None
        try:
            env = json.loads(bytes(buf), object_pairs_hook=_unique, parse_constant=_no_constant)
        except (ValueError, RecursionError):
            return
        request.state.env = env
        if isinstance(env, dict):
            r = env.get("request_id")
            if isinstance(r, str) and REQ_ID_RE.match(r):
                request.state.rid = r

    def principal_of(request: Request) -> Principal:
        return svc.auth.authenticate(request.headers.get("authorization"))

    async def read_envelope(request: Request) -> dict[str, Any]:
        env = getattr(request.state, "env", None)
        if env is None:
            raise ApiError(400, "INVALID_REQUEST", "body is not valid strict JSON")
        if not isinstance(env, dict) or set(env) - {"schema_version", "request_id", "data"}:
            raise ApiError(400, "INVALID_REQUEST", "invalid envelope")
        if env.get("schema_version") != SCHEMA_VERSION:
            raise ApiError(409, "VERSION_MISMATCH", "unsupported schema_version")
        if not isinstance(env.get("data"), dict) or not isinstance(env.get("request_id"), str):
            raise ApiError(400, "INVALID_REQUEST", "envelope requires request_id and data")
        return env["data"]

    def idem_key(request: Request) -> str:
        key = request.headers.get("idempotency-key", "")
        if not (8 <= len(key) <= 128) or not key.isascii() or not key.isprintable():
            raise ApiError(400, "IDEMPOTENCY_KEY_REQUIRED", "valid Idempotency-Key header required")
        return key

    def parse(model: type, data: dict[str, Any]):
        try:
            return model.model_validate(data)
        except ValidationError as exc:
            paths = ",".join(".".join(str(p) for p in e["loc"]) for e in exc.errors())[:200]
            raise ApiError(400, "INVALID_SCHEMA", f"invalid fields: {paths}") from exc

    @app.exception_handler(AuthError)
    async def _auth(request: Request, exc: AuthError):
        return _json(exc.status, envelope_err(rid(request), exc.code, "access denied"))

    @app.exception_handler(ApiError)
    async def _api(request: Request, exc: ApiError):
        return _json(exc.http, envelope_err(rid(request), exc.code, exc.message, exc.retryable))

    @app.exception_handler(ApprovalError)
    async def _appr(request: Request, exc: ApprovalError):
        return _json(exc.http, envelope_err(rid(request), exc.code, "approval request rejected"))

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception):
        cid = uuid.uuid4().hex[:12]
        log.error("unexpected error correlation=%s type=%s", cid, type(exc).__name__)
        return _json(
            500, envelope_err(rid(request), "INTERNAL", f"unexpected error (correlation {cid})")
        )

    def outcome_response(request: Request, out: Outcome) -> JSONResponse:
        if out.status == "completed":
            return _json(200, envelope_ok(rid(request), out.data()))
        retry = out.status in ("dependency_unavailable", "budget_exhausted")
        msg = f"{out.reason_code}; audit_refs={','.join(out.audit_refs)}"[:300]
        return _json(out.http, envelope_err(rid(request), out.status.upper(), msg, retry))

    async def idempotent(request: Request, op: str, principal: Principal, body: dict, run):
        key = idem_key(request)
        state, payload = svc.idem_begin(principal.principal_id, op, key, body)
        if state == "conflict":
            raise ApiError(409, "IDEMPOTENCY_CONFLICT", "key reused with different request")
        if state == "in_progress":
            raise ApiError(409, "IDEMPOTENCY_IN_PROGRESS", "request in progress", True)
        if state == "replay":
            status, text = payload
            body = json.loads(text)
            body["request_id"] = rid(request)  # never replay a stale correlation id
            return _json(status, body)
        try:
            response: JSONResponse = await run()
        except BaseException:
            svc.idem_abandon(principal.principal_id, op, key)
            raise
        return response

    def record_key(request: Request, op: str, principal: Principal, body: dict) -> None:
        """Immutable idempotency for routes whose result must never be replayed as authority
        (authorize) or that are naturally idempotent (halt, reconcile): the key is bound to its
        first request body (a different body => 409) but the operation is always re-evaluated."""
        key = idem_key(request)
        state, _ = svc.idem_begin(principal.principal_id, op, key, body)
        if state == "conflict":
            raise ApiError(409, "IDEMPOTENCY_CONFLICT", "key reused with different request")
        if state == "new":
            svc.idem_done(principal.principal_id, op, key, 200, "{}")

    # ------------------------------------------------------------ health
    @app.get("/v1/health")
    async def health(request: Request):
        h = svc.health()
        return _json(200 if h["readiness"] else 503, envelope_ok(rid(request), h))

    @app.get("/v1/health/details")
    async def health_details(request: Request):
        require(principal_of(request), "operator", "viewer", "reviewer")
        return _json(200, envelope_ok(rid(request), svc.health_details()))

    @app.get("/v1/capabilities")
    async def capabilities(request: Request):
        principal_of(request)
        return _json(200, envelope_ok(rid(request), svc.capabilities_doc()))

    # -------------------------------------------------------- authorize
    @app.post("/v1/authorize")
    async def authorize(request: Request):
        await pre(request)
        p = principal_of(request)
        data = await read_envelope(request)
        req = parse(AuthorizeRequest, data)
        record_key(request, "authorize", p, data)
        return _json(200, envelope_ok(rid(request), svc.authorize(p, req)))

    # ---------------------------------------------------------- execute
    @app.post("/v1/execute")
    async def execute(request: Request):
        await pre(request)
        p = principal_of(request)
        data = await read_envelope(request)
        req = parse(AuthorizeRequest, data)

        async def run():
            out = await svc.execute(p, req)
            resp = outcome_response(request, out)
            if out.cacheable:
                svc.idem_done(
                    p.principal_id,
                    "execute",
                    request.headers["idempotency-key"],
                    resp.status_code,
                    resp.body.decode(),
                )
            else:
                svc.idem_abandon(p.principal_id, "execute", request.headers["idempotency-key"])
            return resp

        return await idempotent(request, "execute", p, data, run)

    # ---------------------------------------------------------- observe
    @app.post("/v1/observe")
    async def observe(request: Request):
        await pre(request)
        p = principal_of(request)
        data = await read_envelope(request)
        req = parse(ObserveRequest, data)

        async def run():
            out, observations = await svc.observe(p, req)
            if out.status != "completed":
                svc.idem_abandon(p.principal_id, "observe", request.headers["idempotency-key"])
                return outcome_response(request, out)
            body = envelope_ok(
                rid(request),
                {"items": observations, "next_cursor": None, "audit_refs": out.audit_refs},
            )
            resp = _json(200, body)
            svc.idem_done(
                p.principal_id,
                "observe",
                request.headers["idempotency-key"],
                200,
                resp.body.decode(),
            )
            return resp

        return await idempotent(request, "observe", p, data, run)

    # --------------------------------------------------------- evidence
    @app.get("/v1/evidence/{evidence_ref}")
    async def evidence(evidence_ref: str, request: Request):
        p = principal_of(request)
        return _json(200, envelope_ok(rid(request), svc.get_evidence(p, evidence_ref)))

    # -------------------------------------------------------- approvals
    @app.get("/v1/runs/{run_id}/approvals")
    async def approvals(run_id: str, request: Request):
        p = principal_of(request)
        items = svc.list_approvals(p, run_id)
        return _json(200, envelope_ok(rid(request), {"items": items, "next_cursor": None}))

    @app.post("/v1/approvals/{approval_id}/decision")
    async def decision(approval_id: str, request: Request):
        await pre(request)
        p = principal_of(request)
        data = await read_envelope(request)
        req = parse(ApprovalDecisionRequest, data)
        reviewer, relay_by = p, None
        relayed = request.headers.get("x-reviewer-authorization")
        if relayed is not None:
            # D03: the Controller may only RELAY a reviewer's own Warden credential. The reviewer
            # is whoever that credential authenticates as; a bare asserted name is never accepted.
            if not svc.s.allow_reviewer_relay:
                raise AuthError(403, "RELAY_DISABLED")
            require(p, "controller")
            reviewer, relay_by = svc.auth.authenticate(relayed), p
            if not p.may_access_target(svc.approval_target(approval_id) or ""):
                raise AuthError(404, "UNKNOWN_APPROVAL")

        async def run():
            rec = svc.decide_approval(
                reviewer, approval_id, req.decision, req.plan_digest, req.reason_code, relay_by
            )
            resp = _json(200, envelope_ok(rid(request), rec))
            svc.idem_done(
                p.principal_id,
                f"decision:{approval_id}",
                request.headers["idempotency-key"],
                200,
                resp.body.decode(),
            )
            return resp

        bound = {**data, "_reviewer": reviewer.principal_id}
        return await idempotent(request, f"decision:{approval_id}", p, bound, run)

    # ------------------------------------------------------------- halt
    @app.post("/v1/runs/{run_id}/halt")
    async def halt(run_id: str, request: Request):
        await pre(request)
        p = principal_of(request)
        data = await read_envelope(request)
        req = parse(HaltRequest, data)
        record_key(request, f"halt:{run_id}", p, data)
        info = await svc.halt(p, run_id, req.reason_code)
        return _json(200, envelope_ok(rid(request), info))

    # --------------------------------------------------------- receipts
    @app.get("/v1/runs/{run_id}/receipts")
    async def receipts(run_id: str, request: Request):
        p = principal_of(request)
        items = svc.list_receipts(p, run_id)
        return _json(200, envelope_ok(rid(request), {"items": items, "next_cursor": None}))

    @app.post("/v1/runs/{run_id}/receipts/{receipt_id}/reconcile")
    async def reconcile(run_id: str, receipt_id: str, request: Request):
        await pre(request)
        p = principal_of(request)
        data = await read_envelope(request)
        req = parse(ReconcileRequest, data)
        record_key(request, f"reconcile:{run_id}:{receipt_id}", p, data)
        rec = svc.reconcile_receipt(p, run_id, receipt_id, req.resolution, req.reason_code)
        return _json(200, envelope_ok(rid(request), rec))

    # ------------------------------------------------------------ audit
    @app.get("/v1/runs/{run_id}/audit")
    async def audit(run_id: str, request: Request):
        p = principal_of(request)
        items = svc.audit_records(p, run_id)
        return _json(200, envelope_ok(rid(request), {"items": items, "next_cursor": None}))

    @app.get("/v1/runs/{run_id}/audit/verification")
    async def audit_verification(run_id: str, request: Request):
        p = principal_of(request)
        return _json(200, envelope_ok(rid(request), await svc.audit_verification(p, run_id)))

    import os

    if candidate_backend is not None or os.getenv("KESTREL_CANDIDATE_REGISTRATION") == "synthetic":
        from contracts.candidate_runtime import configure_candidate

        configure_candidate(app, "warden", candidate_backend)
    return app
