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
                body.extend(chunk)
                if len(body) > 65536:
                    raise ValueError("body too large")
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
            return {"schema_version": "1.1", "request_id": request_id, "data": result}
        except PermissionError:
            return JSONResponse(
                {"schema_version": "1.1", "request_id": request_id, "error": "denied"},
                status_code=403,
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
