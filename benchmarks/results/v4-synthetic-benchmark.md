# Kestrel Verification V4 Benchmark Report

- **Timestamp (UTC):** `2026-12-07T03:53:40.005667Z`
- **Label Origin:** `synthetic_demo`
- **Workload:** `verification_v4_synthetic_non_blind`
- **Cases Scored:** `12` (violation=1, secure=5, inconclusive=6)
- **Sensitive Findings Gated (`review_required`):** `1/1`

## System Comparison (Matched Scope & Limits, 0 LLM Calls)

| System | TP | FP | FN | TN | Inc. Correct | Precision | Recall | F1 | Uncorroborated Promotions | Plans |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | ---: | --- |
| `kestrel_rule_only_full` | 1 | 0 | 0 | 5 | 6 | 100.0% (1/1) | 100.0% (1/1) | 100.0% (2/2) | 0 | 4/4 |
| `kestrel_change_aware` | 1 | 0 | 0 | 5 | 6 | 100.0% (1/1) | 100.0% (1/1) | 100.0% (2/2) | 0 | 3/4 |
| `eligible_deterministic_baseline` | 1 | 6 | 0 | 5 | 0 | 14.3% (1/7) | 100.0% (1/1) | 25.0% (2/8) | 6 | matched |
| `naive_http200_prose_baseline` | 1 | 9 | 0 | 2 | 0 | 10.0% (1/10) | 100.0% (1/1) | 18.2% (2/11) | 6 | matched |

## Methodology & Limitations

- Constructed synthetic fixture benchmark unless label_origin=='evaluator_private' on live lab runs.
- Conventional/naive baselines are local synthetic reference heuristics and do not represent all commercial DAST tools.
- Zero-denominator ratios remain null ('N/A') rather than 0.0 or 1.0.
