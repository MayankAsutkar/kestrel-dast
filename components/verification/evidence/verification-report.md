# Verification Evidence & Readiness Report — Kestrel 2.0

- **Component:** `components/verification/` (`feature/verification`, port `8103`, Contract `1.0`)
- **Report Date:** 2026-12-06
- **Scope:** Standalone deterministic planning, proof verification, triage, retesting, offline Warden HTTP/ASGI adapter, opt-in mock P1 financial invariants, synthetic benchmarks, and sealed held-out evaluation.
- **Readiness Verdict:** **`LOCAL_READY` / `INTEGRATION_PENDING`** *(NOT `INTEGRATED_VERIFIED` — live peer services, CPython 3.12 runtime, and Docker container execution remain pending outside this local environment).*

---

## 1. Milestone Completion Status (`Y-01` – `Y-06`)

| Milestone | Status | Verified Implementation & Evidence |
| --- | --- | --- |
| **Y-01 — Invariant Catalogue & Domain Contracts** | **Complete (P0)** | `policies/catalogue.json` catalogues all 16 candidate properties (`BI-01`–`BI-16`) and 6 oracle families; `BI-01` (`ownership-v1`) is the sole P0 `fixture_supported` baseline (`BI-04`/`BI-07` marked `p1_mock_opt_in`, all others `unsupported`). `verification/policy.py` enforces immutable `FixtureReview` & `ResourcePolicy`. |
| **Y-02 — Data-Driven Binding & Bounded KTS Planning** | **Complete (P0)** | `verification/planning.py` dynamically binds graph nodes (`protected_resource`, `policy`, `governed_by`) without hardcoded endpoint routes; binds `ResolvedScope` + `TestPlan` via SHA-256 canonical digests; enforces expiry, actor, limits caps (`min(max_steps, max_requests, 20)`), revocation-aware replay, and bounded `model_suggestion_refs` tie-breaking (`unsupported_refs` reporting). |
| **Y-03 — Deterministic Proof Engine** | **Complete (P0)** | `verification/core.py` enforces strict `OwnershipMeasurement` schema v2, `source="test_fixture"`, provenance matching (`run_id`, `revision`, `target_ref`, `plan_id`, `oracle_ref`, `resource_ref`, `identity_ref`, `snapshot_ref`, `plan_digest`), `artifact_digest`, freshness window, passing controls, authentication, and distinct read-back corroboration. |
| **Y-04 — Triage, Severity & Actionable Findings** | **Complete (P0 + P1)** | `verification/triage.py` computes deterministic root-cause `fingerprint`, preserves revision-ordered `finding_versions`, blocks stale overwrites (`RevisionConflict`), gates `sensitive`/`high` findings to `review_required`, and records `proof_explanation` + `synthetic_kbis` in `triage_decisions`. |
| **Y-05 — Revision-Aware Retests** | **Complete (P0)** | `verification/retest.py` binds `/v1/retest-plan` & `/v1/retest-result` to a single fresh approved retest review on a newer `revision_index` and matching property; distinguishes `fixed` (`resolved`), `still_present` (`reopened`/`candidate`), `inconclusive`, and `blocked` (revocation), and resists stale replay across SQLite restarts. |
| **Y-06 — Contract Service, Warden Adapter, Evaluation & Docs** | **Complete (Local)** | `verification/api.py`, `verification/warden_client.py` (sync + async ASGI streaming client), caller-scoped idempotency + optional run/target scope `403`, revoked vs expired `/v1/verify` distinction, `Dockerfile`, `.env.example`, `CHECKPOINT.md`, `README.md`, synthetic benchmarks, and sealed holdout evaluation (`18/18`). |

---

## 2. Priority Level Completion Status (`P0` / `P1` / `P2`)

