from datetime import datetime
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
    timestamp = datetime.fromisoformat(value)
    if timestamp.utcoffset() is None or timestamp.utcoffset().total_seconds() != 0:
        raise ValueError("Expected a UTC timestamp")
    return timestamp.isoformat().replace("+00:00", "Z")


Ref = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")]
Timestamp = Annotated[str, StringConstraints(max_length=40), AfterValidator(utc)]
Refs = Annotated[list[Ref], Field(max_length=256)]
Count = Annotated[int, Field(ge=0)]
Method = Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
Route = Annotated[
    str,
    StringConstraints(
        max_length=256,
        pattern=r"^(/|(/[A-Za-z][A-Za-z0-9_-]*|/\{[A-Za-z][A-Za-z0-9_]*\})+)$",
    ),
]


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
    method: Method
    route_template: Route
    field_names: Refs
    observed_at: Timestamp


class TrafficWindow(Strict):
    starts_at: Timestamp
    ends_at: Timestamp
    complete: bool
    evidence_ref: Ref

    @model_validator(mode="after")
    def ordered_bounds(self):
        if datetime.fromisoformat(self.starts_at) >= datetime.fromisoformat(
            self.ends_at
        ):
            raise ValueError("Traffic window must end after it starts")
        return self


class InventoryReview(Strict):
    method: Method
    route_template: Route
    registry_status: Literal["listed", "unlisted", "unknown"] = "unknown"
    registry_evidence_ref: Ref | None = None
    reachable: bool | None = None
    detail_evidence_ref: Ref | None = None
    auth_exposure: Literal["required", "not_required", "unknown"] = "unknown"
    data_categories: Refs = Field(default_factory=list)
    version_risk: Literal["known", "unknown"] = "unknown"
    owner_ref: Ref | None = None

    @model_validator(mode="after")
    def reviewed_details(self):
        if self.registry_status != "unknown" and self.registry_evidence_ref is None:
            raise ValueError("Registry status requires authoritative registry evidence")
        has_details = (
            self.reachable is not None
            or self.auth_exposure != "unknown"
            or bool(self.data_categories)
            or self.version_risk != "unknown"
            or self.owner_ref is not None
        )
        if has_details and self.detail_evidence_ref is None:
            raise ValueError("Inventory details require reviewed evidence")
        return self


class InventoryContext(Strict):
    window: TrafficWindow
    reviews: Annotated[list[InventoryReview], Field(max_length=256)] = Field(
        default_factory=list
    )


class Corpus(Strict):
    target_ref: Ref
    revision: Ref
    observations: Annotated[list[FixtureRow], Field(min_length=1, max_length=256)]
    inventory_context: InventoryContext | None = None

    @model_validator(mode="after")
    def reviewed_routes(self):
        if self.inventory_context is None:
            return self
        observed = {(row.method, row.route_template) for row in self.observations}
        reviewed = [
            (row.method, row.route_template) for row in self.inventory_context.reviews
        ]
        if len(set(reviewed)) != len(reviewed) or not set(reviewed) <= observed:
            raise ValueError(
                "Inventory reviews must identify distinct observed endpoints"
            )
        return self
