"""Bounded HTTP client for the Controller operator API (Contract V1).

* Only Controller paths built by this module are requested; no caller-supplied
  URL or header is ever forwarded.
* No redirects, no proxy inheritance from the environment, strict timeouts and
  a response size cap.
* Every response must be a V1 success or error envelope. Anything else
  (wrong ``schema_version``, non-JSON, unknown fields) is ``invalid_upstream``.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass

import httpx
from pydantic import ValidationError

from server.schemas import Envelope, ErrorEnvelope

MAX_RESPONSE_BYTES = 2 * 1024 * 1024


@dataclass
class UpstreamError(Exception):
    """A truthful, safe description of why upstream data is unavailable."""

    status: int
    code: str
    message: str
    retryable: bool = False

    def __str__(self) -> str:  # pragma: no cover - debugging aid
        return f"{self.status} {self.code}: {self.message}"


def _reject_duplicates(pairs: list[tuple[str, object]]) -> dict:
    seen: dict = {}
    for key, value in pairs:
        if key in seen:
            raise ValueError("duplicate JSON key")
        seen[key] = value
    return seen


def _reject_constant(value: str) -> object:
    raise ValueError("non-finite JSON number")


class ControllerClient:
    def __init__(
        self,
        base_url: str,
        timeout: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self._client = httpx.AsyncClient(
            base_url=base_url,
            timeout=httpx.Timeout(timeout),
            follow_redirects=False,
            trust_env=False,
            transport=transport,
            headers={"Accept": "application/json"},
        )
        self._deadline = timeout

    async def aclose(self) -> None:
        await self._client.aclose()

    async def call(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        params: dict | None = None,
        data: dict | None = None,
        idempotency_key: str | None = None,
    ) -> dict | list:
        if not path.startswith("/v1/"):
            raise UpstreamError(500, "internal", "Refused non-contract path")
        headers = {"X-Request-ID": f"product-{uuid.uuid4()}"}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        content = None
        if data is not None:
            headers["Content-Type"] = "application/json"
            content = json.dumps(
                {
                    "schema_version": "1.0",
                    "request_id": headers["X-Request-ID"],
                    "data": data,
                },
                separators=(",", ":"),
            )
        try:
            # One overall deadline: httpx timeouts are per phase and are not
            # enforced by every transport, so a slow-drip upstream is capped here.
            status, raw = await asyncio.wait_for(
                self._fetch(method, path, params, content, headers), self._deadline
            )
        except (TimeoutError, httpx.TimeoutException) as exc:
            raise UpstreamError(504, "dependency_unavailable", "Controller timed out", True) from exc
        except httpx.HTTPError as exc:
            raise UpstreamError(503, "dependency_unavailable", "Controller unreachable", True) from exc
        return self._parse(status, raw)

    async def _fetch(self, method, path, params, content, headers) -> tuple[int, bytes]:
        request = self._client.build_request(method, path, params=params, content=content, headers=headers)
        response = await self._client.send(request, stream=True)
        try:
            if 300 <= response.status_code < 400:
                raise UpstreamError(502, "invalid_upstream", "Controller redirected")
            declared = response.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > MAX_RESPONSE_BYTES:
                raise UpstreamError(502, "invalid_upstream", "Controller response too large")
            chunks: list[bytes] = []
            size = 0
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > MAX_RESPONSE_BYTES:
                    raise UpstreamError(502, "invalid_upstream", "Controller response too large")
                chunks.append(chunk)
            return response.status_code, b"".join(chunks)
        finally:
            await response.aclose()

    def _parse(self, status_code: int, raw: bytes) -> dict | list:
        try:
            body = json.loads(
                raw,
                object_pairs_hook=_reject_duplicates,
                parse_constant=_reject_constant,
            )
        except (ValueError, RecursionError) as exc:
            raise UpstreamError(502, "invalid_upstream", "Controller returned non-JSON data") from exc
        if not isinstance(body, dict):
            raise UpstreamError(502, "invalid_upstream", "Controller envelope invalid")
        if body.get("schema_version") != "1.0":
            raise UpstreamError(
                502,
                "version_mismatch",
                "Controller contract version is incompatible with 1.0",
            )
        if status_code >= 400:
            try:
                err = ErrorEnvelope.model_validate(body)
            except ValidationError as exc:
                raise UpstreamError(502, "invalid_upstream", "Controller error envelope invalid") from exc
            status = status_code if status_code < 600 else 502
            return_message = err.error.message[:300]
            raise UpstreamError(status, err.error.code, return_message, err.error.retryable)
        try:
            envelope = Envelope.model_validate(body)
        except ValidationError as exc:
            raise UpstreamError(502, "invalid_upstream", "Controller success envelope invalid") from exc
        return envelope.data
