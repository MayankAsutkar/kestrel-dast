# Proposed Joint Decision Record — Issue #6 Evidence Schema & Canonical Binding

- **Owner / Initiator:** Yasharth (`integration/verification`)
- **Requested Peer Approvers:** Ojayit (`integration/warden`), Prem (`integration/core`), Mayank (`discovery`), Independent Safety Reviewer
- **Normative V3 Text SHA-256:** `1df4c2bcc08c6b95dfa9953a60c10558d7ea01ef1d1beca0ed59e41b351f4892` (`01_CONTRACT_V1.md`)
- **Executable Candidate Export SHA-256 (`51644fa`):** `92c52038147024af8a6ee5b1acd09d9a4412e49e307a79415c2b51e6b7572811`
- **Status:** **`OWNER_DECISION_REQUIRED`** (`PROPOSED — NOT APPROVED FOR INTEGRATED EXECUTION`)

> Per `02_CONTRACT_INTEGRATION.md`, no proposed schema or binding below is active, ratified, or enabled. Verification stays fail-closed (`KESTREL_INTEGRATED_POLICY_APPROVED=false`, `UnknownEvidenceSchema` on `http-observation.v1`) until Prem, Ojayit, Mayank, and an independent safety reviewer ratify and test a signed agreement.

---

## 1. Proposed Decision `D05-EVIDENCE` — Live Ownership Measurement Schema (`ownership-corroborated.v1`)

### ID
`D05-EVIDENCE` (extends `D05` for `BI-01` Tenant Isolation / Ownership in `integrated` mode)

### Affected Endpoints
- Warden: `GET /v1/capabilities`, `POST /v1/execute`, `GET /v1/evidence/{evidence_ref}`
- Controller: `POST /v1/verify`, `POST /v1/retest-result` orchestration
- Verification: `GET /v1/capabilities`, `POST /v1/verify`, `POST /v1/retest-result`, `WardenClient.verify_ready()`, `WardenClient.read_evidence()`

### Original Behavior
- Verification requires `EvidenceRecord` + `OwnershipMeasurement` (`schema_ref="fixture-ownership-schema-v2"`, `source="test_fixture"`) with primary + independent read-back observations, positive/negative/auth control booleans, `plan_digest`, and matching `FixtureReview`.
- Warden (`567bad9`, W-D09) now emits singular `{"record": ..., "measurement": ...}` with `"schema_ref": "http-observation.v1"` (`status_code`, `content_type`, `body_bytes`, `truncated`, `redirect_blocked`, `allowlisted_fields_present`), `record.revision = result.app_revision or "unknown"`, and `provenance_refs = ["snapshot:...", "policy:...:rev<n>", "capability:..."]`.

### Observed Mismatch
1. **`http-observation.v1` lacks ownership semantics:** A single HTTP `200`/`403` status check (`oracle.judge`) cannot distinguish an unauthorized cross-tenant read from `shared`/`delegated` authorized access, nor verify a working auth session (`authentication_valid`), a passing positive control (authorized owner access succeeds), a passing negative control (unrelated/blocked access fails), or an independent read-back observation (`readback_source_ref != primary_source_ref`).
2. **`revision` provenance drift:** Warden `record.revision` captures target HTTP header `app_revision` (or `"unknown"`), rather than the reviewed run revision (`TargetProfile.revision` / `TestPlan` run revision). Verification strictly rejects mismatched revisions (`provenance_mismatch`).
3. **`provenance_refs` coverage:** Verification requires `{primary_source_ref, readback_source_ref} <= set(record.provenance_refs)`. Warden currently records `["snapshot:...", "policy:...", "capability:..."]` (useful metadata, not observation source identifiers).
4. **`source` trust separation:** `_verify_record()` currently admits only `source="test_fixture"` while `WardenClient(..., allow_fixture_source=False)` rejects `test_fixture` in `integrated` mode — guaranteeing synthetic fixtures and integrated lab evidence never mix.

### Proposed Safe Compatible Behavior (Authority Split & Minimum Ownership Semantics)
Keep `01_CONTRACT_V1.md` wire DTOs unchanged (`Envelope`, `EvidenceRecord` shape preserved) and introduce a dedicated, explicitly reviewed capability + measurement schema (candidate `ownership-corroborated.v1`, distinct from `http-observation.v1` and `fixture-ownership-schema-v2`):

