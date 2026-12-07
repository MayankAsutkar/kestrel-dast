# CHECKPOINT — Kestrel 2.0 Verification V4 Integration Workstream

- **Last Updated:** 2026-12-07T09:25:00+05:30
- **Owner / Assigned Branch:** Yasharth / `integration/verification`
- **Repository:** `https://github.com/MayankAsutkar/kestrel-dast`
- **Mandatory Baseline SHA:** `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9`
- **Owned Writable Paths:** `components/verification/`, `benchmarks/` (harness only, zero hidden labels)
- **Contract Version:** `1.0` (`01_CONTRACT_V1.md` + `02_CONTRACT_INTEGRATION.md`, contract SHA-256 `1df4c2bcc08c6b95dfa9953a60c10558d7ea01ef1d1beca0ed59e41b351f4892`)
- **Workstream Status:** **`WORKSTREAM_READY` / `LOCAL_READY`** (`INTEGRATION_PENDING`; **not** `INTEGRATED_VERIFIED` or `COMPETITION_READY`)

## 1. Completed V3 Baseline + V4 Integration Deliverables (`V01`–`V06`)

- **V01 (V3 Preservation & Regressions):** Preserved all 132 V3 baseline tests and extended component coverage to **134 tests** (`tests/`), classifying historical `tests/holdout/` accurately as historical regression data (`18/18` observations) rather than fresh blind evaluation.
- **V02 (Interface Audit, Scoped Auth & Context Prioritization):**
  - Audited merged peers (`controller`, `discovery`, `warden`, `product` at `d8ee9d1` plus `origin/integration/core` `51644fa`) in `evidence/interface-compatibility-report.md` and `evidence/decisions-d01-d07.md`.
  - Closed `D01` locally in `verification/api.py`: added `KESTREL_SERVICE_PRINCIPALS_FILE` and `KESTREL_SERVICE_TOKENS` supporting SHA-256 `token_sha256` digests, explicit `targets` + optional `runs` scoping, strict `"*"` wildcard rejection, and integrated readiness enforcement (rejecting unscoped `KESTREL_SERVICE_TOKEN` in `mode="integrated"`).
  - Normalized `contracts.now_utc()`, `planning.py`, and `invariants_p1.py` timestamp emission to trailing-`Z` UTC (`Z`) for Warden `parse_ts` compatibility while preserving exact bytes of caller `TestPlan.expires_at`.
  - Added context-aware endpoint tie-breaking in `planning.py` (`auth_exposure="not_required"` and `classification in {"shadow", "zombie"}` prioritized within equal reviewed `impact` tier without bypassing reviews).
- **V03 (Fail-Closed Warden Client & Sanitized Explanations):**
  - Updated `verification/warden_client.py` (`WardenClient` & `AsyncWardenClient`) to strictly adapt Warden's `/v1/health` (`ready` + HTTP `503`), `/v1/capabilities` (`executable_capability_refs`), and plural `measurements` (`schema_id`), rejecting conflicting boolean/capability fields and raising `UnknownEvidenceSchema` for unreviewed Warden `http-observation.v1` observations (never coercing HTTP status codes into proof).
  - Added `triage.redact_bounded` credential/Bearer/JWT sanitization and corroboration counts in `explain_decision`.
- **V04 (Revision-Aware Retests & Fail-Closed Lifecycle):** Preserved deterministic `retest.py` + `triage.py` revision lineage and integrated `503` fail-closed readiness.
- **V05 (Bounded V4 Benchmark Harness `benchmarks/`):**
  - Fixed zero-denominator metrics in `evidence/run_benchmarks.py` and built `benchmarks/` (`metrics.py`, `harness.py`, `cli.py`, `synthetic_fixture/`, `evaluator_private/README.md`, `tests/test_harness.py`) enforcing `None`/`N/A` on `0` denominators, external blind label isolation (`.gitignore` + path guard + `--require-blind`), matched-budget comparisons (`eligible_deterministic_baseline` vs `kestrel_rule_only_full` vs `kestrel_change_aware`), `0` LLM calls, and `0` INR external spend.
- **V06 (Verification, Evidence & Handoff):** Updated `README.md`, `.env.example`, `evidence/requirements-matrix.md`, `evidence/verification-report.md`, and `evidence/handoff.md` (`10_HANDOFF_TEMPLATE.md` format).

## 2. Final Verified Checks & Measurements (To Be Re-Verified After Final Doc Edit)

- Component tests (`components/verification/tests/`): `134 passed` (`CPython 3.13.15`).
- Benchmark harness tests (`benchmarks/tests/`): `3 passed`.
- Ruff format & lint (`components/verification` & `benchmarks`): `0` errors.
- Host gaps explicitly preserved as `NOT_RUN`: CPython `3.12` (host has `3.14`, `3.13`, `3.11`) and Docker `docker build` (Docker Engine absent on host).

## 3. Active Integration Blockers (Honest Disclosure)

1. **`D05` Evidence & Discovery Schema Gap (`BLOCKED` for live integrated proof):** Discovery emits `kind="endpoint"|"role"`, `confidence=None`; Warden emits `http-observation.v1` without dual-source readback or controls. Verification stays fail-closed (`KESTREL_INTEGRATED_POLICY_APPROVED=false`) until peers converge cleanly.
2. **`D01`–`D03`, `D07` Pending Ratification & Joint Containment (`G1`–`G8`):** Live integrated Docker Compose stack and independent blind evaluation against real lab targets remain `INTEGRATION_PENDING` / `NOT_RUN`.
