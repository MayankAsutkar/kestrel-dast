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

For an independent blind evaluation scoring run over externally measured results and evaluator-held labels (`E05`):

```powershell
$env:PYTHONPATH = ".;components/verification"
python -m benchmarks.cli `
  --results C:\path\to\measured_results.json `
  --labels benchmarks/evaluator_private/blind_labels.json `
  --require-blind `
  --out-json benchmarks/results/blind-eval.json `
  --out-md benchmarks/results/blind-eval.md
```

For an independent blind synthetic case simulation run with private labels:

```powershell
$env:PYTHONPATH = ".;components/verification"
python -m benchmarks.cli `
  --cases C:\path\to\blind_cases.json `
  --labels benchmarks/evaluator_private/blind_labels.json `
  --require-blind `
  --out-json benchmarks/results/blind-eval.json `
  --out-md benchmarks/results/blind-eval.md
```
