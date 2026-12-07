"""V3 records not yet exposed as typed DTOs by baseline services; candidates."""

from typing import Literal

from controller.contracts import StrictModel, utc_timestamp
from pydantic import Field, field_validator


class Observation(StrictModel):
    observation_id: str
    target_ref: str
    run_id: str
    identity_ref: str
    endpoint_ref: str
    method: str
    route_template: str
    field_names: list[str]
    source: Literal["browser", "har", "traffic", "js", "approved_metadata"]
    observed_at: str
    evidence_ref: str
    confidence: float | None = Field(ge=0, le=1)
    _timestamp = field_validator("observed_at")(utc_timestamp)


class BudgetReservation(StrictModel):
    reservation_id: str
    run_id: str
    provider_ref: str
    reserved_minor: int = Field(ge=0)
    actual_minor: int | None = Field(ge=0)
    currency: str
    pricing_ref: str
    status: Literal["reserved", "reconciled", "uncertain", "released"]
    idempotency_key: str
