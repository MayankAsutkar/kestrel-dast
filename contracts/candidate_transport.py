"""Explicit V1.1 offline transport. No production application registers it."""

import json

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import TypeAdapter, ValidationError

from .review_v11 import Ref, Strict


class Envelope(Strict):
    schema_version: str
    request_id: Ref
    data: dict


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def create_candidate_app(discovery):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.post("/candidate/v1.1/{operation}")
    async def call(operation: str, request: Request):
        request_id = "invalid-request"
        try:
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > 65536:
                    raise ValueError("body too large")
                body.extend(chunk)
            envelope = Envelope.model_validate(
                json.loads(body, object_pairs_hook=unique)
            )
            request_id = envelope.request_id
            if (
                envelope.schema_version != "1.1"
                or request.headers.get("Accept")
                != "application/vnd.kestrel.candidate+json;version=1.1"
            ):
                return JSONResponse(
                    {
                        "schema_version": "1.1",
                        "request_id": request_id,
                        "error": "unsupported_version",
                    },
                    status_code=409,
                )
            bearer = request.headers.get("Authorization", "")
            data = envelope.data
            if not hasattr(
                discovery,
                {"revision": "record_revision_event"}.get(operation, operation),
            ):
                return JSONResponse(
                    {
                        "schema_version": "1.1",
                        "request_id": request_id,
                        "error": "unsupported_operation",
                    },
                    status_code=404,
                )
            if operation == "revision":
                result = discovery.record_revision_event(bearer, data).model_dump()
            elif operation in {"refresh", "snapshot", "impact"}:
                fields = {
                    "refresh": {"run_id", "target_ref"},
                    "snapshot": {"run_id", "target_ref", "snapshot_ref"},
                    "impact": {
                        "run_id",
                        "target_ref",
                        "snapshot_ref",
                        "previous_snapshot_ref",
                    },
                }[operation]
                if operation == "impact" and "previous_run_id" in data:
                    fields = fields | {"previous_run_id"}
                if set(data) != fields:
                    raise ValueError("invalid operation fields")
                for name, value in data.items():
                    if value is not None or name != "previous_snapshot_ref":
                        TypeAdapter(Ref).validate_python(value)
                result = getattr(discovery, operation)(bearer, **data)
            else:
                return JSONResponse(
                    {
                        "schema_version": "1.1",
                        "request_id": request_id,
                        "error": "unsupported_operation",
                    },
                    status_code=404,
                )
            import inspect

            if inspect.isawaitable(result):
                result = await result
            return {"schema_version": "1.1", "request_id": request_id, "data": result}
        except PermissionError:
            return JSONResponse(
                {"schema_version": "1.1", "request_id": request_id, "error": "denied"},
                status_code=403,
            )
        except httpx.HTTPError:
            return JSONResponse(
                {
                    "schema_version": "1.1",
                    "request_id": request_id,
                    "error": "dependency_unavailable",
                },
                status_code=503,
            )
        except (ValueError, TypeError, ValidationError):
            return JSONResponse(
                {
                    "schema_version": "1.1",
                    "request_id": request_id,
                    "error": "invalid_candidate",
                },
                status_code=422,
            )

    return app


class CandidateClient:
    """Only an injected isolated ASGI app is accepted; no target networking."""

    def __init__(self, app, token):
        self.app, self.token = app, token

    async def call(self, operation, data, request_id="candidate-request"):
        if operation not in {"revision", "refresh", "snapshot", "impact"}:
            raise ValueError("unsupported operation")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app),
            base_url="http://candidate.invalid",
            trust_env=False,
        ) as client:
            response = await client.post(
                f"/candidate/v1.1/{operation}",
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Accept": "application/vnd.kestrel.candidate+json;version=1.1",
                },
                json={"schema_version": "1.1", "request_id": request_id, "data": data},
            )
        if len(response.content) > 1048576:
            raise ValueError("response too large")
        value = json.loads(response.content, object_pairs_hook=unique)
        if (
            response.status_code != 200
            or set(value) != {"schema_version", "request_id", "data"}
            or value["schema_version"] != "1.1"
            or value["request_id"] != request_id
            or not isinstance(value["data"], dict)
        ):
            raise ValueError("candidate peer rejected or malformed response")
        return value["data"]


class NetworkCandidateClient(CandidateClient):
    """Fixed service-origin transport; deployment configuration owns the URL."""

    def __init__(self, origin, token):
        from urllib.parse import urlsplit

        url = urlsplit(origin)
        if (
            url.scheme not in {"http", "https"}
            or not url.hostname
            or url.username
            or url.password
            or url.path not in {"", "/"}
            or url.query
            or url.fragment
        ):
            raise ValueError("invalid candidate service origin")
        if not token or any(ord(c) <= 32 or ord(c) >= 127 for c in token):
            raise ValueError("invalid candidate credential")
        self.origin, self.token = origin, token

    async def call(self, operation, data, request_id="candidate-request"):
        if operation not in {"revision", "refresh", "snapshot", "impact"}:
            raise ValueError("unsupported operation")
        async with (
            httpx.AsyncClient(
                base_url=self.origin, trust_env=False, follow_redirects=False, timeout=5
            ) as client,
            client.stream(
                "POST",
                f"/candidate/v1.1/{operation}",
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Accept": "application/vnd.kestrel.candidate+json;version=1.1",
                },
                json={"schema_version": "1.1", "request_id": request_id, "data": data},
            ) as response,
        ):
            raw = bytearray()
            async for chunk in response.aiter_bytes():
                if len(raw) + len(chunk) > 1048576:
                    raise ValueError("response too large")
                raw.extend(chunk)
            status = response.status_code
        value = json.loads(raw, object_pairs_hook=unique)
        if (
            status != 200
            or set(value) != {"schema_version", "request_id", "data"}
            or value["schema_version"] != "1.1"
            or value["request_id"] != request_id
            or not isinstance(value["data"], dict)
        ):
            raise ValueError("candidate peer rejected or malformed response")
        return value["data"]


def register_candidate(app, backend=None):
    """Explicit injection only; no environment setting can enable dispatch."""
    if backend is None:
        return
    router = create_candidate_app(backend)
    app.router.routes.extend(router.router.routes)
    app.state.candidate_backend = backend


class NetworkObservationSource:
    """Synchronous fixed Warden service adapter for Discovery refresh."""

    def __init__(self, origin, token):
        validated = NetworkCandidateClient(origin, token)
        self.origin, self.token = validated.origin, validated.token

    def fetch(self, context):
        with (
            httpx.Client(
                base_url=self.origin, trust_env=False, follow_redirects=False, timeout=5
            ) as client,
            client.stream(
                "POST",
                "/candidate/v1.1/refresh",
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Accept": "application/vnd.kestrel.candidate+json;version=1.1",
                },
                json={
                    "schema_version": "1.1",
                    "request_id": "observation-request",
                    "data": {
                        "run_id": context.run_id,
                        "target_ref": context.target_ref,
                    },
                },
            ) as response,
        ):
            raw = bytearray()
            for chunk in response.iter_bytes():
                if len(raw) + len(chunk) > 1048576:
                    raise ValueError("observation response too large")
                raw.extend(chunk)
            status = response.status_code
        value = json.loads(raw, object_pairs_hook=unique)
        if (
            status != 200
            or set(value) != {"schema_version", "request_id", "data"}
            or value["schema_version"] != "1.1"
            or value["request_id"] != "observation-request"
        ):
            raise ValueError("invalid observation response")
        return value["data"]
