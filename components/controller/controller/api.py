"""Authenticated controller API. The controller never connects to targets."""
# FastAPI resolves dependencies declared as default values.
# ruff: noqa: B008

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import sqlite3
import uuid
from contextlib import asynccontextmanager, closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from controller.budgets import BudgetGovernor
from controller.compatibility import dispatch_allowed, peer_is_ready
from controller.contracts import (
    ApprovalRequest,
    ApprovalSummary,
    AuditRecord,
    AuditVerification,
    ChangeEvent,
    Envelope,
    HaltRequest,
    Limits,
    Page,
    RetestRequest,
    RunRequest,
    TargetProfile,
)
from controller.model_runtime import FixtureModelRuntime
from controller.orchestration import OrchestrationError, Orchestrator
from controller.peers import PeerClient, PeerError

MAX_REQUEST_BYTES = 131072
SESSION_ADMISSION_LIMIT = 60
SESSION_ADMISSION_WINDOW_SECONDS = 60
PRODUCT_ROLES = {"viewer", "operator", "reviewer"}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


class BoundedPostBody:
    """Reject an oversized ASGI stream before the JSON middleware buffers it."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        received = 0

        async def bounded_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > MAX_REQUEST_BYTES:
                raise ApiError(413, "invalid_request", "Request too large")
            return message

        return await self.app(scope, bounded_receive, send)


def now() -> datetime:
    return datetime.now(UTC)


def unexpired(value: str) -> bool:
    return datetime.fromisoformat(value) > now()


def encode(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def create_app(config: dict | None = None) -> FastAPI:
    config = config or {}
    staging = config.get("staging", os.getenv("KESTREL_READ_ONLY_STAGING") == "1")
    mode = config.get("mode", os.getenv("KESTREL_MODE", "standalone"))
    if mode not in ("standalone", "integrated"):
        raise ValueError("invalid KESTREL_MODE")
    if os.getenv("KESTREL_CONTRACT_VERSION", "1.0") != "1.0":
        raise ValueError("unsupported contract version")
    state_dir = Path(config.get("state_dir", os.getenv("KESTREL_STATE_DIR", ".state")))
    state_dir.mkdir(parents=True, exist_ok=True)
    path = state_dir / "controller.sqlite3"
    identities = config.get("identities")
    if identities is None:
        identities = json.loads(
            os.getenv("KESTREL_IDENTITIES", "{}"), object_pairs_hook=unique_object
        )
    limits_config = config.get("limits")
    if limits_config is None:
        limits_config = json.loads(os.getenv("KESTREL_LIMITS", "{}"))
    limits = {k: Limits.model_validate(v) for k, v in limits_config.items()}
    if any(k != v.limits_ref for k, v in limits.items()):
        raise ValueError("limits reference mismatch")
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS controller_schema (version INTEGER NOT NULL);
        INSERT INTO controller_schema SELECT 1 WHERE NOT EXISTS (SELECT 1 FROM controller_schema);
        CREATE TABLE IF NOT EXISTS targets (target_ref TEXT PRIMARY KEY, profile TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS deployments (event_id TEXT PRIMARY KEY, target_ref TEXT NOT NULL, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS api_idempotency (caller TEXT NOT NULL, operation TEXT NOT NULL,
          key TEXT NOT NULL, body TEXT NOT NULL, response TEXT NOT NULL,
          PRIMARY KEY(caller, operation, key));
        CREATE TABLE IF NOT EXISTS controller_limits_registry (
          limits_ref TEXT PRIMARY KEY, document TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS controller_session_admission (
          singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
          window_started INTEGER NOT NULL, attempts INTEGER NOT NULL);
        """)
        if db.execute("SELECT version FROM controller_schema").fetchall() != [(1,)]:
            raise ValueError("unsupported controller schema")
        for ref, value in limits.items():
            document = encode(value.model_dump())
            previous = db.execute(
                "SELECT document FROM controller_limits_registry WHERE limits_ref=?",
                (ref,),
            ).fetchone()
            if previous and previous[0] != document:
                raise ValueError(
                    "limits references are immutable; issue a new reference"
                )
            db.execute(
                "INSERT OR IGNORE INTO controller_limits_registry VALUES (?,?)",
                (ref, document),
            )

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        active: dict[str, asyncio.Task] = {}

        async def dispatch():
            while True:
                if application.state.scheduler is not None and await peer_ready():
                    application.state.scheduler.recover_stale()
                    active_copy = list(active.items())
                    for run_id, task in active_copy:
                        if task.done():
                            active.pop(run_id, None)
                            if not task.cancelled():
                                task.exception()
                    for run_id in application.state.scheduler.queued_run_ids(100):
                        if run_id not in active and len(active) < 16:
                            active[run_id] = asyncio.create_task(
                                application.state.scheduler.advance(run_id)
                            )
                await asyncio.sleep(2 if mode == "integrated" else 0.5)

        worker = asyncio.create_task(dispatch())
        application.state.worker_task = worker
        try:
            yield
        finally:
            worker.cancel()
            for task in active.values():
                task.cancel()
            await asyncio.gather(worker, *active.values(), return_exceptions=True)
            if application.state.peers is not None:
                await application.state.peers.aclose()

    app = FastAPI(
        title="Kestrel Controller",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.db_path = path
    app.state.worker_task = None
    app.state.mode = mode
    app.state.identities = identities
    app.state.limits = limits
    app.state.budget = BudgetGovernor(path)
    fixture_model = config.get("fixture_model")
    if fixture_model is None and os.getenv("KESTREL_FIXTURE_MODEL"):
        fixture_model = json.loads(os.environ["KESTREL_FIXTURE_MODEL"])
    app.state.model_runtime = None
    if fixture_model is not None:
        if mode != "standalone" or not isinstance(fixture_model, dict):
            raise ValueError("fixture model requires explicit standalone configuration")
        allowed = {"daily_cap", "approved_refs", "timeout", "provider"}
        if not set(fixture_model) <= allowed or not {
            "daily_cap",
            "approved_refs",
        } <= set(fixture_model):
            raise ValueError("invalid fixture model configuration")
        app.state.model_runtime = FixtureModelRuntime(
            state_dir / "fixture-model.sqlite3",
            mode=mode,
            daily_cap=fixture_model["daily_cap"],
            approved_refs=fixture_model["approved_refs"],
            timeout=fixture_model.get("timeout", 1),
            provider=fixture_model.get("provider"),
        )
    app.state.peers = config.get("peers")
    app.state.scheduler = config.get("scheduler")
    if app.state.peers is not None and getattr(app.state.peers, "mode", None) != mode:
        raise ValueError("peer mode does not match controller mode")
    if (
        app.state.scheduler is not None
        and getattr(app.state.scheduler, "mode", None) != mode
    ):
        raise ValueError("scheduler mode does not match controller mode")
    if app.state.scheduler is None:
        try:
            if app.state.peers is None:
                urls = {
                    name: os.getenv(f"KESTREL_{name.upper()}_URL", "")
                    for name in ("discovery", "verification", "warden")
                }
                tokens = {
                    name: os.getenv(f"KESTREL_{name.upper()}_TOKEN", "")
                    for name in ("discovery", "verification", "warden")
                }
                app.state.peers = PeerClient(
                    mode,
                    urls=urls if mode == "integrated" else None,
                    tokens=tokens if mode == "integrated" else None,
                )
            if mode == "standalone" and isinstance(app.state.peers, PeerClient):
                app.state.peers.attach_fixture_storage(
                    str(state_dir / "fixture-peers.sqlite3")
                )
            app.state.scheduler = Orchestrator(
                path, app.state.peers, mode, model_runtime=app.state.model_runtime
            )
            if not staging:
                app.state.scheduler.recover_stale()
        except ValueError:
            app.state.scheduler = None

    if staging:
        from controller.staging import initialize, workspace_data

        if (
            mode != "integrated"
            or limits
            or not app.state.scheduler
            or not app.state.peers
        ):
            raise ValueError(
                "Read-only staging requires integrated peers and no limits"
            )
        initialize(
            path,
            identities,
            json.loads(
                os.getenv("KESTREL_STAGING_CATALOG", "[]"),
                object_pairs_hook=unique_object,
            ),
        )

    async def peer_ready() -> bool:
        if staging or not dispatch_allowed(mode):
            return False
        if app.state.scheduler is None or app.state.peers is None:
            return False
        worker = app.state.worker_task
        if worker is not None and worker.done():
            return False
        if mode == "standalone":
            return True
        try:
            for service in ("discovery", "verification", "warden"):
                capability = await app.state.peers.call(
                    service, "GET", "/v1/capabilities"
                )
                if not peer_is_ready(service, capability):
                    return False
            return True
        except PeerError:
            return False

    @app.middleware("http")
    async def safe_boundary(request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex
        request.state.correlation_header = request.state.request_id
        try:
            if staging and request.method != "GET":
                raise ApiError(403, "denied", "Read-only staging")
            size = request.headers.get("content-length")
            if request.method == "POST" and (
                not size
                or not size.isascii()
                or not size.isdecimal()
                or len(size.lstrip("0")) > len(str(MAX_REQUEST_BYTES))
                or int(size.lstrip("0") or "0") > MAX_REQUEST_BYTES
                or request.headers.get("transfer-encoding")
            ):
                raise ApiError(413, "invalid_request", "Request too large")
            if request.method == "POST":
                raw = await request.body()
                if size is None or len(raw) != int(size.lstrip("0") or "0"):
                    raise ApiError(413, "invalid_request", "Invalid request size")
                try:
                    parsed = json.loads(
                        raw,
                        object_pairs_hook=unique_object,
                        parse_constant=lambda _: (_ for _ in ()).throw(
                            ValueError("non-finite number")
                        ),
                    )
                    if (
                        isinstance(parsed, dict)
                        and isinstance(parsed.get("request_id"), str)
                        and 0 < len(parsed["request_id"]) <= 128
                    ):
                        request.state.request_id = parsed["request_id"]
                except (ValueError, UnicodeError, RecursionError) as exc:
                    raise ApiError(
                        400, "invalid_schema", "Invalid JSON document"
                    ) from exc
            response = await call_next(request)
        except ApiError as exc:
            response = error(request, exc.status, exc.code, exc.message)
        except Exception:  # noqa: BLE001 - sanitize unexpected failures at boundary
            response = error(request, 500, "failed", "Internal error")
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Request-ID"] = request.state.correlation_header
        return response

    def error(request: Request, status: int, code: str, message: str) -> JSONResponse:
        headers = {"Cache-Control": "no-store"}
        if status == 429:
            headers["Retry-After"] = str(SESSION_ADMISSION_WINDOW_SECONDS)
        return JSONResponse(
            status_code=status,
            headers=headers,
            content={
                "schema_version": "1.0",
                "request_id": request.state.request_id,
                "error": {"code": code, "message": message, "retryable": status == 429},
            },
        )

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError):
        return error(request, exc.status, exc.code, exc.message)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        return error(
            request,
            exc.status_code,
            "not_found" if exc.status_code == 404 else "invalid_request",
            "Request cannot be handled",
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        if any(
            error.get("loc", ())[-1:] == ("schema_version",)
            and error.get("type") == "literal_error"
            for error in exc.errors()
        ):
            return error(
                request, 409, "incompatible_contract", "Unsupported contract version"
            )
        return error(request, 400, "invalid_schema", "Invalid request envelope or data")

    @app.exception_handler(OrchestrationError)
    async def orchestration_error(request: Request, exc: OrchestrationError):
        del exc
        return error(
            request, 409, "conflict", "Run rejected or conflicts with existing request"
        )

    @app.exception_handler(PeerError)
    async def peer_error(request: Request, exc: PeerError):
        del exc
        return error(
            request, 503, "dependency_unavailable", "Peer unavailable or invalid"
        )

    def success(request: Request, data: object) -> dict:
        return {
            "schema_version": "1.0",
            "request_id": request.state.request_id,
            "data": data,
        }

    def authenticate(authorization: Annotated[str | None, Header()] = None) -> dict:
        if not authorization or not authorization.startswith("Bearer "):
            raise ApiError(401, "unauthenticated", "Authentication required")
        token = authorization[7:]
        if (
            not token
            or len(token) > 4096
            or not token.isascii()
            or not token.isprintable()
            or any(c.isspace() for c in token)
        ):
            raise ApiError(401, "unauthenticated", "Authentication required")
        principal = None
        for configured, value in identities.items():
            if hmac.compare_digest(token.encode(), configured.encode()):
                principal = value
        if (
            not isinstance(principal, dict)
            or not isinstance(principal.get("roles"), list)
            or not isinstance(principal.get("targets"), list)
            or not isinstance(principal.get("identity_ref"), str)
        ):
            raise ApiError(401, "unauthenticated", "Authentication required")
        return principal

    def authorize(principal: dict, role: str, target: str | None = None):
        if role not in principal["roles"] or (
            target is not None and target not in principal["targets"]
        ):
            raise ApiError(403, "denied", "Permission denied")

    def idem_key(key: str | None) -> str:
        if not key or len(key) > 128:
            raise ApiError(400, "invalid_request", "Idempotency-Key required")
        return key

    def target_for(ref: str) -> dict:
        with closing(sqlite3.connect(path)) as db, db:
            row = db.execute(
                "SELECT profile FROM targets WHERE target_ref=?", (ref,)
            ).fetchone()
        if not row:
            raise ApiError(404, "not_found", "Target not found")
        return json.loads(row[0])

    def mutation(caller: str, operation: str, key: str, body: dict, fn):
        encoded = encode(body)
        with closing(sqlite3.connect(path, timeout=10, isolation_level=None)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT body,response FROM api_idempotency WHERE caller=? AND operation=? AND key=?",
                (caller, operation, key),
            ).fetchone()
            if row:
                if row[0] != encoded:
                    raise ApiError(409, "conflict", "Idempotency conflict")
                return json.loads(row[1])
            result = fn(db)
            db.execute(
                "INSERT INTO api_idempotency VALUES (?,?,?,?,?)",
                (caller, operation, key, encoded, encode(result)),
            )
            db.commit()
            return result

    @app.get("/v1/health")
    async def health(request: Request):
        return success(
            request,
            {
                "mode": mode,
                "revision": os.getenv("KESTREL_REVISION", "unknown"),
                "contract_version": "1.0",
                "ready": bool(identities)
                and any(unexpired(x.deadline_at) for x in limits.values())
                and await peer_ready(),
            },
        )

    @app.get("/v1/capabilities")
    async def capabilities(request: Request):
        return success(
            request,
            {
                "mode": mode,
                "revision": os.getenv("KESTREL_REVISION", "unknown"),
                "contract_version": "1.0",
                "ready": bool(identities)
                and any(unexpired(x.deadline_at) for x in limits.values())
                and await peer_ready(),
                "capabilities": ["target_metadata", "deployment_events", "rule_only"],
            },
        )

    def reserve_session_admission() -> None:
        # Shared across workers using the same Controller database.
        # No credentials or caller-supplied network identifiers are stored.
        try:
            with closing(sqlite3.connect(path, timeout=1)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                started = int(now().timestamp())
                row = db.execute(
                    "SELECT window_started, attempts FROM controller_session_admission "
                    "WHERE singleton=1"
                ).fetchone()
                if row is None or started - row[0] >= SESSION_ADMISSION_WINDOW_SECONDS:
                    db.execute(
                        "INSERT INTO controller_session_admission VALUES (1, ?, 1) "
                        "ON CONFLICT(singleton) DO UPDATE SET "
                        "window_started=excluded.window_started, attempts=1",
                        (started,),
                    )
                elif row[1] >= SESSION_ADMISSION_LIMIT:
                    raise ApiError(429, "rate_limited", "Sign-in temporarily limited")
                else:
                    db.execute(
                        "UPDATE controller_session_admission SET attempts=attempts+1 "
                        "WHERE singleton=1"
                    )
        except sqlite3.Error as exc:
            raise ApiError(
                503, "dependency_unavailable", "Sign-in temporarily unavailable"
            ) from exc

    @app.get("/v1/session")
    @app.get("/v1/auth/session")
    def validate_session(
        request: Request, authorization: Annotated[str | None, Header()] = None
    ):
        reserve_session_admission()
        principal = authenticate(authorization)
        if not any(
            isinstance(role, str) and role in PRODUCT_ROLES
            for role in principal["roles"]
        ):
            raise ApiError(401, "unauthenticated", "Authentication required")
        # Credential admission is not permission to access any target or run.
        data = {"authenticated": True}
        if request.url.path == "/v1/auth/session":
            data["mode"] = mode
        return JSONResponse(
            success(request, data),
            headers={"Cache-Control": "no-store"},
        )

    if staging:

        @app.get("/v1/staging/identity")
        def binding(request: Request, principal: dict = Depends(authenticate)):
            authorize(principal, "viewer")
            return success(
                request,
                {
                    "identity_ref": principal["identity_ref"],
                    "scoped": bool(principal["targets"]),
                },
            )

        @app.get("/v1/staging/workspace")
        async def workspace(request: Request, principal: dict = Depends(authenticate)):
            authorize(principal, "viewer")
            return success(
                request, await workspace_data(path, principal, app.state.peers)
            )

    @app.post("/v1/targets")
    async def register_target(
        request: Request,
        envelope: Envelope[TargetProfile],
        principal: dict = Depends(authenticate),
        idempotency_key: str | None = Header(default=None),
    ):
        target = envelope.data.model_dump()
        authorize(principal, "operator", target["target_ref"])
        if not unexpired(target["expires_at"]) or not target["authorized"]:
            raise ApiError(422, "expired", "Target authorization invalid")
        if mode == "standalone" and target["environment"] != "synthetic_lab":
            raise ApiError(403, "denied", "Standalone accepts synthetic labs only")

        def write(db):
            row = db.execute(
                "SELECT profile FROM targets WHERE target_ref=?",
                (target["target_ref"],),
            ).fetchone()
            if row and row[0] != encode(target):
                raise ApiError(409, "conflict", "Target already registered")
            db.execute(
                "INSERT OR IGNORE INTO targets VALUES (?,?)",
                (target["target_ref"], encode(target)),
            )
            return {"target_ref": target["target_ref"], "readiness": "registered"}

        return success(
            request,
            mutation(
                principal["identity_ref"],
                "targets",
                idem_key(idempotency_key),
                target,
                write,
            ),
        )

    @app.post("/v1/events/deploy")
    async def deploy(
        request: Request,
        envelope: Envelope[ChangeEvent],
        principal: dict = Depends(authenticate),
        idempotency_key: str | None = Header(default=None),
    ):
        event = envelope.data.model_dump()
        authorize(principal, "deployer", event["target_ref"])
        target_for(event["target_ref"])
        if event["source"] != "deploy":
            raise ApiError(422, "invalid_request", "Expected deploy source")

        def write(db):
            row = db.execute(
                "SELECT body FROM deployments WHERE event_id=?", (event["event_id"],)
            ).fetchone()
            if row and row[0] != encode(event):
                raise ApiError(409, "conflict", "Deployment event conflict")
            if row:
                return {"event_id": event["event_id"], "duplicate": True}
            observed = datetime.fromisoformat(event["observed_at"])
            if abs(now() - observed) > timedelta(minutes=5):
                raise ApiError(
                    422, "expired", "Deployment event outside allowed window"
                )
            current = json.loads(
                db.execute(
                    "SELECT profile FROM targets WHERE target_ref=?",
                    (event["target_ref"],),
                ).fetchone()[0]
            )
            if (
                not current["authorized"]
                or not unexpired(current["expires_at"])
                or event["previous_revision"] != current["revision"]
            ):
                raise ApiError(
                    409, "conflict", "Stale target revision or authorization"
                )
            current["revision"] = event["revision"]
            db.execute(
                "UPDATE targets SET profile=? WHERE target_ref=?",
                (encode(current), event["target_ref"]),
            )
            db.execute(
                "INSERT INTO deployments VALUES (?,?,?)",
                (event["event_id"], event["target_ref"], encode(event)),
            )
            return {"event_id": event["event_id"], "duplicate": bool(row)}

        return success(
            request,
            mutation(
                principal["identity_ref"],
                "deploy",
                idem_key(idempotency_key),
                event,
                write,
            ),
        )

    @app.post("/v1/runs")
    async def start_run(
        request: Request,
        envelope: Envelope[RunRequest],
        principal: dict = Depends(authenticate),
        idempotency_key: str | None = Header(default=None),
    ):
        data = envelope.data.model_dump()
        authorize(principal, "operator", data["target_ref"])
        target = target_for(data["target_ref"])
        if not target["authorized"] or not unexpired(target["expires_at"]):
            raise ApiError(403, "expired", "Target authorization expired")
        selected = limits.get(data["limits_ref"])
        if not selected or not unexpired(selected.deadline_at):
            raise ApiError(422, "invalid_request", "Limits unavailable or expired")
        event = None
        if data["event_id"]:
            with closing(sqlite3.connect(path)) as db, db:
                row = db.execute(
                    "SELECT body FROM deployments WHERE event_id=? AND target_ref=?",
                    (data["event_id"], data["target_ref"]),
                ).fetchone()
            if not row:
                raise ApiError(404, "not_found", "Deployment event not found")
            event = json.loads(row[0])
            if event["revision"] != data["revision"]:
                raise ApiError(409, "conflict", "Revision mismatch")
            # Provenance derives from the authenticated deployer, not the request boolean.
            event["source_verified"] = True
        if target["revision"] != data["revision"]:
            raise ApiError(409, "conflict", "Revision mismatch")
        if not await peer_ready():
            raise ApiError(503, "dependency_unavailable", "Scheduler unavailable")
        target = {**target, "revision": data["revision"]}
        result = app.state.scheduler.create_run(
            target,
            selected.model_dump(),
            "run:" + idem_key(idempotency_key),
            principal["identity_ref"],
            event,
        )
        return success(
            request, {"run_id": result["run_id"], "status": result["status"]}
        )

    def get_run(run_id: str, principal: dict, role: str = "viewer") -> dict:
        if app.state.scheduler is None:
            raise ApiError(503, "dependency_unavailable", "Scheduler unavailable")
        run = app.state.scheduler.get_run(run_id)
        if not run:
            raise ApiError(404, "not_found", "Run not found")
        authorize(principal, role, run["target_ref"])
        return run

    @app.get("/v1/runs/{run_id}")
    async def read_run(
        run_id: str, request: Request, principal: dict = Depends(authenticate)
    ):
        run = get_run(run_id, principal)
        return success(
            request,
            {
                k: run.get(k)
                for k in (
                    "run_id",
                    "target_ref",
                    "revision",
                    "status",
                    "stage",
                    "started_at",
                    "ended_at",
                )
            },
        )

    @app.get("/v1/runs/{run_id}/events")
    async def events(
        run_id: str,
        request: Request,
        after_seq: int = 0,
        principal: dict = Depends(authenticate),
    ):
        get_run(run_id, principal)
        if after_seq < 0:
            raise ApiError(400, "invalid_request", "Invalid cursor")
        return success(request, app.state.scheduler.list_events(run_id, after_seq, 100))

    @app.get("/v1/runs/{run_id}/inventory")
    async def inventory(
        run_id: str, request: Request, principal: dict = Depends(authenticate)
    ):
        get_run(run_id, principal)
        snapshot = app.state.scheduler.snapshot(run_id)
        if snapshot is None:
            raise ApiError(404, "not_found", "Snapshot unavailable")
        return success(request, snapshot)

    @app.get("/v1/runs/{run_id}/findings")
    async def findings(
        run_id: str,
        request: Request,
        cursor: str | None = None,
        principal: dict = Depends(authenticate),
    ):
        get_run(run_id, principal)
        if cursor is not None and (
            not cursor.isascii() or not cursor.isdigit() or len(cursor) > 8
        ):
            raise ApiError(400, "invalid_request", "Invalid cursor")
        offset = int(cursor or "0")
        items = app.state.scheduler.findings(run_id)
        page = items[offset : offset + 100]
        next_cursor = (
            str(offset + len(page)) if offset + len(page) < len(items) else None
        )
        return success(request, {"items": page, "next_cursor": next_cursor})

    def lookup_finding(finding_id: str, principal: dict, role: str) -> dict:
        with closing(sqlite3.connect(path)) as db, db:
            rows = db.execute(
                "SELECT r.run_id, j.value FROM controller_runs r, json_each(r.results_json) j WHERE json_extract(j.value, '$.finding_id')=? AND json_type(j.value, '$.fingerprint')='text' LIMIT 2",
                (finding_id,),
            ).fetchall()
        if not rows:
            raise ApiError(404, "not_found", "Finding not found")
        if len(rows) != 1:
            raise ApiError(409, "conflict", "Finding identity is ambiguous")
        get_run(rows[0][0], principal, role)
        return json.loads(rows[0][1])

    @app.get("/v1/findings/{finding_id}")
    async def read_finding(
        finding_id: str, request: Request, principal: dict = Depends(authenticate)
    ):
        return success(request, lookup_finding(finding_id, principal, "viewer"))

    @app.post("/v1/findings/{finding_id}/retest")
    async def retest(
        finding_id: str,
        request: Request,
        envelope: Envelope[RetestRequest],
        principal: dict = Depends(authenticate),
        idempotency_key: str | None = Header(default=None),
    ):
        finding = lookup_finding(finding_id, principal, "operator")
        if not await peer_ready():
            raise ApiError(503, "dependency_unavailable", "Peers unavailable")
        target = target_for(finding["target_ref"])
        data = envelope.data
        selected = limits.get(data.limits_ref)
        if (
            not target["authorized"]
            or not unexpired(target["expires_at"])
            or target["revision"] != data.revision
            or data.revision == finding["revision"]
        ):
            raise ApiError(
                409, "conflict", "Current target authorization or revision unavailable"
            )
        if not selected or not unexpired(selected.deadline_at):
            raise ApiError(422, "invalid_request", "Limits unavailable or expired")
        result = app.state.scheduler.create_run(
            target,
            selected.model_dump(),
            "retest:" + idem_key(idempotency_key),
            principal["identity_ref"],
            original_finding=finding,
        )
        return success(
            request, {"run_id": result["run_id"], "status": result["status"]}
        )

    @app.get("/v1/runs/{run_id}/usage")
    async def usage(
        run_id: str, request: Request, principal: dict = Depends(authenticate)
    ):
        get_run(run_id, principal)
        with closing(sqlite3.connect(path)) as db, db:
            row = db.execute(
                "SELECT limits_json FROM controller_runs WHERE run_id=?", (run_id,)
            ).fetchone()
        if (
            app.state.model_runtime is not None
            and json.loads(row[0])["currency"] == "TST"
        ):
            return success(request, app.state.model_runtime.usage(run_id))
        ledger = app.state.budget.usage(run_id)
        return success(
            request,
            {
                "run_id": run_id,
                "model_calls": ledger["model_calls"],
                "input_tokens": 0,
                "output_tokens": 0,
                "cached_tokens": 0,
                "actual_minor": ledger["actual_minor"],
                "reserved_minor": ledger["reserved_minor"],
                "uncertain_minor": ledger["uncertain_minor"],
                "currency": json.loads(row[0])["currency"],
                "pricing_ref": None,
                "mode": "rule_only",
                "measurement_source": "actual",
            },
        )

    @app.post("/v1/runs/{run_id}/halt")
    async def halt(
        run_id: str,
        request: Request,
        envelope: Envelope[HaltRequest],
        principal: dict = Depends(authenticate),
        idempotency_key: str | None = Header(default=None),
    ):
        get_run(run_id, principal, "operator")
        return success(
            request,
            await app.state.scheduler.halt(
                run_id,
                envelope.data.reason_code,
                idem_key(idempotency_key),
                principal["identity_ref"],
            ),
        )

    @app.get("/v1/runs/{run_id}/approvals")
    async def approvals(
        run_id: str,
        request: Request,
        cursor: str | None = None,
        principal: dict = Depends(authenticate),
    ):
        run = get_run(run_id, principal)
        if cursor is not None and (
            not cursor.isascii()
            or len(cursor) > 256
            or any(ord(c) < 32 for c in cursor)
        ):
            raise ApiError(400, "invalid_request", "Invalid cursor")
        args = {"cursor": cursor} if cursor is not None else {}
        data = await app.state.peers.call(
            "warden", "GET", f"/v1/runs/{run_id}/approvals", **args
        )
        try:
            page = Page[ApprovalSummary].model_validate(data)
            if any(item.target_ref != run["target_ref"] for item in page.items):
                raise ValueError("approval target mismatch")
        except (ValidationError, ValueError) as exc:
            raise ApiError(
                503, "dependency_unavailable", "Invalid approval response"
            ) from exc
        return success(request, page.model_dump())

    @app.get("/v1/runs/{run_id}/audit")
    async def audit(
        run_id: str,
        request: Request,
        cursor: str | None = None,
        principal: dict = Depends(authenticate),
    ):
        get_run(run_id, principal)
        if cursor is not None and (
            not cursor.isascii()
            or len(cursor) > 256
            or any(ord(c) < 32 for c in cursor)
        ):
            raise ApiError(400, "invalid_request", "Invalid cursor")
        args = {"cursor": cursor} if cursor is not None else {}
        records = await app.state.peers.call(
            "warden", "GET", f"/v1/runs/{run_id}/audit", **args
        )
        verification = await app.state.peers.call(
            "warden", "GET", f"/v1/runs/{run_id}/audit/verification"
        )
        try:
            page = Page[AuditRecord].model_validate(records)
            checked = AuditVerification.model_validate(verification)
            if any(item.run_id != run_id for item in page.items):
                raise ValueError("audit run mismatch")
        except (ValidationError, ValueError) as exc:
            raise ApiError(
                503, "dependency_unavailable", "Invalid audit response"
            ) from exc
        return success(
            request, {**page.model_dump(), "verification": checked.model_dump()}
        )

    @app.post("/v1/approvals/{approval_id}/decision")
    async def approval_decision(
        approval_id: str,
        request: Request,
        envelope: Envelope[ApprovalRequest],
        principal: dict = Depends(authenticate),
        idempotency_key: str | None = Header(default=None),
    ):
        authorize(principal, "reviewer")
        key = idem_key(idempotency_key)
        if mode != "standalone":
            raise ApiError(
                503, "dependency_unavailable", "Reviewer delegation is not configured"
            )
        # Synthetic peers live in process. Reviewer identity comes exclusively
        # from authentication and travels over the local fixture transport.
        with closing(sqlite3.connect(path)) as db:
            match = db.execute(
                "SELECT r.run_id,r.target_ref,c.plan_digest FROM controller_runs r JOIN controller_approval_checkpoints c USING(run_id) WHERE c.approval_id=?",
                (approval_id,),
            ).fetchone()
        if match is None or match[1] not in principal["targets"]:
            raise ApiError(404, "not_found", "Approval not found")
        matched_run, target_ref, digest = match
        if digest != envelope.data.plan_digest:
            raise ApiError(409, "conflict", "Approval digest mismatch")
        pending = await app.state.peers.call(
            "warden", "GET", f"/v1/runs/{matched_run}/approvals"
        )
        try:
            page = Page[ApprovalSummary].model_validate(pending)
        except ValidationError as exc:
            raise ApiError(
                503, "dependency_unavailable", "Invalid approval response"
            ) from exc
        matches = [item for item in page.items if item.approval_id == approval_id]
        if (
            len(matches) != 1
            or matches[0].target_ref != target_ref
            or matches[0].plan_digest != digest
        ):
            raise ApiError(503, "dependency_unavailable", "Approval binding changed")
        remote_key = hashlib.sha256(
            encode([principal["identity_ref"], approval_id, key]).encode()
        ).hexdigest()
        result = await app.state.peers.call(
            "warden",
            "POST",
            f"/v1/approvals/{approval_id}/decision",
            envelope.data.model_dump(),
            idempotency_key=remote_key,
            reviewer_ref=principal["identity_ref"],
        )
        if (
            result.get("reviewer_ref") != principal["identity_ref"]
            or result.get("target_ref") != target_ref
            or result.get("plan_digest") != envelope.data.plan_digest
            or result.get("decision") != envelope.data.decision
        ):
            raise ApiError(503, "dependency_unavailable", "Invalid approval response")
        app.state.scheduler.resume_after_approval(matched_run, result)
        return success(request, result)

    if (
        config.get("candidate_backend") is not None
        or os.getenv("KESTREL_CANDIDATE_REGISTRATION") == "synthetic"
    ):
        from contracts.candidate_runtime import configure_candidate

        configure_candidate(app, "controller", config.get("candidate_backend"))
    app.add_middleware(BoundedPostBody)
    return app


app = create_app()
