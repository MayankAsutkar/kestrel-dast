# Kestrel — Yasharth engineering closeout & completion report

**Status: RELEASE_BLOCKED** | **Branch:** `completion/yasharth-engineering` | **Base:** `origin/integration/mayank-completion` (`50c5782f36fec9e43c2977143e16a51d75362f45`)

Technical engineering delegation covers application source code, dependency locks, contracts, CI workflows, unit/integration tests, Product backend/UI, benchmark scoring, and technical reporting across all five components. It does **not** grant independent safety review authority, self-certification, target dispatch activation, or release approval. `controller.compatibility.INTEGRATION_BLOCKERS`, integrated approval gating, and live execution (`live_execution_enabled=False`) remain fail-closed.

**Prem** owns final release decisions (`RELEASE_ACCEPTED` vs `RELEASE_BLOCKED`) and confirmation of authorized signers, the **Independent Safety Reviewer**, and the **Independent Evaluator**. **Mayank** owns deployment evidence, operational `D07`, private credential custody, Docker runtime validation, and final release integration.

---

## 1. Delivered commits (`completion/yasharth-engineering` above `50c5782`)

| Commit | Scope | Exact files changed | Summary |
|---|---|---|---|
| `7abe631dd598806d4e70aab1c86ab74b4467a0f5` | `Y4` CI triggers & matrix | `.github/workflows/core-integration.yml`, `components/verification/verification/api.py`, `components/warden/warden/api.py` | Enabled push triggers on completion/integration branches + `workflow_dispatch`; added isolated component jobs (`product-backend-and-ui`, `verification-and-benchmarks`, `warden-suite`, `discovery-suite`) alongside `local-gates`. |
| `6697098819a794c91e6fded12b7b0d3fd0b82e46` | `Y4` Action SHA fix | `.github/workflows/core-integration.yml` | Pinned verified `actions/setup-python@ece7cb06...` (`v6`) & `actions/setup-node@49933ea5...` (`v4`); green remote Actions run `48086366213`. |
| `34c19053cb2e743672d5851f487bc7521618818c` | `Y1` Acquisition boundary & Verification lifecycle | `components/warden/warden/candidate_ownership.py`, `components/verification/verification/review_v11.py`, `contracts/candidate_runtime.py`, `components/verification/tests/test_review_v11.py`, `integration/tests/test_y1_trusted_acquisition.py` | Closed non-dispatching acquisition boundary (`produce_reviewed_acquisition`), fail-closed `live_execution_enabled=True` & `test_fixture` rejection, Warden `PolicyDecision` attestation check, two-source separation, UTC bounds, secret hygiene, `CandidateVerificationStore`, proof explanations, `synthetic_kbis`, bounded redaction, `verified_live_finding=False`. |
| `9c564d5c7c11c54933ff17bc7c7487c763b1ee55` | `Y2` / `Y3` Controller & Product lifecycle | `components/controller/controller/review_v11.py`, `contracts/candidate_runtime.py`, `components/product/server/schemas.py`, `components/product/server/app.py`, `components/product/ui/js/logic.js`, `components/product/ui/js/pages.js`, `components/verification/verification/review_v11.py`, `components/product/tests/contract/test_product_api.py`, `components/product/tests/ui/logic.test.mjs`, `integration/tests/test_y2_y3_candidate_lifecycle.py` | Persisted & transported candidate verification via `CandidateController` (`project()` keeps `{"status": "unavailable"}` when absent), wired `verification_service` refresh, added strict Product `CandidateEvidence` (`verified_live_finding: Literal[False]`) + `Sanitizer.deep`, DOM `renderCandidateEvidence`, and D03 reviewer-relay negative tests. |
| `b415a4e8888057020e8ff6d0cb3d47e26f41ddf5` | `Y5` Benchmark latency/accounting | `benchmarks/metrics.py`, `benchmarks/harness.py`, `benchmarks/tests/test_harness.py`, `benchmarks/README.md`, `benchmarks/results/v4-synthetic-benchmark.*` | Added `latency_p50_ms`, `latency_p95_ms`, `tokens_used`, and `timeouts_or_missing`. |
| `2b698e01cae5268998bc68837c9b06dd417e09ea` | `Y6` Initial candidate handoff (`CI 48098243016`) | `docs/integration/*`, `README.md` | First candidate release checkpoint; **all 5 remote CI jobs passed ([`48098243016`](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/48098243016))**. |
| `4b1be8fe8e442f4f0190cc9d2ed8e5a7f6f97bb3` | Closeout D01–D07 audit (`2b698e0`) | `docs/integration/DECISIONS.md` | Published reviewed D01–D07 register (open entries, role/scope matrix, signer confirmation needed, `cda37869...` marked not independently verified). |
| `58817c5646f3d42068c74cc807b047cb8f62ee66` | **P0 closeout fixes (`E01`, `E02`, `E03`)** | `components/verification/verification/review_v11.py`, `components/verification/tests/test_review_v11.py`, `components/warden/warden/candidate_ownership.py`, `components/controller/controller/review_v11.py`, `contracts/candidate_runtime.py`, `components/product/server/schemas.py`, `integration/tests/test_y1_trusted_acquisition.py`, `integration/tests/test_y2_y3_candidate_lifecycle.py` | **Fixes `E01`, `E02`, `E03`** (full 8-field `acquisition_meta` context/digest binding, monotonic `revision_index` ordering in `CandidateVerificationStore` / `candidate_revision_order` without lexicographic revision comparison + concurrent serialization, strict Controller scope/provenance/revision/inventory verification + optional provenance digests in Product `CandidateProvenance`). |
| `8eb02067aa34828342434aa570316fb214d7c1d6` | **P1 closeout fixes (`E04`, `E05`, `E06`, `E07`)** | `benchmarks/metrics.py`, `benchmarks/harness.py`, `benchmarks/cli.py`, `benchmarks/synthetic_fixture/cases.json`, `benchmarks/tests/test_harness.py`, `benchmarks/README.md`, `benchmarks/results/v4-synthetic-benchmark.*` | **Fixes `E04`, `E05`, `E06`, `E07`** (validates prior-verified evidence on skipped resources or classifies `not_assessed`; adds `--results` offline measured evaluation path; count-based `F1 = 2TP/(2TP+FP+FN)`; strict prediction enum rejection + `None`/`unavailable` for unmeasured counters). |
| `b4da3143538ae24c1ce5a8353d9eeb49aa73b2c7` | Final closeout docs & scoring protocol (`CI 48614438574`) | `docs/integration/DECISIONS.md`, `docs/integration/COMPETITION_PREP.md`, `docs/integration/YASHARTH_COMPLETION.md`, `docs/integration/RELEASE_ACCEPTANCE.md`, `docs/integration/FINAL_V4_CHECKPOINT.md` | Finalized closeout records, scoring protocol for Prem/Evaluator review, `E01`–`E07` defect matrix, Issue `#5`–`#8` evidence, and Mayank runtime refresh requirements (`all 5 jobs green` in [`48614438574`](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/48614438574)). |
| *Head commit (this update)* | **Measured-scorer corrections (`E08`, `E09`, `E10`, `E11`)** | `benchmarks/harness.py`, `benchmarks/cli.py`, `benchmarks/tests/test_harness.py`, `benchmarks/README.md`, `benchmarks/results/v4-synthetic-benchmark.*`, `docs/integration/COMPETITION_PREP.md`, `docs/integration/YASHARTH_COMPLETION.md` | **Fixes `E08`–`E11`** strictly inside `benchmarks/` + minimal eval docs (zero changes to `components/`, `contracts/`, `integration/`, `.github/`, or `compose*.yaml`). |

