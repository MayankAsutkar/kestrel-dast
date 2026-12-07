# Verification Evidence & Readiness Report — Kestrel 2.0 (V3 + V4)

- **Owner / Branch:** Yasharth / `integration/verification`
- **Repository:** `https://github.com/MayankAsutkar/kestrel-dast`
- **Baseline Commit SHA:** `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9`
- **Owned Writable Paths:** `components/verification/`, `benchmarks/` (harness only, zero hidden labels)
- **Service Port / Contract:** `8103` / Kestrel Wire Contract `1.0` (`1df4c2bcc08c6b95dfa9953a60c10558d7ea01ef1d1beca0ed59e41b351f4892`)
- **Report Date:** `2026-12-07`
- **Readiness Verdict:** **`WORKSTREAM_READY` / `LOCAL_READY`** and **`INTEGRATION_PENDING`** *(NOT `INTEGRATED_VERIFIED` or `COMPETITION_READY` — live peer orchestration, `D01`–`D03`/`D05` ratification, CPython `3.12` execution, Docker image build, and independent live blind evaluation remain pending).*

---

## 1. V3 Baseline & V4 Integration Deliverables (`Y-01` – `Y-06`, `V01` – `V06`)

| ID | Summary | Verification / Artifacts | Status |
| --- | --- | --- | --- |
| **Y-01 / V01** | 16-property catalogue (`BI-01` P0 `fixture_supported`, `BI-04`/`BI-07` opt-in `KESTREL_ENABLE_P1_MOCK=true`, rest `unsupported`) & immutable `FixtureReview` | `policies/catalogue.json`, `verification/policy.py`, `tests/test_policy.py` | `PASS_LOCAL` |
| **Y-02 / V02** | Graph-grounded KTS planner, SHA-256 `plan_digest` binding, bounded `model_suggestion_refs`, **V4:** UTC `Z` timestamps (`contracts.now_utc()`, `planning.py`, `invariants_p1.py`), context-aware endpoint tie-breaking (`auth_exposure="not_required"`, `shadow`/`zombie`), **D01 scoped principals** (`KESTREL_SERVICE_PRINCIPALS_FILE`, `KESTREL_SERVICE_TOKENS`, wildcard `"*"` rejection) | `verification/planning.py`, `verification/api.py`, `tests/test_binding.py`, `tests/test_http_security_and_contracts.py` | `PASS_LOCAL` (`INTEGRATION_PENDING`) |
| **Y-03 / V03** | Deterministic ownership proof, controls, provenance, freshness, read-back corroboration; **V4:** `WardenClient` & `AsyncWardenClient` adapted to Warden `/v1/health` (`ready` + HTTP `503`), `/v1/capabilities` (`executable_capability_refs`), and plural `measurements` (`http-observation.v1` fails closed with `UnknownEvidenceSchema`) + `triage.redact_bounded` credential sanitization | `verification/core.py`, `verification/warden_client.py`, `verification/triage.py`, `tests/test_proof.py`, `tests/test_warden_client.py` | `PASS_LOCAL` (`BLOCKED` for live proof on `http-observation.v1`) |
| **Y-04 / V04** | Revision-monotonic `finding_versions`, deduplication, `review_required` gate, proof-carrying `triage_decisions`, single-grant revision-aware `/v1/retest-plan` & `/v1/retest-result`, fail-closed `503` in unapproved/unready `integrated` mode | `verification/triage.py`, `verification/retest.py`, `verification/repository.py`, `tests/test_triage.py`, `tests/test_retest.py`, `tests/test_standalone_demo.py` | `PASS_LOCAL` (`INTEGRATION_PENDING`) |
| **V05** | Bounded V4 benchmark harness (`benchmarks/`) with external label separation, path guard & `--require-blind` gate, zero-denominator `None`/`N/A` metrics, matched `Limits` comparison (`kestrel_rule_only_full` vs `kestrel_change_aware` vs `eligible_deterministic_baseline` vs `naive_http200_prose_baseline`), and updated `evidence/run_benchmarks.py` | `benchmarks/` (`metrics.py`, `harness.py`, `cli.py`, `synthetic_fixture/`, `tests/test_harness.py`), `evidence/run_benchmarks.py` | `PASS_LOCAL` (blind live `NOT_RUN`) |
| **Y-06 / V06** | `Dockerfile` (`a2a3084bcd...`), `requirements.lock` (`4dddbc72e5...`), updated `.env.example`, `README.md`, `CHECKPOINT.md`, `requirements-matrix.md`, `decisions-d01-d07.md`, `interface-compatibility-report.md`, `handoff.md` | `components/verification/evidence/*`, `components/verification/README.md` | `PASS_LOCAL` (Py 3.12 & Docker `NOT_RUN`) |

---

## 2. Acceptance Criteria (`Y-T01` – `Y-T12`)

