# Contract Decision Records (`D01`–`D07`) — Verification Perspective

- **Owner:** Yasharth (`integration/verification`)
- **Baseline:** `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9` (audited against `origin/feature/controller` `492dfab` and `origin/integration/warden` `567bad9`/`aeda8ac`)
- **Normative Contract Text SHA-256:** `1df4c2bcc08c6b95dfa9953a60c10558d7ea01ef1d1beca0ed59e41b351f4892` (`01_CONTRACT_V1.md`)
- **Detailed Joint Evidence & Binding Proposal:** [decision-d05-joint-evidence-and-binding.md](decision-d05-joint-evidence-and-binding.md)

---

## D01 — Service Identity and Scoped Credentials
- **Affected Endpoints:** All Verification routes (`/v1/health`, `/v1/capabilities`, `/v1/plan`, `/v1/verify`, `/v1/retest-plan`, `/v1/retest-result`, `/v1/findings/{finding_id}`) and `WardenClient`.
- **Observed Alignment (`567bad9` + Verification):** Warden now enforces least-privilege roles (`controller`, `discovery`, `verifier`, `operator`, `reviewer`, `viewer`) and refuses legacy `service` in `integrated` mode. Verification enforces `KESTREL_SERVICE_PRINCIPALS_FILE` / `KESTREL_SERVICE_TOKENS` (`token_sha256`, explicit `targets`, optional `runs`, `"*"` forbidden), caller-scoped idempotency, and rejects unscoped `KESTREL_SERVICE_TOKEN` from `integrated` readiness.
- **Remaining Action:** Prem/Ojayit provision scoped Compose principal files across peers and independent reviewer signs off.
- **Status:** `LOCAL_IMPLEMENTED; PENDING_OWNER_AND_SAFETY_REVIEW`.

## D02 — Immutable `limits_ref` Resolution, Revision, and Expiry
- **Observed Alignment:** Warden `567bad9` now pins immutable `(policy_ref, revision)` hashes in SQLite (preventing silent edits or rollback) covering bundled limits; Controller persists immutable config `Limits`. Verification validates `FixtureReview.limits == Limits` + deadlines in standalone mode and keeps `KESTREL_INTEGRATED_POLICY_APPROVED=false`.
- **Remaining Action:** Shared cross-service `limits_ref` registry / attestation across Controller, Verification, and Warden.
- **Status:** `PENDING_OWNER_AND_SAFETY_REVIEW` (integrated path disabled).

## D03 — Canonical Binding (`D03-BINDING`) & Authenticated Reviewer Delegation
- **Observed State:** Verification binds `ResolvedScope` (`fixture-2` `plan_digest` + content-addressed `TestPlan.plan_id`); Warden binds `plan_binding` (`binding_version="1"` `PolicyDecision.plan_digest` including `policy.digest`, `limits.digest`, `capability.digest`); Controller checks `PolicyDecision` & relays `test_plan`. Warden added opt-in `X-Reviewer-Authorization` relay (`W-D03`, disabled by default).
- **Remaining Action:** Agree `D03-BINDING` ([decision-d05-joint-evidence-and-binding.md](decision-d05-joint-evidence-and-binding.md)) using shared `TestPlan.plan_id` + Warden `authorization_digest`, and resolve Controller reviewer delegation (`M7`).
- **Status:** `OWNER_DECISION_REQUIRED` (integrated execution disabled).

## D04 — Durable Operation Identity & Uncertain Execution Receipts
- **Observed Alignment:** Warden `567bad9` added op-key replay blocking for interrupted dispatches plus additive `/v1/runs/{id}/receipts` endpoints. Verification never executes target requests and always abstains (`inconclusive`) on missing/incomplete evidence.
- **Status:** `LOCAL_COMPATIBLE; CONTROLLER_WARDEN_PENDING`.

## D05 — Reviewed Evidence Schemas, Discovery Taxonomy & Provenance Binding (`D05-EVIDENCE`)
- **Observed State:** Warden `567bad9` resolved the envelope wrapper (`measurement` singular + `schema_ref`, Ref-clean `provenance_refs`), matching Verification's parser shape. However:
  1. Warden still produces `http-observation.v1` (single HTTP status/size/fields), lacking controls, dual readback, resource/identity/snapshot binding, `authorization_digest`, and reviewed run `revision` (uses `app_revision or "unknown"`).
  2. Discovery (`eb34064`) still emits `kind="endpoint"|"role"` (`confidence=None`), `relation="observed_role"`, `capability_refs=[]`.
- **Verification Fail-Closed Behavior:** `WardenClient` raises `UnknownEvidenceSchema` for `http-observation.v1` and `/v1/verify` returns `status="unsupported", reason_code="unsupported_evidence_schema"`. `_verify_record()` keeps `test_fixture` isolated from `actual_lab`/`approved_staging`. Integrated readiness cannot be enabled by `KESTREL_INTEGRATED_POLICY_APPROVED=true` alone because `verify_ready()` fails closed against Warden's `http-observation.v1` capabilities.
- **Remaining Action:** Joint approval of `D05-EVIDENCE` (`ownership-corroborated.v1`) by Ojayit, Yasharth, Prem, Mayank, and independent safety reviewer.
- **Status:** **`OWNER_DECISION_REQUIRED` / `BLOCKED_FOR_LIVE_INTEGRATION`** (`LOCAL_FAIL_CLOSED_VERIFIED`).

## D06 — Readiness / Health Semantics & Product Projection Compatibility
- **Observed Alignment (`567bad9` + `51644fa`):** Warden now emits `readiness` and `supported_capabilities` on `/v1/health` and `/v1/capabilities` matching Verification and Contract v1.0 (`200`/`503` handled cleanly by `WardenClient`). Prem's `controller/compatibility.py` `M1` checks `ready` on Warden; `51644fa` checks `readiness` on Verification.
- **Status:** `VERIFICATION_COMPATIBLE; CONTROLLER_WARDEN_SYNC_PENDING`.

## D07 — Network Isolation, Lab Enrollment & Independent Containment
- **Observed State:** Warden `567bad9` proved WSL2 Linux namespace isolation (`13/13` checks passing + negative control) while noting Docker Compose remains unverified. Verification performs zero target network I/O and keeps `KESTREL_INTEGRATED_POLICY_APPROVED=false`.
- **Status:** `PENDING_JOINT_SAFETY_REVIEW`.
