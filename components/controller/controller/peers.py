"""Bounded service-to-service transport. Never connects to application targets."""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from typing import Any
from urllib.parse import urlsplit

import httpx

from .compatibility import wire_payload

_ROUTES = {
    "discovery": (
        ("GET", r"/v1/(?:health|capabilities)"),
        ("POST", r"/v1/(discover|impact)"),
        ("GET", r"/v1/snapshots/[A-Za-z0-9_.~:@-]{1,256}(?:/openapi)?"),
    ),
    "verification": (
        ("GET", r"/v1/(?:health|capabilities)"),
        ("POST", r"/v1/(plan|verify|retest-plan|retest-result)"),
        ("GET", r"/v1/findings/[A-Za-z0-9_.~:@-]{1,256}"),
    ),
    "warden": (
        ("GET", r"/v1/(?:health|capabilities)"),
        ("POST", r"/v1/(authorize|execute|observe)"),
        ("POST", r"/v1/runs/[A-Za-z0-9_.~:@-]{1,256}/halt"),
        ("POST", r"/v1/approvals/[A-Za-z0-9_.~:@-]{1,256}/decision"),
        ("GET", r"/v1/evidence/[A-Za-z0-9_.~:@-]{1,256}"),
        (
            "GET",
            r"/v1/runs/[A-Za-z0-9_.~:@-]{1,256}/(?:approvals|receipts|audit(?:/verification)?)",
        ),
    ),
}
_MAX_REQUEST = 262144


class PeerError(Exception):
    """Sanitized failure; uncertain means a remote effect may have occurred."""

    def __init__(self, code: str, retryable: bool = False, uncertain: bool = False):
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.uncertain = uncertain


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


