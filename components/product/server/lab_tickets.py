"""Narrow lab-only ticket API records. No free-text or external destinations."""

import re
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

RecordId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
DATE_PATTERN = r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z$"
TICKET_PATTERN = r"^KT-[0-9a-f]{32}$"
Timestamp = Annotated[str, Field(pattern=DATE_PATTERN)]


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
    ticket_id: Annotated[str, Field(pattern=TICKET_PATTERN)] | None
    created_at: Timestamp | None
    status: Literal["not_created", "draft", "awaiting_review", "approved", "rejected"]
    decisions: list[Review] = Field(max_length=30)
    can_review: bool
    reviewable: bool

    @model_validator(mode="after")
    def coherent_review(self) -> Self:
        created = self.status != "not_created"
        if (self.ticket_id is not None) != created or (self.created_at is not None) != created:
            raise ValueError("Inconsistent ticket identity")
        by_run = {entry.run_id: entry.decision for entry in self.decisions}
        if len(by_run) != len(self.decisions) or (self.decisions and not created):
            raise ValueError("Inconsistent ticket history")
        expected = self.status if self.status in {"approved", "rejected"} else None
        if by_run.get(self.run_id) != expected:
            raise ValueError("Inconsistent review state")
        return self


def ticket_downloadable(finding: dict) -> bool:
    """A visible finding is not permission to export an actionable ticket.

    Legacy confirmed records can lack the newer Controller eligibility flag.
    A matching, dated confirmation is still mandatory for high and critical.
    Explicitly invalid or superseded evidence always blocks download.
    """
    refs = finding.get("evidence_refs")
    run = finding.get("run_id")
    severity = finding.get("severity")
    review = finding.get("review", {})
    if (
        finding.get("status") != "open"
        or not isinstance(run, str)
        or not run.strip()
        or finding.get("latest_run_id", run) != run
        or not isinstance(review, dict)
        or not isinstance(refs, list)
        or not refs
        or not all(isinstance(ref, str) and ref.strip() for ref in refs)
        or len(set(refs)) != len(refs)
        or finding.get("accepted", True) is not True
        or finding.get("review_required", False) is not False
        or finding.get("audit_integrity", "valid") != "valid"
        or finding.get("evidence_complete", True) is not True
    ):
        return False
    if severity in ("medium", "low"):
        return review.get("status", "not_required") == "not_required" and not review.get("history")
    # A modern Controller provides all three together for a journal-backed signoff.
    if any(key in finding for key in ("accepted", "reviewable", "ticket_id")) and not (
        finding.get("accepted") is True
        and finding.get("reviewable") is True
        and isinstance(finding.get("ticket_id"), str)
        and re.fullmatch(TICKET_PATTERN, finding["ticket_id"])
    ):
        return False
    history = review.get("history")
    if (
        severity not in ("high", "critical")
        or review.get("status") != "confirmed"
        or not isinstance(history, list)
        or not history
        or not all(isinstance(entry, dict) for entry in history)
        or sum(entry.get("run_id") == run for entry in history) != 1
    ):
        return False
    current = history[-1]
    at = current.get("at")
    if (
        current.get("decision") != "confirm"
        or current.get("run_id") != run
        or not isinstance(at, str)
        or not re.fullmatch(DATE_PATTERN, at)
    ):
        return False
    try:
        datetime.fromisoformat(at)
    except ValueError:
        return False
    return True