---

## 2. Confirmed Review Defects (`E01`–`E07`) — Reproduction, Fixes & Tests

| ID | Priority | Affected Decisions / Req | Failing Behavior Reproduced (`2b698e0`) | Implemented Fix & Commit | Regression Evidence |
|---|---|---|---|---|---|
| **`E01`** | `P0` | `D02`, `D03`, `D05` | `_verify_acquisition_envelope` only checked `producer`, `source`, `authorization_digest`, and HMAC signature; validly signed `acquisition_meta` with mismatched `schema_version`, `context_digest`, `operation_id`, `policy_digest`, or `limits_digest` returned `"eligible_for_review"`. `VerificationBackend` also passed `expected` unverified. | `58817c5`: Require exact 8-field `acquisition_meta` and verify every digest/`operation_id`/`schema_version` against trusted `expected` context; `VerificationBackend` binds `ReviewedRunContext` + attested `decision` into `trusted_expected`; `produce_reviewed_acquisition` validates optional context fields in `binding`; `CandidateProvenance` accepts optional context digests. | `test_e01_acquisition_metadata_binding_rejects_mismatched_and_missing_context` (`verification/tests/test_review_v11.py`), `test_y1_trusted_acquisition.py`. |
| **`E02`** | `P0` | `D04`, `D05` | `CandidateVerificationStore.record_assessment` used unconditional `ON CONFLICT(finding_id) DO UPDATE`, letting a late/out-of-order `revision_index=1` assessment overwrite `candidate_finding_heads` (`revision_index=2`), and had no `(target_ref, revision, revision_index)` bijection check. | `58817c5`: Added `candidate_revision_order` bijection table (monotonic `revision_index`, never lexicographic on opaque `revision` strings), kept historical `candidate_assessments` rows immutable, updated `candidate_finding_heads` ONLY when `revision_index > head_idx`, rejected conflicting same-index heads & cross-target overwrites, checked stored head in `evaluate_candidate_verification` retests, preserved uncertainty (`inconclusive`), added `get_finding_head` / `list_assessments`. | `test_e02_candidate_verification_store_preserves_monotonic_heads_and_handles_concurrency` (covers opaque names `rev-z-first` vs `rev-a-second`, restart, uncertainty preservation, conflicts, threaded concurrency). |
| **`E03`** | `P0` | `D05`, `D06` | `CandidateController.persist_verification` only verified status/source/live flag; a verification payload with wrong `run_id`, wrong `target_ref`, `"unknown"`/stale `revision`, missing `provenance`, or mismatched `policy_digest` was persisted and projected as `available`. | `58817c5`: `_validate_candidate_verification` requires non-empty `provenance` matching `run_id`, `target_ref`, non-`"unknown"` `revision`, `policy_ref`, `policy_revision`, context digests, `finding`/`retest` revisions; `persist_verification` checks inventory revision equality & prevents conflicting overwrites; `ControllerBackend.refresh` & `.project` enforce `ReviewedRunContext`. | `test_y2_y3_candidate_lifecycle.py` (negative scope/provenance/revision/digest suite keeping `unavailable` when rejected). |
| **`E04`** | `P1` | `Y5` Benchmark | `run_suite` (`kestrel_change_aware`) unconditionally marked skipped unplanned resources (`binding is None`) as `"secure"` (`tn = 4`, `fn = 1` when latent violation forced), hiding unassessed cases as TN. | `8eb0206`: `kestrel_change_aware` classifies skipped resources as `"prior_verified_secure"` ONLY with explicit unexpired valid corroborated `prior_verified_outcomes` matching `previous_snapshot_ref` + `POLICY`; otherwise emits `"not_assessed"`. Missing evidence emits `"missing"`. Separate `assessed_secure` vs `prior_verified_reused_as_secure` counters. | `test_e04_skipped_resources_without_valid_prior_evidence_stay_not_assessed` (`benchmarks/tests/test_harness.py`). |
| **`E05`** | `P1` | `Y5`, Blind Eval | Only fixture workload generation (`--cases`) existed cleanly in CLI; private labels alone on generated fixture runs cannot score independent deployed runs. | `8eb0206`: Added `score_measured_results` / `score_measured_files` & CLI `--results ... --labels ... [--require-blind] [--allow-synthetic-results]` ingesting external `case_id`, `observed_result`, `evidence_classification`, `tested_sha`, `latency_ms`, optional requests/tokens/cost/safety counters, missing cases & timeouts cleanly separated from fixtures. | `test_e05_independent_measured_results_scoring_and_validation` (`benchmarks/tests/test_harness.py`). |
| **`E06`** | `P1` | `Y5` Metrics | When `TP=0` and `FP+FN > 0` (`precision == 0` / `recall == 0`), `score_outcomes` returned `f1["value"] = None` despite nonzero denominator (`2*TP+FP+FN = 3`). | `8eb0206`: Count-based `F1 = 2*TP / (2*TP + FP + missed_positives_total)` returns `0.0` whenever `TP == 0` and denominator `> 0`; returns `None` (`N/A`) only when denominator `== 0`. | `test_e06_and_e07_f1_zero_denominator_invalid_predictions_and_unavailable_metrics`. |
| **`E07`** | `P1` | `Y5` Metrics | Unknown prediction strings (`"bogus_status"`) fell through `else: tn += 1`, and unmeasured `llm_calls`, `external_cost_minor`, `tokens_used`, `safety_counters` defaulted silently to `0`. | `8eb0206`: Strict `VALID_TRUTHS` & `VALID_PREDICTIONS` validation (`ValueError` on unknown values), missing/timeout rows counted explicitly (`timeouts_or_missing`, `missed_positives_total`), strict numeric/bool/duplicate checks, omitted counters default to `None` (`unavailable` in Markdown, never `0`). | `test_e06_and_e07_f1_zero_denominator_invalid_predictions_and_unavailable_metrics` & `test_e05_...`. |
| **`E08`** | `P1` | `Y5`, Blind Eval | `score_measured_results` accepted `"violation"` rows paired with `"unavailable"`, `"none"`, or `"reviewed_prior_reuse"` `evidence_classification` as `TP`. | Enforced per-outcome compatibility matrix (`acquired_corroborated` required for `"violation"`/`"secure"` unless explicit non-blind `allow_synthetic_results=True`; `"unavailable"`/`"none"`/`"reviewed_prior_reuse"` never allowed for `"violation"`). | `test_e08_evidence_classification_compatibility_matrix` (`40` parameterized cases, `benchmarks/tests/test_harness.py`). |
| **`E09`** | `P1` | `Y5`, Blind Eval | `_SHA_RE` accepted `"not-a-commit"` and ignored case-level `tested_sha` conflicts. | Enforced `^[0-9a-f]{40}$` for Kestrel systems across `expected_candidate_sha`, root/system `tested_sha`, and case `tested_sha` (with CLI `--expected-sha`); isolated non-Kestrel baselines under `system_kind="external_baseline"` + `baseline_version`. | `test_e09_exact_candidate_sha_and_external_baseline_identities`. |
| **`E10`** | `P1` | `Y5`, Blind Eval | Incomplete evaluations summed per-case `tokens_used` / `request_count` into complete `0` totals when any supplied row carried `0`. | Added `measurement_coverage` (`expected_case_count`, `sample_count`, `coverage`) + `partial_observed_sums`; complete totals stay `None` (`unavailable`) unless all expected cases are measured (or explicit `"complete"` aggregates agree). | `test_e10_partial_missing_legitimate_zero_and_unavailable_measurements`. |
| **`E11`** | `P1` | `Y5`, Blind Eval | `--require-blind` could be combined with synthetic `--cases` or `--allow-synthetic-results`, and `label_origin=="evaluator_private"` implied `"independent_measured"`. | CLI & scorer reject `--require-blind` with `--cases` or `--allow-synthetic-results`; `evaluation_mode` stays `"measured_evaluator_private_pending_certification"` with explicit note that `label_origin` alone does not prove independent authority. | `test_e11_strict_blind_mode_rejects_synthetic_and_incompatible_flags`. |