- **Y-T01 – Y-T12:** All 12 acceptance criteria remain **PASS_LOCAL** (preserving all 132 V3 baseline assertions plus new V4 adapter, scoped-identity, context-tiebreaker, secret-redaction, and benchmark tests; opt-in `BI-04`/`BI-07` disabled by default unless `KESTREL_ENABLE_P1_MOCK=true`; remaining properties explicitly `unsupported`). Full traceability in [requirements-matrix.md](requirements-matrix.md).

---

## 3. Verified Commands, Tests, Linting & Loopback Checks

Measured on **Windows (`win32`)**, **CPython 3.13.15** (`.venv\Scripts\python.exe`):

1. **Ruff formatting & linting (`components/verification` & `benchmarks`):**
   - `ruff format components/verification benchmarks` → `46 files left unchanged` (`exit 0`)
   - `ruff check components/verification benchmarks` → `All checks passed!` (`0` errors, `exit 0`)
2. **Component Automated Test Suite (`components/verification/tests`):**
   - `pytest components/verification/tests -v` → **`134 passed, 0 failed, 0 skipped, 1 warning in 4.76s`** (`exit 0`; warning: Starlette `TestClient` AnyIO `BlockingPortal` deprecation).
   - Breakdown: `133` non-holdout unit/property/contract/security/P1/Warden-adapter/double/demo tests + `1` historical holdout test (`tests/holdout/test_ownership_holdout.py`).
3. **V4 Benchmark Harness Tests (`benchmarks/tests`):**
   - `pytest benchmarks/tests -v` → **`3 passed, 0 failed, 0 skipped in 0.59s`** (`exit 0`).
4. **Historical Ownership Regression Check (`tests/holdout/`):**
   - **Important Classification:** `tests/holdout/` existed prior to V4 and ran in prior sessions; it is classified strictly as **historical regression data**, **not** a fresh blind V4 evaluation, and was not modified or tuned against.
   - `pytest -v -s components/verification/tests/holdout/` → **`1 passed, 1 warning in 1.50s`** (`exit 0`); `18` synthetic observations evaluated (`2` violation, `4` secure, `12` inconclusive, `0` unsupported; `0` off-diagonal mismatches).
5. **Standalone Demo Check:**
   - `pytest -qs components/verification/tests/test_standalone_demo.py` → **`1 passed, 1 warning in 0.75s`** (`exit 0`; `r1` `candidate` → `r2` `resolved` via `fixed_for_this_test`).
6. **Live Loopback Uvicorn Smoke Check (with `KESTREL_SERVICE_PRINCIPALS_FILE`, ephemeral loopback port):**
   - `GET /v1/health` (unauthenticated) → `401`
   - `GET /v1/health` (scoped bearer token) → `200` (`mode="standalone"`, `readiness=true`, `contract_version="1.0"`, `supported_capabilities=["fixture-ownership-measurements-v1"]`)
   - `GET /v1/capabilities` → `200` (`evidence_schema_ids=["fixture-ownership-schema-v2"]`)
   - `GET /v1/findings/missing-id` → `404`
7. **Static Target-Egress & Safety AST Scan (`components/verification/verification/*.py`):**
   - `0` uses of `eval`/`exec`/`compile`.
   - Network imports across the package appear strictly in `warden_client.py` (`httpx`, `urllib.parse`), with `follow_redirects=False` and `MAX_WARDEN_BODY_BYTES = 262_144`.

---

## 4. Comparative Benchmark & Microbenchmark Results

### 4.1 V4 Bounded Harness Comparison (`benchmarks/cli.py`, Non-Blind `synthetic_demo`)

Workload: `12` synthetic cases (`1` violation, `5` secure including shared/delegated exceptions and misleading summary text, `6` invalid-control/corroboration/provenance/stale cases) across `4` resources (`max_steps=10`, identical authorized snapshots, `0` LLM calls, `0 INR` spend; [v4-synthetic-benchmark.json](../../benchmarks/results/v4-synthetic-benchmark.json)):

| System | TP | FP (`on_sec`+`on_inc`) | FN | TN | Inconclusive Correct | Precision | Recall | F1 | Uncorroborated Promotions | Plans |
| --- | ---: | --- | ---: | ---: | ---: | --- | --- | --- | ---: | --- |
| `kestrel_rule_only_full` | 1 | 0 (`0+0`) | 0 | 5 | 6 / 6 | `1.0000` (`1/1`) | `1.0000` (`1/1`) | `1.0000` (`2/2`) | 0 | `4/4` (`100.0%`) |
| `kestrel_change_aware` | 1 | 0 (`0+0`) | 0 | 5 | 6 / 6 | `1.0000` (`1/1`) | `1.0000` (`1/1`) | `1.0000` (`2/2`) | 0 | `3/4` (`75.0%`) |
| `eligible_deterministic_baseline` | 1 | 6 (`0+6`) | 0 | 5 | 0 / 6 | `0.1429` (`1/7`) | `1.0000` (`1/1`) | `0.2500` (`2/8`) | 6 | matched |
| `naive_http200_prose_baseline` | 1 | 9 (`3+6`) | 0 | 2 | 0 / 6 | `0.1000` (`1/10`) | `1.0000` (`1/1`) | `0.1818` (`2/11`) | 6 | matched |

