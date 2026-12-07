# Individual handoff | Kestrel Verification V4 Workstream

Owner: Yasharth | Assigned branch: `integration/verification` | Repository: `https://github.com/MayankAsutkar/kestrel-dast` | Baseline full SHA: `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9` | Tested pre-commit tree + verified commit/push SHA recorded in final git handoff response (`2026-12-07`).

Status: **`WORKSTREAM_READY` / `LOCAL_READY`**; integrated status: **`INTEGRATION_PENDING`** *(NOT `INTEGRATED_VERIFIED` or `COMPETITION_READY`; live multi-container integration and `D05` live evidence schema remain blocked pending peer ratification).*

## Scope
- **Owned paths modified/added:** `components/verification/` and root `benchmarks/` (benchmark harness only; zero hidden/private labels in Git). Zero edits to `controller/`, `discovery/`, `warden/`, `product/`, root `compose.yaml`, `contracts/`, or `docs/`.
- **Completed V3 & V4 IDs:** `Y-01`–`Y-06`, `Y-T01`–`Y-T12`, and V4 `V01`–`V06` (`evidence/requirements-matrix.md`).
- **P0 / P1 / P2 Coverage:**
  - **P0 (`default`):** `BI-01` (`ownership-v1`) fixture-supported (`fixture-ownership-measurements-v1`, `fixture-ownership-schema-v2`), graph-grounded SHA-256 `plan_digest` planning (`context-aware` endpoint tie-breaking), deterministic ownership proof (controls, provenance, freshness, dual read-back), deduplicated triage (`review_required` gate), revision-aware retest lifecycle, fail-closed `WardenClient`/`AsyncWardenClient`, scoped `KESTREL_SERVICE_PRINCIPALS_FILE`/`KESTREL_SERVICE_TOKENS` (`D01`), and trailing-`Z` UTC timestamps.
  - **P1 (`opt-in / internal`):** `BI-04` Fare Integrity & `BI-07` Refund Conservation gated behind `KESTREL_ENABLE_P1_MOCK=true` (`false` by default); bounded `model_suggestion_refs`; proof-carrying `proof_explanation` + `redact_bounded` + supplemental `synthetic_kbis` in `triage_decisions`; bounded V4 benchmark harness (`benchmarks/`).
  - **Unsupported (explicit):** `BI-02`, `BI-03`, `BI-05`, `BI-06`, `BI-08`–`BI-16` (`policies/catalogue.json`), live target execution, live Warden `http-observation.v1` proof coercion, and unscoped tokens in `integrated` mode.

## Interface
- **Contract text SHA-256:** `1df4c2bcc08c6b95dfa9953a60c10558d7ea01ef1d1beca0ed59e41b351f4892` (`01_CONTRACT_V1.md`).
- **Component Digests:** `Dockerfile` (`a2a3084bcd1b6de6c3a0509ba660603085027467515462f635aeadde9f463959`), `requirements.lock` (`4dddbc72e5b33f8c4c17cf63a8fa43c12aef11245f8b3a8ccbcaa4bb90e12996`), `policies/catalogue.json` (`12e38a2e43cfa2ecb185655ead4afcb72659825ae13e0b229a5846d24b179aa7`).
- **Producer/Consumer Endpoints (redacted examples):**
  - Inbound (`8103`): `GET /v1/health` → `{"mode":"standalone","revision":"verification-fixture-p0","contract_version":"1.0","readiness":true,"supported_capabilities":["fixture-ownership-measurements-v1"]}`; `GET /v1/capabilities` adds `evidence_schema_ids`; `POST /v1/plan` (expects `target_profile`, `graph_snapshot`, `limits`, optional `impact_set`, optional `model_suggestion_refs`); `POST /v1/verify` (expects `run_id`, `test_plan`, `evidence_refs`, `revision`); `POST /v1/retest-plan`; `POST /v1/retest-result`; `GET /v1/findings/{finding_id}` (`Authorization: Bearer <redacted>`).
  - Outbound (`WardenClient` → Warden `8104`): `GET /v1/health` (accepts both `readiness` and Warden `ready` on `200`/`503`), `GET /v1/capabilities` (accepts `supported_capabilities` and Warden `executable_capability_refs`), `GET /v1/evidence/{ref}` (raises `UnknownEvidenceSchema` for Warden `measurements.schema_id="http-observation.v1"`).
