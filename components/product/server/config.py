"""Product configuration. Invalid or ambiguous configuration fails closed.

Three modes exist and they never fall back into each other:

* ``standalone`` — the Controller URL must be a loopback address. Everything
  shown is labelled ``STANDALONE FIXTURE — NOT LIVE`` regardless of what the
  upstream says, because a standalone controller only has synthetic peers.
* ``lab`` — the Controller URL must be loopback unless the fixed Docker lab
  is configured. Only lab mode accepts a public challenge file.
* ``integrated`` — an explicit Controller URL is mandatory and the upstream
  must itself report ``mode == "integrated"``. If it does not (for example a
  fixture double or a standalone controller is configured by mistake) the
  product refuses to proxy data and reports ``not ready``. There is no
  automatic substitution of fixture data.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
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
    google_oauth_enabled: bool
    google_client_id: str | None
    google_client_secret: str | None
    google_redirect_uri: str | None
    google_subject_tokens: dict[str, str]
    challenge_public_path: Path | None
    local_demo_token: str | None = field(default=None, repr=False)
    local_demo_host: str | None = None

    @property
    def data_origin_label(self) -> str:
        if self.mode == "lab":
            return "LIVE LAB — ACQUIRED LOCAL EVIDENCE"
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


def _google_settings(env: dict, *, mode: str, port: int, bind_host: str, cookie_secure: bool):
    raw_enabled = env.get("GOOGLE_OAUTH_ENABLED", "false").lower()
    if raw_enabled not in {"true", "false", "1", "0"}:
        raise ConfigError("GOOGLE_OAUTH_ENABLED must be true or false")

    enabled = raw_enabled in {"true", "1"}
    client_id = env.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = env.get("GOOGLE_CLIENT_SECRET", "")
    redirect_uri = env.get("GOOGLE_REDIRECT_URI", "").strip()
    raw_mapping = env.get("GOOGLE_SUBJECT_TOKENS", "")
    mapping: dict[str, str] = {}

    if raw_mapping:
        try:
            mapping = json.loads(
                raw_mapping,
                object_pairs_hook=lambda pairs: _unique_json_object(pairs),
            )
        except (ValueError, TypeError) as exc:
            raise ConfigError("GOOGLE_SUBJECT_TOKENS must be a valid JSON object") from exc

        if not isinstance(mapping, dict) or any(
            not isinstance(subject, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,255}", subject)
            or not isinstance(token, str)
            or not token
            or len(token) > 4096
            or not token.isascii()
            or any(ord(char) <= 32 or ord(char) == 127 for char in token)
            for subject, token in mapping.items()
        ):
            raise ConfigError("GOOGLE_SUBJECT_TOKENS contains an invalid subject or token")

        if len(set(mapping.values())) != len(mapping):
            raise ConfigError("Each Google subject must have a distinct scoped Controller token")

    if enabled:
        for worker_key in ("WEB_CONCURRENCY", "UVICORN_WORKERS", "KESTREL_PRODUCT_WORKERS"):
            if env.get(worker_key, "1") != "1":
                raise ConfigError("Google OAuth requires exactly one Product worker")

        if not client_id or len(client_id) > 512 or not client_secret or len(client_secret) > 512:
            raise ConfigError("Google OAuth requires a client ID and secret")

        if not redirect_uri:
            raise ConfigError("Google OAuth requires GOOGLE_REDIRECT_URI")

        if not mapping:
            raise ConfigError("Google OAuth requires an explicit subject-to-token enrollment map")

        try:
            parts = urlsplit(redirect_uri)
            callback_port = parts.port
        except ValueError as exc:
            raise ConfigError("GOOGLE_REDIRECT_URI is invalid") from exc

        valid_https = (
            mode == "integrated"
            and cookie_secure
            and parts.scheme == "https"
            and bool(parts.hostname)
            and not parts.username
            and not parts.password
            and parts.path == "/auth/google/callback"
            and not parts.query
            and not parts.fragment
        )

        # This one Docker lab publishes Product's 8115 listener only on the
        # host's 127.0.0.1:8116. Its browser callback therefore uses the
        # published port, while the container still binds its service network.
        # Keep the exception pinned to this lab topology. Other containers
        # must not opt into HTTP OAuth by setting a generic public-port flag.
        lab_loopback_publish = (
            mode == "lab"
            and env.get("KESTREL_LAB_CONTAINER") == "1"
            and env.get("KESTREL_CONTROLLER_URL") == "http://controller:8111"
            and bind_host == "0.0.0.0"  # noqa: S104 - exact check for container lab listen address
            and port == 8115
            and callback_port == 8116
        )

        local_http = (
            env.get("KESTREL_GOOGLE_ALLOW_LOOPBACK_HTTP") == "1"
            # HTTP is limited to a loopback Product listener or the fixed
            # host-loopback Docker lab publish above. Integrated mode still
            # requires its normal TLS, cookie and Controller guards.
            and mode in {"integrated", "standalone", "lab"}
            and cookie_secure
            and (_is_loopback(bind_host) or lab_loopback_publish)
            and parts.scheme == "http"
            and parts.hostname == ("127.0.0.1" if lab_loopback_publish else "localhost")
            and (callback_port == port or lab_loopback_publish)
            and parts.path == "/auth/google/callback"
            and not parts.username
            and not parts.password
            and not parts.query
            and not parts.fragment
        )

        if not (valid_https or local_http):
            raise ConfigError("Google callback must be HTTPS or the explicitly enabled loopback callback")

    elif any((client_id, client_secret, redirect_uri, raw_mapping)):
        # Configuration may be staged before enabling, but is still validated
        # when enabled. It is never exposed in public metadata.
        pass

    return enabled, client_id or None, client_secret or None, redirect_uri or None, mapping


def _unique_json_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate key")
        value[key] = item
    return value


def load_settings(env: dict | None = None) -> Settings:
    env = dict(os.environ if env is None else env)

    mode = env.get("KESTREL_MODE", "standalone")
    if mode not in {"standalone", "integrated", "lab"}:
        raise ConfigError("KESTREL_MODE must be standalone, lab or integrated")

    version = env.get("KESTREL_CONTRACT_VERSION", CONTRACT_VERSION)
    if version != CONTRACT_VERSION:
        raise ConfigError("Unsupported KESTREL_CONTRACT_VERSION")

    raw_url = env.get("KESTREL_CONTROLLER_URL", "")

    if mode == "integrated":
        if not raw_url:
            raise ConfigError("integrated mode requires KESTREL_CONTROLLER_URL")
        url = _validate_url(raw_url, require_loopback=False)

    elif mode == "lab" and env.get("KESTREL_LAB_CONTAINER") == "1":
        if raw_url != "http://controller:8111":
            raise ConfigError("container lab requires its fixed controller service URL")
        url = raw_url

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

    session_idle_ttl = _int(
        env,
        "KESTREL_SESSION_IDLE_TTL_S",
        min(session_ttl, 900),
        60,
        43200,
    )

    if session_idle_ttl > session_ttl:
        raise ConfigError("KESTREL_SESSION_IDLE_TTL_S must not exceed KESTREL_SESSION_TTL_S")

    port = _int(env, "KESTREL_PORT", DEFAULT_PORT, 1, 65535)
    bind_host = _bind_host(env)

    google = _google_settings(
        env,
        mode=mode,
        port=port,
        bind_host=bind_host,
        cookie_secure=cookie_secure,
    )

    local_demo_token = env.get("KESTREL_LOCAL_DEMO_TOKEN") or None
    local_demo_host = None
    if local_demo_token:
        fixed_container = (
            env.get("KESTREL_LAB_CONTAINER") == "1"
            and url == "http://controller:8111"
            and bind_host == "0.0.0.0"  # noqa: S104
            and port == 8115
        )
        if mode != "lab" or google[0] or not (_is_loopback(bind_host) or fixed_container):
            raise ConfigError("Direct demo requires a local lab with Google OAuth disabled")
        if not re.fullmatch(r"[!-~]{1,4096}", local_demo_token):
            raise ConfigError("Invalid local demo credential")
        local_demo_host = "127.0.0.1:8116" if fixed_container else f"{bind_host}:{port}"

    challenge_path_raw = env.get("KESTREL_CHALLENGE_PUBLIC_PATH", "")
    challenge_path = None

    if challenge_path_raw:
        challenge_path = Path(challenge_path_raw)

        if mode != "lab" or not challenge_path.is_absolute() or challenge_path.name != "public.json":
            raise ConfigError(
                "KESTREL_CHALLENGE_PUBLIC_PATH requires lab mode and an absolute public.json path"
            )

        if (
            env.get("KESTREL_LAB_CONTAINER") == "1"
            and challenge_path_raw != "/run/kestrel-challenge/public.json"
        ):
            raise ConfigError("container lab requires its fixed public challenge path")

    return Settings(
        mode=mode,
        port=port,
        bind_host=bind_host,
        controller_url=url,
        revision=env.get("KESTREL_REVISION", "unknown")[:128],
        session_ttl_seconds=session_ttl,
        session_idle_ttl_seconds=session_idle_ttl,
        cookie_secure=cookie_secure,
        upstream_timeout_seconds=timeout,
        max_sessions=_int(env, "KESTREL_MAX_SESSIONS", 64, 1, 4096),
        google_oauth_enabled=google[0],
        google_client_id=google[1],
        google_client_secret=google[2],
        google_redirect_uri=google[3],
        google_subject_tokens=google[4],
        challenge_public_path=challenge_path,
        local_demo_token=local_demo_token,
        local_demo_host=local_demo_host,
    )
