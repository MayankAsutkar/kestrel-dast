"""Fail-closed HTTP clients for reading reviewed evidence from Warden."""

import json
from collections.abc import Collection
from urllib.parse import urlparse

import httpx
from pydantic import TypeAdapter, ValidationError

from .contracts import Capabilities, Envelope, Health, Ref
from .core import CAPABILITY, SCHEMA, FixtureEvidence
from .repository import UnknownEvidenceSchema

MAX_WARDEN_BODY_BYTES = 262_144
_REF_ADAPTER = TypeAdapter(Ref)


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON constant: {value}")


def _validate_base_url(base_url: str) -> str:
    parsed = urlparse(base_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Warden URL must be an explicit http(s) origin.")
    if parsed.username or parsed.password:
        raise ValueError("Warden URL must not embed credentials.")
    if parsed.query or parsed.fragment:
        raise ValueError("Warden URL must not include query or fragment components.")
    return base_url.strip().rstrip("/")


def _validate_content_length(response: httpx.Response, max_body_bytes: int) -> None:
    raw_len = response.headers.get("content-length")
    if raw_len is None:
        return
    try:
        declared = int(raw_len)
    except ValueError as exc:
        raise ConnectionError("Warden returned invalid Content-Length.") from exc
    if declared < 0 or declared > max_body_bytes:
        raise ConnectionError("Warden response exceeded size limit.")


def _parse_envelope(body: bytes) -> Envelope:
    try:
        raw = json.loads(
            body.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_invalid_constant,
        )
        return Envelope.model_validate(raw)
    except (UnicodeDecodeError, ValueError, RecursionError, ValidationError) as exc:
        raise ConnectionError("Warden returned an invalid contract envelope.") from exc


def _parse_evidence_item(
    envelope: Envelope,
    *,
    allowed_schemas: Collection[str],
    allow_fixture_source: bool,
) -> FixtureEvidence:
    data = envelope.data
    if (
        isinstance(data, dict)
        and isinstance(data.get("measurement"), dict)
        and data["measurement"].get("schema_ref") not in allowed_schemas
    ):
        raise UnknownEvidenceSchema()
    try:
        item = FixtureEvidence.model_validate(data)
    except ValidationError as exc:
        raise ConnectionError("Warden returned invalid evidence payload.") from exc
    if not allow_fixture_source and item.record.source == "test_fixture":
        raise ConnectionError("Test fixture evidence is disallowed in integrated mode.")
    return item


def _validate_evidence_ref(ref: str) -> str:
    try:
        return _REF_ADAPTER.validate_python(ref)
    except ValidationError as exc:
        raise ValueError("Invalid evidence reference identifier.") from exc


class _BaseWardenClient:
    def __init__(
        self,
        base_url: str,
        bearer_token: str,
        *,
        timeout_seconds: float = 5.0,
        max_body_bytes: int = MAX_WARDEN_BODY_BYTES,
    ) -> None:
        if not bearer_token or not bearer_token.strip():
            raise ValueError("Warden bearer token is required.")
        if not 0.05 <= timeout_seconds <= 30.0:
            raise ValueError("Warden timeout must be between 0.05s and 30s.")
        if not 1024 <= max_body_bytes <= 1_048_576:
            raise ValueError("Warden max_body_bytes out of safe bounds.")
        self.base_url = _validate_base_url(base_url)
        self._headers = {
            "Authorization": f"Bearer {bearer_token.strip()}",
            "Accept": "application/json",
        }
        self.timeout_seconds = timeout_seconds
        self.max_body_bytes = max_body_bytes

    def _validate_ready_pair(
        self,
        health: Health,
        caps: Capabilities,
        *,
        required_capability: str,
        required_schema: str,
    ) -> bool:
        if not health.readiness or health.contract_version != "1.0":
            return False
        if not caps.readiness or caps.contract_version != "1.0":
            return False
        if (
            required_capability
            and required_capability not in caps.supported_capabilities
        ):
            return False
        return not (required_schema and required_schema not in caps.evidence_schema_ids)


class WardenClient(_BaseWardenClient):
    """Synchronous bounded read-only adapter for Warden contract v1.0 routes."""

    def __init__(
        self,
        base_url: str,
        bearer_token: str,
        *,
        timeout_seconds: float = 5.0,
        max_body_bytes: int = MAX_WARDEN_BODY_BYTES,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(
            base_url,
            bearer_token,
            timeout_seconds=timeout_seconds,
            max_body_bytes=max_body_bytes,
        )
        self._transport = transport

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url,
            headers=self._headers,
            timeout=self.timeout_seconds,
            follow_redirects=False,
            transport=self._transport,
        )

    def _get_envelope(
        self, path: str, *, allow_not_found: bool = False
    ) -> Envelope | None:
        try:
            with self._client() as client, client.stream("GET", path) as response:
                if allow_not_found and response.status_code == 404:
                    return None
                if response.status_code != 200:
                    raise ConnectionError(
                        "Warden dependency could not fulfill request."
                    )
                _validate_content_length(response, self.max_body_bytes)
                buf = bytearray()
                for chunk in response.iter_bytes():
                    if len(buf) + len(chunk) > self.max_body_bytes:
                        raise ConnectionError("Warden response exceeded size limit.")
                    buf.extend(chunk)
        except httpx.TimeoutException as exc:
            raise TimeoutError("Warden request timed out.") from exc
        except httpx.HTTPError as exc:
            raise ConnectionError("Warden peer is unreachable.") from exc
        return _parse_envelope(bytes(buf))

    def check_health(self) -> Health:
        envelope = self._get_envelope("/v1/health")
        assert envelope is not None
        try:
            return Health.model_validate(envelope.data)
        except ValidationError as exc:
            raise ConnectionError("Invalid Warden health payload.") from exc

    def check_capabilities(self) -> Capabilities:
        envelope = self._get_envelope("/v1/capabilities")
        assert envelope is not None
        try:
            return Capabilities.model_validate(envelope.data)
        except ValidationError as exc:
            raise ConnectionError("Invalid Warden capabilities payload.") from exc

    def verify_ready(
        self,
        *,
        required_capability: str = CAPABILITY,
        required_schema: str = SCHEMA,
    ) -> bool:
        try:
            health = self.check_health()
            if not health.readiness or health.contract_version != "1.0":
                return False
            caps = self.check_capabilities()
        except (TimeoutError, ConnectionError):
            return False
        return self._validate_ready_pair(
            health,
            caps,
            required_capability=required_capability,
            required_schema=required_schema,
        )

    def read_evidence(
        self,
        refs: Collection[str],
        *,
        allowed_schemas: Collection[str] = (SCHEMA,),
        allow_fixture_source: bool = False,
    ) -> list[FixtureEvidence]:
        records: list[FixtureEvidence] = []
        for ref in refs:
            safe_ref = _validate_evidence_ref(ref)
            envelope = self._get_envelope(
                f"/v1/evidence/{safe_ref}", allow_not_found=True
            )
            if envelope is None:
                continue
            records.append(
                _parse_evidence_item(
                    envelope,
                    allowed_schemas=allowed_schemas,
                    allow_fixture_source=allow_fixture_source,
                )
            )
        return records


class AsyncWardenClient(_BaseWardenClient):
    """Asynchronous bounded read-only adapter (compatible with httpx.ASGITransport)."""

    def __init__(
        self,
        base_url: str,
        bearer_token: str,
        *,
        timeout_seconds: float = 5.0,
        max_body_bytes: int = MAX_WARDEN_BODY_BYTES,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            base_url,
            bearer_token,
            timeout_seconds=timeout_seconds,
            max_body_bytes=max_body_bytes,
        )
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            headers=self._headers,
            timeout=self.timeout_seconds,
            follow_redirects=False,
            transport=self._transport,
        )

    async def _get_envelope(
        self, path: str, *, allow_not_found: bool = False
    ) -> Envelope | None:
        try:
            async with self._client() as client, client.stream("GET", path) as response:
                if allow_not_found and response.status_code == 404:
                    return None
                if response.status_code != 200:
                    raise ConnectionError(
                        "Warden dependency could not fulfill request."
                    )
                _validate_content_length(response, self.max_body_bytes)
                buf = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(buf) + len(chunk) > self.max_body_bytes:
                        raise ConnectionError("Warden response exceeded size limit.")
                    buf.extend(chunk)
        except httpx.TimeoutException as exc:
            raise TimeoutError("Warden request timed out.") from exc
        except httpx.HTTPError as exc:
            raise ConnectionError("Warden peer is unreachable.") from exc
        return _parse_envelope(bytes(buf))

    async def check_health(self) -> Health:
        envelope = await self._get_envelope("/v1/health")
        assert envelope is not None
        try:
            return Health.model_validate(envelope.data)
        except ValidationError as exc:
            raise ConnectionError("Invalid Warden health payload.") from exc

    async def check_capabilities(self) -> Capabilities:
        envelope = await self._get_envelope("/v1/capabilities")
        assert envelope is not None
        try:
            return Capabilities.model_validate(envelope.data)
        except ValidationError as exc:
            raise ConnectionError("Invalid Warden capabilities payload.") from exc

    async def verify_ready(
        self,
        *,
        required_capability: str = CAPABILITY,
        required_schema: str = SCHEMA,
    ) -> bool:
        try:
            health = await self.check_health()
            if not health.readiness or health.contract_version != "1.0":
                return False
            caps = await self.check_capabilities()
        except (TimeoutError, ConnectionError):
            return False
        return self._validate_ready_pair(
            health,
            caps,
            required_capability=required_capability,
            required_schema=required_schema,
        )

    async def read_evidence(
        self,
        refs: Collection[str],
        *,
        allowed_schemas: Collection[str] = (SCHEMA,),
        allow_fixture_source: bool = False,
    ) -> list[FixtureEvidence]:
        records: list[FixtureEvidence] = []
        for ref in refs:
            safe_ref = _validate_evidence_ref(ref)
            envelope = await self._get_envelope(
                f"/v1/evidence/{safe_ref}", allow_not_found=True
            )
            if envelope is None:
                continue
            records.append(
                _parse_evidence_item(
                    envelope,
                    allowed_schemas=allowed_schemas,
                    allow_fixture_source=allow_fixture_source,
                )
            )
        return records
