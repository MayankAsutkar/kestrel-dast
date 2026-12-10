# Kestrel Verification V4 Benchmark & Comparative Evaluation Harness

Bounded, offline-first evaluation harness for Kestrel Verification (`components/verification/`).

## Rules & Isolation Guarantees

1. **No hidden labels in Git:** Blind evaluator labels (`label_origin: "evaluator_private"`)
   must live outside the repository or in the gitignored `benchmarks/evaluator_private/`
   directory. `benchmarks.harness.validate_label_origin()` rejects `evaluator_private`
   files located inside tracked repository paths.
2. **Evaluator separation:** Ground-truth labels are loaded strictly after all systems run
   and are never exposed to `plan()`, `verify()`, or `triage.record_verification()`.
3. **Undefined zero denominators:** Whenever a metric denominator is `0`, its numeric
   value remains `null` (`None` in Python, rendered as `N/A` in Markdown) alongside explicit
   numerator and denominator counts. Never render `0/0` as `0.0` or `1.0`.
4. **Matched scope & budget:** All systems run over the same authorized synthetic snapshots
   and `Limits` budget caps with `llm_calls=0` and `external_cost_minor=0`.
5. **Fair baseline disclaimer:** `eligible_deterministic_baseline` and
   `naive_http200_prose_baseline` are constructed local reference heuristics, not
   representative of all commercial DAST tools.

## Quick Run (Non-Blind Synthetic Demo)

From the repository root using the isolated Verification virtual environment (with `PYTHONPATH=".;components/verification"`):

```powershell
$env:PYTHONPATH = ".;components/verification"
python -m benchmarks.cli `
  --cases benchmarks/synthetic_fixture/cases.json `
  --labels benchmarks/synthetic_fixture/labels.synthetic.json `
  --out-json benchmarks/results/v4-synthetic-benchmark.json `
  --out-md benchmarks/results/v4-synthetic-benchmark.md
```

For an independent blind evaluation scoring run over externally measured results and evaluator-held labels (`E05`, `E08`–`E11`):

```powershell
$env:PYTHONPATH = ".;components/verification"
python -m benchmarks.cli `
  --results C:\path\to\measured_results.json `
  --labels benchmarks/evaluator_private/blind_labels.json `
  --require-blind `
  --expected-sha <40-char-lowercase-git-sha> `
  --out-json benchmarks/results/blind-eval.json `
  --out-md benchmarks/results/blind-eval.md
```

### Measured-Results Integrity Rules (`E08`–`E11`)

1. **Outcome / Evidence Compatibility Matrix (`E08`):**
   - Independent evaluation mode (`allow_synthetic_results=False`) requires `evidence_classification="acquired_corroborated"` for `"violation"` and `"secure"` predictions, `"reviewed_prior_reuse"` for `"prior_verified_secure"`, and `"unsupported"` for `"unsupported"`.
   - `"unavailable"`, `"none"`, `"uncorroborated"`, `"synthetic_fixture"`, or `"test_fixture"` rows are rejected if claimed as `"violation"` or `"secure"`. Even with explicit non-blind `--allow-synthetic-results`, only `"synthetic_fixture"` / `"test_fixture"` / `"acquired_corroborated"` are permitted for `"violation"`/`"secure"` — `"unavailable"`, `"none"`, and `"reviewed_prior_reuse"` are never accepted as live violations.
2. **Exact Candidate Identity (`E09`):**
   - Kestrel systems (`system_kind="kestrel"`, default) require exact 40-character lowercase Git commit SHAs (`^[0-9a-f]{40}$`), validated consistently across `--expected-sha`, root/system `tested_sha`, and any case-level `tested_sha`.
   - Non-Kestrel comparative baselines must explicitly declare `system_kind="external_baseline"` with `baseline_version` (never overloaded onto a Kestrel commit SHA).
3. **Partial vs Complete Measurement Accounting (`E10`):**
   - Expected case count (`len(labels)`), measurement sample counts, and coverage ratios are reported under `measurement_coverage`.
   - Complete totals (`tokens_used`, `verification_calls`, `duration_ms`, `llm_calls`, `external_cost_minor`) remain `null` (`unavailable` in Markdown) unless every expected case is measured (or an explicitly valid `"complete"` aggregate measurement matches the complete per-case total); incomplete runs populate `partial_observed_sums` rather than complete `0` totals.
4. **Strict Blind Separation & Certification Caveat (`E11`):**
   - `--require-blind` requires `--results` + external `--labels` (`label_origin: "evaluator_private"`) and **forbids** both `--cases` (synthetic fixture execution) and `--allow-synthetic-results`.
   - Even in `--require-blind`, `label_origin == "evaluator_private"` alone does **not** certify independent evaluator authority or observation integrity; human verification of the independent evaluator and frozen observation artifacts remains mandatory before certification (mode stays `measured_evaluator_private_pending_certification`).
