# Interface Compatibility Report — Verification (`8103`)

- **Owner:** Yasharth (`integration/verification`)
- **Baseline SHA:** `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9`
- **Normative Reference:** `references/V3/01_CONTRACT_V1.md` (SHA-256 `1df4c2bcc08c6b95dfa9953a60c10558d7ea01ef1d1beca0ed59e41b351f4892`)
- **Peer Candidate Reference Inspected:** `origin/integration/core` (`51644fade2bd1da7fa0583b57884ed39ae1dfe58`, including `docs/integration/REQUEST_YASHARTH.md`, `DECISIONS.md`, `components/controller/controller/compatibility.py`)
- **Status:** First integration checkpoint prior to code modifications. Affected unratified integrated paths remain fail-closed.

---

## 1. Summary of Cross-Component Mismatches

| ID | Boundary | Observed Producer / Consumer Mismatch | Severity | Owner(s) | Safe Status |
| --- | --- | --- | --- | --- | --- |
| **M-01** | Controller ↔ Verification (`/v1/plan`, `/v1/verify`, `/v1/retest-result`) | On `d8ee9d1`, `controller/orchestration.py:1038,1201` sends `suggestion_refs` and `plan`, whereas `verification/contracts.py:158,163,211` requires `model_suggestion_refs` and `test_plan`. Prem's `integration/core` (`51644fa`) already added `controller/compatibility.py:wire_payload` adapting these aliases. | Medium | Prem / Yasharth | Adapted in `51644fa`; keep Verification strict (`extra="forbid"`) |
| **M-02** | Controller / Warden ↔ Verification (`/v1/health`, `/v1/capabilities`) | Verification emits `readiness: bool` and `supported_capabilities: list[Ref]` with HTTP `200` (`api.py:216-231`). Controller (`d8ee9d1` `controller/api.py:221`), Discovery (`discovery/api.py:154`), Warden (`warden/service.py:173,205`), and Product (`schemas.py:71`) use `ready: bool` (Warden returns HTTP `503` on `/v1/health` when unready, omits `ready` on `/v1/capabilities`, and uses `executable_capability_refs`). Prem's `51644fa` `compatibility.peer_is_ready("verification")` expects Verification's `readiness`. | High | Yasharth / Ojayit / Prem | **Fix in `WardenClient`:** accept Warden's `ready`/`executable_capability_refs` + `503` health envelope cleanly without breaking Verification's own `readiness` output expected by `51644fa` |
| **M-03** | Verification ← Warden (`GET /v1/evidence/{evidence_ref}`) | `warden/service.py:663` returns `{"record": ..., "measurements": {"schema_id": "http-observation.v1", "status_code": ..., ...}}` (plural `measurements`, no controls, no dual readback, no `plan_digest`). Verification (`core.py:33`, `warden_client.py:74`) expects `{"record": ..., "measurement": OwnershipMeasurement}` (`schema_ref: "fixture-ownership-schema-v2"`). Also `warden/service.py:466` populates `record.revision` from target response `app_revision` (`"unknown"` when absent) rather than reviewed run revision. | **Blocker (D05)** | Ojayit / Yasharth | **Fail closed (`UnknownEvidenceSchema` / `unsupported_evidence_schema`):** never coerce `measurements` or HTTP status into deterministic proof |
| **M-04** | Discovery → Verification (`GraphSnapshot` & `ImpactSet`) | `discovery/catalog.py:53-70` produces `Node(kind="endpoint"|"role", confidence=None)`, `Edge(relation="observed_role", confidence=None)`, `capability_refs=[]`. Verification `planning.py:153-200` requires grounded `Node(kind="protected_resource"|"policy", confidence>0)`, `Edge(relation="governed_by")`, non-empty `capability_refs`, and matching `FixtureReview`. | **Blocker (D05)** | Mayank / Yasharth / Ojayit | **Fail closed:** raw Discovery snapshots safely return `unsupported_capability` / `insufficient_evidence` rather than inventing plans |
| **M-05** | Service Identity & Scoped Credentials (`D01`) | `verification/api.py:100-108` defaults to env `KESTREL_SERVICE_TOKEN` (unscoped global principal) when running via CLI/Docker, whereas `tokens=` dict was Python-kwarg-only. `warden/auth.py` uses JSON principals file (`KESTREL_WARDEN_PRINCIPALS_FILE`) with SHA-256 token digests and explicit target lists. | High | Yasharth / Prem / Ojayit | **Fix locally:** add env/file scoped principal configuration (`KESTREL_SERVICE_PRINCIPALS_FILE` / `KESTREL_SERVICE_TOKENS`) with no wildcard `"*"` targets |
| **M-06** | Canonical Plan Binding & Timestamp Format (`D02`, `D03`) | Verification `planning.py:37-86` (`binding_version="fixture-2"`) binds `ResourcePolicy`, `graph_digest`, `review_digest`; Warden `warden/policy.py:225-248` (`binding_version="1"`) binds `policy.digest`, `limits.revision/digest`, `capability.digest`. Additionally `warden/contracts.py:29-32` rejects `+00:00` UTC timestamps (requires trailing `Z`), whereas `verification/contracts.py:now_utc()` emits `+00:00`. | **Blocker (D02/D03)** | Ojayit / Yasharth / Prem | Normalize `now_utc()` to `Z` for outgoing timestamps while retaining exact input string bytes in `Binding`; keep integrated approval disabled until `D02/D03` ratified |
| **M-07** | Controller ↔ Verification `Finding.status` & `VerifyResponse` | `verification/api.py` returns `candidate`/`review_required` (never `confirmed` on fixture evidence). `controller/orchestration.py:1232-1240` rejects `finding.status == "confirmed"` unless `VerifyResponse.status in {"confirmed", "verified_violation"}`, while `VerifyResponse` literal in `verification/contracts.py:224-232` omits `"confirmed"` (fixture safety guard). Product `schemas.py:167` & `metrics.py:26` treat ONLY `"confirmed"` as positive TP in live scoring. | Low (aligned for P0 fixture mode) | Prem / Yasharth / Tanishka | Keep `"confirmed"` gated behind ratified integrated live proof (never emitted for fixtures) |

