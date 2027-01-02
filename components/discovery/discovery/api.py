import hmac
import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from .catalog import build_snapshot, canonical, compare, inferred_spec, ref
from .contracts import Corpus, Discover, Impact, Strict, Ref

VERSION = "1.0"
BODY_LIMIT = 65_536
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class Envelope(Strict):
    schema_version: str
    request_id: Ref
    data: dict


class Problem(Exception):
    def __init__(self, status, code, message):
        self.status = status
        self.code = code
        self.message = message


def respond(request, *, data=None, error=None, status=200):
    payload = dict(schema_version=VERSION, request_id=request.state.request_id)
    payload["error" if error else "data"] = error if error else data
    return JSONResponse(payload, status_code=status)


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def reject_constant(_value):
    raise ValueError("Non-finite JSON value")


async def parse(request, dto):
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > BODY_LIMIT:
            raise Problem(400, "invalid_schema", "Request is too large")
        body.extend(chunk)
    try:
        document = json.loads(
            body,
            object_pairs_hook=unique_fields,
            parse_constant=reject_constant,
        )
        envelope = Envelope.model_validate(document)
        request.state.request_id = envelope.request_id
        if envelope.schema_version != VERSION:
            raise Problem(409, "invalid_schema", "Expected contract version 1.0")
        return dto.model_validate(envelope.data)
    except (ValidationError, ValueError, UnicodeDecodeError, RecursionError):
        raise Problem(400, "invalid_schema", "Invalid request fields") from None


def load_fixtures(path):
    corpora = {}
    for file in sorted(path.glob("*.json")):
        corpus = Corpus.model_validate_json(file.read_bytes())
        key = (corpus.target_ref, corpus.revision)
        if key in corpora:
            raise ValueError("Duplicate fixture revision")
        rows = {}
        for row in corpus.observations:
            if row.evidence_ref in rows and rows[row.evidence_ref] != row:
                raise ValueError("Conflicting fixture evidence reference")
            rows[row.evidence_ref] = row
        corpora[key] = (rows, corpus.inventory_context)
    return corpora


