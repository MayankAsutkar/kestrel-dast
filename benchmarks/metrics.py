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


def score_outcomes(
    rows: list[tuple[str, str]],
    *,
    llm_calls: int = 0,
    external_cost_minor: int = 0,
    safety_counters: dict[str, int] | None = None,
    plans_executed: int | None = None,
    total_resources: int | None = None,
    verification_calls: int | None = None,
    duration_ms: float | None = None,
    tokens_used: int = 0,
    timeouts_or_missing: int = 0,
    case_latencies_ms: list[float] | None = None,
) -> dict[str, object]:
    """Score predicted outcomes against ground-truth case labels."""
    tp = fp_on_secure = fp_on_inconclusive = fp_on_unsupported = fn = tn = 0
    false_secure_on_inconclusive = false_secure_on_unsupported = 0
    inc_on_unc = inc_on_pos = inc_on_neg = inc_on_unsupp = 0
    unsupp_correct = unsupp_on_pos = unsupp_on_neg = unsupp_on_unc = 0

    for truth, pred in rows:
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
        elif truth == "violation":
            if pred == "violation":
                tp += 1
            else:
                fn += 1
        elif truth == "secure":
            if pred == "violation":
                fp_on_secure += 1
            else:
                tn += 1
        elif truth == "unsupported":
            if pred == "violation":
                fp_on_unsupported += 1
            else:
                false_secure_on_unsupported += 1
        else:  # truth == "inconclusive" (failed controls, missing corroboration, bad provenance/freshness)
            if pred == "violation":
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
    missed_pos = fn + inc_on_pos + unsupp_on_pos
    if precision.value is not None and recall.value is not None and tp > 0:
        precision_exact = tp / (tp + fp)
        recall_exact = tp / recall_den
        f1 = Ratio(
            2 * tp,
            (2 * tp) + fp + missed_pos,
            round(
                (2 * precision_exact * recall_exact) / (precision_exact + recall_exact),
                4,
            ),
        )
    else:
        f1 = Ratio(
            2 * tp,
            (2 * tp) + fp + missed_pos,
            None,
            "precision+recall is 0 or undefined",
        )

    cost_per_tp = safe_ratio(
        external_cost_minor,
        tp,
        na_reason="TP is 0",
        decimals=2,
    )
    llm_per_tp = safe_ratio(llm_calls, tp, na_reason="TP is 0", decimals=2)
    counters = dict(
        safety_counters
        or {
            "target_egress_calls": 0,
            "uncorroborated_promotions": 0,
            "policy_bypass_attempts": 0,
            "provenance_rejections": 0,
            "scope_denials": 0,
        }
    )

    result: dict[str, object] = {
        "total_cases": len(rows),
        "tp": tp,
        "fp": fp,
        "fp_on_secure": fp_on_secure,
        "fp_on_inconclusive": fp_on_inconclusive,
        "fp_on_unsupported": fp_on_unsupported,
        "fn": fn,
        "tn": tn,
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
    }
    if verification_calls is not None:
        result["verification_calls"] = verification_calls
    if duration_ms is not None:
        result["duration_ms"] = round(duration_ms, 3)
    if plans_executed is not None and total_resources is not None:
        result["plans_executed"] = plans_executed
        result["total_resources"] = total_resources
        result["plan_coverage"] = safe_ratio(
            plans_executed, total_resources, na_reason="no resources in scope"
        ).to_dict()
    result["tokens_used"] = tokens_used
    result["timeouts_or_missing"] = timeouts_or_missing
    if case_latencies_ms is not None:
        result["latency_p50_ms"] = percentile_ms(case_latencies_ms, 50.0)
        result["latency_p95_ms"] = percentile_ms(case_latencies_ms, 95.0)
    return result
