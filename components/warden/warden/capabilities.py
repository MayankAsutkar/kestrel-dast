"""Reviewed capability registry models. Only bounded, reviewed operations are representable:
no free-form URL, command or payload exists in these types."""

from __future__ import annotations

import re
from fnmatch import fnmatchcase
from typing import Literal

from pydantic import field_validator

from .contracts import REF_RE, Strict

PARAM_VALUE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
TEMPLATE_RE = re.compile(r"^/[A-Za-z0-9_\-./{}]*$")
FIELD_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")

EffectClass = Literal["read_only", "prohibited"]


class Origin(Strict):
    origin_ref: str
    scheme: Literal["http", "https"]
    host: str
    port: int
    allowed_cidrs: list[str]
    gateway_key_env: str | None = None


class ObservationRoute(Strict):
    endpoint_ref: str
    route_template: str

    @field_validator("route_template")
    @classmethod
    def _tpl(cls, v: str) -> str:
        if not TEMPLATE_RE.match(v) or ".." in v or "{" in v:
            raise ValueError("observation routes must be static templates")
        return v


class Capability(Strict):
    capability_ref: str
    kind: Literal["probe", "observe"]
    origin_ref: str
    method: Literal["GET", "POST"]
    route_template: str
    params: list[str] = []
    effect_class: EffectClass
    risk: Literal["low", "high"]
    requires_approval: bool
    evidence_schema_id: str
    allowed_fixture_refs: list[str] = []
    observation_routes: list[ObservationRoute] = []
    evidence_fields: list[str] = []
    # Names one path parameter whose value is a slot (discovered-N). Warden resolves the slot only
    # from its own observation in the same run, so a caller can never supply a path segment.
    discovered_param: str | None = None

    @field_validator("capability_ref", "origin_ref", "evidence_schema_id")
    @classmethod
    def _ref(cls, v: str) -> str:
        if not REF_RE.match(v):
            raise ValueError("invalid reference format")
        return v

    @field_validator("route_template")
    @classmethod
    def _tpl(cls, v: str) -> str:
        if not TEMPLATE_RE.match(v) or ".." in v or "//" in v:
            raise ValueError("invalid route template")
        return v

    @field_validator("evidence_fields")
    @classmethod
    def _fields(cls, v: list[str]) -> list[str]:
        for f in v:
            if not FIELD_NAME_RE.match(f):
                raise ValueError("invalid evidence field name")
        return v

    def template_params(self) -> list[str]:
        return re.findall(r"\{([a-z_][a-z0-9_]*)\}", self.route_template)


class Identity(Strict):
    identity_ref: str
    secret_env: str
    header: str
    scheme: str | None
    capabilities: list[str]


class Fixture(Strict):
    fixture_ref: str
    params: dict[str, str]

    @field_validator("params")
    @classmethod
    def _vals(cls, v: dict[str, str]) -> dict[str, str]:
        for k, val in v.items():
            if not re.match(r"^[a-z_][a-z0-9_]*$", k) or not PARAM_VALUE_RE.match(val):
                raise ValueError("fixture params must be simple tokens")
        return v


class Oracle(Strict):
    oracle_ref: str
    secure_status: list[int]
    insecure_status: list[int]


class Limits(Strict):
    limits_ref: str
    revision: int
    deadline_at: str
    max_steps: int
    max_requests: int
    max_retries: int
    max_model_calls: int
    max_cost_minor: int
    currency: str
    rate_per_second: float
    max_concurrency: int
    max_response_bytes: int
    request_timeout_s: float


def matches_prohibited(route: str, patterns: list[str]) -> bool:
    plain = route.split("?", 1)[0].lower()
    plain = re.sub(r"\{[a-z_]+\}", "x", plain)
    return any(fnmatchcase(plain, p.lower()) for p in patterns)
