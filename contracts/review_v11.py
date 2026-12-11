"""Inactive V1.1 candidate types shared by offline integration tests.

None of the V1 services imports this module at startup. Parsing a candidate
document establishes its shape, not its authority or independent provenance.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)


def utc(value: str) -> str:
    if not value.endswith("Z"):
        raise ValueError("UTC timestamp must end in Z")
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() != UTC.utcoffset(parsed):
        raise ValueError("UTC timestamp required")
    return value


Ref = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Stamp = Annotated[str, AfterValidator(utc)]
FieldName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def canonical(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode()


def digest(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


class ScopedPrincipal(Strict):
    principal_id: Ref
    token_sha256: Digest
    expires_at: Stamp | None = None
    revoked: bool = False
    roles: list[
        Literal["controller", "discovery", "warden", "verifier", "deployer"]
    ] = Field(min_length=1)
    targets: list[Ref]
    runs: list[Ref]

    @model_validator(mode="after")
    def unique_scopes(self):
        if (
            len(set(self.roles)) != len(self.roles)
            or len(set(self.targets)) != len(self.targets)
            or len(set(self.runs)) != len(self.runs)
        ):
            raise ValueError("duplicate role or scope")
        return self


class ScopedIdentityRegistry:
    """Digest-only, least-privilege candidate service authentication."""

    def __init__(self, principals: list[ScopedPrincipal]):
        if len({p.token_sha256 for p in principals}) != len(principals) or len(
            {p.principal_id for p in principals}
        ) != len(principals):
            raise ValueError("duplicate principal")
        self._principals = tuple(principals)

    def require(
        self, bearer: str, *, role: str, target_ref: str, run_id: str
    ) -> ScopedPrincipal:
        if not isinstance(bearer, str) or not bearer.startswith("Bearer "):
            raise PermissionError("unauthenticated")
        token = bearer[7:]
        if not token or any(ord(char) <= 32 or ord(char) == 127 for char in token):
            raise PermissionError("unauthenticated")
        presented = hashlib.sha256(token.encode()).hexdigest()
        matched = None
        for principal in self._principals:
            if hmac.compare_digest(principal.token_sha256, presented):
                matched = principal
        if (
            matched is None
            or matched.revoked
            or (
                matched.expires_at is not None
                and datetime.fromisoformat(matched.expires_at) <= datetime.now(UTC)
            )
        ):
            raise PermissionError("unauthenticated")
        if (
            role not in matched.roles
            or target_ref not in matched.targets
            or run_id not in matched.runs
        ):
            raise PermissionError("forbidden_scope")
        return matched


class ReviewedRunContext(Strict):
    """Injected reviewed context; callers must establish its authority separately."""

    run_id: Ref
    target_ref: Ref
    revision: Ref
    revision_event_ref: Ref
    identity_ref: Ref
    policy_ref: Ref
    policy_revision: int = Field(ge=1)
    policy_digest: Digest
    limits_ref: Ref
    limits_revision: int = Field(ge=1)
    limits_digest: Digest
    observation_capability_ref: Ref
    capability_digest: Digest
    expires_at: Stamp

    @property
    def binding_digest(self) -> str:
        return digest(self.model_dump())


class ReviewedObservation(Strict):
    schema_ref: Literal["reviewed-observation.v1"]
    observation_id: Ref
    run_id: Ref
    target_ref: Ref
    revision: Ref
    context_digest: Digest
    identity_ref: Ref
    policy_ref: Ref
    policy_revision: int = Field(ge=1)
    limits_ref: Ref
    observation_capability_ref: Ref
    endpoint_ref: Ref
    method: Literal["GET", "HEAD", "OPTIONS"]
    route_template: str = Field(min_length=1, max_length=256)
    field_names: list[FieldName] = Field(max_length=256)
    observed_at: Stamp
    evidence_ref: Ref
    audit_refs: list[Ref] = Field(min_length=1, max_length=128)
    source: Literal["warden_http_observation", "synthetic_fixture"]


class ReviewedObservationBatch(Strict):
    schema_version: Literal["1.1"]
    items: list[ReviewedObservation] = Field(min_length=1, max_length=256)


class AuthenticatedRevisionEvent(Strict):
    schema_version: Literal["1.1"]
    event_id: Ref
    run_id: Ref
    target_ref: Ref
    previous_revision: Ref | None
    revision: Ref
    observed_at: Stamp
    principal_id: Ref
    evidence_refs: list[Ref] = Field(max_length=128)


class RevisionEventInput(Strict):
    schema_version: Literal["1.1"]
    event_id: Ref
    run_id: Ref
    target_ref: Ref
    previous_revision: Ref | None
    revision: Ref
    observed_at: Stamp
    evidence_refs: list[Ref] = Field(max_length=128)


class CandidateReceipt(Strict):
    receipt_id: Ref
    run_id: Ref
    plan_id: Ref
    target_ref: Ref
    state: Literal["in_flight", "completed", "failed", "cancelled", "interrupted"]
    outcome: Literal[
        "in_flight",
        "uncertain",
        "completed",
        "failed",
        "reconciled_no_effect_confirmed",
        "reconciled_effect_confirmed",
    ]
    started_ms: int = Field(ge=0)
    ended_ms: int | None = Field(default=None, ge=0)
    reconciled_by: Ref | None
    replay_blocked: bool

    @model_validator(mode="after")
    def uncertain_blocks_replay(self):
        if (
            self.outcome in {"uncertain", "reconciled_effect_confirmed"}
            and not self.replay_blocked
        ):
            raise ValueError("uncertain operation cannot be replayable")
        return self
