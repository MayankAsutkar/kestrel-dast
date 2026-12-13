"""Kestrel Mission Control backend-for-frontend.

Serves the static UI and a narrow, allowlisted proxy to the Controller
operator API. It never talks to Warden, Discovery, Verification or any target,
never fabricates data, and never substitutes fixture data for an unavailable
integrated Controller.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import FastAPI, Query, Request
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError

from server import reports
from server.config import Settings, load_settings
from server.controller_client import ControllerClient, UpstreamError
from server.schemas import (
    Approval,
    ApprovalDecisionRequest,
    ApprovalSummary,
    AuditPage,
    CandidateEvidence,
    CandidateReceipt,
    Capabilities,
    Finding,
    GraphSnapshot,
    HaltRequest,
    HaltResult,
    Health,
    Page,
    RetestRequest,
    Run,
    RunEvent,
    RunRequest,
    RunStarted,
    TargetProfile,
    TargetRegistered,
    UsageRecord,
)
from server.sessions import Session, SessionCapacityError, SessionStore

UI_DIR = Path(__file__).resolve().parent.parent / "ui"
COOKIE = "kestrel_session"
CSRF_HEADER = "x-kestrel-csrf"
MAX_BODY = 64 * 1024
MAX_PAGES = 10
IDEM_RE = re.compile(r"^[A-Za-z0-9-]{8,128}$")
ID_PATTERN = r"^[A-Za-z0-9._:-]{1,256}$"
CURSOR_PATTERN = r"^[A-Za-z0-9._:=-]{1,256}$"
STANDALONE_UPSTREAM_MODES = {"standalone", "standalone_fixture"}
HEALTH_CACHE_SECONDS = 5.0
MAX_SESSION_ADMISSIONS_IN_FLIGHT = 8

Id = Annotated[str, PathParam(pattern=ID_PATTERN)]

CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'self'; "
    "frame-ancestors 'none'"
)


class ProductError(Exception):
    def __init__(self, status: int, code: str, message: str, retryable: bool = False):
        self.status, self.code, self.message, self.retryable = (
            status,
            code,
            message,
            retryable,
        )


def _json_strict(raw: bytes) -> object:
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValueError("duplicate key")
            out[key] = value
        return out

    def reject_constant(_):
        raise ValueError("non-finite number")

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=reject_constant)


def validated(model: type[BaseModel], data):
    try:
        return model.model_validate(data).model_dump()
    except ValidationError as exc:
        raise UpstreamError(
            502, "invalid_upstream", f"Controller returned malformed {model.__name__} data"
        ) from exc


def create_app(
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    sessions = SessionStore(
        settings.session_ttl_seconds,
        settings.max_sessions,
        idle_ttl_seconds=settings.session_idle_ttl_seconds,
    )
    health_cache: dict = {"at": 0.0, "value": None}
    admissions_in_flight = 0

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.client = ControllerClient(
            settings.controller_url, settings.upstream_timeout_seconds, transport
        )
        yield
        await application.state.client.aclose()

    app = FastAPI(
        title="Kestrel Mission Control",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = settings
    app.state.sessions = sessions

    # ------------------------------------------------------------ helpers

    def envelope(request: Request, data, status: int = 200) -> JSONResponse:
        return JSONResponse(
            {
                "schema_version": "1.0",
                "request_id": request.state.request_id,
                "data": data,
                "meta": {
                    "mode": settings.mode,
                    "data_origin": settings.data_origin_label,
                },
            },
            status_code=status,
        )

    def error(request: Request, status: int, code: str, message: str, retryable=False):
        return JSONResponse(
            {
                "schema_version": "1.0",
                "request_id": getattr(request.state, "request_id", str(uuid.uuid4())),
                "error": {"code": code, "message": message, "retryable": retryable},
            },
            status_code=status,
            headers={"Retry-After": "60"} if status == 429 else None,
        )

    async def controller_status(force: bool = False) -> dict:
        now = time.monotonic()
        if not force and health_cache["value"] and now - health_cache["at"] < HEALTH_CACHE_SECONDS:
            return health_cache["value"]
        try:
            health = validated(Health, await app.state.client.call("GET", "/v1/health"))
            mode = health["mode"]
            if settings.mode == "integrated":
                compatible = mode == "integrated"
            else:
                compatible = mode in STANDALONE_UPSTREAM_MODES
            # Product readiness requires the Controller's own V1 `ready` flag (D06):
            # reachable and compatible is not enough.
            ready = compatible and health["ready"] is True
            reason = None
            if not compatible:
                reason = "controller_mode_mismatch"
            elif not ready:
                reason = "controller_not_ready"
            value = {
                "reachable": True,
                "compatible": compatible,
                "ready": ready,
                "health": health,
                "reason": reason,
            }
        except UpstreamError as exc:
            value = {
                "reachable": False,
                "compatible": False,
                "ready": False,
                "health": None,
                "reason": exc.code,
            }
        health_cache.update(at=now, value=value)
        return value

    async def require_compatible() -> None:
        status = await controller_status()
        if not status["reachable"]:
            raise ProductError(503, "dependency_unavailable", "Controller unavailable; no data shown", True)
        if not status["compatible"]:
            raise ProductError(
                503,
                "controller_mode_mismatch",
                f"Product mode '{settings.mode}' refuses data from a controller reporting "
                f"mode '{status['health']['mode']}'. No substitute data is shown.",
            )

    def session_for(request: Request) -> Session:
        session = sessions.get(request.cookies.get(COOKIE))
        if session is None:
            raise ProductError(401, "unauthenticated", "Sign in with a controller token")
        return session

    def mutation_guard(request: Request) -> tuple[Session, str]:
        session = session_for(request)
        if not sessions.csrf_ok(session, request.headers.get(CSRF_HEADER)):
            raise ProductError(403, "csrf_failed", "Missing or invalid CSRF token")
        key = request.headers.get("idempotency-key", "")
        if not IDEM_RE.match(key):
            raise ProductError(400, "invalid_request", "Idempotency-Key header required")
        return session, key

    async def limited_body(request: Request) -> bytes:
        chunks = bytearray()
        async for chunk in request.stream():
            if len(chunks) + len(chunk) > MAX_BODY:
                raise ProductError(413, "invalid_request", "Request too large")
            chunks.extend(chunk)
        media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
        if media_type != "application/json":
            raise ProductError(400, "invalid_request", "Expected application/json")
        return bytes(chunks)

    async def body(request: Request, model: type[BaseModel]) -> dict:
        raw = await limited_body(request)
        try:
            parsed = _json_strict(raw)
            data = parsed["data"] if isinstance(parsed, dict) and "data" in parsed else parsed
            return model.model_validate(data).model_dump()
        except (ValueError, KeyError, TypeError, RecursionError, ValidationError) as exc:
            raise ProductError(400, "invalid_schema", "Request failed schema validation") from exc

    async def upstream(session: Session, method: str, path: str, **kwargs):
        await require_compatible()
        try:
            return await app.state.client.call(method, path, token=session.token, **kwargs)
        except UpstreamError as exc:
            if exc.status == 401:
                sessions.destroy(session.session_id)
            raise

    # --------------------------------------------------------- middleware

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        request.state.request_id = str(uuid.uuid4())
        if request.method not in {"GET", "HEAD", "POST", "DELETE"}:
            response = error(request, 405, "invalid_request", "Method not allowed")
        elif request.method in {"POST", "DELETE"} and not _same_origin(request):
            response = error(request, 403, "denied", "Cross-origin request refused")
        else:
            try:
                length = request.headers.get("content-length")
                if length is not None and (not length.isascii() or not length.isdecimal()):
                    response = error(request, 400, "invalid_request", "Invalid Content-Length")
                elif length is not None and (
                    len(length.lstrip("0")) > len(str(MAX_BODY)) or int(length.lstrip("0") or "0") > MAX_BODY
                ):
                    response = error(request, 413, "invalid_request", "Request too large")
                else:
                    response = await call_next(request)
            except Exception:  # noqa: BLE001 - never leak stack traces
                response = error(request, 500, "failed", "Unexpected product error")
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.path.startswith(("/api/", "/v1/")):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    def _same_origin(request: Request) -> bool:
        origin = request.headers.get("origin")
        if origin is None:
            # Browsers always send Origin on cross-site POST; a missing header
            # is only accepted together with the CSRF token check.
            return True
        host = request.headers.get("host", "")
        scheme = "https" if settings.mode == "integrated" else request.url.scheme
        return origin == f"{scheme}://{host}"

    @app.exception_handler(ProductError)
    async def product_error(request: Request, exc: ProductError):
        return error(request, exc.status, exc.code, exc.message, exc.retryable)

    @app.exception_handler(UpstreamError)
    async def upstream_error(request: Request, exc: UpstreamError):
        return error(request, exc.status, exc.code, exc.message, exc.retryable)

    @app.exception_handler(404)
    async def not_found(request: Request, exc):
        return error(request, 404, "not_found", "Not found")

    @app.exception_handler(RequestValidationError)
    async def bad_params(request: Request, exc):
        return error(request, 400, "invalid_request", "Invalid path or query parameter")

    # ------------------------------------------------------ product health

    def capability_list() -> list[str]:
        return [
            "mission_control_ui",
            "report_export_json",
            "report_export_markdown",
            "finding_ticket_markdown",
            "benchmark_scoring_offline",
        ]

    @app.get("/v1/health")
    async def health(request: Request):
        status = await controller_status()
        return envelope(
            request,
            {
                "mode": settings.mode,
                "revision": settings.revision,
                "contract_version": "1.0",
                "ready": status["ready"],
            },
        )

    @app.get("/v1/capabilities")
    async def capabilities(request: Request):
        status = await controller_status()
        return envelope(
            request,
            {
                "mode": settings.mode,
                "revision": settings.revision,
                "contract_version": "1.0",
                "ready": status["ready"],
                "capabilities": capability_list(),
                "unsupported": sorted(reports.UNSUPPORTED),
            },
        )

    @app.get("/api/meta")
    async def meta(request: Request):
        status = await controller_status(force=True)
        caps = None
        if status["reachable"] and status["compatible"]:
            try:
                caps = validated(Capabilities, await app.state.client.call("GET", "/v1/capabilities"))[
                    "capabilities"
                ]
            except UpstreamError:
                caps = None
        return envelope(
            request,
            {
                "product_mode": settings.mode,
                "product_revision": settings.revision,
                "data_origin": settings.data_origin_label,
                "controller": status,
                "controller_capabilities": caps,
                "unsupported": reports.UNSUPPORTED,
            },
        )

    # ------------------------------------------------------------ session

    @app.post("/api/session")
    async def login(request: Request):
        nonlocal admissions_in_flight
        if admissions_in_flight >= MAX_SESSION_ADMISSIONS_IN_FLIGHT:
            raise ProductError(429, "rate_limited", "Sign-in temporarily limited", True)
        admissions_in_flight += 1
        try:
            raw = await limited_body(request)
            try:
                parsed = _json_strict(raw)
                token = parsed["token"] if isinstance(parsed, dict) else None
                if not isinstance(token, str) or set(parsed) != {"token"}:
                    raise ValueError
                sessions.validate_token(token)
            except (ValueError, KeyError, TypeError, RecursionError) as exc:
                raise ProductError(400, "invalid_request", "Provide a controller token") from exc
            try:
                admission = await app.state.client.call("GET", "/v1/auth/session", token=token)
            except UpstreamError as exc:
                if exc.status in {401, 403}:
                    raise ProductError(401, "unauthenticated", "Authentication required") from exc
                if exc.status == 429:
                    raise ProductError(429, "rate_limited", "Sign-in temporarily limited", True) from exc
                raise ProductError(
                    503, "dependency_unavailable", "Sign-in temporarily unavailable", True
                ) from exc
            if (
                not isinstance(admission, dict)
                or set(admission) != {"authenticated", "mode"}
                or admission["authenticated"] is not True
                or not isinstance(admission["mode"], str)
            ):
                raise ProductError(502, "invalid_upstream", "Invalid sign-in response")
            modes = {"integrated"} if settings.mode == "integrated" else STANDALONE_UPSTREAM_MODES
            if admission["mode"] not in modes:
                raise ProductError(503, "controller_mode_mismatch", "Sign-in temporarily unavailable")
            try:
                session = sessions.rotate(request.cookies.get(COOKIE), token)
            except SessionCapacityError as exc:
                raise ProductError(503, "session_capacity", "Sign-in temporarily unavailable", True) from exc
        finally:
            admissions_in_flight -= 1
        response = envelope(request, {"authenticated": True, "csrf": session.csrf, "run_ids": []})
        response.set_cookie(
            COOKIE,
            session.session_id,
            max_age=settings.session_ttl_seconds,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="strict",
            path="/",
        )
        return response

    @app.get("/api/session")
    async def session_info(request: Request):
        session = sessions.get(request.cookies.get(COOKIE))
        if session is None:
            return envelope(request, {"authenticated": False, "csrf": None, "run_ids": []})
        return envelope(
            request,
            {"authenticated": True, "csrf": session.csrf, "run_ids": list(session.run_ids)},
        )

    @app.delete("/api/session")
    async def logout(request: Request):
        session = session_for(request)
        if not sessions.csrf_ok(session, request.headers.get(CSRF_HEADER)):
            raise ProductError(403, "csrf_failed", "Missing or invalid CSRF token")
        sessions.destroy(session.session_id)
        response = envelope(request, {"authenticated": False})
        response.delete_cookie(COOKIE, path="/")
        return response

    # -------------------------------------------------- read-only proxies

    async def read_run(session: Session, run_id: str) -> dict:
        run = validated(Run, await upstream(session, "GET", f"/v1/runs/{run_id}"))
        if run["run_id"] != run_id:
            raise UpstreamError(502, "invalid_upstream", "Controller returned another run")
        return run

    async def read_events(session: Session, run_id: str, after_seq: int) -> dict:
        page = validated(
            Page[RunEvent],
            await upstream(session, "GET", f"/v1/runs/{run_id}/events", params={"after_seq": after_seq}),
        )
        last = after_seq
        for item in page["items"]:
            if item["run_id"] != run_id or item["seq"] <= last:
                raise UpstreamError(
                    502, "invalid_upstream", "Controller events out of order or for another run"
                )
            last = item["seq"]
        return page

    async def read_findings(session: Session, run_id: str, cursor: str | None) -> dict:
        params = {"cursor": cursor} if cursor else None
        return validated(
            Page[Finding],
            await upstream(session, "GET", f"/v1/runs/{run_id}/findings", params=params),
        )

    async def read_audit(session: Session, run_id: str, cursor: str | None) -> dict:
        params = {"cursor": cursor} if cursor else None
        page = validated(
            AuditPage,
            await upstream(session, "GET", f"/v1/runs/{run_id}/audit", params=params),
        )
        if any(item["run_id"] != run_id for item in page["items"]):
            raise UpstreamError(502, "invalid_upstream", "Audit records for another run")
        return page

    @app.get("/api/v1/runs/{run_id}")
    async def get_run(request: Request, run_id: Id):
        session = session_for(request)
        return envelope(request, await read_run(session, run_id))

    @app.get("/api/v1/runs/{run_id}/events")
    async def get_events(request: Request, run_id: Id, after_seq: Annotated[int, Query(ge=0, le=10**9)] = 0):
        session = session_for(request)
        return envelope(request, await read_events(session, run_id, after_seq))

    @app.get("/api/v1/runs/{run_id}/inventory")
    async def get_inventory(request: Request, run_id: Id):
        session = session_for(request)
        snapshot = validated(GraphSnapshot, await upstream(session, "GET", f"/v1/runs/{run_id}/inventory"))
        return envelope(request, snapshot)

    @app.get("/api/v1/candidate/runs/{run_id}")
    async def candidate_projection(
        request: Request, run_id: Id, after: Annotated[str | None, Query(pattern=CURSOR_PATTERN)] = None
    ):
        session = session_for(request)
        value = await upstream(
            session, "GET", f"/v1/candidate/runs/{run_id}", params={"after": after} if after else None
        )
        if (
            not isinstance(value, dict)
            or set(value) != {"source", "verified_live_finding", "inventory", "evidence", "receipts"}
            or value["source"] != "synthetic_candidate"
            or value["verified_live_finding"] is not False
        ):
            raise UpstreamError(502, "invalid_upstream", "Invalid candidate provenance")
        inventory = value["inventory"]
        if (
            not isinstance(inventory, dict)
            or inventory.get("status") not in {"available", "unavailable"}
            or set(inventory) != ({"status", "data"} if inventory["status"] == "available" else {"status"})
        ):
            raise UpstreamError(502, "invalid_upstream", "Invalid candidate inventory")
        if inventory["status"] == "available":
            inventory["data"] = validated(GraphSnapshot, inventory["data"])
        evidence = validated(CandidateEvidence, value["evidence"])
        if evidence["status"] == "unavailable":
            value["evidence"] = {"status": "unavailable"}
        else:
            value["evidence"] = reports.Sanitizer().deep(evidence)
        page = value["receipts"]
        if (
            not isinstance(page, dict)
            or set(page) != {"items", "next_cursor"}
            or not isinstance(page["items"], list)
            or len(page["items"]) > 100
            or page["next_cursor"] is not None
            and not re.fullmatch(ID_PATTERN, page["next_cursor"])
        ):
            raise UpstreamError(502, "invalid_upstream", "Invalid candidate receipt page")
        for item in page["items"]:
            if (
                not isinstance(item, dict)
                or set(item) != {"operation_id", "receipt"}
                or not isinstance(item["operation_id"], str)
                or not re.fullmatch(ID_PATTERN, item["operation_id"])
            ):
                raise UpstreamError(502, "invalid_upstream", "Invalid candidate operation")
            if item["receipt"] is not None:
                item["receipt"] = validated(CandidateReceipt, item["receipt"])
        return envelope(request, value)

    @app.get("/api/v1/runs/{run_id}/findings")
    async def get_findings(
        request: Request,
        run_id: Id,
        cursor: Annotated[str | None, Query(pattern=CURSOR_PATTERN)] = None,
    ):
        session = session_for(request)
        # Display copy: secrets redacted before anything reaches the browser.
        page = await read_findings(session, run_id, cursor)
        return envelope(request, reports.Sanitizer().deep(page))

    @app.get("/api/v1/findings/{finding_id}")
    async def get_finding(request: Request, finding_id: Id):
        session = session_for(request)
        finding = validated(Finding, await upstream(session, "GET", f"/v1/findings/{finding_id}"))
        return envelope(request, reports.Sanitizer().deep(finding))

    @app.get("/api/v1/runs/{run_id}/usage")
    async def get_usage(request: Request, run_id: Id):
        session = session_for(request)
        usage = validated(UsageRecord, await upstream(session, "GET", f"/v1/runs/{run_id}/usage"))
        return envelope(request, usage)

    @app.get("/api/v1/runs/{run_id}/audit")
    async def get_audit(
        request: Request,
        run_id: Id,
        cursor: Annotated[str | None, Query(pattern=CURSOR_PATTERN)] = None,
    ):
        session = session_for(request)
        return envelope(request, await read_audit(session, run_id, cursor))

    @app.get("/api/v1/runs/{run_id}/approvals")
    async def get_approvals(
        request: Request,
        run_id: Id,
        cursor: Annotated[str | None, Query(pattern=CURSOR_PATTERN)] = None,
    ):
        session = session_for(request)
        params = {"cursor": cursor} if cursor else None
        page = validated(
            Page[ApprovalSummary],
            await upstream(session, "GET", f"/v1/runs/{run_id}/approvals", params=params),
        )
        return envelope(request, page)

    # ---------------------------------------------- explicit mutations

    @app.post("/api/v1/targets")
    async def register_target(request: Request):
        session, key = mutation_guard(request)
        data = await body(request, TargetProfile)
        result = validated(
            TargetRegistered,
            await upstream(session, "POST", "/v1/targets", data=data, idempotency_key=key),
        )
        return envelope(request, result)

    @app.post("/api/v1/runs")
    async def start_run(request: Request):
        session, key = mutation_guard(request)
        data = await body(request, RunRequest)
        result = validated(
            RunStarted,
            await upstream(session, "POST", "/v1/runs", data=data, idempotency_key=key),
        )
        session.remember_run(result["run_id"])
        return envelope(request, result)

    @app.post("/api/v1/runs/{run_id}/halt")
    async def halt(request: Request, run_id: Id):
        session, key = mutation_guard(request)
        data = await body(request, HaltRequest)
        result = validated(
            HaltResult,
            await upstream(session, "POST", f"/v1/runs/{run_id}/halt", data=data, idempotency_key=key),
        )
        return envelope(request, result)

    @app.post("/api/v1/findings/{finding_id}/retest")
    async def retest(request: Request, finding_id: Id):
        session, key = mutation_guard(request)
        data = await body(request, RetestRequest)
        result = validated(
            RunStarted,
            await upstream(
                session,
                "POST",
                f"/v1/findings/{finding_id}/retest",
                data=data,
                idempotency_key=key,
            ),
        )
        session.remember_run(result["run_id"])
        return envelope(request, result)

    @app.post("/api/v1/approvals/{approval_id}/decision")
    async def decide(request: Request, approval_id: Id):
        session, key = mutation_guard(request)
        data = await body(request, ApprovalDecisionRequest)
        result = validated(
            Approval,
            await upstream(
                session,
                "POST",
                f"/v1/approvals/{approval_id}/decision",
                data=data,
                idempotency_key=key,
            ),
        )
        if result["approval_id"] != approval_id or result["plan_digest"] != data["plan_digest"]:
            raise UpstreamError(502, "invalid_upstream", "Approval response binding mismatch")
        return envelope(request, result)

    # ------------------------------------------------------------ reports

    async def section(coro_factory):
        try:
            return reports.available(await coro_factory())
        except UpstreamError as exc:
            if exc.status == 401:
                raise
            return reports.unavailable(exc.code, exc.message)
        except ProductError as exc:
            if exc.status == 401:
                raise
            return reports.unavailable(exc.code, exc.message)

    async def all_events(session: Session, run_id: str) -> dict:
        items, after, truncated = [], 0, False
        for _ in range(MAX_PAGES):
            page = await read_events(session, run_id, after)
            items += page["items"]
            if not page["next_cursor"] or not page["items"]:
                break
            after = items[-1]["seq"]
        else:
            truncated = True
        return {"items": items, "truncated": truncated}

    async def all_findings(session: Session, run_id: str) -> list:
        items, cursor, seen = [], None, set()
        for _ in range(MAX_PAGES):
            page = await read_findings(session, run_id, cursor)
            items += page["items"]
            cursor = page["next_cursor"]
            if not cursor:
                return items
            if cursor in seen:
                raise UpstreamError(502, "pagination_incomplete", "Controller repeated a findings cursor")
            seen.add(cursor)
        raise UpstreamError(502, "pagination_incomplete", "Findings exceed the report page limit")

    async def all_audit(session: Session, run_id: str) -> dict:
        items, cursor, verification, truncated = [], None, None, True
        for _ in range(MAX_PAGES):
            page = await read_audit(session, run_id, cursor)
            items += page["items"]
            verification = page["verification"]
            cursor = page["next_cursor"]
            if not cursor:
                truncated = False
                break
        return {"items": items, "next_cursor": None, "verification": verification, "truncated": truncated}

    async def build_run_report(session: Session, run_id: str) -> dict:
        status = await controller_status(force=True)
        controller = (
            reports.available(status["health"])
            if status["reachable"]
            else reports.unavailable(status["reason"], "Controller unreachable")
        )

        async def inventory():
            return validated(GraphSnapshot, await upstream(session, "GET", f"/v1/runs/{run_id}/inventory"))

        async def usage():
            return validated(UsageRecord, await upstream(session, "GET", f"/v1/runs/{run_id}/usage"))

        return reports.build_report(
            settings_mode=settings.mode,
            data_origin=settings.data_origin_label,
            product_revision=settings.revision,
            controller=controller,
            run=await section(lambda: read_run(session, run_id)),
            events=await section(lambda: all_events(session, run_id)),
            findings=await section(lambda: all_findings(session, run_id)),
            inventory=await section(inventory),
            usage=await section(usage),
            audit=await section(lambda: all_audit(session, run_id)),
        )

    def download(content: str, media: str, name: str) -> Response:
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)[:120]
        return PlainTextResponse(
            content,
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{safe}"'},
        )

    @app.get("/api/v1/runs/{run_id}/report.json")
    async def report_json(request: Request, run_id: Id):
        session = session_for(request)
        await require_compatible()
        report = await build_run_report(session, run_id)
        return download(
            json.dumps(report, indent=2, sort_keys=True),
            "application/json",
            f"kestrel-report-{run_id}.json",
        )

    @app.get("/api/v1/runs/{run_id}/report.md")
    async def report_md(request: Request, run_id: Id):
        session = session_for(request)
        await require_compatible()
        report = await build_run_report(session, run_id)
        return download(
            reports.report_markdown(report),
            "text/markdown; charset=utf-8",
            f"kestrel-report-{run_id}.md",
        )

    @app.get("/api/v1/findings/{finding_id}/ticket.md")
    async def ticket_md(request: Request, finding_id: Id):
        session = session_for(request)
        finding = validated(Finding, await upstream(session, "GET", f"/v1/findings/{finding_id}"))
        return download(
            reports.ticket_markdown(
                finding, data_origin=settings.data_origin_label, revision=settings.revision
            ),
            "text/markdown; charset=utf-8",
            f"kestrel-ticket-{finding_id}.md",
        )

    # ------------------------------------------------------------- static

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "DELETE"])
    async def unknown_api(request: Request, rest: str):
        return error(request, 404, "not_found", "Unknown product API route")

    app.mount("/", StaticFiles(directory=UI_DIR, html=True), name="ui")
    return app


def main() -> None:  # pragma: no cover - process entry point
    import uvicorn

    settings = load_settings()
    uvicorn.run(create_app(settings), host=settings.bind_host, port=settings.port)


if __name__ == "__main__":  # pragma: no cover
    main()