- **P0 (Mandatory Foundation):** **100% locally implemented and verified** against all P0 specifications and `01_CONTRACT_V1.md` (`118` + `13` new P0/adapter/security tests + `1` holdout test). Live peer integration awaits teammate branches.
- **P1 (Competitive Enhancements):** **Implemented for opt-in mock workflows & explainability:**
  - `BI-04` Fare Integrity (`verification/invariants_p1.py`: `fare_integrity_oracle`, exact integer minor-unit arithmetic, currency validation, approved adjustment bounds), strictly gated behind `KESTREL_ENABLE_P1_MOCK=true` (`false` by default).
  - `BI-07` Refund Conservation (`verification/invariants_p1.py`: `refund_conservation_oracle`, exact integer minor-unit ledger conservation `<= paid - fee + approved_credit`), strictly gated behind `KESTREL_ENABLE_P1_MOCK=true`.
  - Proof-carrying structured explanations & supplemental synthetic KBIS (`verification/triage.py`: `explain_decision`, `synthetic_kbis`) persisted in `triage_decisions` without altering frozen wire DTOs.
  - Safe planning & DB enhancements (bounded `model_suggestion_refs`, SQLite WAL + `PRAGMA foreign_keys = ON`, batched `store_plans()` / `evidence()` queries, secondary indexes).
  - Remaining P1 backlog items (`BI-03`, `BI-05`, `BI-06`, `BI-08`, `BI-09`, `BI-10`, `BI-13`, `BI-15`, `BI-16`) remain **unsupported** in `policies/catalogue.json`.
- **P2 (Stretch):** **Not implemented** (`BI-11`, `BI-12`, `BI-14` remain `unsupported` in `policies/catalogue.json`).

---

## 3. Acceptance Test Matrix (`Y-T01` – `Y-T12`)

| ID | Criterion | Implementation (`verification/`) | Automated Tests (`tests/`) | Verified Result |
| --- | --- | --- | --- | --- |
| **Y-T01** | Valid/malformed/expired KTS metadata | `contracts.py`, `planning.py`, `api.py` | `test_contracts.py` (8), `test_policy.py::test_plan_wire_is_strict`, `test_binding.py`, `test_http_security_and_contracts.py` | **PASS** |
| **Y-T02** | Renamed graph variant | `planning.py` (`plan()`) | `test_binding.py::test_renamed_resource_requires_review_and_grounding`, `test_verification.py::test_semantic_binding` | **PASS** |
| **Y-T03** | Unknown policy/capability | `planning.py`, `repository.py`, `api.py` | `test_binding.py`, `test_verification.py::test_policy_reject`, `test_http_security_and_contracts.py`, `test_p1_invariants.py` | **PASS** |
| **Y-T04** | Synthetic ownership proof & legitimate sharing | `core.py` (`ownership_oracle`, `verify`), `policy.py` | `test_proof.py`, `test_policy.py`, `test_verification.py`, `holdout/test_ownership_holdout.py` | **PASS** |
| **Y-T05** | Synthetic value/conservation/state fixtures | P0 cut excludes value/conservation/state; P1 opt-in implements `BI-04` & `BI-07` in `invariants_p1.py` (`BI-09` unsupported) | `test_p1_invariants.py` (unit + Hypothesis minor-unit tests) | **PASS (P1 opt-in)** |
| **Y-T06** | Wrong run, revision, target or missing control | `core.py` (`_verify_record`, `verify`), `invariants_p1.py` | `test_proof.py`, `test_verification.py::test_provenance` | **PASS** |
| **Y-T07** | Misleading/reflected content | `core.py` (prose ignored, schema + digest required) | `test_verification.py::test_prose_cannot_prove_violation`, `test_proof.py`, `test_evidence_store.py` | **PASS** |
| **Y-T08** | Duplicate/root-cause grouping | `triage.py` (`fingerprint`, `record_verification`) | `test_triage.py` (dedup, stale arrival, conflicts), `test_verification.py` | **PASS** |
| **Y-T09** | Business severity & high-risk review gate | `triage.py` (`CLASSIFICATION`, `candidate`, `synthetic_kbis`) | `test_triage.py`, `test_finding_api.py`, `test_p1_invariants.py` | **PASS** |
| **Y-T10** | Fixed/still present/inconclusive retest | `retest.py`, `triage.py` (`record_retest`), `api.py` | `test_retest.py` (11), `test_triage.py`, `test_standalone_demo.py` | **PASS** |
| **Y-T11** | Warden unavailable / fail-closed integrated mode | `api.py` (`ready()`), `warden_client.py` | `test_verification.py::test_integrated_fails_closed`, `test_warden_double.py` (9), `test_warden_client.py` (3) | **PASS** |
| **Y-T12** | Property-based tests (Hypothesis) | `planning.py`, `contracts.py`, `core.py`, `invariants_p1.py` | `test_binding.py`, `test_contracts.py`, `test_proof.py`, `test_p1_invariants.py` (5 Hypothesis tests) | **PASS** |

