# Contract Decision Records (`D01`–`D07`) — Verification Perspective

- **Owner:** Yasharth (`integration/verification`)
- **Baseline:** `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9`
- **Cross-Reference:** `origin/integration/core` (`51644fa`) `docs/integration/DECISIONS.md` & `docs/integration/REQUEST_YASHARTH.md`
- **Normative Contract Text SHA-256:** `1df4c2bcc08c6b95dfa9953a60c10558d7ea01ef1d1beca0ed59e41b351f4892` (`references/V3/01_CONTRACT_V1.md`)
- **Format:** Per `02_CONTRACT_INTEGRATION.md`. No trust-boundary change is activated without affected-owner sign-off and independent safety review.

---

## D01 — Service Identity and Scoped Credentials
- **Affected Endpoints:** All Verification routes (`/v1/health`, `/v1/capabilities`, `/v1/plan`, `/v1/verify`, `/v1/retest-plan`, `/v1/retest-result`, `/v1/findings/{finding_id}`) and `WardenClient` outbound calls.
- **Original Behavior:** `create_app()` accepted a Python `tokens` mapping, while environment/CLI/Compose startup read only `KESTREL_SERVICE_TOKEN` (unscoped global principal).
- **Observed Mismatch:** `REQUEST_YASHARTH.md` flagged that env-only config lacked target/run-scoped credentials (`warden/auth.py` uses SHA-256 principal files without wildcard `"*"` targets).
- **Proposed Safe Compatible Behavior:** Add `KESTREL_SERVICE_PRINCIPALS_FILE` and `KESTREL_SERVICE_TOKENS` env configuration in `verification/api.py` supporting scoped principals (`principal_id`/`principal`, `token_sha256` or explicit dev token, `targets`, `runs`, rejecting `"*"` wildcards), while keeping `KESTREL_SERVICE_TOKEN` for standalone single-principal tests (never valid for multi-tenant integrated deployment). Scope idempotency namespace by authenticated `caller.principal`.
- **Machine-Readable Schema / Tests:** `tests/test_http_security_and_contracts.py` (scoped `403 denied`, principal-isolated idempotency, principals-file validation tests).
- **Security Consequences:** Prevents confused-deputy cross-target/cross-run access and cross-caller idempotency collisions; integrated mode still fails closed without explicit policy approval.
- **Affected-Owner Approvals:** Prem (Controller), Ojayit (Warden), Mayank (Discovery), Yasharth (Verification — prepared).
- **Independent Security Reviewer:** Required before enabling integrated mode.
- **Digest:** Pending ratification (`contracts/manifest.json` candidate `92c52038147024af8a6ee5b1acd09d9a4412e49e307a79415c2b51e6b7572811`).
- **Migration / Rollback:** Additive env/file config; existing `token=` Python API and `KESTREL_SERVICE_TOKEN` standalone usage remain compatible. Roll back by unsetting `KESTREL_SERVICE_PRINCIPALS_FILE`.
- **Status:** `LOCAL_IMPLEMENTED; PENDING_OWNER_AND_SAFETY_REVIEW`.

---

## D02 — Immutable `limits_ref` Resolution, Revision, and Expiry
- **Affected Endpoints:** `POST /v1/plan`, `POST /v1/retest-plan`, Warden `/v1/authorize`, `/v1/execute`.
- **Original Behavior:** Verification resolves `Limits` via local `FixtureReview.limits` + `limits_revision` and checks `limits == review.limits` and `deadline_at > now`.
- **Observed Mismatch:** Warden `limits` model (`warden/capabilities.py:110-124`) adds `revision`, `rate_per_second`, `max_concurrency`, `max_response_bytes`, `request_timeout_s`; Controller resolves `Limits` from JSON config (`controller/api.py:84-87`). No shared immutable limits registry exists across services yet.
- **Proposed Safe Compatible Behavior:** Preserve `FixtureReview.limits` immutable equality check in standalone mode; keep `KESTREL_INTEGRATED_POLICY_APPROVED=false` so integrated planning/execution remains blocked until Controller, Verification, and Warden resolve identical versioned limits references.
- **Machine-Readable Schema / Tests:** `tests/test_binding.py::test_binding_and_plan_identity_cover_each_resolved_input[limits_revision]`, `tests/test_contracts.py`.
- **Security Consequences:** Eliminates TOCTOU budget escalation between planning and execution.
- **Affected-Owner Approvals:** Prem, Ojayit, Yasharth (pending).
- **Independent Security Reviewer:** Required.
- **Digest:** Pending ratification.
- **Migration / Rollback:** Fail-closed in integrated mode; no migration risk.
- **Status:** `PENDING_OWNER_AND_SAFETY_REVIEW` (integrated path disabled).

---

