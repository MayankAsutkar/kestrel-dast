"""Kestrel Mission Control backend-for-frontend.

Serves the static UI and a narrow, allowlisted proxy to the Controller
operator API. It never talks to Warden, Discovery, Verification or any target,
never fabricates data, and never substitutes fixture data for an unavailable
integrated Controller.
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
import secrets
import ssl
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import FastAPI, Query, Request
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError

from server import reports
from server.challenge_public import read_public_challenge
from server.config import Settings, load_settings
from server.controller_client import ControllerClient, UpstreamError
from server.google_auth import (
    GoogleOIDCProvider,
    OAuthTransaction,
    OAuthTransactionCapacityError,
    OAuthTransactionError,
    OAuthTransactionStore,
    WindowRateLimiter,
)
from server.lab_tickets import TicketAction, TicketState, ticket_downloadable
from server.schemas import (
    Approval,
    ApprovalDecisionRequest,
    ApprovalSummary,
    AuditPage,
    CandidateEvidence,
    CandidateReceipt,
    Capabilities,
    Finding,
    FixtureRetests,
    GraphSnapshot,
    HaltRequest,
    HaltResult,
    Health,
    LabDecision,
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
GOOGLE_BROWSER_COOKIE = "kestrel_google_tx"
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


@functools.lru_cache(maxsize=1)
def tls_context() -> ssl.SSLContext:
    """One verifying TLS context instead of reloading the CA bundle for every Controller call."""
    return httpx.create_ssl_context(trust_env=False)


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
    google_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    sessions = SessionStore(
        settings.session_ttl_seconds,
        settings.max_sessions,
        idle_ttl_seconds=settings.session_idle_ttl_seconds,
    )
    health_cache: dict = {"at": 0.0, "value": None}
    admissions_in_flight = 0
    oauth_transactions = OAuthTransactionStore()
    auth_rate_limiter = WindowRateLimiter()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.client = ControllerClient(
            settings.controller_url, settings.upstream_timeout_seconds, transport
        )
        if application.state.google_provider is not None:
            yield
            await application.state.google_provider.aclose()
            await application.state.client.aclose()
            return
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
    app.state.oauth_transactions = oauth_transactions
    app.state.auth_rate_limiter = auth_rate_limiter
    app.state.google_provider = (
        GoogleOIDCProvider(settings, transport=google_transport) if settings.google_oauth_enabled else None
    )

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

    def auth_redirect(code: str) -> RedirectResponse:
        # Only fixed local paths and enumerated error codes reach this redirect.
        response = RedirectResponse(f"/?auth_error={code}", status_code=303)
        response.headers["Cache-Control"] = "no-store"
        return response

    def auth_client_key(request: Request) -> str:
        # Do not trust X-Forwarded-For. The service must be behind its reviewed
        # proxy configuration before proxy-derived client identities are used.
        address = request.client.host if request.client else "unknown"
        return hashlib.sha256(address.encode("utf-8", "replace")).hexdigest()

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
            if settings.mode == "lab":
                compatible = mode == "lab"
            elif settings.mode == "integrated":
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
        if settings.local_demo_token and (
            request.headers.get("host") != settings.local_demo_host
            or request.headers.get("sec-fetch-site", "none") not in {"same-origin", "none"}
            or not _same_origin(request)
        ):
            response = error(request, 403, "denied", "Direct demo accepts only its local origin")
        elif request.method not in {"GET", "HEAD", "POST", "DELETE"}:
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
        # OAuth callback query strings contain one-time codes and state. Uvicorn
        # access logging reads the ASGI scope after the response returns, so
        # clear the query here to prevent those values appearing in access logs.
        if request.url.path == "/auth/google/callback":
            request.scope["query_string"] = b""
        if request.url.path.startswith(("/api/", "/v1/")) or request.url.path in {
            "/",
            "/index.html",
            "/js/boot.js",
            "/js/app.js",
            "/js/api.js",
            "/js/dom.js",
            "/js/pages.js",
            "/js/lab_pages.js",
            "/js/lab_inventory.js",
            "/js/lab_handoff.js",
            "/js/lab_report.js",
            "/js/lab_pdf.js",
            "/js/logic.js",
            "/css/handoff.css",
            "/css/app.css",
            "/js/challenge_page.js",
            "/data/evaluation-summary.json",
            "/data/inventory-review.json",
        }:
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
                "google_auth_enabled": settings.google_oauth_enabled,
                "local_demo_enabled": bool(settings.local_demo_token),
            },
        )

    def lab_client() -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=5, trust_env=False, transport=transport, verify=tls_context())

    async def lab_fetch(request: Request, path: str):
        if settings.mode != "lab":
            raise ProductError(404, "not_found", "Live lab is unavailable")
        if any(segment in (".", "..") for segment in path.split("/")):
            raise ProductError(400, "invalid_request", "Invalid record reference")
        session = session_for(request)
        await require_compatible()
        try:
            async with lab_client() as client:
                response = await client.get(
                    f"{settings.controller_url}{path}", headers={"Authorization": f"Bearer {session.token}"}
                )
            if response.status_code == 401:
                sessions.destroy(session.session_id)
                raise ProductError(401, "unauthenticated", "Controller rejected the session")
            if response.status_code == 404:
                raise ProductError(404, "not_found", "No matching record")
            if response.status_code == 403:
                raise ProductError(403, "forbidden", "Access refused")
            response.raise_for_status()
            record = _json_strict(response.content)
            if path in ("/runs", "/findings"):
                if not isinstance(record, list) or not all(isinstance(row, dict) for row in record):
                    raise ValueError
            elif not isinstance(record, dict):
                raise ValueError
            elif path == "/role":
                if set(record) != {"role"} or record["role"] not in ("viewer", "operator"):
                    raise ValueError
            elif path.startswith("/runs/") and record.get("run_id") != path.split("/")[2]:
                raise ValueError
            elif path.startswith("/findings/"):
                items, cursor = record.get("items"), record.get("next_before")
                if (
                    set(record) != {"items", "next_before"}
                    or not isinstance(items, list)
                    or len(items) > 30
                    or not all(isinstance(row, dict) for row in items)
                    or (cursor is not None and (type(cursor) is not int or cursor < 1))
                ):
                    raise ValueError
            return record
        except (ValueError, RecursionError) as exc:
            raise ProductError(502, "invalid_upstream", "Malformed laboratory record") from exc
        except httpx.HTTPError as exc:
            raise ProductError(
                503, "dependency_unavailable", "Live lab Controller unavailable", True
            ) from exc

    async def lab_read(request: Request, path: str):
        return envelope(request, await lab_fetch(request, path))

    @app.get("/api/lab/runs")
    async def lab_runs(request: Request):
        return await lab_read(request, "/runs")

    @app.get("/api/lab/runs/{run_id}")
    async def lab_run(run_id: Id, request: Request):
        return await lab_read(request, f"/runs/{run_id}")

    @app.get("/api/lab/role")
    async def lab_role(request: Request):
        return await lab_read(request, "/role")

    @app.get("/api/lab/findings/{finding_id}/history")
    async def lab_history(
        request: Request, finding_id: Id, before: int | None = Query(None, ge=1, le=2**63 - 1)
    ):
        cursor = f"&before={before}" if before is not None else ""
        return await lab_read(request, f"/findings/{finding_id}/history?limit=30{cursor}")

    @app.get("/api/lab/findings")
    async def lab_findings(request: Request):
        return await lab_read(request, "/findings")

    @app.get("/api/lab/health")
    async def lab_health(request: Request):
        return await lab_read(request, "/health")

    @app.get("/api/lab/tickets/{finding_id}")
    @app.post("/api/lab/tickets/{finding_id}")
    async def lab_ticket_record(finding_id: Id, request: Request):
        if settings.mode != "lab":
            raise ProductError(404, "not_found", "Lab tickets are unavailable")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", finding_id):
            raise ProductError(400, "invalid_request", "Invalid finding reference")
        command = None
        if request.method == "POST":
            session, _ = mutation_guard(request)
            command = await body(request, TicketAction)
        else:
            session = session_for(request)
        await require_compatible()
        try:
            async with lab_client() as client:
                result = await client.request(
                    request.method,
                    f"{settings.controller_url}/tickets/{finding_id}",
                    headers={"Authorization": f"Bearer {session.token}"},
                    json=command,
                )
            if result.status_code in {401, 403}:
                raise ProductError(403, "forbidden", "This action requires an authorized lab role")
            if result.status_code == 404:
                raise ProductError(404, "not_found", "No matching finding")
            if result.status_code == 409:
                raise ProductError(409, "conflict", "Record changed or ineligible for review. Reload.")
            if result.status_code == 422:
                raise ProductError(
                    422, "decision_refused", "Check the decision and any required review note."
                )
            result.raise_for_status()
            record = validated(TicketState, _json_strict(result.content))
            if record["finding_id"] != finding_id or (command and record["run_id"] != command["run_id"]):
                raise ProductError(502, "invalid_upstream", "Ticket reference mismatch")
            if command:
                expected = {"approve": "approved", "reject": "rejected"}.get(command["action"])
                if not record["ticket_id"] or (expected and expected != record["status"]):
                    raise ProductError(502, "invalid_upstream", "Ticket update unconfirmed")
            return envelope(request, record)
        except (ValueError, RecursionError) as exc:
            raise ProductError(502, "invalid_upstream", "Invalid lab ticket record") from exc
        except httpx.HTTPError as exc:
            raise ProductError(503, "dependency_unavailable", "Lab ticket unavailable", True) from exc

    @app.get("/api/challenge")
    async def challenge(request: Request):
        if settings.mode != "lab":
            raise ProductError(404, "not_found", "Judge-seeded challenge is unavailable")
        session_for(request)
        if settings.challenge_public_path is None:
            return envelope(request, {"status": "unavailable"})
        try:
            public = read_public_challenge(settings.challenge_public_path)
        except (OSError, ValueError) as exc:
            raise ProductError(
                503, "challenge_unavailable", "Challenge public results are unavailable", True
            ) from exc
        return envelope(request, public if public is not None else {"status": "unavailable"})

    @app.post("/api/lab/runs/{run_id}/halt")
    async def lab_halt(run_id: Id, request: Request):
        if settings.mode != "lab":
            raise ProductError(404, "not_found", "Live lab is unavailable")
        if run_id in (".", ".."):
            raise ProductError(400, "invalid_request", "Invalid run reference")
        session, _ = mutation_guard(request)
        await require_compatible()
        try:
            async with lab_client() as client:
                response = await client.post(
                    f"{settings.controller_url}/runs/{run_id}/halt",
                    headers={"Authorization": f"Bearer {session.token}"},
                )
            if response.status_code in (401, 403):
                raise ProductError(403, "forbidden", "Operator access required")
            errors = {
                404: "Run not found",
                409: "This run is already stopping or has ended",
            }
            if response.status_code in errors:
                raise ProductError(response.status_code, "halt_refused", errors[response.status_code])
            response.raise_for_status()
            record = _json_strict(response.content)
            if not isinstance(record, dict) or record.get("status") != "halted":
                raise ValueError
            return envelope(
                request,
                {
                    k: record.get(k)
                    for k in ("status", "requested_at", "acknowledged_at", "halt_ref", "in_flight_count")
                },
            )
        except (ValueError, RecursionError) as exc:
            raise ProductError(502, "invalid_upstream", "Halt unconfirmed") from exc
        except httpx.HTTPError as exc:
            raise ProductError(503, "dependency_unavailable", "Live lab halt unavailable", True) from exc

    @app.post("/api/lab/findings/{finding_id}/decision")
    async def lab_decision(finding_id: Id, request: Request):
        if settings.mode != "lab":
            raise ProductError(404, "not_found", "Live lab is unavailable")
        session, _ = mutation_guard(request)
        if finding_id in (".", ".."):
            raise ProductError(400, "invalid_request", "Invalid finding reference")
        data = await body(request, LabDecision)
        await require_compatible()
        try:
            async with lab_client() as client:
                response = await client.post(
                    f"{settings.controller_url}/findings/{finding_id}/decision",
                    json=data,
                    headers={"Authorization": f"Bearer {session.token}"},
                )
            if response.status_code in (401, 403):
                raise ProductError(403, "forbidden", "Only the operator can approve or dismiss findings")
            errors = {
                404: "Finding not found",
                409: "This decision conflicts with the current record. Check for newer evidence.",
                422: "Check the review details. A dismissal requires a reason.",
            }
            if response.status_code in errors:
                raise ProductError(response.status_code, "decision_refused", errors[response.status_code])
            response.raise_for_status()
            record = _json_strict(response.content)
            expected = {"confirm": "confirmed", "dismiss": "dismissed"}[data["decision"]]
            if (
                not isinstance(record, dict)
                or record.get("finding_id") != finding_id
                or record.get("run_id") != data["run_id"]
                or not isinstance(record.get("review"), dict)
                or record["review"].get("status") != expected
            ):
                raise ValueError
            return envelope(request, record)
        except (ValueError, RecursionError) as exc:
            raise ProductError(502, "invalid_upstream", "Finding review unconfirmed") from exc
        except httpx.HTTPError as exc:
            raise ProductError(503, "dependency_unavailable", "Live lab approval unavailable", True) from exc

    @app.get("/api/lab/findings/{finding_id}/ticket.md")
    async def lab_ticket_download(
        finding_id: Id, request: Request, run_id: str | None = Query(None, pattern=ID_PATTERN)
    ):
        # Read authorization, current evidence and approval from a single Controller snapshot.
        records = await lab_fetch(request, "/findings")
        matches = [row for row in records if row.get("finding_id") == finding_id]
        if not matches:
            raise ProductError(404, "not_found", "Finding not found")
        if len(matches) != 1:
            raise ProductError(502, "invalid_upstream", "Duplicate finding reference")
        finding = matches[0]
        if run_id is not None and run_id != finding.get("run_id"):
            raise ProductError(409, "conflict", "The observation changed. Reload the finding.")
        if not ticket_downloadable(finding):
            raise ProductError(409, "approval_required", "No current, eligible ticket for this finding")
        return download(
            reports.lab_ticket_markdown(finding, revision=settings.revision),
            "text/markdown; charset=utf-8",
            f"kestrel-ticket-{finding_id}.md",
        )

    # ------------------------------------------------------------ session

    async def validate_admission(token: str) -> None:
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
        if settings.mode == "integrated":
            modes = {"integrated"}
        elif settings.mode == "lab":
            # A lab Product admits only the live-lab Controller's "lab" admission mode.
            modes = {"lab"}
        else:
            modes = STANDALONE_UPSTREAM_MODES
        if admission["mode"] not in modes:
            raise ProductError(503, "controller_mode_mismatch", "Sign-in temporarily unavailable")

    @app.get("/auth/google")
    async def google_login(request: Request):
        provider = app.state.google_provider
        if not settings.google_oauth_enabled or provider is None:
            return auth_redirect("google_unavailable")
        if not auth_rate_limiter.allow(auth_client_key(request), "google-start", limit=5):
            return auth_redirect("temporarily_unavailable")
        browser_binding = request.cookies.get(GOOGLE_BROWSER_COOKIE)
        if not isinstance(browser_binding, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{40,128}", browser_binding
        ):
            browser_binding = secrets.token_urlsafe(32)
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        code_verifier = secrets.token_urlsafe(64)
        try:
            authorization_url = await provider.authorization_url(
                state=state, nonce=nonce, code_verifier=code_verifier
            )
            oauth_transactions.issue(
                state,
                OAuthTransaction(
                    nonce=nonce,
                    code_verifier=code_verifier,
                    browser_binding=browser_binding,
                    return_path="/",
                    expires_at=time.monotonic() + 300,
                ),
            )
        except OAuthTransactionCapacityError:
            return auth_redirect("temporarily_unavailable")
        except Exception:  # noqa: BLE001 - provider/config errors must not leak
            return auth_redirect("provider_unavailable")
        response = RedirectResponse(authorization_url, status_code=302)
        response.headers["Cache-Control"] = "no-store"
        response.set_cookie(
            GOOGLE_BROWSER_COOKIE,
            browser_binding,
            max_age=300,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="lax",
            path="/auth/google/callback",
        )
        return response

    @app.get("/auth/google/callback")
    async def google_callback(request: Request):
        nonlocal admissions_in_flight
        provider = app.state.google_provider
        if not settings.google_oauth_enabled or provider is None:
            return auth_redirect("google_unavailable")
        if not auth_rate_limiter.allow(auth_client_key(request), "google-callback", limit=12):
            return auth_redirect("temporarily_unavailable")
        state_values = request.query_params.getlist("state")
        code_values = request.query_params.getlist("code")
        error_values = request.query_params.getlist("error")
        state = state_values[0] if len(state_values) == 1 else None
        try:
            transaction = oauth_transactions.consume(state, request.cookies.get(GOOGLE_BROWSER_COOKIE))
        except OAuthTransactionError:
            response = auth_redirect("authentication_failed")
            response.delete_cookie(GOOGLE_BROWSER_COOKIE, path="/auth/google/callback")
            return response
        if len(error_values) > 1 or error_values:
            failure = "sign_in_cancelled" if error_values[0] == "access_denied" else "authentication_failed"
            response = auth_redirect(failure)
            response.delete_cookie(GOOGLE_BROWSER_COOKIE, path="/auth/google/callback")
            return response
        if len(code_values) != 1 or not code_values[0] or len(code_values[0]) > 4096:
            response = auth_redirect("authentication_failed")
            response.delete_cookie(GOOGLE_BROWSER_COOKIE, path="/auth/google/callback")
            return response
        if admissions_in_flight >= MAX_SESSION_ADMISSIONS_IN_FLIGHT:
            response = auth_redirect("temporarily_unavailable")
            response.delete_cookie(GOOGLE_BROWSER_COOKIE, path="/auth/google/callback")
            return response
        admissions_in_flight += 1
        try:
            profile = await provider.authenticate(
                code=code_values[0],
                nonce=transaction.nonce,
                code_verifier=transaction.code_verifier,
            )
            subject = profile.get("subject") if isinstance(profile, dict) else None
            email = profile.get("email") if isinstance(profile, dict) else None
            if (
                not isinstance(subject, str)
                or not subject
                or profile.get("email_verified") is not True
                or not isinstance(email, str)
            ):
                raise ValueError("identity rejected")
            mapped_token = settings.google_subject_tokens.get(subject)
            if mapped_token is None:
                response = auth_redirect("access_denied")
                response.delete_cookie(GOOGLE_BROWSER_COOKIE, path="/auth/google/callback")
                return response
            await validate_admission(mapped_token)
            session = sessions.rotate(
                request.cookies.get(COOKIE),
                mapped_token,
                auth_method="google",
                identity={
                    "provider": "Google",
                    "email": email[:320],
                    "name": str(profile.get("name", ""))[:160],
                },
            )
        except SessionCapacityError:
            response = auth_redirect("temporarily_unavailable")
            response.delete_cookie(GOOGLE_BROWSER_COOKIE, path="/auth/google/callback")
            return response
        except UpstreamError as exc:
            response = auth_redirect("access_denied" if exc.status in (401, 403) else "provider_unavailable")
            response.delete_cookie(GOOGLE_BROWSER_COOKIE, path="/auth/google/callback")
            return response
        except Exception:  # noqa: BLE001 - no provider, claim, or token details in the browser
            response = auth_redirect("authentication_failed")
            response.delete_cookie(GOOGLE_BROWSER_COOKIE, path="/auth/google/callback")
            return response
        finally:
            admissions_in_flight -= 1
        response = RedirectResponse(transaction.return_path, status_code=303)
        response.headers["Cache-Control"] = "no-store"
        response.set_cookie(
            COOKIE,
            session.session_id,
            max_age=settings.session_ttl_seconds,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="strict",
            path="/",
        )
        response.delete_cookie(GOOGLE_BROWSER_COOKIE, path="/auth/google/callback")
        return response

    @app.post("/api/session")
    async def login(request: Request):
        nonlocal admissions_in_flight
        if settings.local_demo_token:
            raise ProductError(403, "denied", "Token sign-in is disabled in direct demo mode")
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
            await validate_admission(token)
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
        nonlocal admissions_in_flight
        session = sessions.get(request.cookies.get(COOKIE))
        created = False
        if session is None and settings.local_demo_token:
            if admissions_in_flight >= MAX_SESSION_ADMISSIONS_IN_FLIGHT:
                raise ProductError(429, "rate_limited", "Demo session temporarily limited", True)
            admissions_in_flight += 1
            try:
                await validate_admission(settings.local_demo_token)
                try:
                    session = sessions.rotate(
                        request.cookies.get(COOKIE), settings.local_demo_token, auth_method="local_demo"
                    )
                except SessionCapacityError as exc:
                    raise ProductError(503, "session_capacity", "Demo temporarily unavailable", True) from exc
                created = True
            finally:
                admissions_in_flight -= 1
        if session is None:
            return envelope(
                request,
                {
                    "authenticated": False,
                    "csrf": None,
                    "run_ids": [],
                    "auth_method": None,
                    "identity": None,
                },
            )
        response = envelope(
            request,
            {
                "authenticated": True,
                "csrf": session.csrf,
                "run_ids": list(session.run_ids),
                "auth_method": session.auth_method,
                "identity": session.identity or None,
            },
        )
        if created:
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
        # Run identity and permission are required. Only secondary sections can be partial.
        run = await read_run(session, run_id)
        controller = (
            reports.available(status["health"])
            if status["reachable"]
            else reports.unavailable(status["reason"], "Controller unreachable")
        )

        async def inventory():
            return validated(GraphSnapshot, await upstream(session, "GET", f"/v1/runs/{run_id}/inventory"))

        async def usage():
            return validated(UsageRecord, await upstream(session, "GET", f"/v1/runs/{run_id}/usage"))

        async def fixture_retests():
            results = validated(
                FixtureRetests, await upstream(session, "GET", f"/v1/fixture/runs/{run_id}/retest")
            )
            if results["run_id"] != run_id:
                raise UpstreamError(502, "invalid_upstream", "Retest belongs to another run")
            for item in results["items"]:
                if item["target_ref"] != run["target_ref"] or item["revision"] != run["revision"]:
                    raise UpstreamError(502, "invalid_upstream", "Retest target or revision mismatch")
                if run["status"] != "completed" and item["outcome"] != "unavailable":
                    raise UpstreamError(502, "incomplete_run", "Refresh after the retest completes")
                original = validated(
                    Finding, await upstream(session, "GET", f"/v1/findings/{item['finding_id']}")
                )
                if original["revision"] != item["previous_revision"] or any(
                    original[key] != item[key] for key in ("finding_id", "target_ref", "invariant_ref")
                ):
                    raise UpstreamError(502, "invalid_upstream", "Retest does not match original finding")
            return results

        retests = None
        if (
            settings.mode == "standalone"
            and status["reachable"]
            and status["health"]["mode"] == "standalone_fixture"
        ):
            retests = await section(fixture_retests)

        return reports.build_report(
            settings_mode=settings.mode,
            data_origin=settings.data_origin_label,
            product_revision=settings.revision,
            controller=controller,
            run=reports.available(run),
            retest_results=retests,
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
        if settings.mode == "lab":
            raise ProductError(404, "not_found", "Use the lab finding review workflow")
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
