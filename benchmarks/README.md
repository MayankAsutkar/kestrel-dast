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

## V5 live-lab randomized challenge (developer-run)

`benchmarks.challenge_v5` is an offline selector and scorer for the existing approved 28-case live-lab trial. It never switches target revisions, deploys, scans, or calls a service. The source session must contain `heldout.labels.json`, `heldout.observations.json`, and `heldout.summary.json` from the prior four-configuration trial. Selection creates an ignored host-only private catalog, a private case plan, and a separate private answer file. Only `.live-lab-local/challenges/public/` is mounted read-only into Product. The historical 28-case score remains a separate developer-held-out result; a selected challenge stays pending until new completed runs are imported.

From the repository root in PowerShell, substitute the session directory containing those three historical files:

```powershell
python -m benchmarks.challenge_v5 prepare --source-session .live-lab-local/docker/sessions/<historical-session-id>
python -m benchmarks.challenge_v5 select --auto-seed --configurations 2
# Or repeat a user-chosen selection exactly:
python -m benchmarks.challenge_v5 select --seed jury-2026-12-15 --configurations 2
```

The selection prints its opaque `challenge_id` and seed. Two configurations select 14 of the approved 28 cases and guarantee both expected classes. The selected configuration ordinals and synthetic fault names are in `.live-lab-local/challenges/private/<challenge-id>/selection.private.json`; the answers are in a different file and must stay evaluator-private. An operator uses the existing documented laboratory workflow to run each selected configuration, then binds each completed run ID to its ordinal. Scoring rejects historical source revisions and does not publish a score before prediction import.

```powershell
python -m benchmarks.challenge_v5 bind --challenge-id <challenge-id> --ordinal 1 --run-id <new-completed-run-id-1>
python -m benchmarks.challenge_v5 bind --challenge-id <challenge-id> --ordinal 2 --run-id <new-completed-run-id-2>
```

Save the authenticated Controller `GET /runs` JSON array locally, including each bound completed run's `detail` with verification, Warden receipts, and metrics. This read-only export command keeps the operator token out of the saved result file:

```powershell
python -c "import json,httpx; from pathlib import Path; from integration.live_lab.docker_cli import SESSION_ROOT,active_session; token=json.loads((SESSION_ROOT/active_session()/'operator.json').read_text())['operator']; response=httpx.get('http://127.0.0.1:8112/runs',headers={'Authorization':f'Bearer {token}'},trust_env=False); response.raise_for_status(); Path('.live-lab-local/challenges/private/controller-runs.json').write_text(json.dumps(response.json()),encoding='utf-8')"
python -m benchmarks.challenge_v5 record --challenge-id <challenge-id> --runs .live-lab-local/challenges/private/controller-runs.json
python -m benchmarks.challenge_v5 finalize --challenge-id <challenge-id>
```

`record` freezes the actual imported outcomes before `finalize` reads the separate answer file. The public manifest is `.live-lab-local/challenges/public/public.json`; Product serves its validated projection at `/api/challenge`. It contains opaque case IDs, recorded outcomes, run references, measured run/finding latency where present, and aggregate TP/FP/TN/FN, precision, recall, and F1. Missing, unsupported, and inconclusive counts remain explicit; precision, recall, and F1 remain unavailable until every selected case has a binary outcome. The local export and ordinal-to-run binding are operator assertions; the evaluator validates completed Controller records and receipts but cannot independently prove which synthetic faults were active at run time. This is a developer-run known-application challenge, not independent blind certification.