---

## 2. Per-Endpoint Contract Audit

All Verification endpoints enforce `Authorization: Bearer <token>`, `schema_version == "1.0"`, `MAX_BODY_BYTES = 262,144`, strict JSON parsing (rejecting duplicate keys and `NaN`/`Infinity`), and `extra="forbid"` Pydantic models.

### 2.1 `GET /v1/health`
- **Implementation & Tests:** `components/verification/verification/api.py:216-226`, `tests/test_verification.py:125,151`, `tests/test_warden_client.py`
- **Request:** Bearer auth header, no body.
- **Response (`200 OK`):** `Envelope[Health]`, where `Health = {mode: "standalone"|"integrated"|"unknown", revision: Ref, contract_version: "1.0", readiness: bool, supported_capabilities: list[Ref]}`.
- **Auth & Error Mapping:** `401 unauthenticated` if missing/invalid token. Returns `200` with `readiness: false` when `mode == "integrated"` without approved config (`51644fa:integration/tests/test_compatibility.py` depends on this `200` + `readiness: false` behavior).
- **Redacted Example:**
  ```json
  {"schema_version":"1.0","request_id":"r-1","data":{"mode":"standalone","revision":"verification-fixture-p0","contract_version":"1.0","readiness":true,"supported_capabilities":["fixture-ownership-measurements-v1"]}}
  ```

### 2.2 `GET /v1/capabilities`
- **Implementation & Tests:** `components/verification/verification/api.py:228-233`, `tests/test_p1_invariants.py:118-145`
- **Response (`200 OK`):** `Envelope[Capabilities]` (`Health` + `evidence_schema_ids: list[Ref]`). Default P0 advertises `["fixture-ownership-measurements-v1"]` and `["fixture-ownership-schema-v2"]`; `KESTREL_ENABLE_P1_MOCK=true` adds `BI-04` and `BI-07` mock capabilities/schemas.
- **Mismatch vs Normative Contract / Warden:** Warden omits `ready`/`readiness` and uses `executable_capability_refs`; Controller (`d8ee9d1`) checked `ready`, fixed in `51644fa` via `compatibility.peer_is_ready`.

### 2.3 `POST /v1/plan`
- **Implementation & Tests:** `components/verification/verification/api.py:278-295`, `verification/planning.py`, `tests/test_binding.py`, `tests/test_http_security_and_contracts.py`
- **Headers:** `Authorization: Bearer ...`, `Idempotency-Key` (`1..200` non-blank chars, scoped to `caller.principal + operation`).
- **Request `data` (`PlanInput`):** `run_id`, `target_profile` (`TargetProfile`), `graph_snapshot` (`GraphSnapshot`), `limits` (`Limits`), optional `impact_set` (`ImpactSet | null`), optional `model_suggestion_refs` (`list[Ref]`, max `20`).
- **Response (`200 OK`, `PlanResponse`):** `{plans: list[TestPlan], unsupported_refs: list[Ref], reason_codes: list[Ref]}`.
- **Binding, Limits & Expiry:** Binds `run_id`, `identity_ref`, `revision`, `revision_index`, `ResourcePolicy`, `snapshot_at`, `graph_digest`, `review_digest`, `policy_revision`, `limits_revision`, `limits_digest`, and `expires_at` (`min(target.expires_at, limits.deadline_at, review.expires_at)`). Caps candidates at `min(limits.max_steps, limits.max_requests, 20)` per run across `run_plans`.
- **Error Mapping:** `400 invalid_schema`, `401 unauthenticated`, `403 denied` (caller scope), `409 conflict` (idempotency mismatch or retest review misuse), `409 expired` (replay after revocation/expiry), `503 dependency_unavailable` (unready integrated mode or DB fault).
- **Mismatch:** `d8ee9d1` Controller sent `suggestion_refs` instead of `model_suggestion_refs` (adapted in `51644fa`); Discovery emits `kind="endpoint"|"role"` instead of `protected_resource`/`policy`.

