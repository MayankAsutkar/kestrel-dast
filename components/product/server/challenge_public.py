"""Strict, read-only projection of the evaluator's public challenge export.

The private case catalog, answer key and operator plan are never read here.
The evaluator writes this small public file atomically outside the Product UI
tree; the Product container mounts only that public directory read-only.
"""

from __future__ import annotations

import json
import math
import os
import re
import stat
import statistics
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

MAX_PUBLIC_BYTES = 64 * 1024


def _matches_latency(summary: Latency, measured: list[int | float | None]) -> bool:
    samples = sorted(value for value in measured if value is not None)
    if summary.n != len(samples):
        return False
    if not samples:
        return summary.median is None and summary.p95_nearest_rank is None
    if len(samples) < 20 and summary.p95_nearest_rank is None:
        return math.isclose(summary.median, statistics.median(samples), rel_tol=1e-9, abs_tol=1e-9)
    return math.isclose(
        summary.median, statistics.median(samples), rel_tol=1e-9, abs_tol=1e-9
    ) and math.isclose(
        summary.p95_nearest_rank, samples[math.ceil(len(samples) * 0.95) - 1], rel_tol=1e-9, abs_tol=1e-9
    )


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class SelectedCase(_Strict):
    case_id: str = Field(pattern=r"^[a-f0-9]{16}$")
    ordinal: int = Field(ge=1, le=100)


class ActualResult(_Strict):
    case_id: str = Field(pattern=r"^[a-f0-9]{16}$")
    run_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._-]+$")
    observed_result: Literal["violation", "secure", "inconclusive", "unsupported", "unavailable"]


class RunMeasurement(_Strict):
    run_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._-]+$")
    total_run_ms: int | float | None = Field(ge=0)
    change_to_finding_ms: int | float | None = Field(ge=0)


class Latency(_Strict):
    n: int = Field(ge=0, le=100)
    median: int | float | None = Field(default=None, ge=0)
    p95_nearest_rank: int | float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def check_measurements(self):
        if (
            (self.median is None) != (self.n == 0)
            or (self.n == 0 and self.p95_nearest_rank is not None)
            or (self.n >= 20 and self.p95_nearest_rank is None)
        ):
            raise ValueError("latency summary does not match its sample count")
        if self.n and self.p95_nearest_rank is not None and self.median > self.p95_nearest_rank:
            raise ValueError("latency percentile is below the median")
        return self


class Scorecard(_Strict):
    total_selected: int = Field(ge=0, le=100)
    submitted_cases: int = Field(ge=0, le=100)
    tp: int = Field(ge=0, le=100)
    fp: int = Field(ge=0, le=100)
    tn: int = Field(ge=0, le=100)
    fn: int = Field(ge=0, le=100)
    inconclusive: int = Field(ge=0, le=100)
    unsupported: int = Field(ge=0, le=100)
    missing: int = Field(ge=0, le=100)
    precision: int | float | None = Field(default=None, ge=0, le=1)
    recall: int | float | None = Field(default=None, ge=0, le=1)
    f1: int | float | None = Field(default=None, ge=0, le=1)
    coverage_pct: int | float | None = Field(default=None, ge=0, le=100)
    completion_pct: int | float | None = Field(default=None, ge=0, le=100)
    duplicates: int | None = Field(default=None, ge=0, le=100)
    failed_runs: int | None = Field(default=None, ge=0, le=100)
    latency_ms: Latency
    finding_latency_ms: Latency | None = None
    request_count: int | None = Field(default=None, ge=0)
    external_model_cost_minor: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def check_totals(self):
        scored = self.tp + self.fp + self.tn + self.fn + self.inconclusive + self.unsupported
        if scored != self.submitted_cases or scored + self.missing != self.total_selected:
            raise ValueError("challenge scorecard totals do not reconcile")
        if self.total_selected == 0 or self.duplicates or self.failed_runs:
            raise ValueError("challenge needs unique, completed runs")
        for percentage, count in (
            (self.coverage_pct, self.tp + self.fp + self.tn + self.fn),
            (self.completion_pct, self.submitted_cases),
        ):
            if percentage is not None and not math.isclose(percentage, 100 * count / self.total_selected):
                raise ValueError("challenge completion or coverage is inconsistent")
        if self.missing or self.inconclusive or self.unsupported:
            expected_precision = expected_recall = expected_f1 = None
        else:
            expected_precision = self.tp / (self.tp + self.fp) if self.tp + self.fp else None
            expected_recall = self.tp / (self.tp + self.fn) if self.tp + self.fn else None
            denominator = 2 * self.tp + self.fp + self.fn
            expected_f1 = 2 * self.tp / denominator if denominator else None
        for actual, expected in (
            (self.precision, expected_precision),
            (self.recall, expected_recall),
            (self.f1, expected_f1),
        ):
            if (actual is None) != (expected is None) or (
                actual is not None and not math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-9)
            ):
                raise ValueError("challenge scorecard rate does not match its counts")
        return self


