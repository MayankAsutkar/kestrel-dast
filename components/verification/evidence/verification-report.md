# Verification Evidence, Benchmarks & Issue #6 Report — Kestrel 2.0

- **Owner / Branch:** Yasharth / `integration/verification`
- **Repository:** `https://github.com/MayankAsutkar/kestrel-dast` (Issue `#6`)
- **Baseline Commit SHA:** `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9` (checked against combined `origin/feature/controller` `492dfab` & `origin/integration/warden` `567bad9`/`aeda8ac`)
- **Report Date:** `2026-12-07`
- **Issue #6 Status:** **`OWNER_DECISION_REQUIRED`** *(fail-closed local adapters, integrated evidence wiring, and compatibility/benchmark verification are implemented, while live ownership proof cannot be activated until Ojayit, Prem, Mayank, and an independent safety reviewer ratify `D05-EVIDENCE` & `D03-BINDING`).*
- **Component Readiness Verdict:** **`WORKSTREAM_READY` / `LOCAL_READY`** and **`INTEGRATION_PENDING`** *(NOT `INTEGRATED_VERIFIED` or `COMPETITION_READY`).*

---

## 1. Issue #6 Status Breakdown

### 1.1 Actual Problem Observed (`492dfab` + `567bad9`)
1. Warden (`567bad9`, W-D09) now aligns `/v1/health` (`readiness`, `200`/`503`), `/v1/capabilities` (`supported_capabilities`, `evidence_schema_ids`), and singular `{"record": ..., "measurement": ...}` with `"schema_ref"` and Ref-clean `provenance_refs`.
2. **Remaining Blockers:** Warden's `"http-observation.v1"` contains only single-request HTTP observation metrics (`status_code`, `content_type`, `body_bytes`, `truncated`, `redirect_blocked`, `allowlisted_fields_present`), emits target `app_revision or "unknown"` as `record.revision`, lacks positive/negative/auth control booleans and dual-source readback corroboration, and uses Warden `plan_binding` (`PolicyDecision.plan_digest`) which structurally differs from Verification `ResolvedScope` `plan_digest`. Meanwhile `discovery` (`eb34064`) still emits `endpoint`/`role` nodes (`confidence=None`) with empty `capability_refs`.

