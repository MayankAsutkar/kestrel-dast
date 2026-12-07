# Verification Requirements & Acceptance Matrix (V3 + V4)

- **Owner:** Yasharth (`integration/verification`)
- **Baseline SHA:** `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9`
- **Status Legend:** `PASS_LOCAL` (verified locally against component tests/doubles), `INTEGRATION_PENDING` (awaits combined topology & D01–D07 sign-off), `NOT_RUN` (tool/runtime unavailable on host), `BLOCKED` (safety/contract blocker keeps integrated execution disabled).

---

## 1. Original V3 Milestones (`Y-01` – `Y-06`)

| ID | Requirement | Implementation | Tests / Evidence | Status |
| --- | --- | --- | --- | --- |
| Y-01 | 16-property catalogue, 6 oracle families, reviewed `FixtureReview` | `policies/catalogue.json`, `verification/policy.py` | `tests/test_policy.py` | `PASS_LOCAL` |
| Y-02 | Graph-grounded planning, SHA-256 `plan_digest`, bounded `model_suggestion_refs`, expiry/caps | `verification/planning.py`, `verification/contracts.py` | `tests/test_binding.py`, `tests/test_contracts.py`, `tests/test_http_security_and_contracts.py` | `PASS_LOCAL` |
| Y-03 | Deterministic ownership proof, controls, provenance, freshness, corroboration, `WardenClient` | `verification/core.py`, `verification/warden_client.py` | `tests/test_proof.py`, `tests/test_warden_double.py`, `tests/test_warden_client.py` | `PASS_LOCAL` |
| Y-04 | Deduplication, revision history, `review_required` gate, proof explanations & supplemental KBIS | `verification/triage.py`, `verification/repository.py` | `tests/test_triage.py`, `tests/test_finding_api.py`, `tests/test_p1_invariants.py` | `PASS_LOCAL` |
| Y-05 | Revision-aware retest planning/results, revocation & replay blocking | `verification/retest.py`, `verification/triage.py` | `tests/test_retest.py`, `tests/test_standalone_demo.py` | `PASS_LOCAL` |
| Y-06 | Contract HTTP service, offline doubles, benchmarks, `Dockerfile`, docs | `verification/api.py`, `Dockerfile`, `README.md`, `evidence/` | `pytest -q` (baseline 132 passed; see V4 updates) | `PASS_LOCAL` (`INTEGRATION_PENDING`) |

---

## 2. Original Acceptance Matrix (`Y-T01` – `Y-T12`)

| ID | Criterion | Implementation | Test(s) | Status |
| --- | --- | --- | --- | --- |
| Y-T01 | Valid/malformed/expired KTS metadata | `contracts.py`, `planning.py`, `api.py` | `test_contracts.py`, `test_policy.py`, `test_http_security_and_contracts.py` | `PASS_LOCAL` |
| Y-T02 | Renamed graph variant | `planning.py` (`plan()`) | `test_binding.py::test_renamed_resource_requires_review_and_grounding`, `test_verification.py` | `PASS_LOCAL` |
| Y-T03 | Unknown policy/capability | `planning.py`, `repository.py`, `api.py` | `test_binding.py`, `test_verification.py`, `test_p1_invariants.py` | `PASS_LOCAL` |
| Y-T04 | Synthetic ownership proof & legitimate sharing | `core.py` (`ownership_oracle`, `verify`) | `test_proof.py`, `test_verification.py`, `holdout/test_ownership_holdout.py` (historical regression) | `PASS_LOCAL` |
| Y-T05 | Synthetic value/conservation/state fixtures | `invariants_p1.py` (`BI-04` & `BI-07` opt-in mock; `BI-09` unsupported) | `test_p1_invariants.py` | `PASS_LOCAL` (P1 opt-in) |
| Y-T06 | Wrong run, revision, target or missing control | `core.py`, `invariants_p1.py` | `test_proof.py`, `test_verification.py::test_provenance` | `PASS_LOCAL` |
| Y-T07 | Misleading/reflected prose content | `core.py` | `test_verification.py::test_prose_cannot_prove_violation`, `test_evidence_store.py` | `PASS_LOCAL` |
| Y-T08 | Duplicate/root-cause grouping | `triage.py` (`fingerprint`, `record_verification`) | `test_triage.py`, `test_verification.py` | `PASS_LOCAL` |
| Y-T09 | Business severity & high-risk review gate | `triage.py` (`CLASSIFICATION`, `synthetic_kbis`) | `test_triage.py`, `test_finding_api.py`, `test_p1_invariants.py` | `PASS_LOCAL` |
| Y-T10 | Fixed/still_present/inconclusive/blocked retest | `retest.py`, `triage.py` | `test_retest.py`, `test_standalone_demo.py` | `PASS_LOCAL` |
| Y-T11 | Warden unavailable / fail-closed integrated mode | `api.py`, `warden_client.py` | `test_verification.py::test_integrated_fails_closed`, `test_warden_double.py`, `test_warden_client.py` | `PASS_LOCAL` |
| Y-T12 | Property-based tests (Hypothesis) | `planning.py`, `contracts.py`, `core.py`, `invariants_p1.py` | `test_binding.py`, `test_contracts.py`, `test_proof.py`, `test_p1_invariants.py` | `PASS_LOCAL` |

