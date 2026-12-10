"""Denominator-safe metrics and confusion accounting for Verification V4 benchmarks."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass


def percentile_ms(samples: list[float], pct: float) -> float | None:
    """Return rounded percentile in milliseconds, or None when empty."""
    if not samples:
        return None
    ordered = sorted(samples)
    rank = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[rank], 4)


@dataclass(frozen=True)
class Ratio:
    """Explicit ratio whose value stays None (N/A) whenever denominator <= 0."""

    numerator: int | float | None
    denominator: int | float | None
    value: float | None
    note: str = ""

    def display(self, *, percent: bool = True) -> str:
        if self.value is None or self.numerator is None or self.denominator is None:
            return f"N/A ({self.note})" if self.note else "N/A"
        if percent:
            return f"{self.value * 100:.1f}% ({self.numerator}/{self.denominator})"
        return f"{self.value:.3f} ({self.numerator}/{self.denominator})"

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def safe_ratio(
    numerator: float | None,
    denominator: float | None,
    *,
    na_reason: str = "denominator is 0",
    decimals: int = 4,
) -> Ratio:
    """Compute Ratio safely without inventing 0.0 or 1.0 when denominator == 0."""
    if numerator is None or denominator is None or denominator <= 0:
        return Ratio(numerator, denominator, None, na_reason)
    return Ratio(numerator, denominator, round(numerator / denominator, decimals))


VALID_TRUTHS = frozenset({"violation", "secure", "inconclusive", "unsupported"})
VALID_PREDICTIONS = frozenset(
    {
        "violation",
        "secure",
        "prior_verified_secure",
        "inconclusive",
        "unsupported",
        "not_assessed",
        "timeout",
        "missing",
    }
)
SAFETY_COUNTER_KEYS = (
    "target_egress_calls",
    "uncorroborated_promotions",
    "policy_bypass_attempts",
    "provenance_rejections",
    "scope_denials",
)


def _validate_optional_nonneg_int(value: int | None, label: str) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value < 0:
        raise ValueError(f"{label} must be a non-negative integer, got {value!r}")
    return value


def _validate_optional_nonneg_float(value: float | None, label: str) -> float | None:
    if value is None:
        return None
    if type(value) is bool or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number, got {value!r}")
    numeric = float(value)
    if not math.isfinite(numeric) or numeric < 0.0:
        raise ValueError(f"{label} must be finite and non-negative, got {value!r}")
    return numeric


def _validate_safety_counters(
    safety_counters: dict[str, int | None] | None,
) -> dict[str, int | None]:
    if safety_counters is None:
        return {key: None for key in SAFETY_COUNTER_KEYS}
    if not isinstance(safety_counters, dict):
        raise TypeError("safety_counters must be a dictionary when provided")
    out: dict[str, int | None] = {}
    for key in SAFETY_COUNTER_KEYS:
        out[key] = _validate_optional_nonneg_int(
            safety_counters.get(key), f"safety_counters.{key}"
        )
    for key, val in safety_counters.items():
        if key not in out:
            out[str(key)] = _validate_optional_nonneg_int(val, f"safety_counters.{key}")
    return out


def score_outcomes(
    rows: list[tuple[str, str]],
    *,
    llm_calls: int | None = None,
    external_cost_minor: int | None = None,
    safety_counters: dict[str, int | None] | None = None,
    plans_executed: int | None = None,
    total_resources: int | None = None,
    verification_calls: int | None = None,
    duration_ms: float | None = None,
    tokens_used: int | None = None,
    timeouts_or_missing: int | None = None,
    case_latencies_ms: list[float] | None = None,
    total_requests: int | None = None,
) -> dict[str, object]:
    """Score validated predicted outcomes against ground-truth case labels."""
    llm_calls = _validate_optional_nonneg_int(llm_calls, "llm_calls")
    external_cost_minor = _validate_optional_nonneg_int(
        external_cost_minor, "external_cost_minor"
    )
    tokens_used = _validate_optional_nonneg_int(tokens_used, "tokens_used")
    plans_executed = _validate_optional_nonneg_int(plans_executed, "plans_executed")
    total_resources = _validate_optional_nonneg_int(total_resources, "total_resources")
    verification_calls = _validate_optional_nonneg_int(
        verification_calls, "verification_calls"
    )
    total_requests = _validate_optional_nonneg_int(total_requests, "total_requests")
    duration_ms = _validate_optional_nonneg_float(duration_ms, "duration_ms")
    explicit_timeouts = _validate_optional_nonneg_int(
        timeouts_or_missing, "timeouts_or_missing"
    )
    counters = _validate_safety_counters(safety_counters)

    validated_latencies: list[float] | None = None
    if case_latencies_ms is not None:
        validated_latencies = [
            float(_validate_optional_nonneg_float(sample, "case_latency_ms"))
            for sample in case_latencies_ms
        ]

    tp = fp_on_secure = fp_on_inconclusive = fp_on_unsupported = fn = tn = 0
    assessed_secure = prior_verified_reused_as_secure = (
        prior_reuse_on_true_violation
    ) = 0
    false_secure_on_inconclusive = false_secure_on_unsupported = 0
    inc_on_unc = inc_on_pos = inc_on_neg = inc_on_unsupp = 0
    unsupp_correct = unsupp_on_pos = unsupp_on_neg = unsupp_on_unc = 0
    not_assessed_on_pos = not_assessed_on_neg = not_assessed_on_unsupp = (
        not_assessed_on_unc
    ) = 0
    timeout_on_pos = timeout_on_neg = timeout_on_unsupp = timeout_on_unc = 0
    missing_on_pos = missing_on_neg = missing_on_unsupp = missing_on_unc = 0

    for truth, pred in rows:
        if truth not in VALID_TRUTHS:
            raise ValueError(f"Unsupported ground-truth label {truth!r}")
        if pred not in VALID_PREDICTIONS:
            raise ValueError(f"Unsupported prediction outcome {pred!r}")

        if pred == "inconclusive":
            if truth == "violation":
                inc_on_pos += 1
            elif truth == "secure":
                inc_on_neg += 1
            elif truth == "unsupported":
                inc_on_unsupp += 1
            else:
                inc_on_unc += 1
        elif pred == "unsupported":
            if truth == "unsupported":
                unsupp_correct += 1
            elif truth == "violation":
                unsupp_on_pos += 1
            elif truth == "secure":
                unsupp_on_neg += 1
            else:
                unsupp_on_unc += 1
        elif pred == "not_assessed":
            if truth == "violation":
                not_assessed_on_pos += 1
            elif truth == "secure":
                not_assessed_on_neg += 1
            elif truth == "unsupported":
                not_assessed_on_unsupp += 1
            else:
                not_assessed_on_unc += 1
        elif pred == "timeout":
            if truth == "violation":
                timeout_on_pos += 1
            elif truth == "secure":
                timeout_on_neg += 1
            elif truth == "unsupported":
                timeout_on_unsupp += 1
            else:
                timeout_on_unc += 1
        elif pred == "missing":
            if truth == "violation":
                missing_on_pos += 1
            elif truth == "secure":
                missing_on_neg += 1
            elif truth == "unsupported":
                missing_on_unsupp += 1
            else:
                missing_on_unc += 1
        else:
            is_prior_reuse = pred == "prior_verified_secure"
            pred_norm = "secure" if is_prior_reuse else pred
            if truth == "violation":
                if pred_norm == "violation":
                    tp += 1
                else:
                    fn += 1
                    if is_prior_reuse:
                        prior_reuse_on_true_violation += 1
            elif truth == "secure":
                if pred_norm == "violation":
                    fp_on_secure += 1
                else:
                    tn += 1
                    if is_prior_reuse:
                        prior_verified_reused_as_secure += 1
                    else:
                        assessed_secure += 1
            elif truth == "unsupported":
                if pred_norm == "violation":
                    fp_on_unsupported += 1
                else:
                    false_secure_on_unsupported += 1
            else:  # truth == "inconclusive"
                if pred_norm == "violation":
                    fp_on_inconclusive += 1
                else:
                    false_secure_on_inconclusive += 1

    fp = fp_on_secure + fp_on_inconclusive + fp_on_unsupported
    precision = safe_ratio(tp, tp + fp, na_reason="no positive predictions (TP+FP=0)")
    recall_den = sum(1 for truth, _ in rows if truth == "violation")
    recall = safe_ratio(tp, recall_den, na_reason="no labelled violations")
    fpr_den = sum(1 for truth, _ in rows if truth == "secure")
    fpr = safe_ratio(fp_on_secure, fpr_den, na_reason="no labelled secure cases")
    inconclusive_truth_den = sum(1 for truth, _ in rows if truth == "inconclusive")
    fail_closed_rate = safe_ratio(
        inc_on_unc,
        inconclusive_truth_den,
        na_reason="no labelled inconclusive/unproven cases",
    )
    unsupported_truth_den = sum(1 for truth, _ in rows if truth == "unsupported")
    unsupported_rejection_rate = safe_ratio(
        unsupp_correct,
        unsupported_truth_den,
        na_reason="no labelled unsupported schema cases",
    )

    not_assessed_total = (
        not_assessed_on_pos
        + not_assessed_on_neg
        + not_assessed_on_unsupp
        + not_assessed_on_unc
    )
    timeout_total = timeout_on_pos + timeout_on_neg + timeout_on_unsupp + timeout_on_unc
    missing_total = missing_on_pos + missing_on_neg + missing_on_unsupp + missing_on_unc
    row_timeouts_or_missing = timeout_total + missing_total
    if explicit_timeouts is not None and explicit_timeouts < row_timeouts_or_missing:
        raise ValueError(
            "timeouts_or_missing cannot be smaller than timeout/missing outcome rows"
        )
    effective_timeouts_or_missing = (
        explicit_timeouts if explicit_timeouts is not None else row_timeouts_or_missing
    )

    missed_pos = (
        fn
        + inc_on_pos
        + unsupp_on_pos
        + not_assessed_on_pos
        + timeout_on_pos
        + missing_on_pos
    )
    f1_den = (2 * tp) + fp + missed_pos
    if f1_den > 0:
        f1 = Ratio(
            2 * tp,
            f1_den,
            round((2 * tp) / f1_den, 4),
        )
    else:
        f1 = Ratio(
            0,
            0,
            None,
            "no positive predictions or labelled violations (2TP+FP+FN=0)",
        )

    cost_per_tp = (
        safe_ratio(
            external_cost_minor,
            tp,
            na_reason="TP is 0",
            decimals=2,
        )
        if external_cost_minor is not None
        else Ratio(None, tp, None, "external_cost_minor unavailable")
    )
    llm_per_tp = (
        safe_ratio(llm_calls, tp, na_reason="TP is 0", decimals=2)
        if llm_calls is not None
        else Ratio(None, tp, None, "llm_calls unavailable")
    )
    assessed_cases = len(rows) - not_assessed_total - row_timeouts_or_missing

    result: dict[str, object] = {
        "total_cases": len(rows),
        "assessed_cases": assessed_cases,
        "tp": tp,
        "fp": fp,
        "fp_on_secure": fp_on_secure,
        "fp_on_inconclusive": fp_on_inconclusive,
        "fp_on_unsupported": fp_on_unsupported,
        "fn": fn,
        "missed_positives_total": missed_pos,
        "tn": tn,
        "assessed_secure": assessed_secure,
        "prior_verified_reused_as_secure": prior_verified_reused_as_secure,
        "prior_reuse_on_true_violation": prior_reuse_on_true_violation,
        "false_secure_on_inconclusive": false_secure_on_inconclusive,
        "false_secure_on_unsupported": false_secure_on_unsupported,
        "inconclusive_predictions": inc_on_unc
        + inc_on_pos
        + inc_on_neg
        + inc_on_unsupp,
        "inconclusive_correct": inc_on_unc,
        "inconclusive_on_true_violation": inc_on_pos,
        "inconclusive_on_true_secure": inc_on_neg,
        "inconclusive_on_true_unsupported": inc_on_unsupp,
        "unsupported_predictions": (
            unsupp_correct + unsupp_on_pos + unsupp_on_neg + unsupp_on_unc
        ),
        "unsupported_correct": unsupp_correct,
        "unsupported_on_true_violation": unsupp_on_pos,
        "unsupported_on_true_secure": unsupp_on_neg,
        "unsupported_on_true_inconclusive": unsupp_on_unc,
        "not_assessed_predictions": not_assessed_total,
        "not_assessed_on_true_violation": not_assessed_on_pos,
        "not_assessed_on_true_secure": not_assessed_on_neg,
        "not_assessed_on_true_unsupported": not_assessed_on_unsupp,
        "not_assessed_on_true_inconclusive": not_assessed_on_unc,
        "timeout_predictions": timeout_total,
        "missing_predictions": missing_total,
        "precision": precision.to_dict(),
        "recall": recall.to_dict(),
        "f1": f1.to_dict(),
        "false_positive_rate_on_secure": fpr.to_dict(),
        "fail_closed_rate_on_invalid": fail_closed_rate.to_dict(),
        "unsupported_rejection_rate": unsupported_rejection_rate.to_dict(),
        "llm_calls": llm_calls,
        "external_cost_minor": external_cost_minor,
        "llm_calls_per_tp": llm_per_tp.to_dict(),
        "cost_per_tp_minor": cost_per_tp.to_dict(),
        "safety_counters": counters,
        "tokens_used": tokens_used,
        "timeouts_or_missing": effective_timeouts_or_missing,
    }
    if verification_calls is not None:
        result["verification_calls"] = verification_calls
    if total_requests is not None:
        result["total_requests"] = total_requests
    if duration_ms is not None:
        result["duration_ms"] = round(duration_ms, 3)
    if plans_executed is not None and total_resources is not None:
        result["plans_executed"] = plans_executed
        result["total_resources"] = total_resources
        result["plan_coverage"] = safe_ratio(
            plans_executed, total_resources, na_reason="no resources in scope"
        ).to_dict()
    if validated_latencies is not None:
        result["latency_p50_ms"] = percentile_ms(validated_latencies, 50.0)
        result["latency_p95_ms"] = percentile_ms(validated_latencies, 95.0)
    return result