- **Triage Review Gate:** `1/1` sensitive violation gated at `status="review_required"` (`0` auto-confirmations).
- **Zero-Denominator Rule:** When `TP+FP=0` or `TP+FN=0`, `benchmarks/metrics.py` returns `value=None` (`N/A`), verified in `benchmarks/tests/test_harness.py`.

### 4.2 Component Microbenchmarks & 20-Case Ablation ([v4-component-benchmarks.json](v4-component-benchmarks.json))

Measured cleanly via `components/verification/evidence/run_benchmarks.py --label v4-final` (CPython `3.13.15`, `0` LLM calls, `0 INR` spend):
- **Scaling `p50` (`15` trials):** `10` resources = `5.763 ms` (`161.5/s`); `50` resources = `12.365 ms` (`80.2/s`); `100` resources = `14.572 ms` (`68.5/s`); `128` resources (cap) = `15.910 ms` (`61.3/s`).
- **SQLite / Verify / Retest `p50` (`20` trials):** `store_plans(20)` = `6.026 ms`; `evidence(20)` = `3.692 ms`; `verify+triage` = `4.304 ms`; `retest(plan+result)` = `19.378 ms`; deduplication = `5.0x` (`50 -> 10`); peak `tracemalloc` = `1006.5 KiB`.
- **20-Case Synthetic Ablation (`4` violation, `8` secure, `8` inconclusive):**
  - `kestrel_oracle`: `TP=4, FP=0, FN=0, TN=8, inconclusive_correct=8/8, false_secure_on_inconclusive=0` (`Precision=1.0, Recall=1.0, F1=1.0`).
  - `eligible_deterministic_baseline`: `TP=4, FP=7 (fp_on_inconclusive=7), FN=0, TN=8, false_secure_on_inconclusive=1` (`Precision=0.3636 (4/11), Recall=1.0, F1=0.5333`).
  - `naive_http200_prose_baseline`: `TP=4, FP=13 (6+7), FN=0, TN=2, false_secure_on_inconclusive=1` (`Precision=0.2353 (4/17), Recall=1.0, F1=0.3810`).
- **Limitations Disclosure:** All benchmarks here ran on constructed synthetic workloads (`synthetic_demo`), **not** blind real-target evaluations; reference baselines are local synthetic heuristics and not representative of all commercial DAST tools.

---

## 5. Cross-Component Interface Status & Dependencies (`D01` – `D07`, `G1` – `G10`)

- **Interface & Decision Artifacts:** [interface-compatibility-report.md](interface-compatibility-report.md), [decisions-d01-d07.md](decisions-d01-d07.md).
- **Verified SHA-256 Artifacts:**
  - `components/verification/Dockerfile`: `a2a3084bcd1b6de6c3a0509ba660603085027467515462f635aeadde9f463959`
  - `components/verification/requirements.lock`: `4dddbc72e5b33f8c4c17cf63a8fa43c12aef11245f8b3a8ccbcaa4bb90e12996`
  - `components/verification/policies/catalogue.json`: `12e38a2e43cfa2ecb185655ead4afcb72659825ae13e0b229a5846d24b179aa7`
- **Dependency Licenses (verified in `.venv` via `importlib.metadata`):** `fastapi==0.128.2` (`MIT`), `httpx==0.28.1` (`BSD-3-Clause`), `pydantic==2.13.5` (`MIT`), `uvicorn==0.48.0` (`BSD-3-Clause`), `pytest==9.0.2` (`MIT`), `hypothesis==6.170.28` (`MPL-2.0`), `ruff==0.17.6` (`MIT`). Zero GPL/AGPL dependencies declared.
- **Unverified Runtime / Integration Gaps (`NOT_RUN` / `BLOCKED`):**
  1. `CPython 3.12` execution (`NOT_RUN` — host has `3.14`, `3.13`, `3.11`).
  2. `docker build` / container run (`NOT_RUN` — Docker Engine absent on host).
  3. Live multi-container integration (`INTEGRATION_PENDING` — `D01`–`D03`, `D05` require joint Controller/Discovery/Warden ratification; `mode="integrated"` stays fail-closed via `KESTREL_INTEGRATED_POLICY_APPROVED=false` and `UnknownEvidenceSchema` on `http-observation.v1`).
  4. Independent live blind benchmark (`NOT_RUN` — awaiting joint lab deployment and evaluator-private labels in `benchmarks/evaluator_private/`).