---

## 4. Automated Test, Lint & Loopback Runtime Verification

- **Execution Environment:** Windows (`win32`), **CPython 3.13.15** (`.venv\Scripts\python.exe`).
- **Historical vs Current Verification:**
  - *Historical starter baseline:* `27 passed` (from unmodified starter ZIP).
  - *Historical Codex checkpoints:* `Y-02` (`61 passed`), `Y-03` (`83 passed`), `Y-04` (`95 passed`), `Y-05` (`108 passed`).
  - *Recovered workspace state at handoff:* `119 passed` (`118` non-holdout + `1` holdout test). **Note:** Because the recovered 119-test suite already executed `tests/holdout/test_ownership_holdout.py`, the final post-freeze holdout execution below is **not** the first-ever run of the holdout test; however, `tests/holdout/` files were kept completely unmodified and unread by implementation code.
- **Final Frozen Verification Runs:**
  - `.\.venv\Scripts\python.exe -m pytest -q` → **`132 passed, 0 failed, 0 skipped, 1 warning in 7.07s`** (warning: Starlette `TestClient` AnyIO `BlockingPortal` deprecation).
    - Breakdown: `131` unit/API/contract/security/P1/double/demo tests + `1` holdout evaluator test (`18` observations).
  - `.\.venv\Scripts\python.exe -m ruff check .` → **`All checks passed!` (`0` errors)** across all `34` Python files.
  - `.\.venv\Scripts\python.exe -m ruff format --check .` → **`34 files already formatted`**.
  - **Live Loopback Uvicorn Smoke Check (`http://127.0.0.1:8103`):**
    - `GET /v1/health` without token → `401`
    - `GET /v1/health` with bearer token → `200` (`mode="standalone"`, `readiness=True`, `contract_version="1.0"`, `supported_capabilities=["fixture-ownership-measurements-v1"]`)
    - `GET /v1/capabilities` → `200` (`evidence_schema_ids=["fixture-ownership-schema-v2"]`)
    - `GET /v1/findings/missing` → `404`

---

## 5. Independent Held-Out Evaluation (`tests/holdout/`)

Executed after implementation freeze via `.\.venv\Scripts\python.exe -m pytest -v -s tests/holdout/`:

```text
Expected rows and observed columns: violation, secure, inconclusive, unsupported
violation    2  0   0  0
secure       0  4   0  0
inconclusive 0  0  12  0
unsupported  0  0   0  0
Synthetic observations evaluated: 18
PASSED (1 passed in 2.38s)
```

- **Denominators & Metrics:** `18` synthetic ownership observations (`2` true violations, `4` secure/exception cases, `12` inconclusive/invalid-control/provenance cases, `0` unsupported).
- **Precision / Recall / Abstention:** `2/2` true positives (`FP=0`, `FN=0`, `TN=4`), `12/12` inconclusive abstentions (`100%` exact agreement with held-out labels under synthetic fixture conditions).
- **Disclosure:** Held-out fixture results verify deterministic rule/oracle behavior on abstract synthetic measurements; they do **not** claim live target detection recall.

---

## 6. Reproducible Non-Holdout Benchmark & Baseline Ablation

Script: [run_benchmarks.py](run_benchmarks.py) (non-holdout synthetic scenarios only; `tests/holdout/` untouched).

### 6.1 Synthetic Baseline Ablation (20 Identical Non-Holdout Cases)
Cases: `4` private violations, `8` secure/legitimate exceptions (including `2` with misleading violation-claiming prose), `8` inconclusive cases (failed controls, invalid auth, missing corroboration, conflicting readback, wrong run provenance, stale evidence, failed record control).

