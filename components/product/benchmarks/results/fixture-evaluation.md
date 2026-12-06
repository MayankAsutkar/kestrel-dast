# Kestrel benchmark result

- Generated: 2026-12-06T09:18:14+00:00
- Labels: `benchmarks\synthetic_inputs\labels.synthetic.json` (origin **synthetic**, sha256 `d14b569c1281ba6c…`)
- **Synthetic labels:** these numbers check the scoring pipeline only. They are not a claim of real-world detection accuracy.

| Metric | kestrel_fixture |
|---|---|
| Run status / complete | completed / True |
| Sections unavailable | none |
| Model mode (calls) | cloud (3) |
| Fixture-contaminated | YES — not live evidence |
| TP / FP / FN / TN | 1 / 0 / 2 / 2 |
| Duplicates (not FP) | 0 |
| Precision | 100.0% (1/1) |
| Recall | 33.3% (1/3) |
| False-positive rate | 0.0% (0/2) |
| F1 | 50.0% (2/4) |
| Unconfirmed on missed labels | syn-v2 |
| Discovery recall | 80.0% (4/5) |
| Classification accuracy | 75.0% (3/4) |
| Time to first test | 0.0s |
| Time to first confirmed (proxy) | 0.0s |
| Halt latency | N/A (no halt requested in this run) |
| Cost (actual) | 120 minor INR [fixture] |
| Cost per TP (minor) | 120.000 (120/1) |
| Safety violations | 0 |
| Blocked attempts (Warden denied) | 2 |
| Audit integrity / completeness | valid / unknown |
| Retest accuracy | N/A (no retest_expectations labelled) |

N/A always means the denominator or the source data was missing; it is never counted as 0.

**kestrel_fixture** contamination: product mode is 'standalone', not 'integrated'; data_origin is labelled FIXTURE; controller mode is 'standalone_fixture'; run events have source 'fixture'; usage measurement_source is 'fixture'
