from __future__ import annotations

import functools
import os
import ssl
import uuid
from datetime import UTC, datetime, timedelta

import httpx

TARGET = "tgt-synthetic-lab"
POLICY = "pol-lab"
LIMITS = "lim-lab"


@functools.lru_cache(maxsize=1)
def tls_context() -> ssl.SSLContext:
    """One verifying TLS context per service instead of reloading the CA bundle per call."""
    return httpx.create_ssl_context()


def timestamp() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def envelope(data: dict) -> dict:
    return {
        "schema_version": "1.0",
        "request_id": f"r-{uuid.uuid4().hex[:16]}",
        "data": data,
    }


def plan(run_id: str, name: str, capability: str, fixture: str, oracle: str) -> dict:
    return {
        "schema_version": "1.0",
        "plan_id": f"{run_id}-{name}",
        "target_ref": TARGET,
        "snapshot_ref": f"snap-{run_id}",
        "policy_ref": POLICY,
        "invariant_ref": "inv-cross-agency-booking",
        "capability_ref": capability,
        "fixture_ref": fixture,
        "oracle_ref": oracle,
        "limits_ref": LIMITS,
        "expires_at": (datetime.now(UTC) + timedelta(minutes=10)).strftime(
            "%Y-%m-%dT%H:%M:%S.%f"
        )[:-3]
        + "Z",
        "evidence_requirements_ref": "http-observation.v1",
    }


class WardenRefusal(RuntimeError):
    def __init__(self, path: str, status: int, error: dict):
        super().__init__(f"Warden {path}: {status} {error}")
        self.status, self.error = status, error

    @property
    def rate_limited(self) -> bool:
        """Refused by the rate limit before anything was sent, so trying again is safe."""
        return self.status == 429 and "rate_limited" in str(self.error)


async def warden_call(
    method: str, path: str, token: str, data: dict | None = None
) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    if data is not None:
        headers["Idempotency-Key"] = f"k-{uuid.uuid4().hex}"
    async with httpx.AsyncClient(
        base_url=os.getenv("LAB_WARDEN_URL", "http://127.0.0.1:8104"),
        timeout=12,
        trust_env=False,
        verify=tls_context(),
    ) as client:
        response = await client.request(
            method,
            path,
            json=envelope(data) if data is not None else None,
            headers=headers,
        )
    body = response.json()
    if response.status_code >= 400 or "data" not in body:
        raise WardenRefusal(path, response.status_code, body.get("error", {}))
    return body["data"]