### 2.4 `POST /v1/verify`
- **Implementation & Tests:** `components/verification/verification/api.py:310-370`, `verification/core.py`, `tests/test_proof.py`, `tests/test_warden_double.py`
- **Request `data` (`VerifyInput`):** `run_id`, `test_plan` (`TestPlan`), `evidence_refs` (`list[Ref]`, max `20`), `revision` (`Ref`).
- **Response (`200 OK`, `VerifyResponse`):** `{finding: Finding | null, status: "candidate"|"review_required"|"reopened"|"not_observed"|"inconclusive"|"unsupported"|"blocked", reason_code: Ref}`.
- **Provenance & Validation:** Verifies active binding + matching review digest, `source == "test_fixture"`, exact `(run_id, revision, target_ref, plan_id, oracle_ref, resource_ref, identity_ref, snapshot_ref, plan_digest)`, unique `audit_refs` & `provenance_refs` covering primary + readback sources, `artifact_digest`, `issued <= observed <= recorded <= now`, `control_outcome == "pass"`, `authentication_valid`, positive/negative controls, and distinct-source read-back agreement.
- **Mismatch:** `d8ee9d1` Controller sent `plan` instead of `test_plan` (adapted in `51644fa`). Warden's `/v1/evidence/{ref}` uses plural `measurements` (`http-observation.v1`), which cannot satisfy Verification's dual-control corroborated schema (`M-03`).

### 2.5 `POST /v1/retest-plan` & `POST /v1/retest-result`
- **Implementation & Tests:** `components/verification/verification/api.py:372-394`, `verification/retest.py`, `tests/test_retest.py`, `tests/test_standalone_demo.py`
- **`/v1/retest-plan` Request (`RetestPlanInput`):** `finding` (`Finding`), `graph_snapshot`, `target_profile`, `limits` → `PlanResponse`. Requires matching stored `current_head`, newer `revision`, newer `snapshot_ref` & `created_at`, single active approved retest review with `retest_finding_id == finding.finding_id`, `review.run_id != old.run_id`, `review.revision_index > head.revision_index`, and identical property (`_same_property`).
- **`/v1/retest-result` Request (`RetestResultInput`):** `finding` (`Finding`), `test_plan` (`TestPlan`), `evidence_refs` (`list[Ref]`), `revision` (`Ref`) → `RetestResult` (`outcome`: `"fixed"|"still_present"|"inconclusive"|"blocked"`).
- **Retest Retry Semantics:** Exact retries re-check active authorization and head lineage rather than returning stale cached success after revocation or superseding updates.
- **Mismatch:** `d8ee9d1` Controller sent `plan` instead of `test_plan` to `/v1/retest-result` (adapted in `51644fa`).

### 2.6 `GET /v1/findings/{finding_id}`
- **Implementation & Tests:** `components/verification/verification/api.py:396-410`, `tests/test_finding_api.py`, `tests/test_http_security_and_contracts.py`
- **Validation & Auth:** Validates `finding_id` against `Ref` (`400 invalid_schema` if malformed), requires active plan binding (`404 not_found` if absent or revoked), checks caller `target_ref` and `run_id` scope (`403 denied`).
- **Response (`200 OK`):** `Envelope[Finding]`. High severity (`sensitive`) enforces `status="review_required"`; `confidence` stays `null`; `owner_ref` stays `null` when unknown.
- **Peer Compatibility:** Matches Controller `orchestration.Finding` and Product `schemas.Finding` field-for-field.

### 2.7 Verification ← Warden Evidence Interface (`WardenClient` / `AsyncWardenClient`)
- **Consumer Implementation:** `components/verification/verification/warden_client.py`
- **Producer Implementation:** `components/warden/warden/api.py:127-136,199-203`, `components/warden/warden/service.py:158-209,655-664`
- **Mismatches Observed:**
  1. `GET /v1/health` producer uses `ready` + HTTP `503` when unready; client checked `readiness` + HTTP `200` only.
  2. `GET /v1/capabilities` producer uses `executable_capability_refs` without `ready`; client checked `supported_capabilities` + `readiness`.
  3. `GET /v1/evidence/{evidence_ref}` producer returns `{"record": ..., "measurements": {"schema_id": "http-observation.v1", ...}}`; client checked `measurement.schema_ref` (`fixture-ownership-schema-v2`).
  4. Producer `record.revision` uses target `app_revision` (`"unknown"` fallback) rather than reviewed run revision.
