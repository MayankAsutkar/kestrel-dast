# Kestrel Verification V4 Benchmark & Comparative Evaluation Harness

**Profile boundary.** The archived seven-rule evaluation and challenge have labels and a receipt budget for the fixed suite only. The integration candidate can contain linked results from PR #31. Those sessions cannot enter this historical scoring profile. A projected scope mismatch survives replay. Retain the original complete records for review.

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

## V5 offline replay

Use `python -m benchmarks.evaluation_v5 <session-folder>` to check one saved synthetic lab trial. The working copy must contain the same session ID, clean source SHA, image digest, current evaluation ID and frozen archive. Refer to the [acceptance guide](../docs/finals/ACCEPTANCE.md) for the exact files and prerequisites. The command only reads local artifacts. It exits with an error if it cannot reconcile the current trial. Each trial captures four exact Controller run IDs and their final records immediately. Other revisions in the same session cannot supply missing measurements.

## V5 one-command judge rehearsal

`benchmarks.judge_challenge` runs one challenge against the already-running local Docker lab without changing the Product website. Ask a judge for a seed after freezing the implementation, then run from the repository root:

```powershell
py -3.14 -m benchmarks.judge_challenge --seed judge-choice-42
```

The script selects one of 99 combinations of three to seven of the seven supported fault categories. It keeps the selection and answer key in an ignored, host-only session folder. It prints a commitment before injecting the faults into the synthetic target, sends KESTREL only the deployment revision, waits for a completed scan, and saves the full prediction before revealing the answer. At the prompt, show the Test Plan, Inventory, Findings, and evidence in `http://127.0.0.1:8116/#/lab`; then press Enter to reveal the category score and deploy a clean revision for retest. `--no-pause` is available for automated rehearsal. The score and full run records remain in the private session folder printed by the script.

If the presentation is interrupted while a fault revision is active, run `py -3.14 -m benchmarks.judge_challenge --reset` to deploy a clean revision and wait for its retest.

This is 99 fault **combinations**, not 99 new vulnerability classes or an external-site scan. KESTREL knows the seven reviewed rules, but receives neither the selected combination nor its labels. The runner fixes the synthetic target; KESTREL verifies the fix using fresh evidence. This does not demonstrate that an underlying model was not pretrained. Selection uses the judge's seed plus a fresh nonce; the private answer records both for reproducibility.

The default command requires a clean committed checkout, matching clean lab provenance, and all eight running containers using the recorded image. Commit the reviewed changes and rebuild/start the lab from that commit before claiming a frozen demonstration. For development only, add `--rehearsal`; results explicitly identify the host and running-lab provenance and are not frozen evidence. Neither mode permits an unexpected container image. The runner checks provenance again before revealing the answer, binds predictions to completed runs and revisions, and leaves metrics unavailable for inconclusive checks. A successful clean retest requires all seven checks to be secure and all challenge findings resolved.

Run one challenge at a time and wait for its retest before starting another. The host session lock prevents concurrent invocations of this runner, but does not prevent another operator from using V2/V3 or other lab commands: do not run those during a challenge. If a process is forcibly killed, verify it has stopped before removing its stale `judge-challenge.lock` from the active ignored session directory, then run `--reset`. Never delete a lock belonging to a running process. Private results are written exclusively, not overwritten.

## V5 judge-seeded lab challenge

This offline selector uses four historical configurations on a known synthetic application. Developers control the labels. The optional seed changes the selection and does not establish independent review. Keep the private catalog, answer file and case plan local. Product reads only the public projection. The score remains pending until fresh bound observations are received and finalized.

Legacy catalog import accepts three historical files containing labels, observations and their summary. A current trial also requires the frozen archive and provenance above. The historical score never becomes a fresh challenge result.

From the repository root in PowerShell, substitute the session directory containing the relevant historical evidence:

```powershell
python -m benchmarks.challenge_v5 prepare --source-session .live-lab-local/docker/sessions/<historical-session-id>
python -m benchmarks.challenge_v5 select --auto-seed --configurations 2
# Or repeat a user-chosen selection exactly:
python -m benchmarks.challenge_v5 select --seed jury-2026-12-15 --configurations 2
```

The selection prints its opaque `challenge_id` and seed. Two configurations select 14 of the approved 28 cases and guarantee both expected classes. The selected configuration ordinals and synthetic fault names are in `.live-lab-local/challenges/private/<challenge-id>/selection.private.json`; the answers are in a different file and must stay evaluator-private. Scoring rejects historical source run IDs and does not publish a score before prediction import. `lab-bench-*` revision numbers are session-local and can repeat in a fresh lab.

