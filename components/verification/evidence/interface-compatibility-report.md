# Interface Compatibility Report — Verification (`8103`) & Issue #6 Matrix

- **Owner:** Yasharth (`integration/verification`)
- **V4 Baseline SHA:** `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9`
- **Combined Peer Head Inspected:** `origin/feature/controller` (`492dfab`, merging `integration/core` `51644fa`, `integration/product` `f0a40ce`, `integration/verification` `52d81d4`, `integration/warden` `aeda8ac` / `567bad9`), plus `origin/feature/discovery` (`eb34064`)
- **Normative V3 Text SHA-256:** `1df4c2bcc08c6b95dfa9953a60c10558d7ea01ef1d1beca0ed59e41b351f4892` (`01_CONTRACT_V1.md`)
- **Issue #6 Classification:** **`OWNER_DECISION_REQUIRED`** *(fail-closed local compatibility & integration plumbing implemented; live ownership proof stays disabled until `D01`–`D03` & `D05` joint sign-off).*

---

## 1. Status of Previously Reported Mismatches Since `52d81d4`

| ID | Boundary | Change Observed on `origin/integration/warden` (`567bad9`) / `492dfab` | Current Verification Handling | Status |
| --- | --- | --- | --- | --- |
| **M-01** | Controller ↔ Verification (`/v1/plan`, `/v1/verify`, `/v1/retest-result`) | Controller `compatibility.py:wire_payload` (`51644fa` / `492dfab`) maps `plan -> test_plan` and `suggestion_refs -> model_suggestion_refs`. | Strict `extra="forbid"` DTOs preserved; tested directly in `test_warden_compatibility_v4.py`. | **Adapted by Controller** |
| **M-02** | Warden ↔ Verification (`/v1/health`, `/v1/capabilities`) | **Changed in `567bad9`:** Warden now emits exact contract fields `readiness`, `supported_capabilities`, and `evidence_schema_ids` (still `503` when `/v1/health` is unready; diagnostics moved to `/v1/health/details` with `403` for `verifier`). | `WardenClient` & `AsyncWardenClient` validate exact `567bad9` payloads (`200`/`503`) AND keep fallback compatibility with legacy `ready`/`executable_capability_refs` while rejecting conflicts. | **Compatible in Shape; Ready Gate Preserved** |
| **M-03** | Warden → Verification (`GET /v1/evidence/{ref}`) | **Partially changed in `567bad9` (W-D09):** Warden now returns singular `{"record": ..., "measurement": ...}`, uses `"schema_ref"`, and uses Ref-clean `provenance_refs` (no `@`). **However**, `measurement.schema_ref` is still `"http-observation.v1"` without ownership semantics, controls, dual read-back, or matching run `revision`. | `WardenClient` validates `EvidenceRecord` and raises `UnknownEvidenceSchema` for `http-observation.v1`; `/v1/verify` returns `status="unsupported", reason_code="unsupported_evidence_schema"`. Zero prose/status coercion. | **`OWNER_DECISION_REQUIRED` (`D05`)** |
| **M-04** | Discovery → Verification (`GraphSnapshot`) | No `integration/discovery` branch yet; `origin/feature/discovery` (`eb34064`) emits `kind="endpoint"|"role"` (`confidence=None`), `relation="observed_role"`, `capability_refs=[]`. | Raw Discovery snapshots fail closed (`unsupported_capability` / `insufficient_evidence`). | **Pending Discovery (`D05`)** |
| **M-05** | Scoped Service Identity (`D01`) | Warden `567bad9` enforces `verifier` least-privilege role & refuses legacy `service` in integrated mode. Verification `api.py` enforces `KESTREL_SERVICE_PRINCIPALS_FILE` / `KESTREL_SERVICE_TOKENS` (`"*"` forbidden) and rejects unscoped `KESTREL_SERVICE_TOKEN` in integrated mode. | Compose / Deployment wiring pending Prem & Ojayit sign-off. | **Locally Implemented; Review Pending** |
| **M-06** | Canonical Binding & Timestamps (`D02` / `D03`) | Both Verification and Warden emit/parse trailing-`Z` UTC; `TestPlan.plan_id` matches end-to-end, while Verification `plan_digest` (`ResolvedScope` `fixture-2`) != Warden `plan_binding` (`PolicyDecision.plan_digest` `binding_version="1"`). | Joint proposal documented in [decision-d05-joint-evidence-and-binding.md](decision-d05-joint-evidence-and-binding.md). | **`OWNER_DECISION_REQUIRED` (`D02`/`D03`)** |