---

## 3. Architecture & V1.1 Non-Dispatching Lifecycle (Post-`58817c5`)

```text
Revision Event + Scoped Principal (D01)
   │
   ▼
Discovery CandidateDiscovery (discovery/review_v11.py)
   ├─► Unknown revision / missing history stays "unknown" (never "complete")
   └─► Emits immutable cross-run snapshots
   │
   ▼
Controller CandidateController + ReviewedRunContext (controller/review_v11.py)
   ├─► Immutable Limits hashes (D02) + Warden signed PolicyDecision attestation (plan_digest, D03)
   ▼
Warden Non-Dispatching Acquisition Boundary (warden/candidate_ownership.py :: produce_reviewed_acquisition)
   ├─► Fails closed if live_execution_enabled=True or source="test_fixture"
   ├─► Validates PolicyDecision attestation + optional context fields + UTC bounds + two keyed captures
   └─► Signs 8-field acquisition_meta + {record, measurement} (receipts stay non-replayable, D04)
   │
   ▼
Verification Standalone Consumer (verification/review_v11.py :: evaluate_candidate_verification)
   ├─► E01: Verifies 8-field acquisition_meta (schema_version, context_digest, operation_id,
   │        policy_digest, limits_digest, authorization_digest) against trusted expected context
   ├─► Rejects http-observation.v1 as proof; validates artifact digest & independent sources (D05)
   └─► E02: CandidateVerificationStore enforces monotonic revision_index + candidate_revision_order
            bijection without lexicographic revision sort; preserves history & uncertainty
   │
   ▼
Controller Verification Scope Gate & Product UI (E03 / D06)
   ├─► ControllerBackend + CandidateController verify provenance (run, target, revision, policy, digests)
   │   and inventory revision match before persisting (unavailable/unsupported preserved truthfully)
   └─► Product CandidateEvidence rejects verified_live_finding=True (502); renders DOM safely
```

