# Individual handoff | Kestrel Verification V4 Workstream (Issue #6)

Owner: Yasharth | Assigned branch: `integration/verification` | Repository: `https://github.com/MayankAsutkar/kestrel-dast` | Baseline full SHA: `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9` | Prior PR #12 SHA: `52d81d4355a335b2b4500a3b85db56fc74f03709` | Issue #6 resolution commit & pushed remote SHA recorded in final delivery report (`2026-12-07`).

Status: **`WORKSTREAM_READY` / `LOCAL_READY`**; integrated status: **`INTEGRATION_PENDING`**; **Issue #6 Status: `OWNER_DECISION_REQUIRED`** *(NOT `RESOLVED`, `INTEGRATED_VERIFIED`, or `COMPETITION_READY` — live ownership proof stays disabled pending joint Ojayit/Prem/Mayank agreement on `D05-EVIDENCE` & `D03-BINDING`).*

## Scope
- **Owned paths modified/added:** Strictly `components/verification/` and `benchmarks/` (harness only, zero hidden evaluator labels in Git). Zero edits to `controller/`, `discovery/`, `warden/`, `product/`, root `compose.yaml`, `contracts/`, or `docs/`.
- **Completed V3 & V4 IDs:** `Y-01`–`Y-06`, `Y-T01`–`Y-T12`, `V01`–`V06` (`evidence/requirements-matrix.md`), and all locally achievable Issue #6 compatibility/benchmark checks.
- **P0 / P1 / Unsupported:** P0 `BI-01` (`ownership-v1`), `D01` scoped principals (`KESTREL_SERVICE_PRINCIPALS_FILE`/`KESTREL_SERVICE_TOKENS`, `"*"` rejected), integrated `_integrated_evidence_loader` (`allow_fixture_source=False`, zero fixture fallback), fail-closed `http-observation.v1` rejection (`UnknownEvidenceSchema`), context-aware endpoint tie-breaking, UTC `Z` timestamps, redacted explanations; opt-in mock P1 `BI-04`/`BI-07` (`KESTREL_ENABLE_P1_MOCK=true`, standalone-only); bounded V4 benchmark harness (`benchmarks/`). `BI-02`/`03`/`05`/`06`/`08`–`16` and live HTTP-status proof coercion remain explicitly unsupported.

## Interface
- **Normative V3 text SHA-256:** `1df4c2bcc08c6b95dfa9953a60c10558d7ea01ef1d1beca0ed59e41b351f4892`.
- **Component Digests:** `Dockerfile` (`a2a3084bcd...`), `requirements.lock` (`4dddbc72e5...`), `policies/catalogue.json` (`12e38a2e43...`).
- **Latest Producer Alignment (`492dfab` / Warden `567bad9`):**
  - Warden `/v1/health` (`200`/`503`) & `/v1/capabilities` now match Verification (`readiness`, `supported_capabilities`, `evidence_schema_ids`) cleanly; Controller `wire_payload` adapts `plan -> test_plan` and `suggestion_refs -> model_suggestion_refs`; Warden `GET /v1/evidence/{ref}` now emits singular `{"record": ..., "measurement": ...}` with `"schema_ref"` and Ref-clean `provenance_refs`.
  - **Open Issue #6 Decisions ([interface-compatibility-report.md](interface-compatibility-report.md), [decision-d05-joint-evidence-and-binding.md](decision-d05-joint-evidence-and-binding.md)):**
    1. **`D05-EVIDENCE` (`Ojayit` + `Yasharth` + `Prem` + `Mayank`):** Agree reviewed `ownership-corroborated.v1` capability & schema (`resource_ref`, `identity_ref`, `snapshot_ref`, `positive_control_passed`, `negative_control_passed`, `authentication_valid`, `observation_complete`, distinct `primary_source_ref`/`readback_source_ref` with UTC `Z` timestamps, reviewed run `revision` rather than `app_revision or "unknown"`). Verification continues rejecting `http-observation.v1` (`status="unsupported"`).
    2. **`D03-BINDING` (`Prem` + `Ojayit` + `Yasharth`):** Agree zero-wire-break binding using shared `TestPlan.plan_id` + Warden `authorization_digest` (`PolicyDecision.plan_digest`) + Verification `ResolvedScope` `plan_digest`.