For a local operator rehearsal on an already started lab, the reviewed synthetic fixture sequence can be run end-to-end with `python -m benchmarks.challenge_run_v5 --challenge-id <challenge-id>`. It applies only the selected private fault configurations, waits for each completed Controller run, saves a private run export, records predictions, and then finalizes the scorecard. Use `--no-finalize` to leave scoring pending after predictions freeze. The script does not make this an independent blind evaluation; the operator still controls the fixture and run association. Do not use the V2/V3 shortcuts for a challenge.

### Manual operator handoff for an existing selection

Use the already running, authorized Docker laboratory; do not call `start` again or reselect the challenge. From the repository root, check `.\integration\live_lab\docker-demo.ps1 status` and inspect only the private **selection** plan on the host:

```powershell
$challengeId = '<challenge-id>'
$plan = Get-Content ".live-lab-local/challenges/private/$challengeId/selection.private.json" | ConvertFrom-Json
$plan.configurations | Select-Object ordinal, configuration_id, faults
```

For each configuration in ordinal order, the authorized operator manually applies **that configuration's listed `faults`** to the existing synthetic target through the approved benchmark fixture path shown in `benchmarks/live_v5_eval.py` (`PATCH` and its target-container call). Retain the fixture response's new `lab-bench-*` revision and the ordinal/configuration ID. Submit that exact revision as an authenticated deployment event to the existing Controller, with `target_ref` fixed to `tgt-synthetic-lab`, using the same operator procedure shown in `live_v5_eval.py` and `integration/live_lab/docker_cli.py`. Retain the returned `run_id`. Wait for the Controller record to report `completed` **before** applying the next configuration. Its `detail` must include matching `run_id` and revision, target reference, verification outcomes, Warden receipts, and metrics. Do not treat `lab-rev-*` V1/V2/V3 runs or historical source run IDs as challenge runs. The V2/V3 shortcuts and a complete invocation of `live_v5_eval.py` do not run this selected challenge: the latter chooses its own four configurations.

Keep a private two-row operator note: `ordinal`, `configuration_id`, fixture revision, Controller `run_id`, and completion status. This is the association evidence: the evaluator checks the saved Controller record against each bound run ID and rejects historical run IDs, but it cannot independently prove which fixture faults were active when the run started. If either run is absent or incomplete, leave the challenge in its pending state; do not bind a substitute or report a score.

Once both new runs are complete, save the Controller export below. It must be the **JSON array returned by `GET /runs`**, including each run's full `detail`, not a screenshot or a summarized UI view. Keep this ignored file on the host and do not copy `operator.json`, the selection plan, or `answers.private.json` into Product. This read-only export command keeps the operator token out of the saved result file:

```powershell
python -c "import json,httpx; from pathlib import Path; from integration.live_lab.docker_cli import SESSION_ROOT,active_session; token=json.loads((SESSION_ROOT/active_session()/'operator.json').read_text())['operator']; response=httpx.get('http://127.0.0.1:8112/runs',headers={'Authorization':f'Bearer {token}'},trust_env=False); response.raise_for_status(); Path('.live-lab-local/challenges/private/controller-runs.json').write_text(json.dumps(response.json()),encoding='utf-8')"
```

Compare the two rows in the operator note with the exported run IDs and revisions. Only then bind the genuine completed runs, record their outcomes, and finalize:

```powershell
python -m benchmarks.challenge_v5 bind --challenge-id <challenge-id> --ordinal 1 --run-id <new-completed-run-id-1>
python -m benchmarks.challenge_v5 bind --challenge-id <challenge-id> --ordinal 2 --run-id <new-completed-run-id-2>
python -m benchmarks.challenge_v5 record --challenge-id <challenge-id> --runs .live-lab-local/challenges/private/controller-runs.json
python -m benchmarks.challenge_v5 finalize --challenge-id <challenge-id>
```

Run `bind` only for the two genuinely completed IDs in the operator note. `record` freezes the observed outcomes from the saved Controller export; `finalize` then reads the separate private answer file. Finally, open `http://127.0.0.1:8116/#/challenge` in a fresh signed-in browser session and compare its challenge ID, two run references, 14 outcomes, measurements, and aggregate scorecard with `.live-lab-local/challenges/public/public.json`. If either result is missing, stop before `finalize` and leave the scorecard pending.

`record` freezes the actual imported outcomes before `finalize` reads the separate answer file. The public manifest is `.live-lab-local/challenges/public/public.json`; Product serves its validated projection at `/api/challenge`. It contains opaque case IDs, recorded outcomes, run references, measured run/finding latency where present, and aggregate TP/FP/TN/FN, precision, recall, and F1. Missing, unsupported, and inconclusive counts remain explicit; precision, recall, and F1 remain unavailable until every selected case has a binary outcome. The local export and ordinal-to-run binding are operator assertions; the evaluator validates completed Controller records and receipts but cannot independently prove which synthetic faults were active at run time. This is a developer-run known-application challenge, not independent blind certification.