---

## 4. Validation Results & Disclosed Environment Limits

### Local Windows Isolated Verification (After `58817c5` & `8eb0206`)

- **Host environment:** Windows (`Python 3.13.15` in isolated per-component `.audit-tmp/*` venvs; `Node v22.18.0`). Remote Linux CI executes pinned `'3.11'` (core, product, warden) and `'3.12'` (verification, discovery) on `ubuntu-latest`.
- **Disclosed local skips / omissions:**
  1. `integration/check.py` Check 6 (`docker compose -f compose.yaml -f compose.candidate.yaml config --quiet`) cannot run locally on this host (no Docker CLI) and runs on remote Ubuntu CI (`local-gates`).
  2. Core suite has `1 skipped` (`test_candidate_acceptance.py` Playwright/local TLS browser prerequisite skip on this host).
  3. Warden suite has `2 skipped` (`test_netns_topology.py` Linux namespace prerequisites skipped on Windows & unprivileged Ubuntu CI runners; previously executed in WSL2 per `components/warden/evidence/safety-report.md`). Tracked `components/warden/evidence/halt-measurements.json` was restored cleanly after Warden tests.
  4. **Mayank WSL runtime artifact (`SHA-256: cda37869e08674ab800238e1ebc14dad970f88b6a9a38a18ada94c07e1218f03`)** referenced in `Kestrel_Yasharth_Release_Handoff.md` is absent from the Git repo and local workspace, so its hash and command report are **not independently verified**. Additionally, the genuine `CandidateEvidence` browser flow was recorded as **skipped** in that handoff.

