"""Isolated workspace API. No Controller, demo tokens or outbound target clients."""

import os
import threading
from pathlib import Path

import psycopg
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from workspace import auth, google, projects
from workspace.db import connect

LIMIT = 1_500_000
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
    "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
GOOGLE_CSP = (
    "default-src 'none'; script-src 'self' https://accounts.google.com/gsi/client; "
    "style-src 'self' https://accounts.google.com/gsi/style; img-src 'self'; font-src 'self'; "
    "connect-src 'self' https://accounts.google.com/gsi/; frame-src https://accounts.google.com/gsi/; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


def create_app(*, origin=None, ui=None, revision=None):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    if origin is None:
        origin = os.environ.get("WORKSPACE_ORIGIN", "https://kestrel-dast.vercel.app")
    allowed = {origin}
    for env in ("RENDER_EXTERNAL_HOSTNAME", "VERCEL_URL"):
        if os.environ.get(env):
            allowed.add("https://" + os.environ[env])
    release = revision or os.getenv("WORKSPACE_REVISION") or os.getenv("RENDER_GIT_COMMIT", "local")
    migrate = threading.Lock()
    initialized = False

    def initialize():
        nonlocal initialized
        with migrate:
            if initialized:
                return
            with connect() as conn:
                conn.execute("SET LOCAL lock_timeout = '5s'")
                conn.execute("SELECT pg_advisory_xact_lock(594763201)")
                auth.init_auth(conn)
                projects.init_projects(conn)
            initialized = True

    def problem(status, message):
        return JSONResponse({"detail": message}, status_code=status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return problem(422, "Check the supplied fields, lengths and file format.")

    @app.exception_handler(psycopg.Error)
    async def db_error(request, exc):
        return problem(503, "Storage is temporarily unavailable. Try again shortly.")

    async def handle(request, call_next):
        host = request.headers.getlist("host")
        if len(host) != 1 or f"https://{host[0]}" not in allowed:
            return problem(400, "Unknown site.")
        if request.method not in {"GET", "HEAD", "POST"}:
            return problem(405, "Unsupported method.")
        if request.method == "POST":
            if request.headers.getlist("origin") != [f"https://{host[0]}"]:
                return problem(403, "Open the workspace on the original site and retry.")
            if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                return problem(415, "Send JSON.")
            sizes = request.headers.getlist("content-length")
            maximum = LIMIT if request.url.path.endswith("/import") else 32_768
            if sizes and (
                len(sizes) != 1 or not sizes[0].isascii() or not sizes[0].isdigit() or len(sizes[0]) > 8
            ):
                return problem(400, "Invalid request length.")
            if (sizes and int(sizes[0]) > maximum) or len(await request.body()) > maximum:
                return problem(413, "This upload is too large.")
        if request.url.path.startswith("/api/") and not initialized:
            try:
                await run_in_threadpool(initialize)
            except (psycopg.Error, KeyError, RuntimeError, ValueError):
                return problem(503, "The database is unavailable. Try again shortly.")
        return await call_next(request)

    @app.middleware("http")
    async def boundary(request: Request, call_next):
        try:
            response = await handle(request, call_next)
        except Exception:  # noqa: BLE001 - never log request fields, cookies or connection details
            response = problem(500, "Unable to complete this request.")
        response.headers.update(
            {
                "Cache-Control": "private, no-store",
                "Content-Security-Policy": CSP,
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "DENY",
                "Strict-Transport-Security": "max-age=31536000",
                "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
            }
        )
        if request.url.path == "/google.html":
            response.headers["Content-Security-Policy"] = GOOGLE_CSP
            response.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    @app.get("/api/ready")
    def ready():
        with connect() as conn:
            conn.execute("SELECT 1 FROM ws_users JOIN ws_projects ON ws_users.id=ws_projects.owner LIMIT 0")
        return {"ready": True, "mode": "workspace", "revision": release}

    app.include_router(auth.router)
    app.include_router(google.router)
    app.include_router(projects.router)
    if ui:
        app.mount("/", StaticFiles(directory=Path(ui), html=True), name="workspace")
    return app