## Evidence table
| Gate | Status | Exact command / exit code | Evidence path | Tested SHA / config | Fixture or actual | Reviewer |
| --- | --- | --- | --- | --- | --- | --- |
| Original V3 + V4 Issue #6 component `pytest` | **PASS** (local) | `pytest components/verification/tests -v` → **exit 0** (`149 passed, 1 warning in 10.91s`) | [verification-report.md](verification-report.md), [test_warden_compatibility_v4.py](../tests/test_warden_compatibility_v4.py) | `integration/verification` (Issue #6 working tree, Py `3.13.15`) | Local fixtures + Warden `567bad9`/Controller `492dfab` mirrors | Yasharth |
| V4 benchmark & lint/format gate | **PASS** (local) | `ruff format`, `ruff check` (`49 files`, `0` errors), `pytest benchmarks/tests -v` (`4 passed in 0.83s`), `benchmarks.cli` (13 cases), `run_benchmarks.py` → **all exit 0** | [v4-synthetic-benchmark.json](../../benchmarks/results/v4-synthetic-benchmark.json), [v4-component-benchmarks.json](v4-component-benchmarks.json) | `KESTREL_MODE=standalone`, `KESTREL_INTEGRATED_POLICY_APPROVED=false` | Constructed non-blind synthetic harness | Yasharth |
| Historical holdout check | **PASS** (regression only) | `pytest -v -s components/verification/tests/holdout/` (included in `149 passed`) | [test_ownership_holdout.py](../tests/holdout/test_ownership_holdout.py) | Historical regression fixture (`18/18`; not blind V4) | Synthetic historical fixture | Prior baseline (re-run) |
| CPython `3.12` / Docker build | **NOT_RUN** | Host has Py `3.14`/`3.13`/`3.11`; `docker` absent | [README.md](../README.md), [Dockerfile](../Dockerfile) | Host missing CPython `3.12` & Docker Engine | N/A | N/A |
| Combined live integration & `G8` blind eval | **OWNER_DECISION_REQUIRED / NOT_RUN** | Verification `ready()` stays `False` against Warden `567bad9` `http-observation.v1`; `--require-blind` exits `2` on synthetic demo | [decision-d05-joint-evidence-and-binding.md](decision-d05-joint-evidence-and-binding.md) | `KESTREL_INTEGRATED_POLICY_APPROVED=false` | Awaits joint `D05`/`D03` ratification & private labels | Joint peers & independent reviewer |

## Runtime and quality
- **Setup & Run:** `python -m venv .venv && pip install -r components/verification/requirements.lock && pip install --no-deps -e components/verification`; serve via `python -m uvicorn verification.api:create_app --factory --host 127.0.0.1 --port 8103`.
- **Tests / Lint / Warning:** `149 passed` (`components/verification/tests`) + `4 passed` (`benchmarks/tests`); `ruff check` `0` errors; `ruff format` `0` changes (`49 files`); `1` third-party Starlette `BlockingPortal` deprecation warning.
- **Safety Boundaries:** Zero direct target requests, zero secrets committed, `allow_fixture_source=False` enforced in integrated `WardenClient`, and config flag alone cannot enable integrated readiness against Warden `567bad9`.

## Measured value
- **V4 Comparative Benchmark (13 non-blind synthetic cases, `4` resources, matched `max_steps=10`, `0` LLM calls, `0 INR` spend):**
  - `kestrel_rule_only_full`: `TP=1, FP=0, FN=0, TN=5, inc_correct=6/6, unsupp_correct=1/1`, Precision `100.0% (1/1)`, Recall `100.0% (1/1)`, F1 `100.0% (2/2)`, `uncorr_promos=0`, Plans `4/4`, Calls `13`, `112.888 ms`.
  - `kestrel_change_aware`: `TP=1, FP=0, FN=0, TN=5, inc_correct=6/6, unsupp_correct=1/1`, Precision `100.0% (1/1)`, Recall `100.0% (1/1)`, F1 `100.0% (2/2)`, `uncorr_promos=0`, Plans `3/4`, Calls `12`, `2.341 ms`.
  - `eligible_deterministic_baseline`: `TP=1, FP=7 (0+6+1), FN=0, TN=5`, Precision `12.5% (1/8)`, F1 `22.2% (2/9)`, `uncorr_promos=7`, Plans `4/4`, Calls `13`, `0.027 ms`.
  - `naive_http200_prose_baseline`: `TP=1, FP=10 (3+6+1), FN=0, TN=2`, Precision `9.1% (1/11)`, F1 `16.7% (2/12)`, `uncorr_promos=7`, Plans `4/4`, Calls `13`, `0.022 ms`.
- **Component 20-Case Ablation & Latency ([v4-component-benchmarks.json](v4-component-benchmarks.json)):** `plan(10)=5.836 ms`, `plan(128)=16.410 ms`, `verify+triage=3.792 ms`, dedup `5.0x`; `kestrel_oracle` Precision `1.0 (4/4), FP=0` vs `eligible_deterministic_baseline` Precision `0.3636 (4/11), FP=7`.

## Joint remaining work
1. **Ojayit (`integration/warden`):** Confirm whether Warden will implement `D05-EVIDENCE` (`ownership-corroborated.v1`, controls, dual-source readback, reviewed run `revision`, `authorization_digest`), and confirm `D03-BINDING` (`plan_id` + `authorization_digest`).
2. **Prem (`integration/core`) & Mayank (`discovery`):** Ratify `D01` Compose scoped principals, `D02` shared `limits_ref`, `D03-BINDING`, `D05-EVIDENCE`, Discovery node/confidence alignment, and execute full-stack `compose.yaml` + CPython `3.12` + `G8` blind lab run before independent safety sign-off.

## Git
- Strictly on branch `integration/verification` from `52d81d4` (`d8ee9d1` ancestor); only `components/verification/` and `benchmarks/` changed; zero hidden labels/secrets/caches; push exclusively to `HEAD:refs/heads/integration/verification`.
# Final integration candidate addendum

`verification/review_v11.py` defines offline-only strict DTOs for the unratified
Option B authorization digest and proposed corroborated ownership measurement.
It is not imported by the active API, Warden client, readiness or triage.
Current `http-observation.v1` cannot establish ownership or trusted run
revision, and remains unsupported. Final-branch Verification tests: 152 passed.
D03/D05 owner and independent safety approvals remain pending.