| Suite (Isolated `.audit-tmp/*` or Node) | Post-Fix Result |
|---|---|
| Verification (`pytest -q -p no:cacheprovider`, `ruff check .`, `ruff format --check .`) | **156 passed**, 1 non-blocking Starlette warning; `42 files` Ruff clean |
| Core & Integration (`pytest -q -p no:cacheprovider components/controller/tests integration/tests`, `ruff`, `contracts/export.py --check`) | **167 passed, 1 skipped** (+ 7 subtests); `62 files` Ruff clean; contract export verified |
| Product Backend & UI (`pytest -q`, `ruff`, `npm test`) | **128 Python passed**, **22 Node UI passed**; `40 files` Ruff clean |
| Warden (`pytest -q`, `ruff`, `halt-measurements.json` restored) | **95 passed, 2 skipped** (`test_netns_topology.py`); `54 files` Ruff clean |
| Discovery (`pytest -q`, `ruff`) | **11 passed**; Ruff clean (re-verified pre-push cleanly) |
| Benchmarks (`PYTHONPATH=".;components/verification" pytest -q -p no:cacheprovider benchmarks/tests`, `ruff`, `benchmarks.cli`) | **50 passed**; `9 files` Ruff clean; regenerated 13-case synthetic report |

### Non-Blind 13-Case Synthetic Fixture Benchmark (`benchmarks/results/v4-synthetic-benchmark.md`)

`label_origin: "synthetic_demo"` (`evaluation_mode: "synthetic_fixture"`), **not** an independent blind evaluation (`0` LLM calls, `0` external cost):