- **Decisions Reviewed (`evidence/decisions-d01-d07.md`):**
  - **D01:** Scoped `KESTREL_SERVICE_PRINCIPALS_FILE`/`KESTREL_SERVICE_TOKENS` implemented (`"*"` forbidden; integrated rejects unscoped token). Compose wiring pending Prem/Ojayit sign-off.
  - **D02 / D03:** `now_utc()` & planners emit trailing-`Z` UTC; `ResolvedScope` vs Warden `plan_binding` & immutable `limits_ref` registry pending Prem/Ojayit ratification (`KESTREL_INTEGRATED_POLICY_APPROVED=false`).
  - **D04:** Unproven/missing Warden receipts abstain cleanly (`inconclusive`).
  - **D05 (`BLOCKED` for live proof):** Discovery (`kind="endpoint"|"role"`, `confidence=None`) & Warden (`http-observation.v1` without controls/readback) fail closed (`insufficient_evidence` / `UnknownEvidenceSchema`) until Ojayit/Mayank/Prem ratify live schema.
  - **D06 / D07:** Verification preserves `readiness`/`supported_capabilities` (`51644fa` compatible), adapts `WardenClient` to Warden shapes, makes zero target connections, and stays unready in `integrated` mode until joint safety review.

## Evidence table
| Gate | Status | Exact command / exit code | Evidence path | Tested SHA / config | Fixture or actual | Reviewer |
| --- | --- | --- | --- | --- | --- | --- |
| Original V3 gate (`pytest`) | **PASS** (local) | `pytest components/verification/tests -v` → **exit 0** (`134 passed, 1 warning`) | `components/verification/evidence/verification-report.md` | `integration/verification` (`d8ee9d1` + V4 edits, Py `3.13.15`) | Local fixtures + offline doubles (`holdout/` historical regression) | Yasharth (self-tested) |
| V4 owner gate (`benchmarks/tests`, lint, format, smoke) | **PASS** (local) | `ruff format`, `ruff check`, `pytest benchmarks/tests -v` (`3 passed`), loopback Uvicorn smoke → **exit 0** | `benchmarks/results/v4-synthetic-benchmark.json`, `evidence/v4-component-benchmarks.json` | `KESTREL_MODE=standalone`, `KESTREL_ENABLE_P1_MOCK=false`, `KESTREL_INTEGRATED_POLICY_APPROVED=false` | Local fixtures & loopback ASGI/HTTP smoke | Yasharth (self-tested) |
| Historical holdout check | **PASS** (regression only) | `pytest -v -s components/verification/tests/holdout/` → **exit 0** (`18/18` observations) | `components/verification/tests/holdout/` (unmodified) | Historical regression fixture set (not blind V4) | Synthetic historical fixture | Prior baseline (re-run cleanly) |
| CPython 3.12 runtime | **NOT_RUN** | `py -0p` showed `3.14`, `3.13`, `3.11` only | `components/verification/README.md` | Host missing CPython `3.12` | Host limitation | N/A |
| Docker container build | **NOT_RUN** | `Get-Command docker` empty | `components/verification/Dockerfile` | Host missing Docker Engine | N/A | N/A |
| Combined integrated / G8 blind run | **INTEGRATION_PENDING / BLOCKED** | `--require-blind` exits `2` on synthetic demo | `benchmarks/evaluator_private/`, `evidence/decisions-d01-d07.md` | `KESTREL_INTEGRATED_POLICY_APPROVED=false` | Awaits joint lab & private labels | Joint peers & independent reviewer |