- **How `inconclusive` outcomes are counted:**
  - Correct `inconclusive` abstention on an uncertain/invalid-control case is tracked as `inconclusive_correct`.
  - Predicting `"violation"` on a `secure` or `inconclusive` case counts as a False Positive (`fp = fp_on_secure + fp_on_inconclusive`).
  - Predicting `"secure"` on an `inconclusive` (failed-control/invalid-provenance) case is tracked separately as `false_secure_on_inconclusive` (not credited as `tn`, because `08_PRIORITY_AND_RESEARCH.md` forbids treating missing controls as proof of security).

| Metric | Kestrel Deterministic Oracle | Naive HTTP-200 / Prose-Only Baseline* |
| --- | --- | --- |
| Total / Decisive / Inconclusive | `20` / `12` / `8` | `20` / `20` / `0` |
| TP / FP (`on_secure` + `on_inc`) / FN / TN | `4` / `0` (`0+0`) / `0` / `8` | `4` / `13` (`6+7`) / `0` / `2` |
| `false_secure_on_inconclusive` | `0` | `1` |
| `inconclusive_correct` | `8 / 8` | `0 / 8` |
| Precision (`TP / (TP + FP)`) | `1.0000` | `0.2353` |
| Recall (`TP / 4 supportable violations`) | `1.0000` | `1.0000` |
| F1 Score | `1.0000` | `0.3810` |

*\*Disclaimer: The naive HTTP-200/prose-only heuristic illustrates why status/prose checks fail on exceptions and broken controls; it is **not** representative of all commercial DAST scanners.*

### 6.2 Measured Performance, Memory, Deduplication & Cost Comparison

Measured on CPython `3.13.15` Windows local storage (20 fresh per-trial SQLite DB files for DB operations; 15 trials per graph scale):

| Benchmark | Pre-Optimization Baseline | Final Frozen Post-Opt (`WAL + FK + Batch`) | Notes |
| --- | --- | --- | --- |
| `plan()` — 10 resources (`p50` / `p95` / throughput) | `9.855 ms` / `10.362 ms` / `101.2/s` | `10.354 ms` / `12.530 ms` / `94.5/s` | Comparable within run variance |
| `plan()` — 50 resources (`p50` / `p95` / throughput) | `21.630 ms` / `22.547 ms` / `46.1/s` | `22.575 ms` / `25.828 ms` / `43.4/s` | Bounded output `<= 20` plans |
| `plan()` — 100 resources (`p50` / `p95` / throughput) | `25.367 ms` / `26.969 ms` / `39.0/s` | `25.505 ms` / `26.824 ms` / `38.9/s` | Sub-30ms at 100 resources |
| `plan()` — 128 resources (max review cap) | `27.529 ms` / `28.538 ms` / `36.3/s` | `27.730 ms` / `28.841 ms` / `35.9/s` | `FixtureReview` hard limit = 128 |
| `store_plans()` (20 plans, `p50` / `p95`) | `6.622 ms` / `7.267 ms` | `8.010 ms` / `11.089 ms` | Reduced SQLite statements via `IN` + `executemany`, while adding `PRAGMA foreign_keys=ON`, WAL setup on new DB files, and secondary indexes (+1.39ms safety/WAL init cost on fresh DB files) |
| `evidence()` (20 fixtures, `p50` / `p95`) | `6.138 ms` / `7.492 ms` | `6.170 ms` / `8.886 ms` | Single batched `SELECT ... WHERE id IN (...)`; runtime dominated by Pydantic validation |
| `verify` + `record_verification` (`p50`) | `5.045 ms` | `6.141 ms` | Includes P1 `proof_explanation` + `synthetic_kbis` JSON serialization |
| `retest` (`plan_retest` + `finish_retest`, `p50`) | `24.758 ms` | `31.507 ms` | Durable revision-aware roundtrip |
| Deduplication (`50` obs across `10` findings) | `5.0x` (`50 -> 10`) | `5.0x` (`50 -> 10`) | Zero duplicate finding rows |
| Peak Heap (`tracemalloc`) | `1010.2 KiB` | `1009.5 KiB` | ~1 MiB peak |
| **LLM Calls / External API Cost** | **`0` / `0 INR`** | **`0` / `0 INR`** | 100% deterministic rules-only P0/P1 |

---

## 7. Safety & Contract Compliance Audit

