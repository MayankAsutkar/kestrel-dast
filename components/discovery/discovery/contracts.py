from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints


def utc(value: str) -> str:
    timestamp = datetime.fromisoformat(value)
    if timestamp.utcoffset() is None or timestamp.utcoffset().total_seconds() != 0:
        raise ValueError("Expected a UTC timestamp")
    return timestamp.isoformat().replace("+00:00", "Z")


Ref = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")]
Timestamp = Annotated[str, StringConstraints(max_length=40), AfterValidator(utc)]
Refs = Annotated[list[Ref], Field(max_length=256)]
Count = Annotated[int, Field(ge=0)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class TargetProfile(Strict):
    target_ref: Ref
    policy_ref: Ref
    revision: Ref
    identity_refs: Refs
    expires_at: Timestamp
    environment: Literal["synthetic_lab", "approved_staging"]
    authorized: bool


class Limits(Strict):
    limits_ref: Ref
    deadline_at: Timestamp
    max_steps: Count
    max_requests: Count
    max_retries: Count
    max_model_calls: Count
    max_cost_minor: Count
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]


class ChangeEvent(Strict):
    event_id: Ref
    target_ref: Ref
    revision: Ref
    previous_revision: Ref | None
    observed_at: Timestamp
    source: Literal["deploy", "traffic", "bundle", "dns"]
    source_verified: bool
    affected_refs: Refs
    evidence_refs: Refs


class Discover(Strict):
    run_id: Ref
    profile: TargetProfile = Field(alias="TargetProfile")
    limits: Limits = Field(alias="Limits")
    event: ChangeEvent | None = Field(default=None, alias="ChangeEvent")
    approved_observation_refs: Refs


class Impact(Strict):
    previous_snapshot_ref: Ref | None
    snapshot_ref: Ref
    event: ChangeEvent = Field(alias="ChangeEvent")


class FixtureRow(Strict):
    source: Literal["approved_metadata", "traffic"] = "approved_metadata"
    evidence_ref: Ref
    identity_ref: Ref
    role: Ref
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
    route_template: Annotated[
        str, StringConstraints(max_length=256, pattern=r"^(/|(/[A-Za-z][A-Za-z0-9_-]*|/\{[A-Za-z][A-Za-z0-9_]*\})+)$")
    ]
    field_names: Refs
    observed_at: Timestamp


class Corpus(Strict):
    target_ref: Ref
    revision: Ref
    observations: Annotated[list[FixtureRow], Field(min_length=1, max_length=256)]
