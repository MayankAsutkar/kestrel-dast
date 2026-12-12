"""Google OIDC client and bounded, single-use OAuth transaction state."""

from __future__ import annotations

import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass, replace
from urllib.parse import urlsplit

from authlib.common.urls import add_params_to_uri
from authlib.integrations.starlette_client import OAuth
from authlib.oauth2.rfc7636 import create_s256_code_challenge

from server.config import Settings

DISCOVERY_URL = "https://accounts.google.com/.well-known/openid-configuration"
ISSUER = "https://accounts.google.com"
GOOGLE_AUTH_HOST = "accounts.google.com"
GOOGLE_TOKEN_HOST = "oauth2.googleapis.com"  # noqa: S105 - public Google endpoint, not a secret
GOOGLE_JWKS_HOST = "www.googleapis.com"


class OAuthTransactionError(Exception):
    """A missing, expired, replayed, or browser-mismatched OAuth transaction."""


class OAuthTransactionCapacityError(Exception):
    """The bounded in-memory transaction store is full."""


@dataclass(frozen=True)
class OAuthTransaction:
    nonce: str
    code_verifier: str
    browser_binding: str
    return_path: str
    expires_at: float


class OAuthTransactionStore:
    def __init__(self, *, maximum: int = 256, ttl_seconds: int = 300, clock=time.monotonic):
        self._maximum = maximum
        self._ttl = ttl_seconds
        self._clock = clock
        self._items: dict[str, OAuthTransaction] = {}
        self._lock = threading.Lock()

    def _purge(self) -> None:
        now = self._clock()
        for state in [key for key, item in self._items.items() if item.expires_at <= now]:
            del self._items[state]

    def issue(self, state: str, transaction: OAuthTransaction) -> None:
        with self._lock:
            self._purge()
            if len(self._items) >= self._maximum:
                raise OAuthTransactionCapacityError
            now = self._clock()
            if transaction.expires_at <= now:
                raise OAuthTransactionError
            # Enforce the store's lifetime even if a caller passes a later
            # expiry by mistake.
            self._items[state] = replace(
                transaction, expires_at=min(transaction.expires_at, now + self._ttl)
            )

    def consume(self, state: str | None, browser_binding: str | None) -> OAuthTransaction:
        with self._lock:
            self._purge()
            item = self._items.pop(state, None) if isinstance(state, str) else None
        if (
            item is None
            or not isinstance(browser_binding, str)
            or not secrets.compare_digest(item.browser_binding, browser_binding)
        ):
            raise OAuthTransactionError
        return item

    def __len__(self) -> int:
        with self._lock:
            self._purge()
            return len(self._items)


class WindowRateLimiter:
    """Small bounded per-process guard for the Product's memory-backed auth routes."""

    def __init__(self, *, maximum_keys: int = 1024, window_seconds: int = 300, clock=time.monotonic):
        self._maximum_keys = maximum_keys
        self._window = window_seconds
        self._clock = clock
        self._hits: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, action: str, *, limit: int) -> bool:
        now = self._clock()
        lookup = (action, key[:128])
        with self._lock:
            stale = [
                name
                for name, hits in self._hits.items()
                if not hits or hits[-1] <= now - self._window
            ]
            for item in stale:
                del self._hits[item]
            if lookup not in self._hits and len(self._hits) >= self._maximum_keys:
                return False
            hits = self._hits.setdefault(lookup, deque())
            while hits and hits[0] <= now - self._window:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            return True


class GoogleOIDCProvider:
    """Authlib-backed OAuth exchange and OIDC ID-token verification."""

    def __init__(self, settings: Settings, *, transport=None):
        self._settings = settings
        oauth = OAuth()
        client_kwargs = {
            "scope": "openid email profile",
            "code_challenge_method": "S256",
            "timeout": 8.0,
            "trust_env": False,
            "follow_redirects": False,
        }
        if transport is not None:
            client_kwargs["transport"] = transport
        self._client = oauth.register(
            "google",
            client_id=settings.google_client_id,
            client_secret=settings.google_client_secret,
            server_metadata_url=DISCOVERY_URL,
            client_kwargs=client_kwargs,
        )

    async def authorization_url(self, *, state: str, nonce: str, code_verifier: str) -> str:
        metadata = await self._metadata()
        endpoint = _trusted_endpoint(metadata.get("authorization_endpoint"), GOOGLE_AUTH_HOST)
        params = [
            ("client_id", self._settings.google_client_id),
            ("response_type", "code"),
            ("scope", "openid email profile"),
            ("redirect_uri", self._settings.google_redirect_uri),
            ("state", state),
            ("nonce", nonce),
            ("code_challenge", create_s256_code_challenge(code_verifier)),
            ("code_challenge_method", "S256"),
            ("prompt", "select_account"),
        ]
        return add_params_to_uri(endpoint, params)

    async def authenticate(self, *, code: str, nonce: str, code_verifier: str) -> dict[str, str | bool]:
        metadata = await self._metadata()
        _trusted_endpoint(metadata.get("token_endpoint"), GOOGLE_TOKEN_HOST)
        _trusted_endpoint(metadata.get("jwks_uri"), GOOGLE_JWKS_HOST)
        # Google's signing contract is RS256. Do not widen accepted algorithms
        # based on arbitrary discovery values.
        metadata["id_token_signing_alg_values_supported"] = ["RS256"]
        token = await self._client.fetch_access_token(
            redirect_uri=self._settings.google_redirect_uri,
            code=code,
            grant_type="authorization_code",
            code_verifier=code_verifier,
        )
        claims = await self._client.parse_id_token(
            token,
            nonce=nonce,
            claims_options={
                "iss": {"values": [ISSUER]},
                "aud": {"values": [self._settings.google_client_id]},
            },
            leeway=30,
        )
        subject = claims.get("sub")
        email = claims.get("email")
        if (
            not isinstance(subject, str)
            or not subject
            or len(subject) > 255
            or not isinstance(email, str)
            or len(email) > 320
            or claims.get("email_verified") is not True
        ):
            raise ValueError("identity claims rejected")
        name = claims.get("name", "")
        return {
            "subject": subject,
            "email": email,
            "email_verified": True,
            "name": name[:160] if isinstance(name, str) else "",
        }

    async def aclose(self) -> None:
        # Authlib creates and closes short-lived HTTP clients for each request;
        # the registered app retains only public discovery/JWKS metadata.
        return None

    async def _metadata(self) -> dict:
        metadata = await self._client.load_server_metadata()
        if metadata.get("issuer") != ISSUER:
            raise ValueError("Google issuer metadata rejected")
        _trusted_endpoint(metadata.get("authorization_endpoint"), GOOGLE_AUTH_HOST)
        _trusted_endpoint(metadata.get("token_endpoint"), GOOGLE_TOKEN_HOST)
        _trusted_endpoint(metadata.get("jwks_uri"), GOOGLE_JWKS_HOST)
        return metadata


def _trusted_endpoint(value, hostname: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Google endpoint metadata rejected")
    parts = urlsplit(value)
    if (
        parts.scheme != "https"
        or parts.hostname != hostname
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
    ):
        raise ValueError("Google endpoint metadata rejected")
    return value