- **Target Isolation:** Verified statically across all `verification/*.py` modules (`0` `eval`/`exec`/`subprocess`/`pickle` calls). Only `warden_client.py` issues HTTP requests, restricted to configured `http(s)` `KESTREL_WARDEN_URL` with `follow_redirects=False`, validated `Ref` path components, streaming chunk byte limits (`MAX_WARDEN_BODY_BYTES = 262,144`), and explicit timeouts.
- **Authorization & Idempotency:** All routes require constant-time bearer verification (`401`). Multi-principal `tokens` support target/run scoping (`403 denied`). Idempotency keys are scoped by `caller.principal` and `operation`; payload mismatch returns `409`; revoked review blocks replay (`409`) and returns `blocked/revoked` on fresh `/v1/verify` or `404` on `/v1/findings/{id}`.
- **Secret & Error Minimization:** Unhandled exceptions log server-side with `request_id` correlation and return a generic `500 failed` JSON envelope without stack traces or tokens.
- **Contract v1.0 Compliance:** All 7 endpoints match `01_CONTRACT_V1.md` envelopes, `schema_version == "1.0"`, strict `extra="forbid"` DTOs, duplicate JSON key rejection, non-finite number (`NaN`/`Infinity`) rejection, and unchanged `Finding`/`RetestResult` enums.

---

## 8. Dependency & License Inventory

Runtime/test packages declared in `pyproject.toml` and pinned in `requirements.lock` (verified via `importlib.metadata` in `.venv`):
- **Core Runtime:** `fastapi==0.128.2` (`MIT`), `httpx==0.28.1` (`BSD-3-Clause`), `pydantic==2.13.5` (`MIT`), `pydantic-core==2.46.5` (`MIT`), `uvicorn==0.48.0` (`BSD-3-Clause`), `starlette==0.50.0` (`BSD-3-Clause`), `anyio==4.16.0` (`MIT`), `h11==0.16.0` (`MIT`), `httpcore==1.0.9` (`BSD-3-Clause`), `certifi==2026.11.20` (`MPL-2.0`), `click==8.5.1` (`BSD-3-Clause`), `idna==3.20` (`BSD-3-Clause`), `annotated-doc==0.0.5` (`MIT`), `annotated-types==0.8.0` (`MIT`), `typing-extensions==4.16.0` (`PSF-2.0`), `typing-inspection==0.4.5` (`MIT`).
- **Test / Dev Only:** `pytest==9.0.2` (`MIT`), `hypothesis==6.170.28` (`MPL-2.0`), `ruff==0.17.6` (`MIT`), `iniconfig==2.3.1` (`MIT`), `pluggy==1.7.0` (`MIT`), `packaging==26.4` (`Apache-2.0 OR BSD-2-Clause`), `sortedcontainers==2.4.0` (`Apache-2.0`), `pygments==2.21.0` (`BSD-2-Clause`), `colorama==0.4.6` (`BSD-3-Clause` upstream; local dist-info lacks classifier).
- **License Risk:** Zero copyleft (`GPL`/`AGPL`) dependencies. *(Note: pre-supplied `.venv` also contains unused secondary dist-info entries `fastapi==0.143.0`, `httpcore2`, `httpx2`, `opentelemetry-api`, `truststore`; active runtime imports match `requirements.lock` exactly).*

---

## 9. Unverified Requirements & Integration Blockers

1. **CPython 3.12 runtime execution:** Host lacks CPython 3.12 (`py -0p` has 3.14, 3.13, 3.11); tested on CPython `3.13.15` with static 3.12 compatibility verified.
2. **Docker build & container health check:** `Dockerfile` authored (`python:3.12-slim`, non-root user, `/v1/health` check), **not built/run** because Docker is absent on this host.
3. **Live Peer Integration (`INTEGRATION_PENDING`):** Controller (`8101`), Discovery (`8102`), Warden (`8104`), and Product (`8105`) are not present in this workspace; integrated mode intentionally fails closed (`503`) until teammates ratify wrapper keys, graph vocabulary, canonical binding digest, and Warden live evidence schemas.
4. **Git Baseline SHA:** No `.git` metadata in workspace; ready to copy `components/verification/` into `feature/verification` once base SHA is selected.
