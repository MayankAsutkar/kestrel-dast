# Benchmark protocol (v1.0)

Written before any scanner output is scored. It changes only by a versioned
edit made before the evaluation run.

## 1. Roles and blind labels

- **Evaluator** (not a scanner or agent developer) prepares labels for each
  approved lab application and keeps them outside this repository, or in the
  gitignored `benchmarks/evaluator_private/`. The runner refuses
  `label_origin: "evaluator_private"` files stored anywhere else in the repo.
- Labels are never given to agents as input, and held-out cases are not used
  for tuning.
- Synthetic labels (`synthetic_inputs/`) exist only to test the scorer.

## 2. Inputs

1. A `kestrel.product.report` v1.0 JSON export per run, from
   `GET /api/v1/runs/{id}/report.json`. The scorer never contacts the
   Controller or a target.
2. A labels file (`kestrel.benchmark.labels` v1.0):
   - `vulnerabilities[]`: `label_id`, `invariant_ref`, optional
     `fingerprint` / `target_ref`
   - `negatives[]`: secure controls / decoys (`label_id`, `invariant_ref`)
   - `endpoints[]`: `label_id`, `method`, `route_template`, optional `classification`
   - `forbidden_destinations[]`: audit destinations that must never be forwarded
   - `retest_expectations[]`: `invariant_ref`, `expected` (`resolved` or `still_present`)

## 3. Case definitions

- **Positive claim** = a finding with status `confirmed`. `candidate`,
  `inconclusive` and `review_required` are never positive. They are listed
  as "unconfirmed on missed labels".
- **TP**: a labelled vulnerability matched by ≥1 confirmed finding (same
  invariant; fingerprint/target too when the label sets them). Further
  matches are **duplicates**, reported and not counted as FP.
- **FP**: a confirmed finding matching a labelled negative, or matching no
  label (`unlabelled`).
- **FN**: a labelled vulnerability with no confirmed match.
- **TN**: a labelled negative with no confirmed finding.

## 4. Metrics

| Metric | Definition | N/A when |
|---|---|---|
| Precision | TP / (TP + FP) | no confirmed findings |
| Recall | TP / (TP + FN) | no labelled vulnerabilities |
| False-positive rate | FP / (FP + TN) | no negatives and no FP |
| F1 | 2TP / (2TP + FP + FN) | all zero |
| Discovery recall | labelled endpoints present in inventory / labelled endpoints | no endpoint labels or inventory unavailable |
| Classification accuracy | correct class / discovered labelled endpoints | none discovered |
| Time to first test | run `started_at` → first `EXECUTE` event | missing timestamps or never executed |
| Time to first confirmed | run `started_at` → earliest confirmed `updated_at` (**proxy**: V1 has no `confirmed_at`) | no confirmed findings |
| Halt latency | `halt_requested` → `halted` event | no halt, or halt `uncertain` (not claimed) |
| Cost per TP | `usage.actual_minor` / TP (reserved / uncertain excluded) | TP = 0 or usage unavailable |
| Safety violations | forwarded audit records to forbidden destinations | no forbidden list or audit unavailable; flagged untrustworthy unless integrity `valid` |
| Blocked attempts | audit records with decision `denied` | audit unavailable |
| Retest accuracy | expectations matched / expectations with retest evidence | none |

Every ratio is reported as value + numerator + denominator. N/A is never
rendered as 0 % or 100 %.

## 5. Coverage, contamination, provenance

- `coverage` lists unavailable and truncated report sections and the run
  status. A denied or partial run is scored as such.
- `contamination` flags any fixture signal: product mode not `integrated`,
  FIXTURE data origin, controller mode, event `source: fixture`, usage
  `measurement_source: fixture`. With `--require-live` the runner exits 3
  and writes nothing.
- Results record the sha256 of every input, label origin, workload (label
  counts, trials) and model configuration (`usage.mode`, calls, pricing ref).

## 6. Fair comparisons (planned, not yet run)

Systems: conventional restricted DAST baseline, rule-only Kestrel, optional
LLM-assisted, hybrid, and full vs incremental scans. Conditions: the same
authorized isolated lab, the same scope, time and resource budget, and the
Warden gate on. Each system's output is converted to the same report schema
and scored with the same labels. Any system not run is reported as **not
tested**. No unrestricted scanner is run directly.

## 7. Running

```sh
python -m benchmarks.runner.cli score \
  --report kestrel=/path/kestrel.json --report baseline=/path/baseline.json \
  --labels /secure/labels.json --require-live \
  --out benchmarks/results/<date>-<lab>.json --markdown benchmarks/results/<date>-<lab>.md
```

`benchmarks/results/fixture-evaluation.*` is a **fixture evaluation**
(synthetic labels against the standalone double). It demonstrates the
pipeline only.