1. **Trusted Reviewed Policy Responsibilities (Verification + Reviewed Policy Store — NEVER from observations or Controller callers):**
   - `relationship` (`"private" | "shared" | "delegated"`) and derived `expected_access: bool`.
   - `impact` (`"sensitive" | "ordinary" | "unknown"`), `scope_ref`, `root_cause_ref`, `owner_ref`.
   - Reviewed `policy_revision`, `limits`, `identity_ref`, `target_ref`, `snapshot_digest`, and human reviewer sign-off (`decision="approved"`, unexpired `expires_at`).
2. **Warden Observation Responsibilities (Sanitized `EvidenceRecord` + `measurement`, NEVER self-judging severity):**
   - Execute ONLY reviewed read-only probe templates against approved `synthetic_lab` origins with primary + corroborating observations.
   - `record.run_id`, `record.target_ref`, `record.plan_id`, `record.oracle_ref`, reviewed `record.revision` (from run context, optional `target_app_revision` stored only inside metadata if wanted), `record.observed_at` (UTC `Z`), `record.audit_refs` (non-empty unique), `record.provenance_refs` (unique, including both `primary_source_ref` and `readback_source_ref`), `record.artifact_digest` (SHA-256 of canonical `measurement`), `record.source` (`"actual_lab"` or `"approved_staging"`).
   - `measurement` (`schema_ref="ownership-corroborated.v1"`):
     - `schema_ref`: `"ownership-corroborated.v1"`
     - `resource_ref`, `identity_ref`, `snapshot_ref`
     - `authorization_digest`: Warden `PolicyDecision.plan_digest` (canonical execution binding SHA-256 from `/v1/authorize`)
     - `positive_control_passed: bool` (legitimate owner/permitted identity succeeded)
     - `negative_control_passed: bool` (unauthenticated/revoked control failed as expected)
     - `authentication_valid: bool`
     - `observation_complete: bool`
     - `primary_source_ref`, `primary_observed_at` (UTC `Z`), `observed_access: bool | None`
     - `readback_source_ref` (`!= primary_source_ref`), `readback_observed_at` (UTC `Z`), `readback_access: bool | None`
3. **Verification Independent Validation Responsibilities (`core.py` / `api.py`):**
   - Verify active approved binding, unexpired limits/review, and `record.source in {"actual_lab", "approved_staging"}` (NEVER `test_fixture` in `integrated` mode, NEVER `http-observation.v1`).
   - Recompute `artifact_digest` over canonical `measurement`; fail closed on tamper (`artifact_digest_mismatch`).
   - Verify exact `(run_id, reviewed revision, target_ref, plan_id, oracle_ref, resource_ref, identity_ref, snapshot_ref)` and monotonic freshness (`plan_issued_at <= primary_observed_at, readback_observed_at <= observed_at <= now`).
   - Require `positive_control_passed and negative_control_passed and authentication_valid and observation_complete` AND `primary_source_ref != readback_source_ref` AND `observed_access == readback_access`.
   - Compare `observed_access` against trusted `ResourcePolicy.expected_access` (`shared`/`delegated` remain `not_observed`/`secure`; private unauthorized access creates `candidate`/`review_required`).

### Machine-Readable Schema / Tests
- Current fail-closed verification tests: `components/verification/tests/test_warden_compatibility_v4.py`, `test_warden_client.py`.
- Future live schema validation tests (only after joint ratification): add `OwnershipCorroboratedMeasurement` behind an explicit approved integrated policy registry flag paired with live Warden integration tests.

### Security Consequences
- Prevents HTTP `200`/`403` false positives/false negatives on legitimate `shared`/`delegated` access or broken auth/controls.
- Prevents target response headers (`app_revision`, prose fields) from forging run revisions or proof.
- Enforces clean isolation between synthetic fixture testing and live `actual_lab` evidence.

### Affected-Owner Approvals
- Ojayit (`integration/warden`): Pending
- Prem (`integration/core`): Pending
- Mayank (`discovery`): Pending (snapshot `resource_ref` + `capability_refs` alignment)
- Yasharth (`integration/verification`): Proposal drafted (`PROPOSED`)

### Independent Security Reviewer
Required before enabling `ownership-corroborated.v1` or `KESTREL_INTEGRATED_POLICY_APPROVED=true`.

### Digest & Status
- Proposal digest: Pending joint ratification (`contracts/manifest.json` remains `REVIEW_CANDIDATE`).
- Migration / Rollback: Keep `UnknownEvidenceSchema` failing closed (`status="unsupported"`) until approved; rollback simply disables capability advertisement in Warden & Verification.
- **Status:** **`OWNER_DECISION_REQUIRED` / `PROPOSED` (NOT ACTIVE)**.