---

## 2. Field-by-Field Warden Evidence Compatibility Matrix (`567bad9` vs Verification)

Inspected directly against `origin/integration/warden:components/warden/warden/{evidence.py,service.py,policy.py,contracts.py}` and `components/verification/verification/{core.py,contracts.py,warden_client.py,repository.py}`:

| Field / Area | Actual Warden `567bad9` Output | Verification Requirement (`core.py` / `contracts.py`) | Category | Owner / Action |
| --- | --- | --- | --- | --- |
| Outer HTTP envelope | `{"schema_version":"1.0","request_id":...,"data":{...}}` | `Envelope(schema_version="1.0", request_id=Ref, data=dict)` | **1. Already compatible** | Verified on `567bad9` mirror tests. |
| Evidence payload wrapper | `{"record": {...}, "measurement": {...}}` (singular, W-D09) | `FixtureEvidence(record=EvidenceRecord, measurement=...)` | **1. Already compatible** | Updated in Warden `567bad9`; validated in Verification. |
| `record.evidence_ref`, `run_id`, `target_ref`, `plan_id`, `oracle_ref` | Matching `Ref` strings from execution context (`ev-...`, plan/run IDs) | Exact `Ref` match against active `Binding` (`_verify_record`) | **1. Already compatible** | Verify Controller/Warden echo reviewed `run_id`/`plan_id`. |
| `record.observed_at` | UTC ISO-8601 trailing `Z` (`iso(utcnow())`) | `UTCStamp` + monotonic `issued <= observed <= recorded <= now` | **1. Already compatible** | Both emit/parse UTC `Z`. |
| `record.control_outcome` | `"pass" \| "fail" \| "unknown"` (from HTTP `judge`) | `"pass" \| "fail" \| "unknown"`, requires `"pass"` | **1. Compatible type / 3. Semantic diff** | Warden derives from HTTP status only; needs multi-control check (`D05`). |
| `record.artifact_digest` | SHA-256 hex of `canonical_json(measurement)` | SHA-256 hex of `digest(m.model_dump())` (identical JSON rules) | **1. Already compatible** | Same canonical JSON SHA-256. |
| `record.result_summary` | Sanitized status/bytes/fields (`<=200` chars) | `<=500` chars; **never** used as proof | **1. Already compatible** | Prose ignored by Oracle. |
| `record.provenance_refs` | `["snapshot:...", "policy:...:rev1", "capability:..."]` (no `@`) | Unique `Ref` list containing `{primary_source_ref, readback_source_ref}` | **1. Type compatible / 3. Semantic gap** | **Warden change:** include primary & readback source refs (`D05`). |
| `record.audit_refs` | `[attempt_ref, result_ref]` (non-empty unique `Ref`s) | Non-empty unique `list[Ref]` | **1. Already compatible** | Preserved end-to-end. |
| `record.revision` | `result.app_revision or "unknown"` (HTTP response header fallback) | Must equal reviewed `binding.revision` (`TargetProfile.revision`) | **3. Semantic mismatch** | **Warden change (`Ojayit`):** emit reviewed run `revision` alongside optional metadata (`D05`). |
| `record.source` | `"actual_lab"` or `"approved_staging"` | Literal accepts those, but P0 `_verify_record` permits `"test_fixture"` ONLY; `WardenClient` (`integrated`) rejects `"test_fixture"` | **4. Safe fail-closed split / 6. Joint approval** | Deliberate safety barrier until `D05` ratified live schema + separate oracle path. |
| `measurement.schema_ref` | `"http-observation.v1"` | `"fixture-ownership-schema-v2"` (`OwnershipMeasurement`) | **3. Fail-closed schema gap** | **Warden + Verification (`D05`):** agree new `ownership-corroborated.v1`. |
| `measurement.status_code`, `content_type`, `body_bytes`, `truncated`, `redirect_blocked`, `allowlisted_fields_present` | Present in `http-observation.v1` | Not accepted by `OwnershipMeasurement` (`extra="forbid"`) | **3. Cannot coerce** | Never convert HTTP `200` into ownership proof. |
| `measurement.{resource_ref, identity_ref, snapshot_ref}` | **Absent** | Required `Ref` identity/resource/snapshot bindings | **2. Missing fields** | **Warden change (`Ojayit`)** under `D05-EVIDENCE`. |
| `measurement.{positive_control_passed, negative_control_passed, authentication_valid, observation_complete}` | **Absent** | Required boolean control-gate flags | **2. Missing fields** | **Warden change (`Ojayit`)** via reviewed two-identity/control probe (`D05`). |
| `measurement.{primary_source_ref, primary_observed_at, observed_access, readback_source_ref, readback_observed_at, readback_access}` | **Absent** | Required dual-source distinct corroboration (`primary != readback`, `observed == readback`) | **2. Missing fields** | **Warden change (`Ojayit`)** under `D05-EVIDENCE`. |
| `plan_digest` / `plan_binding` | Warden computes `plan_binding` (`policy.digest`, `limits.digest`, `capability.digest`) on `/v1/authorize`; **absent** inside `http-observation.v1` `measurement` | Verification binds `ResolvedScope` `plan_digest` (graph + review + policy + limits); **cannot** recompute Warden's digest | **3. Structural split / 6. Joint decision** | **Prem + Ojayit + Yasharth:** ratify `D03-BINDING` (`plan_id` + `authorization_digest`). |