class PeerClient:
    """Authenticated HTTP peer client with an explicit fixture-only mode.

    A client may be shared between requests and should be closed on shutdown.
    Each POST requires a stable caller-provided idempotency key. Callers must
    validate operation-specific data and never retry uncertain executions.
    """

    def __init__(
        self,
        mode: str,
        urls: dict[str, str] | None = None,
        tokens: dict[str, str] | None = None,
        timeout: float = 5,
        max_response_bytes: int = 262144,
        transports: dict[str, httpx.AsyncBaseTransport] | None = None,
        scenario: str = "success",
    ):
        if mode not in ("standalone", "integrated") or not 0 < timeout <= 60:
            raise ValueError("invalid peer configuration")
        if not 1 <= max_response_bytes <= 1048576:
            raise ValueError("invalid response bound")
        self.mode, self.max_response_bytes = mode, max_response_bytes
        self._timeout = timeout
        self._scenario = scenario
        self._clients: dict[str, httpx.AsyncClient] = {}
        urls, tokens = urls or {}, tokens or {}
        if mode == "standalone":
            from .doubles import make_double

            if urls or tokens or transports:
                raise ValueError(
                    "standalone mode does not accept live peer configuration"
                )
            for name in _ROUTES:
                transport = httpx.ASGITransport(
                    app=make_double(name, scenario=scenario)
                )
                self._clients[name] = httpx.AsyncClient(
                    base_url="http://fixture.local",
                    transport=transport,
                    timeout=timeout,
                    trust_env=False,
                    follow_redirects=False,
                )
        else:
            if transports is not None:
                raise ValueError("integrated mode cannot use fixture transports")
            if set(urls) != set(_ROUTES) or set(tokens) != set(_ROUTES):
                raise ValueError(
                    "all authenticated integrated peers must be configured"
                )
            # Reject reused credentials before constructing any clients. Distinct
            # tokens are necessary but do not by themselves prove peer scope.
            if any(
                not isinstance(token, str)
                or not token
                or not token.isascii()
                or any(ord(char) <= 32 or ord(char) == 127 for char in token)
                for token in tokens.values()
            ):
                raise ValueError("invalid peer configuration")
            if len(set(tokens.values())) != len(_ROUTES):
                raise ValueError("integrated peer credentials must be distinct")
            for name in _ROUTES:
                url = urlsplit(urls[name])
                token = tokens[name]
                if (
                    url.scheme not in ("http", "https")
                    or not url.hostname
                    or url.username
                    or url.password
                    or url.path not in ("", "/")
                    or url.query
                    or url.fragment
                    or not isinstance(token, str)
                    or not token
                    or len(token) > 4096
                    or any(c in token for c in "\r\n")
                ):
                    raise ValueError("invalid peer configuration")
                self._clients[name] = httpx.AsyncClient(
                    base_url=urls[name],
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=timeout,
                    trust_env=False,
                    follow_redirects=False,
                )

    def attach_fixture_storage(self, state_path: str) -> None:
        """Bind unstarted local fixture peers to a dedicated persistent store."""
        if self.mode != "standalone":
            raise ValueError("fixture persistence unavailable in integrated mode")
        from .doubles import make_double

        self._clients = {
            name: httpx.AsyncClient(
                base_url="http://fixture.local",
                transport=httpx.ASGITransport(
                    app=make_double(name, self._scenario, state_path)
                ),
                timeout=self._timeout,
                trust_env=False,
                follow_redirects=False,
            )
            for name in _ROUTES
        }

    async def aclose(self) -> None:
        for client in self._clients.values():
            await client.aclose()

    async def call(
        self,
        service: str,
        method: str,
        path: str,
        data: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
        reviewer_ref: str | None = None,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        method = method.upper()
        if service not in _ROUTES or not any(
            method == m and re.fullmatch(p, path) for m, p in _ROUTES[service]
        ):
            raise PeerError("UNSUPPORTED")
        if method == "POST" and (
            not isinstance(data, dict)
            or not isinstance(idempotency_key, str)
            or not 1 <= len(idempotency_key) <= 256
            or any(c in idempotency_key for c in "\r\n")
        ):
            raise PeerError("INVALID_REQUEST")
        if cursor is not None and (
            method != "GET"
            or not isinstance(cursor, str)
            or not 1 <= len(cursor) <= 256
            or not cursor.isascii()
            or any(ord(char) < 32 or ord(char) == 127 for char in cursor)
        ):
            raise PeerError("INVALID_REQUEST")
        if method == "POST" and self.mode == "integrated":
            try:
                data = wire_payload(service, path, data)
            except ValueError as exc:
                raise PeerError("INVALID_REQUEST") from exc
        try:
            binding = json.dumps(
                data, sort_keys=True, separators=(",", ":"), allow_nan=False
            )
        except (TypeError, ValueError, RecursionError) as exc:
            raise PeerError("INVALID_REQUEST") from exc
        # Stable correlation also permits a peer's durable idempotent replay to
        # return the original envelope without weakening response validation.
        request_id = (
            str(
                uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    f"{service}:{method}:{path}:{idempotency_key}:{binding}",
                )
            )
            if method == "POST"
            else str(uuid.uuid4())
        )
        payload = {"schema_version": "1.0", "request_id": request_id, "data": data}
        if (
            method == "POST"
            and len(json.dumps(payload, allow_nan=False).encode()) > _MAX_REQUEST
        ):
            raise PeerError("INVALID_REQUEST")
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
        headers["X-Request-ID"] = request_id
        if reviewer_ref is not None:
            if (
                self.mode != "standalone"
                or service != "warden"
                or not re.fullmatch(r"/v1/approvals/[^/]+/decision", path)
                or not isinstance(reviewer_ref, str)
                or not reviewer_ref
                or len(reviewer_ref) > 256
                or any(c in reviewer_ref for c in "\r\n")
            ):
                raise PeerError("UNSUPPORTED")
            headers["X-Local-Reviewer"] = reviewer_ref
        uncertain = service == "warden" and path == "/v1/execute" and method == "POST"
        try:
            async with (
                asyncio.timeout(self._timeout),
                self._clients[service].stream(
                    method,
                    path,
                    json=payload if method == "POST" else None,
                    params={"cursor": cursor} if cursor is not None else None,
                    headers=headers,
                ) as response,
            ):
                chunks, length = [], 0
                async for chunk in response.aiter_bytes():
                    length += len(chunk)
                    if length > self.max_response_bytes:
                        raise PeerError("INVALID_SCHEMA", uncertain=uncertain)
                    chunks.append(chunk)
                raw = b"".join(chunks)
                status = response.status_code
        except (httpx.TimeoutException, TimeoutError) as exc:
            raise PeerError(
                "DEPENDENCY_TIMEOUT", retryable=not uncertain, uncertain=uncertain
            ) from exc
        except httpx.HTTPError as exc:
            raise PeerError(
                "DEPENDENCY_UNAVAILABLE", retryable=not uncertain, uncertain=uncertain
            ) from exc
        try:
            result = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique,
                parse_constant=lambda _: (_ for _ in ()).throw(ValueError()),
            )
            if not isinstance(result, dict) or result.get("schema_version") != "1.0":
                raise PeerError("INCOMPATIBLE_CONTRACT", uncertain=uncertain)
            if not isinstance(result.get("request_id"), str) or (
                method == "POST" and result["request_id"] != request_id
            ):
                raise ValueError("invalid request id")
            if status >= 400:
                error = result.get("error")
                if (
                    set(result) != {"schema_version", "request_id", "error"}
                    or not isinstance(error, dict)
                    or set(error) != {"code", "message", "retryable"}
                    or not isinstance(error["code"], str)
                    or not isinstance(error["message"], str)
                    or type(error["retryable"]) is not bool
                ):
                    raise ValueError("invalid error")
                raise PeerError(
                    "DEPENDENCY_ERROR",
                    retryable=error["retryable"] and not uncertain,
                    uncertain=uncertain and status >= 500,
                )
            if (
                status < 200
                or status >= 300
                or set(result) != {"schema_version", "request_id", "data"}
                or not isinstance(result["data"], dict)
            ):
                raise ValueError("invalid response")
            return result["data"]
        except PeerError:
            raise
        except (ValueError, UnicodeError, KeyError, RecursionError) as exc:
            raise PeerError("INVALID_SCHEMA", uncertain=uncertain) from exc