def create_app(state_dir=None, mode=None, fixture_dir=FIXTURES, candidate_backend=None):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    mode = mode or os.getenv("KESTREL_MODE", "standalone")
    service_token = os.getenv("KESTREL_SERVICE_TOKEN", "")
    ready = (
        mode == "standalone"
        and os.getenv("KESTREL_CONTRACT_VERSION", VERSION) == VERSION
    )
    corpora = load_fixtures(fixture_dir) if ready else {}
    ready = ready and bool(corpora)
    if ready:
        directory = Path(state_dir or os.getenv("KESTREL_STATE_DIR", ".state"))
        directory.mkdir(parents=True, exist_ok=True)
        database = directory / "discovery-v1.sqlite"
        with closing(sqlite3.connect(database)) as conn, conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS snapshots (ref TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            conn.execute("""CREATE TABLE IF NOT EXISTS fixture_events (
                target TEXT, event_id TEXT, digest TEXT NOT NULL,
                PRIMARY KEY (target, event_id)
            )""")
            conn.execute("""CREATE TABLE IF NOT EXISTS requests (
                operation TEXT, key TEXT, digest TEXT NOT NULL, result TEXT NOT NULL,
                PRIMARY KEY (operation, key)
            )""")

    @app.middleware("http")
    async def boundary(request, call_next):
        request.state.request_id = str(uuid4())
        try:
            # Contract V1 peer routes use the dedicated Discovery credential
            # provisioned to Controller. Candidate routes retain their own
            # scoped authorization mechanism.
            peer_route = request.url.path in {
                "/v1/discover",
                "/v1/impact",
            } or request.url.path.startswith("/v1/snapshots/")
            if peer_route:
                if mode == "integrated" and not service_token:
                    raise Problem(
                        503,
                        "dependency_unavailable",
                        "Discovery authorization is not configured",
                    )
                if service_token:
                    expected = f"Bearer {service_token}".encode("utf-8")
                    presented = request.headers.get("authorization", "").encode("utf-8")
                    if not hmac.compare_digest(presented, expected):
                        raise Problem(
                            401, "unauthenticated", "Service authentication required"
                        )
            return await call_next(request)
        except Problem as exc:
            return respond(
                request,
                status=exc.status,
                error={
                    "code": exc.code,
                    "message": exc.message,
                    "retryable": False,
                },
            )
        except sqlite3.OperationalError:
            return respond(
                request,
                status=503,
                error={
                    "code": "dependency_unavailable",
                    "message": "Snapshot store unavailable",
                    "retryable": True,
                },
            )
        except Exception:
            return respond(
                request,
                status=500,
                error={
                    "code": "failed",
                    "message": "Unexpected discovery error",
                    "retryable": False,
                },
            )

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        return respond(
            request,
            status=exc.status_code,
            error={
                "code": "unknown_route",
                "message": "Unknown route or method",
                "retryable": False,
            },
        )

    def require_ready():
        if not ready:
            raise Problem(
                503,
                "dependency_unavailable",
                "Offline discovery is unavailable in this mode",
            )

    def snapshot(conn, key):
        row = conn.execute(
            "SELECT value FROM snapshots WHERE ref = ?", (key,)
        ).fetchone()
        if row is None:
            raise Problem(404, "unknown_record", "Snapshot not found")
        return json.loads(row[0])

    def mutate(request, operation, payload, execute):
        try:
            key = Envelope.model_validate(
                {
                    "schema_version": VERSION,
                    "request_id": request.headers.get("Idempotency-Key"),
                    "data": {},
                }
            ).request_id
        except ValidationError:
            raise Problem(
                400, "invalid_schema", "A valid Idempotency-Key is required"
            ) from None
        digest = ref("request", payload.model_dump(by_alias=True))
        with closing(sqlite3.connect(database, timeout=2)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT digest, result FROM requests WHERE operation = ? AND key = ?",
                (operation, key),
            ).fetchone()
            if existing:
                if existing[0] != digest:
                    raise Problem(
                        409,
                        "conflict",
                        "Idempotency key already used with different inputs",
                    )
                return json.loads(existing[1])
            result = execute(conn)
            conn.execute(
                "INSERT INTO requests VALUES (?, ?, ?, ?)",
                (operation, key, digest, canonical(result)),
            )
            return result

    @app.get("/v1/health")
    @app.get("/v1/capabilities")
    async def health(request: Request):
        return (
            respond(
                request,
                status=200 if ready else 503,
                data=dict(
                    mode=mode,
                    revision="0.2.0",
                    contract_version=VERSION,
                    ready=ready,
                    capabilities=[
                        "offline_inventory",
                        "snapshot",
                        "impact",
                        "inferred_openapi",
                    ]
                    if ready
                    else [],
                    evidence_schema_ids=["discovery-fixture-metadata-v1"]
                    if ready
                    else [],
                ),
            )
            if ready
            else respond(
                request,
                status=503,
                error={
                    "code": "dependency_unavailable",
                    "message": "Discovery is not ready",
                    "retryable": False,
                },
            )
        )

    @app.post("/v1/discover")
    async def discover(request: Request):
        require_ready()
        payload = await parse(request, Discover)
        profile = payload.profile

        def execute(conn):
            if profile.environment != "synthetic_lab" or not profile.authorized:
                raise Problem(
                    403,
                    "denied",
                    "Only enabled synthetic fixture profiles are supported",
                )
            now = datetime.now(UTC)
            if (
                min(
                    datetime.fromisoformat(profile.expires_at),
                    datetime.fromisoformat(payload.limits.deadline_at),
                )
                <= now
            ):
                raise Problem(422, "expired", "Profile or request deadline has expired")
            if payload.event:
                raise Problem(422, "unsupported", "Live change events are unsupported")
            corpus, inventory_context = corpora.get(
                (profile.target_ref, profile.revision), ({}, None)
            )
            selected = set(payload.approved_observation_refs)
            if not selected or not selected <= corpus.keys():
                raise Problem(
                    422,
                    "insufficient_evidence",
                    "Fixture references are missing or outside the revision",
                )
            rows = [corpus[key] for key in sorted(selected)]
            if not {row.identity_ref for row in rows} <= set(profile.identity_refs):
                raise Problem(403, "denied", "Fixture identity outside the profile")
            # A caller-selected subset cannot establish absence across the reviewed window.
            record = build_snapshot(
                profile.target_ref,
                profile.revision,
                payload.run_id,
                rows,
                inventory_context=inventory_context
                if selected == corpus.keys()
                else None,
            )
            result = record["snapshot"]
            conn.execute(
                "INSERT OR IGNORE INTO snapshots VALUES (?, ?)",
                (result["snapshot_ref"], canonical(record)),
            )
            return snapshot(conn, result["snapshot_ref"])["snapshot"]

        data = await run_in_threadpool(mutate, request, "discover", payload, execute)
        return respond(request, data=data)

    @app.post("/v1/impact")
    async def impact(request: Request):
        require_ready()
        payload = await parse(request, Impact)

        def execute(conn):
            current = snapshot(conn, payload.snapshot_ref)
            event = payload.event
            if (event.target_ref, event.revision) != (
                current["snapshot"]["target_ref"],
                current["snapshot"]["revision"],
            ):
                raise Problem(
                    409, "conflict", "Change event and snapshot scopes differ"
                )
            previous = None
            if payload.previous_snapshot_ref:
                previous = snapshot(conn, payload.previous_snapshot_ref)
                if (event.target_ref, event.previous_revision) != (
                    previous["snapshot"]["target_ref"],
                    previous["snapshot"]["revision"],
                ):
                    raise Problem(409, "conflict", "Previous snapshot scope differs")
            event_digest = ref("fixture-event", event.model_dump())
            existing = conn.execute(
                "SELECT digest FROM fixture_events WHERE target = ? AND event_id = ?",
                (event.target_ref, event.event_id),
            ).fetchone()
            if existing and existing[0] != event_digest:
                raise Problem(
                    409, "conflict", "Fixture event ID reused with different metadata"
                )
            conn.execute(
                "INSERT OR IGNORE INTO fixture_events VALUES (?, ?, ?)",
                (event.target_ref, event.event_id, event_digest),
            )
            return compare(current, previous)

        data = await run_in_threadpool(mutate, request, "impact", payload, execute)
        return respond(request, data=data)

    @app.get("/v1/snapshots/{snapshot_ref}")
    @app.get("/v1/snapshots/{snapshot_ref}/openapi")
    def read(request: Request, snapshot_ref: str):
        require_ready()
        with closing(sqlite3.connect(database, timeout=2)) as conn:
            result = snapshot(conn, snapshot_ref)["snapshot"]
        if request.url.path.endswith("/openapi"):
            result = inferred_spec(result)
        return respond(request, data=result)

    if (
        candidate_backend is not None
        or os.getenv("KESTREL_CANDIDATE_REGISTRATION") == "synthetic"
    ):
        from contracts.candidate_runtime import configure_candidate

        configure_candidate(app, "discovery", candidate_backend)
    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        create_app(), host="127.0.0.1", port=int(os.getenv("KESTREL_PORT", "8102"))
    )
