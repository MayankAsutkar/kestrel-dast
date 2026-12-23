"""Bearer-token authentication with role and target scoping. Only token SHA-256 digests are
configured; plaintext tokens are issued once by `python -m warden.admin new-principal`."""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from pathlib import Path

#: `service` is the legacy all-purpose peer role (standalone only). Integrated mode requires the
#: least-privilege roles: `controller` (authorize/execute/halt + read), `discovery` (observe +
#: evidence read) and `verifier` (evidence read only). Authenticating a caller never authorizes
#: target access: policy, identity binding and approval still decide every dispatch.
ROLES = {"service", "controller", "discovery", "verifier", "operator", "reviewer", "viewer"}
LEGACY_ROLES = {"service"}
DISPATCH_ROLES = ("service", "controller")
OBSERVE_ROLES = ("service", "discovery")
HALT_ROLES = ("service", "controller", "operator")
EVIDENCE_ROLES = (
    "service",
    "controller",
    "discovery",
    "verifier",
    "operator",
    "viewer",
    "reviewer",
)
RUN_READ_ROLES = ("service", "controller", "operator", "viewer", "reviewer")


class AuthError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


@dataclass(frozen=True)
class Principal:
    principal_id: str
    roles: frozenset[str]
    targets: frozenset[str]

    def has_role(self, *roles: str) -> bool:
        return bool(self.roles & set(roles))

    def may_access_target(self, target_ref: str) -> bool:
        return target_ref in self.targets


class Authenticator:
    def __init__(self, principals_file: str | Path | None, allow_legacy: bool = True):
        self._entries: list[tuple[bytes, Principal]] = []
        self.error: str | None = None
        if not principals_file:
            self.error = "principals file not configured"
            return
        try:
            raw = json.loads(Path(principals_file).read_text(encoding="utf-8"))
            seen_digests: set[bytes] = set()
            for p in raw["principals"]:
                if (
                    not isinstance(p, dict)
                    or not isinstance(p.get("principal_id"), str)
                    or not p["principal_id"].strip()
                ):
                    raise ValueError("invalid principal identity")
                if any(
                    not isinstance(p.get(field), list)
                    or any(not isinstance(value, str) or not value.strip() for value in p[field])
                    for field in ("roles", "targets")
                ):
                    raise ValueError("invalid principal scope")
                roles = frozenset(p["roles"])
                if not roles <= ROLES or not roles:
                    raise ValueError("unknown role")
                if not allow_legacy and roles & LEGACY_ROLES:
                    raise ValueError("legacy service role is not permitted in integrated mode")
                digest = bytes.fromhex(p["token_sha256"])
                if len(digest) != 32:
                    raise ValueError("bad digest")
                if digest in seen_digests:
                    raise ValueError("duplicate credential")
                seen_digests.add(digest)
                targets = frozenset(p["targets"])
                if "*" in targets:
                    raise ValueError("wildcard targets are not permitted")
                self._entries.append((digest, Principal(p["principal_id"], roles, targets)))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self._entries = []
            self.error = f"principals file invalid: {type(exc).__name__}"

    @property
    def ready(self) -> bool:
        return self.error is None and bool(self._entries)

    def authenticate(self, authorization: str | None) -> Principal:
        if not self.ready:
            raise AuthError(503, "AUTH_UNAVAILABLE")
        if not authorization or not authorization.startswith("Bearer "):
            raise AuthError(401, "UNAUTHENTICATED")
        token = authorization[7:]
        if (
            not token
            or len(token) > 4096
            or not token.isascii()
            or not token.isprintable()
            or any(c.isspace() for c in token)
        ):
            raise AuthError(401, "UNAUTHENTICATED")
        presented = hashlib.sha256(token.encode()).digest()
        found: Principal | None = None
        for digest, principal in self._entries:  # no early exit: constant work per request
            if hmac.compare_digest(digest, presented):
                found = principal
        if found is None:
            raise AuthError(401, "UNAUTHENTICATED")
        return found


def require(principal: Principal, *roles: str) -> None:
    if not principal.has_role(*roles):
        raise AuthError(403, "FORBIDDEN_ROLE")
