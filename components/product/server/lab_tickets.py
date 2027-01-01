"""Narrow lab-only ticket API records. No free-text or external destinations."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

RecordId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
Timestamp = Annotated[str, Field(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z$")]


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class TicketAction(_Record):
    run_id: RecordId
    action: Literal["draft", "approve", "reject"]


class Review(_Record):
    run_id: RecordId
    decision: Literal["approved", "rejected"]
    reviewed_at: Timestamp
    reviewer_role: Literal["lab operator"]


class TicketState(_Record):
    finding_id: RecordId
    run_id: RecordId
    ticket_id: Annotated[str, Field(pattern=r"^KT-[0-9a-f]{32}$")] | None
    created_at: Timestamp | None
    status: Literal["not_created", "draft", "awaiting_review", "approved", "rejected"]
    decisions: list[Review] = Field(max_length=30)
    can_review: bool
    reviewable: bool