| System | TP | FP | FN | TN (Assessed/Prior) | Inc. Correct | Unsupp. Correct | Not Assessed | Missing/Timeout | Precision | Recall | F1 | Plans | Calls | Time (ms) | p50 (ms) | p95 (ms) |
|---|---:|---:|---:|---|---:|---:|---:|---:|---|---|---|---:|---:|---:|---:|---:|
| `kestrel_rule_only_full` | 1 | 0 | 0 | 5 (5/0) | 6 | 1 | 0 | 0 | 100.0% (1/1) | 100.0% (1/1) | 100.0% (2/2) | 4/4 | 13 | 107.23 | 6.8497 | 8.968 |
| `kestrel_change_aware` | 1 | 0 | 0 | 5 (4/1) | 6 | 1 | 0 | 0 | 100.0% (1/1) | 100.0% (1/1) | 100.0% (2/2) | 3/4 | 12 | 2.445 | 0.0385 | 0.0751 |
| `eligible_deterministic_baseline` | 1 | 7 | 0 | 5 (5/0) | 0 | 0 | 0 | 0 | 12.5% (1/8) | 100.0% (1/1) | 22.2% (2/9) | 4/4 | 13 | 0.029 | 0.0013 | 0.0066 |
| `naive_http200_prose_baseline` | 1 | 10 | 0 | 2 (2/0) | 0 | 0 | 0 | 0 | 9.1% (1/11) | 100.0% (1/1) | 16.7% (2/12) | 4/4 | 13 | 0.024 | 0.0012 | 0.0061 |

---

## 5. Genuine Acquisition Limitation & Prerequisites

- Live execution remains strictly blocked (`INTEGRATION_BLOCKERS`, `live_execution_enabled=False`). Synthetic fixture captures or `http-observation.v1` responses can never promote into verified live findings (`verified_live_finding` stays `False`).
- Establishing genuine `CandidateEvidence` on the deployed stack requires:
  1. **Prem** confirming authorized D01–D07 signers, reviewer delegation policy, the Independent Safety Reviewer, and the Independent Evaluator.
  2. **Mayank** confirming private credential/HMAC key custody (`D01`), deployed combined-overlay Docker provenance (`F03`), operational `D07`, and running the deployed Product HTTPS browser flow exercising real `CandidateEvidence` (`D06`).
  3. **Independent Safety Reviewer** independently observing egress containment, halt/recovery, and limits on the final topology (`F06`) before any authorized owned synthetic lab slice (`F07`).

---

## 6. Issue `#5`–`#8` Closure Evidence (All Remain **OPEN**)

| Issue | Original Requirement | Relevant Implementation & Commit(s) | Regression Evidence | Deployment Evidence | Remaining Open Condition | Required Signer / Reviewer |
|---|---|---|---|---|---|---|
| **#5 Discovery** | Integrated authenticated Discovery via Warden capability, snapshot/revision binding, conservative impact. | `discovery/review_v11.py`, `contracts/candidate_runtime.py` (`7abe631`, `34c1905`). | Discovery `11 passed`, Core/Integration `167 passed, 1 skipped` (offline/CI). | V1 stays `ready=false` in Docker deny-all (`503`). Mayank WSL `cda37869...` not independently verified here. | Formal `D01`/`D05`/`D07` ratification, reviewed live target/observation enrollment (`F06`), authorized slice (`F07`). | Prem, Mayank, Independent Safety Reviewer |
| **#6 Verification** | Warden measurement/readiness compatibility, provenance/digest/binding validation, monotonic retesting, fail closed on `http-observation.v1`. | `verification/review_v11.py`, `contracts/candidate_runtime.py`, `benchmarks/*` (`34c1905`, `9c564d5`, **`58817c5`**, **`8eb0206`**). | Verification `156 passed`, Benchmarks `7 passed`, `test_y1_trusted_acquisition.py`. | Combined Docker provenance refresh required after `58817c5`/`8eb0206`. | `D01`/`D02`/`D03`/`D05` ratification (`E01`–`E02` reviewed), genuine lab acquisition (`F07`), blind `evaluator_private` run (`F08`). | Prem, Yasharth, Independent Safety Reviewer & Evaluator |
| **#7 Warden** | Least-privilege scoped roles, immutable limits, durable uncertain receipts, isolated lab topology, request integrity. | `warden/candidate_ownership.py`, `warden/policy.py`, `warden/limits.py`, `warden/auth.py` (`34c1905`, **`58817c5`**). | Warden `95 passed, 2 skipped` (`test_netns_topology.py`), `test_v4_hardening.py`, `test_y1_trusted_acquisition.py`. | Combined Docker provenance refresh needed after `58817c5`. `netns` skipped in Windows/unprivileged CI. | Key custody SOP (`Mayank`), `D01`–`D05`/`D07` ratification, independent egress/containment observation (`F06`). | Prem, Mayank, Independent Safety Reviewer |
| **#8 Product** | Propagate Controller readiness, HTTPS browser roles/redaction/unavailable states, truthful `CandidateEvidence`. | `product/server/schemas.py`, `product/server/app.py`, `product/ui/js/pages.js`, `product/ui/js/logic.js`, `controller/review_v11.py` (`9c564d5`, **`58817c5`**). | Product `128 Python + 22 Node UI passed`, `test_y2_y3_candidate_lifecycle.py` (`E03`). | Localhost TLS browser check reported in handoff **skipped genuine `CandidateEvidence`** (`cda37869...` unverified here). | `D06` ratification + live deployed HTTPS browser refresh exercising genuine `CandidateEvidence` rendering & role isolation on new SHA. | Prem, Mayank, Yasharth |