## Runtime and quality
- **Setup & Run:** `python -m venv .venv && pip install -r components/verification/requirements.lock && pip install --no-deps -e components/verification`; launch `uvicorn verification.api:create_app --factory --host 127.0.0.1 --port 8103`.
- **Docker:** `Dockerfile` (`python:3.12-slim`, non-root `kestrel`, `8103`), config SHA-256 `a2a3084bcd...`; build/run `NOT_RUN` on Docker-less host.
- **Test & Lint Counts:** `134 passed` (`components/verification/tests`) + `3 passed` (`benchmarks/tests`) + `18/18` historical holdout regression; `ruff check` `0` errors across all files; `ruff format` `0` changes needed.
- **Known Warning:** `1` third-party Starlette `TestClient` AnyIO `BlockingPortal` deprecation warning.
- **Dependencies & Licenses:** `fastapi==0.128.2` (`MIT`), `httpx==0.28.1` (`BSD-3-Clause`), `pydantic==2.13.5` (`MIT`), `uvicorn==0.48.0` (`BSD-3-Clause`), `pytest==9.0.2` (`MIT`), `hypothesis==6.170.28` (`MPL-2.0`), `ruff==0.17.6` (`MIT`). Zero GPL/AGPL deps; zero secrets committed; static AST scan confirms network imports restricted to `warden_client.py`.
- **Peer Tests vs Doubles:** Verified offline against Warden wire payloads mirroring `components/warden/warden/service.py`; live multi-container peer execution not yet run.

## Measured value
- **V4 Comparative Synthetic Benchmark (`12` non-holdout cases, matched `Limits` / scope, `0` LLM calls, `0 INR` spend, CPython `3.13.15`):**
  - `kestrel_rule_only_full`: `TP=1, FP=0, FN=0, TN=5, inconclusive_correct=6/6`, Precision `1.0 (1/1)`, Recall `1.0 (1/1)`, F1 `1.0 (2/2)`, `uncorroborated_promotions=0`, Plans `4/4` (`100.0%`).
  - `kestrel_change_aware`: `TP=1, FP=0, FN=0, TN=5, inconclusive_correct=6/6`, Precision `1.0 (1/1)`, Recall `1.0 (1/1)`, F1 `1.0 (2/2)`, `uncorroborated_promotions=0`, Plans `3/4` (`75.0%`).
  - `eligible_deterministic_baseline`: `TP=1, FP=6 (0+6), FN=0, TN=5`, Precision `0.1429 (1/7)`, Recall `1.0 (1/1)`, F1 `0.2500 (2/8)`, `uncorroborated_promotions=6`.
  - `naive_http200_prose_baseline`: `TP=1, FP=9 (3+6), FN=0, TN=2`, Precision `0.1000 (1/10)`, Recall `1.0 (1/1)`, F1 `0.1818 (2/11)`.
- **Component 20-Case Ablation & Microbenchmarks (`v4-component-benchmarks.json`):** `plan(10)=5.763 ms`, `plan(128)=15.910 ms`, `verify+triage=4.304 ms`, deduplication `5.0x` (`50 -> 10`), `kestrel_oracle` `Precision=1.0 (4/4), FP=0` vs `eligible_deterministic_baseline` `Precision=0.3636 (4/11), FP=7`.
- **Limitations:** Synthetic workloads only (`label_origin="synthetic_demo"`); zero-denominator ratios stay `None`/`N/A`; reference baselines are constructed local heuristics, not all commercial scanners.

## Joint remaining work
1. **Ojayit (Warden) + Mayank (Discovery) + Prem (Controller):** Ratify `D01` principals deployment, `D02` shared `limits_ref` registry, `D03` canonical `ResolvedScope` vs `plan_binding` digest, and `D05` live `ownership-corroborated.v1` evidence + Discovery node/confidence taxonomy (`endpoint`/`role` vs `protected_resource`/`governed_by`).
2. **Whole Team + Independent Reviewer:** Execute combined `compose.yaml` integration run, verify `G1`–`G7`, build/test Docker on Python 3.12, and run independent evaluator `--require-blind` benchmark (`G8`) using private labels before approving `KESTREL_INTEGRATED_POLICY_APPROVED=true` or merging to `main`.

## Git
- **Branch & Path Scope:** Committed strictly on `integration/verification` from `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9` covering ONLY `components/verification/` and `benchmarks/`. Never merged into `main`.
- **Secrets / Cleanliness:** Verified zero `.env`, `.sqlite3`, `.venv`, `__pycache__`, or private blind labels staged; exact commit message, local SHA, remote SHA (`git ls-remote`), and `git push` exit status included in handoff summary after push.