## D03 — Canonical Plan/Run/Identity/Policy/Limits Binding & Reviewer Delegation
- **Affected Endpoints:** `POST /v1/plan`, `POST /v1/verify`, `POST /v1/retest-plan`, `POST /v1/retest-result`, Warden `/v1/authorize`, `/v1/execute`, `/v1/approvals/{approval_id}/decision`.
- **Original Behavior:** Verification computes `plan_id` and `plan_digest` over `ResolvedScope` (`binding_version="fixture-2"`) + `TestPlan`. Warden computes `plan_binding` (`binding_version="1"`) including `policy.digest`, `limits.digest`, and `capability.digest`. Warden `parse_ts` requires trailing `Z`, whereas Verification `now_utc()` emitted `+00:00`.
- **Observed Mismatch:** Two different binding structures (`fixture-2` vs Warden `1`); timestamp suffix mismatch (`+00:00` vs `Z`); `d8ee9d1` Controller sent `plan` instead of `test_plan` (adapted in `51644fa`).
- **Proposed Safe Compatible Behavior:** Normalize `now_utc()` in Verification to emit UTC `Z` format (compatible with both Verification `parse_utc` and Warden `parse_ts`, while retaining exact caller-supplied bytes inside `TestPlan.expires_at`). Keep integrated planning/dispatch disabled until canonical binding structure is jointly ratified with Prem and Ojayit.
- **Machine-Readable Schema / Tests:** `tests/test_binding.py`, `tests/test_retest.py`, `tests/test_contracts.py`.
- **Security Consequences:** Prevents approval replay across changed policy, limits, capability, or actor scope.
- **Affected-Owner Approvals:** Prem, Ojayit, Yasharth (pending).
- **Independent Security Reviewer:** Required.
- **Digest:** Pending ratification.
- **Migration / Rollback:** `now_utc()` `Z` format is strictly ISO-8601 UTC; safe and reversible.
- **Status:** `PENDING_OWNER_AND_SAFETY_REVIEW` (integrated path disabled).

---

## D04 — Durable Operation Identity & Uncertain Execution Receipts
- **Affected Endpoints:** Verification `POST` routes (`Idempotency-Key`), Controller `/v1/execute` recovery, Warden `/v1/execute` & `/v1/halt`.
- **Original Behavior:** Verification checks `requests` table scoped by `(principal, operation, key)` and revalidates `active_binding` on replay; `retest-plan`/`retest-result` re-evaluate head lineage on every retry.
- **Observed Mismatch:** Primarily Controller ↔ Warden boundary (`controller/reconciliation.py` vs Warden startup pending-idempotency `502`). Verification is side-effect-free against targets (never executes target requests).
- **Proposed Safe Compatible Behavior:** Verification never auto-confirms findings or retests from interrupted/uncertain Warden receipts (`evidence_refs=[]` or missing evidence records cleanly return `inconclusive`/`insufficient_evidence`).
- **Machine-Readable Schema / Tests:** `tests/test_warden_double.py`, `tests/test_retest.py`, `tests/test_http_security_and_contracts.py::test_concurrent_plan_idempotency_consistency`.
- **Security Consequences:** Prevents false finding closure or duplicate findings under retries/restarts.
- **Affected-Owner Approvals:** Prem, Ojayit (Verification aligns).
- **Independent Security Reviewer:** Required for Controller/Warden.
- **Digest:** N/A for Verification-owned endpoints.
- **Migration / Rollback:** Purely additive safety guard.
- **Status:** `LOCAL_COMPATIBLE; CONTROLLER_WARDEN_PENDING`.

---

## D05 — Reviewed Evidence Schemas, Discovery Graph Vocabulary & Provenance Binding
- **Affected Endpoints:** `POST /v1/plan`, `POST /v1/verify`, `POST /v1/retest-plan`, `POST /v1/retest-result`, Warden `GET /v1/evidence/{evidence_ref}`, Discovery `GraphSnapshot`.
- **Original Behavior:** Verification uses `OwnershipMeasurement` (`measurement.schema_ref="fixture-ownership-schema-v2"`) with primary + independent read-back observations, positive/negative/auth controls, and `plan_digest` binding; requires Discovery graph `kind="protected_resource"|"policy"`, `relation="governed_by"`, `confidence>0`.
- **Observed Mismatch:**
  1. Warden `service.py:663` emits `{"record": ..., "measurements": {"schema_id": "http-observation.v1", ...}}` (single HTTP status/size/field summary, no dual read-back, no control outcomes, `record.revision` defaults to target `app_revision` or `"unknown"`).
  2. Discovery `catalog.py:53-70` emits `kind="endpoint"|"role"` (`confidence=None`), `relation="observed_role"`, `capability_refs=[]`.
  3. Controller `d8ee9d1` sent `suggestion_refs`/`plan` (fixed in `51644fa` `wire_payload`).