### 1.2 Verification-Owned Changes Implemented
- [warden_client.py](file:///D:/Downloads/KESTREL/kestrel-dast-v4/components/verification/verification/warden_client.py): Validates `Envelope` + `EvidenceRecord`, supports Warden `567bad9` contract shapes (`200`/`503`) alongside legacy shapes, rejects conflicting booleans/lists, and raises `UnknownEvidenceSchema` on `"http-observation.v1"`.
- [api.py](file:///D:/Downloads/KESTREL/kestrel-dast-v4/components/verification/verification/api.py), [repository.py](file:///D:/Downloads/KESTREL/kestrel-dast-v4/components/verification/verification/repository.py), [retest.py](file:///D:/Downloads/KESTREL/kestrel-dast-v4/components/verification/verification/retest.py): Wired `_integrated_evidence_loader` into `/v1/verify` and `/v1/retest-result` when `mode == "integrated"` (`allow_fixture_source=False`, zero SQLite `fixtures` fallback, zero P1 mock execution in integrated mode). Config flag `KESTREL_INTEGRATED_POLICY_APPROVED=true` alone cannot pass `ready()` against Warden `567bad9` because `verify_ready()` checks approved ownership capabilities & schemas.
- [test_warden_compatibility_v4.py](file:///D:/Downloads/KESTREL/kestrel-dast-v4/components/verification/tests/test_warden_compatibility_v4.py): Added 15 new compatibility tests covering Warden `567bad9` `200`/`503`/capabilities/`http-observation.v1` rejection, integrated no-fixture fallback & `test_fixture` rejection, Controller `wire_payload` field aliases (`test_plan`/`model_suggestion_refs`), valid violations, missing controls, missing/conflicting corroboration, wrong revision/target/run/digest/tampered digests, stale timestamps, legitimate shared exceptions, and revoked/blocked retests.
- [benchmarks/metrics.py](file:///D:/Downloads/KESTREL/kestrel-dast-v4/benchmarks/metrics.py), [benchmarks/harness.py](file:///D:/Downloads/KESTREL/kestrel-dast-v4/benchmarks/harness.py), [cases.json](file:///D:/Downloads/KESTREL/kestrel-dast-v4/benchmarks/synthetic_fixture/cases.json), [labels.synthetic.json](file:///D:/Downloads/KESTREL/kestrel-dast-v4/benchmarks/synthetic_fixture/labels.synthetic.json): Added explicit separate `unsupported` metrics, wall-clock `duration_ms`, plan/call counters across all systems, exact F1 algebra test, and a 13th synthetic scenario validating `http-observation.v1` fail-closed `unsupported` rejection vs baseline false positives.
- **Joint Proposal & Compatibility Audit:** [interface-compatibility-report.md](interface-compatibility-report.md), [decision-d05-joint-evidence-and-binding.md](decision-d05-joint-evidence-and-binding.md), [decisions-d01-d07.md](decisions-d01-d07.md).

---

## 2. Verified Commands, Tests, Linting & Runtime Checks

Measured on **Windows (`win32`)**, **CPython 3.13.15** (`.venv\Scripts\python.exe`):

1. **Ruff formatting & linting (`components/verification` & `benchmarks`):**
   - `ruff format components/verification benchmarks` → `49 files left unchanged` (`exit 0`)
   - `ruff check components/verification benchmarks` → `All checks passed!` (`0` errors, `exit 0`)
2. **Verification Test Suite (`components/verification/tests`):**
   - `pytest components/verification/tests -v` → **`149 passed, 0 failed, 0 skipped, 1 warning in 10.91s`** (`exit 0`; warning: Starlette `TestClient` AnyIO `BlockingPortal` deprecation).
   - Breakdown: `148` non-holdout unit/property/contract/security/P1/Warden-adapter/compatibility/double/demo tests + `1` historical holdout regression test (`tests/holdout/test_ownership_holdout.py`).
   - **Local Doubles vs Integrated Services:** All HTTP/ASGI compatibility tests execute offline against local strict DTO mirrors of Warden `567bad9` and Controller `492dfab` (zero target requests, zero live multi-container orchestration).
3. **V4 Benchmark Harness Tests (`benchmarks/tests`):**
   - `pytest benchmarks/tests -v` → **`4 passed, 0 failed, 0 skipped in 0.83s`** (`exit 0`).
4. **Historical Ownership Regression Check (`tests/holdout/`):**
   - Strictly classified as **historical regression data** (NOT fresh blind V4 evaluation). Executed earlier cleanly: `1 passed` (`18/18` observations: `2` violation, `4` secure, `12` inconclusive).
5. **CPython `3.12` & Docker Container Build:**
   - **`NOT_RUN`** on this host (`py -0p` lists `3.14`, `3.13`, `3.11`; `Get-Command docker` empty).

---

## 3. Reproducible Benchmark Results (`synthetic_demo`, 0 LLM Calls, 0 INR Cost)

### 3.1 V4 Bounded Harness Comparison (`benchmarks/cli.py`, 13 Non-Holdout Cases)
Workload ([cases.json](../../benchmarks/synthetic_fixture/cases.json), [labels.synthetic.json](../../benchmarks/synthetic_fixture/labels.synthetic.json)): `1` violation, `5` secure (including shared/delegated exceptions and misleading summary text), `6` inconclusive (failed controls, invalid auth, missing/conflicting readback, wrong run, stale timestamp), `1` unsupported (`http-observation.v1`), across `4` resources (`max_steps=10`, identical authorized snapshots):

| System | TP | FP (`sec+inc+uns`) | FN | TN | Inc. Correct | Unsupp. Correct | Precision | Recall | F1 | Uncorr. Promos | Plans | Calls | Time (ms) |
| --- | ---: | --- | ---: | ---: | ---: | ---: | --- | --- | --- | ---: | --- | ---: | ---: |
| `kestrel_rule_only_full` | 1 | 0 (`0+0+0`) | 0 | 5 | 6 / 6 | 1 / 1 | `1.0000` (`1/1`) | `1.0000` (`1/1`) | `1.0000` (`2/2`) | 0 | `4/4` | 13 | `112.888` |
| `kestrel_change_aware` | 1 | 0 (`0+0+0`) | 0 | 5 | 6 / 6 | 1 / 1 | `1.0000` (`1/1`) | `1.0000` (`1/1`) | `1.0000` (`2/2`) | 0 | `3/4` | 12 | `2.341` |
| `eligible_deterministic_baseline` | 1 | 7 (`0+6+1`) | 0 | 5 | 0 / 6 | 0 / 1 | `0.1250` (`1/8`) | `1.0000` (`1/1`) | `0.2222` (`2/9`) | 7 | `4/4` | 13 | `0.027` |
| `naive_http200_prose_baseline` | 1 | 10 (`3+6+1`) | 0 | 2 | 0 / 6 | 0 / 1 | `0.0909` (`1/11`) | `1.0000` (`1/1`) | `0.1667` (`2/12`) | 7 | `4/4` | 13 | `0.022` |

### 3.2 Component Microbenchmarks & 20-Case Ablation ([v4-component-benchmarks.json](v4-component-benchmarks.json))
Measured via `components/verification/evidence/run_benchmarks.py --label v4-issue6`:
- `plan()` scaling `p50`: `10` = `5.836 ms` (`169.3/s`), `50` = `12.453 ms` (`78.9/s`), `100` = `15.105 ms` (`65.3/s`), `128` = `16.410 ms` (`61.4/s`).
- SQLite / verify / retest `p50`: `store_plans(20)` = `4.985 ms`, `evidence(20)` = `3.487 ms`, `verify+triage` = `3.792 ms`, `retest` = `16.824 ms`, dedup = `5.0x` (`50 -> 10`), peak `tracemalloc` = `1006.7 KiB`.
- 20-case ablation (`4` violation, `8` secure, `8` inconclusive): `kestrel_oracle` `Precision=1.0 (4/4), Recall=1.0 (4/4), F1=1.0, FP=0` vs `eligible_deterministic_baseline` `Precision=0.3636 (4/11), FP=7, false_secure_on_inconclusive=1` vs `naive_http200_prose_baseline` `Precision=0.2353 (4/17), FP=13`.
- **Disclosures:** All benchmarks used local constructed synthetic fixtures; baseline heuristics are local references and do not represent commercial DAST scanners; zero-denominator ratios stay `None`/`N/A`.

---

## 4. Remaining Peer Actions Required to Resolve Issue #6
- **From Ojayit (`integration/warden`):** Agree & implement `D05-EVIDENCE` (`ownership-corroborated.v1` probe capability with positive/negative/auth controls, dual-source distinct read-back timestamps/provenance, reviewed run `revision`, and `authorization_digest`).
- **From Prem (`integration/core`) & Joint Owners:** Ratify `D01` Compose principals, `D02` shared `limits_ref` registry, `D03-BINDING` (`plan_id` + `authorization_digest`), `D05-EVIDENCE`, and run integrated Compose + CPython `3.12` + `G8` blind evaluation with independent safety review before setting `KESTREL_INTEGRATED_POLICY_APPROVED=true`.