---

## 2. Proposed Decision `D03-BINDING` — Canonical Plan & Authorization Binding Alignment

### ID
`D03-BINDING` (Clarifies `D02` / `D03` across Controller, Verification, and Warden)

### Affected Endpoints
- Verification: `POST /v1/plan`, `POST /v1/verify`, `POST /v1/retest-plan`, `POST /v1/retest-result`
- Warden: `POST /v1/authorize`, `POST /v1/execute`, `GET /v1/approvals`, `POST /v1/approvals/{id}/decision`, `GET /v1/evidence/{ref}`
- Controller: `controller/orchestration.py`

### Original Behavior & Observed Mismatch
- **Verification `ResolvedScope` (`binding_version="fixture-2"`, `planning.py:37-86`):** computes `plan_id` and `plan_digest` over `{run_id, identity_ref, revision, revision_index, resource, snapshot_at, graph_digest, review_digest, policy_revision, policy_expires_at, limits_revision, limits_digest, limits_expires_at, target_expires_at, plan}`. Warden does **not** receive `GraphSnapshot`, `graph_digest`, `FixtureReview`, `review_digest`, or `ResourcePolicy`, so Warden **cannot** recompute Verification's `plan_digest`.
- **Warden `plan_binding` (`binding_version="1"`, `policy.py:225-248`):** computes `PolicyDecision.plan_digest` over `{binding_version, run_id, identity_ref, plan (TestPlan), policy{policy_ref, revision, digest}, limits{limits_ref, revision, digest}, capability{capability_ref, digest}}`. Verification does **not** hold Warden's `policy.bundle.digest` or `capability.digest`, so Verification **cannot** recompute Warden's `plan_digest` independently either.
- **Shared Invariant Across All 3 Services:** `TestPlan` (`schema_version`, `plan_id`, `target_ref`, `snapshot_ref`, `policy_ref`, `invariant_ref`, `capability_ref`, `fixture_ref`, `oracle_ref`, `limits_ref`, `expires_at`, `evidence_requirements_ref`) flows identically from Verification -> Controller -> Warden, and `record.plan_id == TestPlan.plan_id`.

### Proposed Safe Compatible Behavior
Do **not** invent a third digest algorithm or relax `ResolvedScope` integrity:
1. Keep `TestPlan.plan_id` (generated content-addressed by Verification from `ResolvedScope` + plan fields) as the immutable **planning identity** carried unmodified by Controller and echoed in Warden `PolicyDecision.plan_id` and `EvidenceRecord.plan_id`.
2. Recognize two distinct cryptographic bindings by role:
   - `plan_digest` (Verification `ResolvedScope` digest): binds planning graph + review + resource policy + limits.
   - `authorization_digest` (Warden `PolicyDecision.plan_digest`): binds execution policy bundle digest + Warden limits revision/digest + capability digest + actor/run/`TestPlan`.
3. Under Option A (zero change to `VerifyInput` wire schema): Warden embeds `authorization_digest` inside ratified live `measurement` (`ownership-corroborated.v1`) alongside `plan_id`, while Controller checks `PolicyDecision.plan_id == TestPlan.plan_id` and `PolicyDecision.plan_digest == approval.plan_digest`. Both components verify their respective cryptographic digests independently against `plan_id` + `run_id` + `target_ref` + `identity_ref` + `revision` + `expires_at`.
4. Under Option B (if Contract `1.1` minor evolution ratified by Prem): add optional `authorization_digest` field to `VerifyInput` so Verification directly cross-checks Controller's observed `PolicyDecision.plan_digest` against Warden's `measurement.authorization_digest`.

### Machine-Readable Schema / Tests
- `components/verification/tests/test_warden_compatibility_v4.py`: asserts mismatched `plan_digest`, mismatched `TestPlan`, revoked approval, expired plan/review, and unknown `plan_id` all fail closed (`provenance_mismatch` / `binding_mismatch` / `revoked` / `expired` / `unknown_plan`).

### Security Consequences & Approvals
- Eliminates pressure to weaken `ResolvedScope` or bypass Warden `plan_binding` checks just to force two unequal hashes to match.
- Requires sign-off from **Prem** (Controller orchestration handoff of `plan_id` / `authorization_digest`), **Ojayit** (Warden `EvidenceStore` binding `run_id`, reviewed `revision`, `plan_id`, `authorization_digest`), **Yasharth** (Verification), and an **independent safety reviewer**.
- **Status:** **`OWNER_DECISION_REQUIRED` / `PROPOSED` (NOT ACTIVE)**.