- **Proposed Safe Compatible Behavior:**
  - Never coerce `http-observation.v1` or HTTP status codes into deterministic ownership proof (`REQUEST_YASHARTH.md`).
  - Update `WardenClient` / `AsyncWardenClient` to parse both `measurement` (`schema_ref`) and Warden's actual `measurements` (`schema_id`), explicitly raising `UnknownEvidenceSchema` for unreviewed schemas such as `http-observation.v1` so `/v1/verify` fails closed with `status="unsupported", reason_code="unsupported_evidence_schema"`.
  - Propose a joint D05 live evidence schema (`ownership-corroborated.v1`) requiring Warden to include `run_id`, reviewed `revision`, `plan_digest`, `snapshot_ref`, `identity_ref`, `resource_ref`, positive/negative control outcomes, and dual-observation timestamps before integrated proof is enabled.
- **Machine-Readable Schema / Tests:** `tests/test_warden_client.py` (tests Warden `measurements` + `http-observation.v1` fail-closed rejection), `tests/test_proof.py`, `tests/test_binding.py`.
- **Security Consequences:** Prevents fabricated findings from uncorroborated HTTP status codes or ungrounded Discovery graphs.
- **Affected-Owner Approvals:** Ojayit (Warden), Mayank (Discovery), Prem (Controller), Yasharth (Verification — awaiting Ojayit/Mayank review).
- **Independent Security Reviewer:** Required.
- **Digest:** Pending ratification.
- **Migration / Rollback:** Fail-closed `UnknownEvidenceSchema` ensures zero false positives until D05 is ratified.
- **Status:** `BLOCKED_FOR_LIVE_INTEGRATION` (`LOCAL_FAIL_CLOSED_VERIFIED`).

---

## D06 — Readiness / Health Semantics & Product Projection Compatibility
- **Affected Endpoints:** `GET /v1/health`, `GET /v1/capabilities`, `GET /v1/findings/{finding_id}`.
- **Original Behavior:** Verification returns `200` with `readiness: bool`, `supported_capabilities`, `evidence_schema_ids`. Warden `/v1/health` returns `ready: bool` and HTTP `503` when unready; Warden `/v1/capabilities` returns `executable_capability_refs` without `ready`.
- **Observed Mismatch:** `ready` vs `readiness`; `supported_capabilities` vs `executable_capability_refs`; `200` vs `503` on unready `/v1/health`. Prem's `51644fa` `compatibility.py` and `test_compatibility.py` explicitly validate Verification's `readiness` boolean.
- **Proposed Safe Compatible Behavior:** Keep Verification's own `/v1/health` and `/v1/capabilities` output unchanged (`readiness`, `supported_capabilities`, `evidence_schema_ids`) so `51644fa` remains 100% compatible. Update `WardenClient` / `AsyncWardenClient` to strictly parse Warden's `ready` (including HTTP `503` unready `/v1/health`) and `executable_capability_refs`, while rejecting conflicting `ready`/`readiness` booleans.
- **Machine-Readable Schema / Tests:** `tests/test_warden_client.py`, `51644fa:integration/tests/test_compatibility.py`.
- **Security Consequences:** Prevents false readiness reporting when Warden is down or policy-unready.
- **Affected-Owner Approvals:** Prem, Ojayit, Tanishka, Yasharth.
- **Independent Security Reviewer:** N/A (read-only telemetry semantics, fail-closed preserved).
- **Digest:** Pending ratification.
- **Migration / Rollback:** Backward compatible with existing Verification health doubles and Warden `service.py`.
- **Status:** `CLIENT_ADAPTED_LOCALLY; RATIFICATION_PENDING`.

---

## D07 — Network Isolation, Lab Enrollment & Independent Containment
- **Affected Endpoints:** Integrated topology (`compose.yaml`, Warden target zone).
- **Original Behavior:** Verification makes zero target network requests; `WardenClient` connects only to `KESTREL_WARDEN_URL` with `follow_redirects=False` and streaming byte caps.
- **Observed Mismatch:** On `d8ee9d1`, no combined lab containment proof exists; `51644fa:compose.yaml` places Verification strictly on `services` internal network (not `target_zone`) with `KESTREL_INTEGRATED_POLICY_APPROVED="false"`.
- **Proposed Safe Compatible Behavior:** Keep Verification off `target_zone` and keep `KESTREL_INTEGRATED_POLICY_APPROVED=false` by default until Ojayit and an independent reviewer verify lab isolation (`G1`/`G2`).
- **Machine-Readable Schema / Tests:** AST zero-target-egress checks + `tests/test_warden_client.py` (`follow_redirects=False`, streaming cap, invalid URL/ref rejection).
- **Security Consequences:** Enforces defense-in-depth containment.
- **Affected-Owner Approvals:** Ojayit, Prem, independent safety reviewer (pending).
- **Independent Security Reviewer:** Required.
- **Digest:** Pending combined topology sign-off.
- **Migration / Rollback:** Default disabled in `integrated` mode.
- **Status:** `PENDING_JOINT_SAFETY_REVIEW`.