---

## 3. V4 Workstream Requirements (`V01` – `V06`)

| ID | Priority | Requirement | Implementation | Evidence / Tests | Status | Blocker |
| --- | --- | --- | --- | --- | --- | --- |
| **V01** | P0 | All V3 local gates & regressions; preserve positive/secure/legitimate/inconclusive/wrong-scope/revision cases | `verification/*`, `tests/*` | `tests/*` (`149 passed`), `evidence/verification-report.md` | `PASS_LOCAL` | None locally |
| **V02** | P0 | Reviewed catalogue & capability/evidence bindings, scoped service identity (`D01`), Warden/Discovery contract audit, no target access | `verification/api.py`, `warden_client.py`, `planning.py`, `policies/catalogue.json` | `evidence/interface-compatibility-report.md`, `decisions-d01-d07.md`, `decision-d05-joint-evidence-and-binding.md`, `tests/test_warden_compatibility_v4.py` | `PASS_LOCAL` / `INTEGRATION_PENDING` | Peer ratification (`D01`–`D03`, `D05`) |
| **V03** | P0 | Deterministic ownership verification, strict provenance/corroboration/freshness, dedup, conservative severity & reviewer gating; fail-closed Warden `measurement` (`http-observation.v1`) rejection & integrated loader wiring | `verification/core.py`, `warden_client.py`, `repository.py`, `retest.py`, `api.py`, `triage.py` | `tests/test_proof.py`, `tests/test_triage.py`, `tests/test_warden_client.py`, `tests/test_warden_compatibility_v4.py` | `PASS_LOCAL` / `OWNER_DECISION_REQUIRED` | `D05-EVIDENCE` schema agreement (`http-observation.v1` insufficient) |
| **V04** | P0 | Fresh retest revision/snapshot/authorization; `fixed`/`still_present`/`blocked`/`inconclusive`; fail-closed on missing peer | `verification/retest.py`, `api.py` | `tests/test_retest.py`, `tests/test_warden_compatibility_v4.py`, `tests/test_standalone_demo.py` | `PASS_LOCAL` / `INTEGRATION_PENDING` | Live Controller/Warden topology |
| **V05** | P0/P1 | Bounded V4 benchmark harness (`benchmarks/`) supporting external evaluator labels, zero-denominator undefined (`N/A`), separate `inconclusive` & `unsupported`, timing/plan/call counts, `eligible_deterministic_baseline` vs Kestrel full vs change-aware comparison, no hidden labels in Git | `benchmarks/` (`metrics.py`, `harness.py`, `cli.py`, `synthetic_fixture/`), `components/verification/evidence/run_benchmarks.py` | `benchmarks/tests/test_harness.py` (`4 passed`), `benchmarks/results/v4-synthetic-benchmark.*` | `PASS_LOCAL` (blind live evaluation `NOT_RUN` until evaluator supplies private labels) | Independent evaluator live run (`G8`) |
| **V06** | P0 | Python/Docker setup review, exact commands/exit codes, interface/decision/Issue #6 docs, `CHECKPOINT.md`, `10_HANDOFF_TEMPLATE.md` handoff | `pyproject.toml`, `requirements.lock`, `Dockerfile`, `.env.example`, `README.md`, `CHECKPOINT.md`, `evidence/` | Verified commands, `evidence/verification-report.md`, `evidence/handoff.md` | `PASS_LOCAL` (Py 3.12 & Docker `NOT_RUN` on host) | Host lacks CPython 3.12 / Docker daemon |

---

## 4. Combined Release Gate Dependencies (`G1` – `G10`)

- **G1–G2 (Scope, Permissions & Warden Containment):** `BLOCKED` / `INTEGRATION_PENDING` (owned by Ojayit + Prem + independent reviewer; Verification never connects to targets and stays unready in integrated mode).
- **G3 (Discovery Graph):** `INTEGRATION_PENDING` (Mayank Discovery schema uses `kind="endpoint"|"role"`, `confidence=None`; Verification fails closed).
- **G4 (Ownership Invariant & Proof):** `PASS_LOCAL` on synthetic fixtures; `INTEGRATION_PENDING` for live Warden evidence (`D05`).
- **G5 (Change Event & Retest):** `PASS_LOCAL` on synthetic revision/retest flows; `INTEGRATION_PENDING` across live Controller + Discovery + Warden.
- **G6–G7 (Rule-Only Path & Budgets):** `PASS_LOCAL` (`0` LLM calls, `0` external spend, `Limits` enforced); combined orchestration pending.
- **G8 (Independent Blind Benchmark):** Harness `PASS_LOCAL`; live blind evaluation `NOT_RUN` until joint topology and evaluator-private labels.
- **G9–G10 (Fresh Clone, Licenses, Secret Scan, Release):** `PASS_LOCAL` for `components/verification/` and `benchmarks/` on CPython 3.13.15; Docker build and joint regression `NOT_RUN` on this host.