class PublicChallenge(_Strict):
    schema_version: Literal[1]
    challenge_id: str = Field(pattern=r"^[a-f0-9]{16}$")
    seed: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._-]+$")
    evaluation_mode: Literal["randomized_developer_run_lab"]
    status: Literal["selected", "predictions_recorded", "finalized"]
    selected_cases: list[SelectedCase] = Field(min_length=1, max_length=100)
    run_ids: list[str] = Field(max_length=100)
    actual_results: list[ActualResult] = Field(max_length=100)
    run_measurements: list[RunMeasurement] = Field(default_factory=list, max_length=100)
    predictions_recorded_at: str | None = Field(max_length=40)
    scorecard: Scorecard | None
    expected_outcomes_hidden: Literal[True]
    historical_benchmark: Literal[False]

    @model_validator(mode="after")
    def check_state(self):
        ids = [item.case_id for item in self.selected_cases]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate challenge case IDs")
        if [item.ordinal for item in self.selected_cases] != list(range(1, len(ids) + 1)):
            raise ValueError("invalid challenge selection order")
        result_ids = [item.case_id for item in self.actual_results]
        if len(result_ids) != len(set(result_ids)) or not set(result_ids).issubset(ids):
            raise ValueError("invalid challenge result IDs")
        if any(result.run_id not in self.run_ids for result in self.actual_results):
            raise ValueError("challenge result run is not listed")
        if any(
            not isinstance(run_id, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", run_id)
            for run_id in self.run_ids
        ):
            raise ValueError("invalid challenge run IDs")
        if len(self.run_ids) != len(set(self.run_ids)):
            raise ValueError("duplicate challenge run IDs")
        measurement_ids = [item.run_id for item in self.run_measurements]
        if len(measurement_ids) != len(set(measurement_ids)) or (
            measurement_ids and set(measurement_ids) != set(self.run_ids)
        ):
            raise ValueError("challenge run measurements do not match recorded runs")
        if self.status == "selected" and (
            self.actual_results or self.run_ids or self.run_measurements or self.predictions_recorded_at
        ):
            raise ValueError("selected challenge cannot contain predictions")
        if self.status in {"predictions_recorded", "finalized"} and not self.predictions_recorded_at:
            raise ValueError("recorded challenge requires a timestamp")
        if self.status in {"predictions_recorded", "finalized"} and (
            not self.actual_results or set(self.run_ids) != {item.run_id for item in self.actual_results}
        ):
            raise ValueError("recorded runs do not match actual challenge results")
        if self.predictions_recorded_at:
            try:
                if not self.predictions_recorded_at.endswith("Z"):
                    raise ValueError("timestamp is not UTC")
                datetime.fromisoformat(self.predictions_recorded_at)
            except ValueError as exc:
                raise ValueError("invalid challenge recording timestamp") from exc
        if self.status == "finalized":
            if (
                self.scorecard is None
                or self.scorecard.total_selected != len(ids)
                or self.scorecard.submitted_cases != len(result_ids)
                or self.scorecard.latency_ms.n > len(self.run_ids)
                or (
                    self.scorecard.finding_latency_ms is not None
                    and self.scorecard.finding_latency_ms.n > len(self.run_ids)
                )
            ):
                raise ValueError("finalized challenge requires a reconciled scorecard")
            observed = [result.observed_result for result in self.actual_results]
            if (
                self.scorecard.tp + self.scorecard.fp != observed.count("violation")
                or self.scorecard.tn + self.scorecard.fn != observed.count("secure")
                or self.scorecard.unsupported != observed.count("unsupported")
                or self.scorecard.inconclusive
                != observed.count("inconclusive") + observed.count("unavailable")
            ):
                raise ValueError("scorecard outcomes differ from observed decisions")
            if self.run_measurements:
                if not _matches_latency(
                    self.scorecard.latency_ms, [item.total_run_ms for item in self.run_measurements]
                ):
                    raise ValueError("run latency summary does not match measurements")
                if self.scorecard.finding_latency_ms is None or not _matches_latency(
                    self.scorecard.finding_latency_ms,
                    [item.change_to_finding_ms for item in self.run_measurements],
                ):
                    raise ValueError("finding latency summary does not match measurements")
        elif self.scorecard is not None:
            raise ValueError("non-final challenge must not reveal a scorecard")
        return self


def _unique_pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate JSON key")
        value[key] = item
    return value


def _reject_constant(value):
    raise ValueError("non-finite JSON number")


def read_public_challenge(path: Path) -> dict | None:
    """Read a bounded public export, or None when none has been selected yet.

    A malformed export raises ValueError; the API returns an unavailable state
    without publishing any raw bytes or filesystem details.
    """
    try:
        if path.is_symlink():
            raise ValueError("challenge public export must be a regular file")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags)
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise ValueError("challenge public export must be a regular file")
            with os.fdopen(descriptor, "rb") as stream:
                descriptor = -1
                raw = stream.read(MAX_PUBLIC_BYTES + 1)
        finally:
            if descriptor != -1:
                os.close(descriptor)
    except FileNotFoundError:
        return None
    if len(raw) > MAX_PUBLIC_BYTES:
        raise ValueError("challenge public export too large")
    try:
        data = json.loads(raw, object_pairs_hook=_unique_pairs, parse_constant=_reject_constant)
        return PublicChallenge.model_validate(data).model_dump(exclude_none=False)
    except (UnicodeError, json.JSONDecodeError, ValidationError, TypeError, RecursionError) as exc:
        raise ValueError("invalid challenge public export") from exc