---

## 3. Summary of Safe Local Changes vs Required Peer Decisions

- **Safely Adapted in `components/verification/` (`52d81d4` + current branch):**
  - `api.py`, `repository.py`, `retest.py`: in `mode == "integrated"`, `/v1/verify` and `/v1/retest-result` strictly invoke `_integrated_evidence_loader` (`warden_client.read_evidence(..., allow_fixture_source=False)`) — never touching local SQLite `fixtures` and never executing mock P1 policies (`KESTREL_ENABLE_P1_MOCK` stays standalone-only).
  - `warden_client.py`: validates outer `Envelope` + `EvidenceRecord`, supports both legacy Warden shapes and `567bad9` contract shapes (`readiness` on `200`/`503`, `supported_capabilities`, singular `measurement`), rejects conflicting booleans/lists, and fails closed with `UnknownEvidenceSchema` on `http-observation.v1`.
- **Blocked Pending Owner Decisions (see [decision-d05-joint-evidence-and-binding.md](decision-d05-joint-evidence-and-binding.md)):**
  - **From Ojayit (`integration/warden`):** Reviewed ownership probe capability (`ownership-corroborated.v1`), positive/negative/auth controls, dual-source read-back timestamps/provenance, reviewed run `revision` (not `app_revision`), and `authorization_digest` inside live ownership `measurement`.
  - **From Prem (`integration/core`) & Joint Owners:** Ratify `D01` principals deployment, `D02` immutable `limits_ref` registry, `D03-BINDING` canonical `plan_id` + `authorization_digest` handoff, and `D05-EVIDENCE` schema digest in `contracts/manifest.json` before lifting `KESTREL_INTEGRATED_POLICY_APPROVED=false`.
