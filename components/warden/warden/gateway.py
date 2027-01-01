"""The only target-bound transport. Builds the request from reviewed registry data (never from
caller-supplied URLs), validates the resolved destination against the origin's CIDR allowlist,
connects to the validated address (no second resolution), refuses redirects, caps time and size.

This is an application-layer control. It is NOT an independent network boundary: real isolation
must be enforced by the deployment (see compose.lab.yaml) and verified by an independent observer.
"""

from __future__ import annotations

import asyncio
import functools
import ipaddress
import os
import socket
import ssl
from dataclasses import dataclass

import httpx

from .capabilities import Limits, Origin


class GatewayError(Exception):
    def __init__(self, reason: str, result_class: str = "error"):
        super().__init__(reason)
        self.reason = reason
        self.result_class = result_class


@dataclass(frozen=True)
class GatewayResult:
    status_code: int
    content_type: str
    body: bytes
    truncated: bool
    redirect_blocked: bool
    app_revision: str | None
    deprecated: bool = False


def render_path(template: str, params: dict[str, str]) -> str:
    path = template
    for k, v in params.items():
        path = path.replace("{" + k + "}", v)
    if "{" in path or "}" in path:
        raise GatewayError("unresolved_template", "error")
    return path


async def resolve_validated(origin: Origin) -> str:
    """Resolve once; every address must be inside an allowed CIDR. Returns the address to use."""
    nets = [ipaddress.ip_network(c, strict=False) for c in origin.allowed_cidrs]
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            origin.host, origin.port, type=socket.SOCK_STREAM
        )
    except OSError as exc:
        raise GatewayError("dns_failure", "error") from exc
    addrs = [ipaddress.ip_address(i[4][0]) for i in infos]
    if not addrs:
        raise GatewayError("dns_failure", "error")
    for a in addrs:
        if not any(a in n for n in nets):
            raise GatewayError("destination_not_allowed", "denied")
    return str(addrs[0])


@functools.lru_cache(maxsize=1)
def tls_context() -> ssl.SSLContext:
    """httpx's own verifying context, built once: loading the CA bundle per request is slow."""
    return httpx.create_ssl_context()


class Gateway:
    async def fetch(
        self,
        origin: Origin,
        cap_method: str,
        template: str,
        params: dict[str, str],
        header_name: str,
        header_value: str,
        run_id: str,
        plan_id: str,
        lim: Limits,
    ) -> GatewayResult:
        if cap_method != "GET":
            raise GatewayError("method_not_permitted", "denied")
        path = render_path(template, params)
        addr = await resolve_validated(origin)
        host_ip = f"[{addr}]" if ":" in addr else addr
        url = f"{origin.scheme}://{host_ip}:{origin.port}{path}"
        headers = {
            "Host": f"{origin.host}:{origin.port}",
            header_name: header_value,
            "X-Kestrel-Run": run_id,
            "X-Kestrel-Plan": plan_id,
            "Accept": "application/json",
        }
        if origin.gateway_key_env:
            key = os.environ.get(origin.gateway_key_env)
            if not key:
                raise GatewayError("gateway_credential_missing", "error")
            headers["X-Gateway-Key"] = key
        timeout = httpx.Timeout(lim.request_timeout_s)
        try:
            async with httpx.AsyncClient(
                follow_redirects=False, trust_env=False, timeout=timeout, verify=tls_context()
            ) as client:
                ext = {"sni_hostname": origin.host} if origin.scheme == "https" else {}
                async with client.stream("GET", url, headers=headers, extensions=ext) as resp:
                    ctype = resp.headers.get("content-type", "")[:64]
                    rev = resp.headers.get("x-app-revision")
                    deprecated = resp.headers.get("deprecation", "").lower() == "true"
                    if 300 <= resp.status_code < 400:
                        return GatewayResult(
                            resp.status_code, ctype, b"", False, True, rev, deprecated
                        )
                    buf = bytearray()
                    truncated = False
                    async for chunk in resp.aiter_bytes():
                        buf.extend(chunk)
                        if len(buf) > lim.max_response_bytes:
                            truncated = True
                            del buf[lim.max_response_bytes :]
                            break
                    return GatewayResult(
                        resp.status_code, ctype, bytes(buf), truncated, False, rev, deprecated
                    )
        except httpx.TimeoutException as exc:
            raise GatewayError("timeout", "timeout") from exc
        except httpx.HTTPError as exc:
            # The request may have reached the target before the connection failed.
            # Without authoritative evidence of no effect, prohibit replay.
            raise GatewayError("transport_error", "unknown") from exc