---

## 7. Exact Mayank Runtime & Deployment Refresh Requirements (Above `2b698e0`)

Because commits `58817c5` (P0) and `8eb0206` (P1) modified code after `2b698e0`, **`2b698e0` runtime evidence does not validate the new source**. On the new final candidate SHA from `completion/yasharth-engineering`:

- **Affected code components:** `components/controller`, `components/verification`, `components/warden`, `components/product`, `contracts/`, `benchmarks/`. (`components/discovery` and `.github/workflows/core-integration.yml` source unchanged since `2b698e0`).
- **Post-`b4da314` `E08`–`E11` delta:** Only `benchmarks/` and evaluation documentation changed; no source files in `components/`, `contracts/`, `integration/`, `.github/`, or `compose*.yaml` changed after `b4da3143538ae24c1ce5a8353d9eeb49aa73b2c7` (candidate SHA itself advances to the `E08`–`E11` commit for `--expected-sha` / blind scoring).
- **Interface / schema notes:**
  - `produce_reviewed_acquisition` & `Verification` now enforce all 8 `acquisition_meta` fields (`producer`, `schema_version="1.1"`, `source`, `context_digest`, `operation_id`, `authorization_digest`, `policy_digest`, `limits_digest`) against trusted `expected` context (`E01`).
  - `CandidateVerificationStore` adds `candidate_revision_order` table for existing SQLite candidate verification DBs (`CREATE TABLE IF NOT EXISTS` handles new/existing DBs cleanly with no manual migration, `E02`).
  - `CandidateController.persist_verification` & `project()` enforce run/target/revision/context/inventory provenance agreement (`E03`); `CandidateProvenance` accepts optional `context_digest`, `operation_id`, `policy_digest`, `limits_digest`.
  - Benchmark CLI supports `--results ... --labels ... --require-blind --expected-sha <40-char-sha>` (`--require-blind` strictly rejects `--cases` & `--allow-synthetic-results`) with strict outcome/evidence compatibility & partial coverage accounting (`E05`, `E08`–`E11`).
- **Checks Mayank must refresh:**
  1. Rebuild affected service images & re-run two-file deny-all smoke/provenance (`docker compose -f compose.yaml -f compose.candidate.yaml up -d --build` + `python integration/smoke.py --output ...`) preserving existing volumes and private keys.
  2. Re-run localhost HTTPS desktop & mobile Chromium checks against `https://localhost:8105`, **explicitly executing the previously skipped `CandidateEvidence` rendering flow** (alongside `unavailable`, `unsupported`, and rejected-session flows).
  3. Supply the new frozen candidate SHA + sanitized runtime artifact + operational `D07` record to the Prem-confirmed Independent Safety Reviewer, and run the frozen `benchmarks/evaluator_private/` workload with the Independent Evaluator.
