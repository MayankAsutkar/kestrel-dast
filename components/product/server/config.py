"""Product configuration. Invalid or ambiguous configuration fails closed.

Two modes exist and they never fall back into each other:

* ``standalone`` — the Controller URL must be a loopback address. Everything
  shown is labelled ``STANDALONE FIXTURE — NOT LIVE`` regardless of what the
  upstream says, because a standalone controller only has synthetic peers.
* ``integrated`` — an explicit Controller URL is mandatory and the upstream
  must itself report ``mode == "integrated"``. If it does not (for example a
  fixture double or a standalone controller is configured by mistake) the
  product refuses to proxy data and reports ``not ready``. There is no
  automatic substitution of fixture data.
"""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass
from urllib.parse import urlsplit

CONTRACT_VERSION = "1.0"
DEFAULT_PORT = 8105
DEFAULT_FIXTURE_CONTROLLER_URL = "http://127.0.0.1:8195"


class ConfigError(ValueError):
    """Raised when configuration is unsafe or incomplete."""


@dataclass(frozen=True)
class Settings:
    mode: str
    port: int
    bind_host: str
    controller_url: str
    revision: str
    session_ttl_seconds: int
    session_idle_ttl_seconds: int
    cookie_secure: bool
    upstream_timeout_seconds: float
    max_sessions: int

    @property
    def data_origin_label(self) -> str:
        if self.mode == "standalone":
            return "STANDALONE FIXTURE — NOT LIVE"
        return "INTEGRATED — LIVE CONTROLLER"


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _validate_url(url: str, *, require_loopback: bool) -> str:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ConfigError("KESTREL_CONTROLLER_URL must be an http(s) URL")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ConfigError("KESTREL_CONTROLLER_URL must not carry credentials or query")
    if parts.path not in {"", "/"}:
        raise ConfigError("KESTREL_CONTROLLER_URL must be a service root")
    if require_loopback and not _is_loopback(parts.hostname):
        raise ConfigError("standalone mode only talks to a loopback controller")
    return url.rstrip("/")


def _int(env: dict, name: str, default: int, low: int, high: int) -> int:
    raw = env.get(name)
    if raw in (None, ""):
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer") from exc
    if not low <= value <= high:
        raise ConfigError(f"{name} out of range")
    return value


def _bind_host(env: dict) -> str:
    raw = env.get("KESTREL_BIND_HOST", "127.0.0.1")
    try:
        addr = ipaddress.ip_address(raw)
    except ValueError as exc:
        raise ConfigError("KESTREL_BIND_HOST must be an IP address") from exc
    # Binding beyond loopback (e.g. 0.0.0.0 inside a container) must be explicit.
    if not addr.is_loopback and env.get("KESTREL_ALLOW_NON_LOOPBACK_BIND") != "1":
        raise ConfigError("non-loopback KESTREL_BIND_HOST requires KESTREL_ALLOW_NON_LOOPBACK_BIND=1")
    return raw


def load_settings(env: dict | None = None) -> Settings:
    env = dict(os.environ if env is None else env)
    mode = env.get("KESTREL_MODE", "standalone")
    if mode not in {"standalone", "integrated"}:
        raise ConfigError("KESTREL_MODE must be standalone or integrated")
    version = env.get("KESTREL_CONTRACT_VERSION", CONTRACT_VERSION)
    if version != CONTRACT_VERSION:
        raise ConfigError("Unsupported KESTREL_CONTRACT_VERSION")
    raw_url = env.get("KESTREL_CONTROLLER_URL", "")
    if mode == "integrated":
        if not raw_url:
            raise ConfigError("integrated mode requires KESTREL_CONTROLLER_URL")
        url = _validate_url(raw_url, require_loopback=False)
    else:
        url = _validate_url(raw_url or DEFAULT_FIXTURE_CONTROLLER_URL, require_loopback=True)
    secure_default = "1" if mode == "integrated" else "0"
    cookie_setting = env.get("KESTREL_COOKIE_SECURE", secure_default)
    if cookie_setting not in {"0", "1"}:
        raise ConfigError("KESTREL_COOKIE_SECURE must be 0 or 1")
    cookie_secure = cookie_setting == "1"
    if mode == "integrated" and not cookie_secure:
        raise ConfigError("integrated mode requires secure session cookies")
    timeout = _int(env, "KESTREL_UPSTREAM_TIMEOUT_MS", 5000, 100, 30000) / 1000
    session_ttl = _int(env, "KESTREL_SESSION_TTL_S", 3600, 60, 43200)
    session_idle_ttl = _int(env, "KESTREL_SESSION_IDLE_TTL_S", min(session_ttl, 900), 60, 43200)
    if session_idle_ttl > session_ttl:
        raise ConfigError("KESTREL_SESSION_IDLE_TTL_S must not exceed KESTREL_SESSION_TTL_S")
    return Settings(
        mode=mode,
        port=_int(env, "KESTREL_PORT", DEFAULT_PORT, 1, 65535),
        bind_host=_bind_host(env),
        controller_url=url,
        revision=env.get("KESTREL_REVISION", "unknown")[:128],
        session_ttl_seconds=session_ttl,
        session_idle_ttl_seconds=session_idle_ttl,
        cookie_secure=cookie_secure,
        upstream_timeout_seconds=timeout,
        max_sessions=_int(env, "KESTREL_MAX_SESSIONS", 64, 1, 4096),
    )
