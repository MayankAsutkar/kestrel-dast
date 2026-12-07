"""Tests for WardenClient (sync MockTransport) and AsyncWardenClient (httpx.ASGITransport)."""

import asyncio
import json

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from policy_support import review_for
from test_verification import fixture, input_for, inputs, measurement

from verification.api import create_app
from verification.contracts import Capabilities, Health
from verification.core import CAPABILITY, SCHEMA, FixtureEvidence
from verification.repository import Repository, UnknownEvidenceSchema
from verification.warden_client import AsyncWardenClient, WardenClient


def _warden_asgi_app(item: FixtureEvidence, *, fault: str | None = None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def _err(code: str, status: int):
        return JSONResponse(
            status_code=status,
            content={
                "schema_version": "1.0",
                "request_id": "w-req",
                "error": {
                    "code": code,
                    "message": "Denied or unavailable.",
                    "retryable": False,
                },
            },
        )

    @app.get("/v1/health")
    def health(request: Request):
        if request.headers.get("authorization") != "Bearer warden-tok":
            return _err("unauthenticated", 401)
        data = Health(
            mode="standalone",
            revision="warden-double-1",
            contract_version="1.0",
            readiness=fault != "not-ready",
            supported_capabilities=[CAPABILITY],
        ).model_dump()
        return {
            "schema_version": "2.0" if fault == "bad-version" else "1.0",
            "request_id": "w-h",
            "data": data,
        }

    @app.get("/v1/capabilities")
    def capabilities(request: Request):
        if request.headers.get("authorization") != "Bearer warden-tok":
            return _err("unauthenticated", 401)
        caps = [CAPABILITY] if fault != "missing-cap" else ["other-cap"]
        schemas = [SCHEMA] if fault != "missing-schema" else ["other-schema"]
        data = Capabilities(
            mode="standalone",
            revision="warden-double-1",
            contract_version="1.0",
            readiness=True,
            supported_capabilities=caps,
            evidence_schema_ids=schemas,
        ).model_dump()
        return {"schema_version": "1.0", "request_id": "w-c", "data": data}

    @app.get("/v1/evidence/{ref}")
    def evidence(ref: str, request: Request):
        if request.headers.get("authorization") != "Bearer warden-tok":
            return _err("unauthenticated", 401)
        if fault == "forbidden":
            return _err("denied", 403)
        if fault == "redirect":
            return RedirectResponse("/v1/elsewhere", status_code=302)
        if fault == "unavailable":
            return _err("dependency_unavailable", 503)
        if ref != item.record.evidence_ref:
            return _err("not_found", 404)
        payload = json.loads(item.model_dump_json())
        if fault == "actual-lab":
            payload["record"]["source"] = "actual_lab"
        elif fault == "unknown-schema":
            payload["measurement"]["schema_ref"] = "unknown-schema-v99"
        elif fault == "malformed":
            del payload["measurement"]["negative_control_passed"]
        elif fault == "oversized":
            payload["record"]["result_summary"] = "x" * 5000
        elif fault == "dup-keys":
            return PlainTextResponse(
                '{"schema_version":"1.0","request_id":"w","data":{},"data":{}}',
                media_type="application/json",
            )
        elif fault == "nan":
            return PlainTextResponse(
                '{"schema_version":"1.0","request_id":"w","data":{"x":NaN}}',
                media_type="application/json",
            )
        return {
            "schema_version": "2.0" if fault == "bad-version" else "1.0",
            "request_id": "w-e",
            "data": payload,
        }

    return app


def _sample_item(tmp_path):
    repo = Repository(tmp_path / "w.db")
    inp = input_for()
    review = review_for(inp)
    repo.install_review(review)
    from verification.planning import plan

    _, (binding,) = plan(inp, review)
    return fixture(binding, measurement(binding)), binding, repo


def test_async_warden_client_asgi_transport_happy_and_fault_paths(tmp_path):
    item, _, _ = _sample_item(tmp_path)

    async def scenario():
        # 1. Valid actual_lab record & readiness
        app_ok = _warden_asgi_app(item, fault="actual-lab")
        client = AsyncWardenClient(
            "http://warden.internal",
            "warden-tok",
            transport=httpx.ASGITransport(app=app_ok),
        )
        assert await client.verify_ready() is True
        records = await client.read_evidence([item.record.evidence_ref, "missing-ref"])
        assert len(records) == 1
        assert records[0].record.source == "actual_lab"

        # 2. Disallows test_fixture evidence unless explicitly opted in
        app_fix = _warden_asgi_app(item)
        c_fix = AsyncWardenClient(
            "http://warden.internal",
            "warden-tok",
            transport=httpx.ASGITransport(app=app_fix),
        )
        with pytest.raises(ConnectionError, match="disallowed"):
            await c_fix.read_evidence(
                [item.record.evidence_ref], allow_fixture_source=False
            )
        allowed = await c_fix.read_evidence(
            [item.record.evidence_ref], allow_fixture_source=True
        )
        assert allowed == [item]

        # 3. Streaming size cap rejects oversized responses cleanly
        app_big = _warden_asgi_app(item, fault="oversized")
        c_small = AsyncWardenClient(
            "http://warden.internal",
            "warden-tok",
            max_body_bytes=1024,
            transport=httpx.ASGITransport(app=app_big),
        )
        with pytest.raises(ConnectionError, match="size limit"):
            await c_small.read_evidence(
                [item.record.evidence_ref], allow_fixture_source=True
            )

        # 4. Fault checks: 403, 503, 302 redirect, bad-version, dup-keys, nan, unknown-schema, malformed
        for fault, exc_type in [
            ("forbidden", ConnectionError),
            ("unavailable", ConnectionError),
            ("redirect", ConnectionError),
            ("bad-version", ConnectionError),
            ("dup-keys", ConnectionError),
            ("nan", ConnectionError),
            ("unknown-schema", UnknownEvidenceSchema),
            ("malformed", ConnectionError),
        ]:
            c_fault = AsyncWardenClient(
                "http://warden.internal",
                "warden-tok",
                transport=httpx.ASGITransport(app=_warden_asgi_app(item, fault=fault)),
            )
            with pytest.raises(exc_type):
                await c_fault.read_evidence(
                    [item.record.evidence_ref], allow_fixture_source=True
                )

        # 5. Readiness fails closed on bad caps/not-ready/auth fail
        for fault in ("not-ready", "missing-cap", "missing-schema", "bad-version"):
            c_bad = AsyncWardenClient(
                "http://warden.internal",
                "warden-tok",
                transport=httpx.ASGITransport(app=_warden_asgi_app(item, fault=fault)),
            )
            assert await c_bad.verify_ready() is False

    asyncio.run(scenario())


def test_sync_warden_client_streaming_bounds_timeouts_and_url_validation(tmp_path):
    item, _, _ = _sample_item(tmp_path)

    # Invalid configs rejected at construction
    for bad_url in (
        "ftp://warden",
        "http://user:pass@warden",
        "http://warden/x?q=1",
        "not-a-url",
    ):
        with pytest.raises(ValueError):
            WardenClient(bad_url, "tok")
    with pytest.raises(ValueError):
        WardenClient("http://warden.internal", " ")

    # Streaming body without Content-Length exceeding max_body_bytes aborts during streaming
    class OversizedStream(httpx.SyncByteStream):
        def __init__(self):
            self.chunks_yielded = 0

        def __iter__(self):
            for _ in range(10):
                self.chunks_yielded += 1
                yield b"a" * 512

    stream = OversizedStream()
    transport_big = httpx.MockTransport(lambda req: httpx.Response(200, stream=stream))
    client_big = WardenClient(
        "http://warden.internal", "tok", max_body_bytes=1024, transport=transport_big
    )
    with pytest.raises(ConnectionError, match="size limit"):
        client_big.read_evidence(["ev-1"])
    assert (
        stream.chunks_yielded < 10
    )  # Aborted mid-stream before buffering entire payload

    # Timeout mapped to TimeoutError
    def timeout_handler(_req):
        raise httpx.ReadTimeout("simulated timeout")

    client_to = WardenClient(
        "http://warden.internal", "tok", transport=httpx.MockTransport(timeout_handler)
    )
    with pytest.raises(TimeoutError):
        client_to.read_evidence(["ev-1"])
    assert client_to.verify_ready() is False

    # Ref validation blocks path traversal before HTTP call
    called = False

    def should_not_run(_req):
        nonlocal called
        called = True
        return httpx.Response(
            200,
            json={
                "schema_version": "1.0",
                "request_id": "r",
                "data": item.model_dump(),
            },
        )

    client_guard = WardenClient(
        "http://warden.internal", "tok", transport=httpx.MockTransport(should_not_run)
    )
    with pytest.raises(ValueError, match="Invalid evidence reference"):
        client_guard.read_evidence(["../escape"])
    assert called is False


def test_integrated_mode_requires_approval_and_ready_warden(tmp_path):
    item, binding, repo = _sample_item(tmp_path)
    repo.add_fixture(item)

    class StubWarden:
        def __init__(self, ready_state: bool):
            self.ready_state = ready_state

        def verify_ready(self) -> bool:
            return self.ready_state

    from fastapi.testclient import TestClient

    # Even with ready Warden, unapproved integrated policy keeps service fail-closed (503)
    c_unapproved = TestClient(
        create_app(
            repo,
            mode="integrated",
            token="svc",
            warden_client=StubWarden(True),  # type: ignore[arg-type]
            integrated_policy_approved=False,
        )
    )
    assert (
        c_unapproved.get("/v1/health", headers={"Authorization": "Bearer svc"}).json()[
            "data"
        ]["readiness"]
        is False
    )
    assert (
        c_unapproved.post(
            "/v1/verify",
            json={
                "schema_version": "1.0",
                "request_id": "r",
                "data": inputs(binding, item).model_dump(),
            },
            headers={"Authorization": "Bearer svc", "Idempotency-Key": "k"},
        ).status_code
        == 503
    )

    # With approved flag but unready Warden, still fails closed (503)
    c_unready = TestClient(
        create_app(
            repo,
            mode="integrated",
            token="svc",
            warden_client=StubWarden(False),  # type: ignore[arg-type]
            integrated_policy_approved=True,
        )
    )
    assert (
        c_unready.get("/v1/health", headers={"Authorization": "Bearer svc"}).json()[
            "data"
        ]["readiness"]
        is False
    )


def test_warden_v4_wire_format_compatibility_and_fail_closed_measurements(tmp_path):
    """Ensure Warden's ready/503/executable_capability_refs & plural measurements work fail-closed."""
    item, _, _ = _sample_item(tmp_path)

    def warden_native_handler(req: httpx.Request) -> httpx.Response:
        if req.headers.get("authorization") != "Bearer warden-tok":
            return httpx.Response(401, json={"error": {"code": "UNAUTHENTICATED"}})
        if req.url.path == "/v1/health":
            return httpx.Response(
                200,
                json={
                    "schema_version": "1.0",
                    "request_id": "w-h-native",
                    "data": {
                        "service": "warden",
                        "mode": "integrated",
                        "revision": "warden-v4-1",
                        "contract_version": "1.0",
                        "ready": True,
                        "checks": {"policy": True, "auth": True},
                    },
                },
            )
        if req.url.path == "/v1/capabilities":
            return httpx.Response(
                200,
                json={
                    "schema_version": "1.0",
                    "request_id": "w-c-native",
                    "data": {
                        "contract_version": "1.0",
                        "mode": "integrated",
                        "supported_endpoints": ["authorize", "execute", "evidence"],
                        "executable_capability_refs": [CAPABILITY],
                        "evidence_schema_ids": [SCHEMA],
                        "unsupported": ["mutating_dispatch"],
                    },
                },
            )
        if req.url.path == "/v1/evidence/obs-http-only":
            return httpx.Response(
                200,
                json={
                    "schema_version": "1.0",
                    "request_id": "w-ev-http",
                    "data": {
                        "record": json.loads(item.record.model_dump_json()),
                        "measurements": {
                            "schema_id": "http-observation.v1",
                            "status_code": 200,
                            "body_bytes": 128,
                        },
                    },
                },
            )
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})

    client_ok = WardenClient(
        "http://warden.internal",
        "warden-tok",
        transport=httpx.MockTransport(warden_native_handler),
    )
    assert client_ok.verify_ready() is True
    health = client_ok.check_health()
    assert health.readiness is True
    assert health.mode == "integrated"
    caps = client_ok.check_capabilities()
    assert CAPABILITY in caps.supported_capabilities

    # Unreviewed Warden `http-observation.v1` must never coerce into proof: fail closed!
    with pytest.raises(UnknownEvidenceSchema):
        client_ok.read_evidence(["obs-http-only"], allow_fixture_source=True)

    # HTTP 503 with Warden Envelope data {"ready": False} reports readiness=False without crashing
    def warden_503_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1/health":
            return httpx.Response(
                503,
                json={
                    "schema_version": "1.0",
                    "request_id": "w-503",
                    "data": {
                        "service": "warden",
                        "mode": "integrated",
                        "revision": "warden-v4-1",
                        "contract_version": "1.0",
                        "ready": False,
                        "checks": {"policy": False},
                    },
                },
            )
        return httpx.Response(404)

    client_503 = WardenClient(
        "http://warden.internal",
        "warden-tok",
        transport=httpx.MockTransport(warden_503_handler),
    )
    assert client_503.check_health().readiness is False
    assert client_503.verify_ready() is False

    # Conflicting ready vs readiness or inconsistent 503 + ready=True fails closed
    def conflicting_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1/health":
            return httpx.Response(
                200,
                json={
                    "schema_version": "1.0",
                    "request_id": "w-conflict",
                    "data": {
                        "mode": "integrated",
                        "revision": "warden-v4-1",
                        "contract_version": "1.0",
                        "ready": True,
                        "readiness": False,
                    },
                },
            )
        return httpx.Response(
            200,
            json={
                "schema_version": "1.0",
                "request_id": "w-cap-conflict",
                "data": {
                    "mode": "integrated",
                    "contract_version": "1.0",
                    "supported_capabilities": [CAPABILITY],
                    "executable_capability_refs": ["other-cap"],
                    "evidence_schema_ids": [SCHEMA],
                },
            },
        )

    client_conflict = WardenClient(
        "http://warden.internal",
        "warden-tok",
        transport=httpx.MockTransport(conflicting_handler),
    )
    with pytest.raises(ConnectionError, match="Conflicting"):
        client_conflict.check_health()
    with pytest.raises(ConnectionError, match="Conflicting"):
        client_conflict.check_capabilities()
    assert client_conflict.verify_ready() is False
