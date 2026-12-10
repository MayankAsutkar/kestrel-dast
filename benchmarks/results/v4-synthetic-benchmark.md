# Kestrel Verification V4 Benchmark Report

- **Timestamp (UTC):** `2026-12-10T18:32:33.117991Z`
- **Evaluation Mode:** `synthetic_fixture`
- **Label Origin:** `synthetic_demo`
- **Workload:** `verification_v4_synthetic_non_blind`
- **Cases Scored:** `13` (violation=1, secure=5, inconclusive=6, unsupported=1)
- **Sensitive Findings Gated (`review_required`):** `1/1`

## System Comparison (Matched Scope & Limits, 0 LLM Calls)

| System | TP | FP | FN | TN (Assessed/Prior) | Inc. Correct | Unsupp. Correct | Not Assessed | Missing/Timeout | Precision | Recall | F1 | Uncorr. Promos | Plans | Calls | Time (ms) | p50 (ms) | p95 (ms) | Tokens | LLM Calls | Cost |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `kestrel_rule_only_full` | 1 | 0 | 0 | 5 (5/0) | 6 | 1 | 0 | 0 | 100.0% (1/1) | 100.0% (1/1) | 100.0% (2/2) | 0 | 4/4 | 13 | 138.083 | 9.4666 | 11.8036 | 0 | 0 | 0 |
| `kestrel_change_aware` | 1 | 0 | 0 | 5 (4/1) | 6 | 1 | 0 | 0 | 100.0% (1/1) | 100.0% (1/1) | 100.0% (2/2) | 0 | 3/4 | 12 | 2.194 | 0.0368 | 0.0662 | 0 | 0 | 0 |
| `eligible_deterministic_baseline` | 1 | 7 | 0 | 5 (5/0) | 0 | 0 | 0 | 0 | 12.5% (1/8) | 100.0% (1/1) | 22.2% (2/9) | 7 | 4/4 | 13 | 0.033 | 0.0015 | 0.0079 | 0 | 0 | 0 |
| `naive_http200_prose_baseline` | 1 | 10 | 0 | 2 (2/0) | 0 | 0 | 0 | 0 | 9.1% (1/11) | 100.0% (1/1) | 16.7% (2/12) | 7 | 4/4 | 13 | 0.026 | 0.0012 | 0.0066 | 0 | 0 | 0 |

## Methodology & Limitations

- Constructed synthetic fixture benchmark unless label_origin=='evaluator_private' on live lab runs.
- Conventional/naive baselines are local synthetic reference heuristics and do not represent all commercial DAST tools.
- Zero-denominator ratios remain null ('N/A') rather than 0.0 or 1.0.
