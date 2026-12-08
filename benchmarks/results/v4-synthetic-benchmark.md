# Kestrel Verification V4 Benchmark Report

- **Timestamp (UTC):** `2026-12-08T15:33:04.377967Z`
- **Label Origin:** `synthetic_demo`
- **Workload:** `verification_v4_synthetic_non_blind`
- **Cases Scored:** `13` (violation=1, secure=5, inconclusive=6, unsupported=1)
- **Sensitive Findings Gated (`review_required`):** `1/1`

## System Comparison (Matched Scope & Limits, 0 LLM Calls)

| System | TP | FP | FN | TN | Inc. Correct | Unsupp. Correct | Precision | Recall | F1 | Uncorr. Promos | Plans | Calls | Time (ms) | p50 (ms) | p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | ---: | --- | ---: | ---: | ---: | ---: |
| `kestrel_rule_only_full` | 1 | 0 | 0 | 5 | 6 | 1 | 100.0% (1/1) | 100.0% (1/1) | 100.0% (2/2) | 0 | 4/4 | 13 | 103.598 | 6.8611 | 7.7983 |
| `kestrel_change_aware` | 1 | 0 | 0 | 5 | 6 | 1 | 100.0% (1/1) | 100.0% (1/1) | 100.0% (2/2) | 0 | 3/4 | 12 | 2.123 | 0.0358 | 0.0621 |
| `eligible_deterministic_baseline` | 1 | 7 | 0 | 5 | 0 | 0 | 12.5% (1/8) | 100.0% (1/1) | 22.2% (2/9) | 7 | 4/4 | 13 | 0.033 | 0.0014 | 0.0084 |
| `naive_http200_prose_baseline` | 1 | 10 | 0 | 2 | 0 | 0 | 9.1% (1/11) | 100.0% (1/1) | 16.7% (2/12) | 7 | 4/4 | 13 | 0.023 | 0.0011 | 0.005 |

## Methodology & Limitations

- Constructed synthetic fixture benchmark unless label_origin=='evaluator_private' on live lab runs.
- Conventional/naive baselines are local synthetic reference heuristics and do not represent all commercial DAST tools.
- Zero-denominator ratios remain null ('N/A') rather than 0.0 or 1.0.
