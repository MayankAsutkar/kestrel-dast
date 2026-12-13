# Kestrel Compatibility Decisions and Activation Blockers (`D01`–`D07`)

**Current decision disposition:** `OPEN` (`PENDING_OWNER_REVIEW` / `PENDING_INDEPENDENT_REVIEW`)  
**Release classification:** `RELEASE_BLOCKED` (dispatch, integrated approvals, and `live_execution_enabled` remain disabled)  
**Baseline reviewed candidate SHA (D01–D07 audit):** `2b698e01cae5268998bc68837c9b06dd417e09ea` (`completion/yasharth-engineering`, CI run `48098243016`)  
**Post-review closeout commits (`E01`–`E07` code & scorer fixes):**
- `4b1be8f` — Initial reviewed `D01`–`D07` decision register at `2b698e01cae5268998bc68837c9b06dd417e09ea`
- `58817c5` — P0 fixes: **`E01`** (complete 8-field `acquisition_meta` context/digest binding across Warden/Verification/`VerificationBackend`), **`E02`** (`CandidateVerificationStore` monotonic `revision_index` ordering & `candidate_revision_order` bijection preventing stale `candidate_finding_heads` overwrites), **`E03`** (Controller `persist_verification`/`project`/`ControllerBackend` scope/provenance/revision/inventory binding validation)
- `8eb0206` — P1 fixes: **`E04`** (change-aware skipped resources require explicit valid prior evidence or emit `not_assessed`), **`E05`** (standalone `--results` measured evaluation ingest), **`E06`** (count-based `F1 = 2TP/(2TP+FP+FN)` returning `0.0` when `TP=0` and denominator `>0`), **`E07`** (strict prediction enum rejection + `None`/`unavailable` for unmeasured cost/token/safety fields)
- Docs closeout HEAD (supersedes `2b698e0` as latest engineering candidate; Mayank runtime & genuine `CandidateEvidence` refresh required — see [YASHARTH_COMPLETION.md](YASHARTH_COMPLETION.md) §9)
**Audited baseline / history:** `50c5782f36fec9e43c2977143e16a51d75362f45` (`integration/mayank-completion`, incorporating `d8ee9d1`, PR #17 `d7bfab1`, PR #18 `c02ec13`)  
**Contract & schema revisions:**
- Frozen V1 contract text: `1.0` (`v3_text_sha256: 1df4c2bcc08c6b95dfa9953a60c10558d7ea01ef1d1beca0ed59e41b351f4892`)
- Candidate V1 schema export ([`contracts/manifest.json`](../../contracts/manifest.json)): `46` models, `schemas_sha256: 92c52038147024af8a6ee5b1acd09d9a4412e49e307a79415c2b51e6b7572811` (`status: REVIEW_CANDIDATE`, `ratified: false`)
- Candidate V1.1 Option B schema ([`contracts/v1_1_option_b.manifest.json`](../../contracts/v1_1_option_b.manifest.json)): `schema_sha256: 02df5ac8d8b2ef66f158b0c4cfd3f0f1e442d5f9488da92f25dd9fc8e9df72ea` (`status: REVIEW_CANDIDATE`, `ratified: false`, `active: false`)
- Inactive V1.1 candidate runtime DTOs: [`contracts/review_v11.py`](../../contracts/review_v11.py) (`schema_version: "1.1"`, not advertised by default V1 APIs)

> **Authority & Evidence Notice:** No signature, owner approval, reviewer delegation, or independent safety sign-off has been recorded or inferred. Technical delegation (`00_SHARED_COMPLETION.md`) authorizes source engineering only; **Prem** owns final release decisions and confirmation of signer/reviewer/evaluator authority, **Mayank** owns operational deployment/`D07`/credential custody, and **Yasharth** owns the engineering closeout and technical register. Review findings `E01`–`E07` identified on `2b698e01cae5268998bc68837c9b06dd417e09ea` have now been reproduced, fixed, and regression-tested in commits `58817c5` (P0) and `8eb0206` (P1), establishing a new release candidate HEAD whose updated Docker/browser/`CandidateEvidence` refresh must be executed by Mayank before freeze.

---

## Verification Status of External & Runtime Artifacts

| Artifact / Evidence Claim | Source | Verification Status on Host / Repo |
|---|---|---|
| Remote CI run [`48098243016`](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/48098243016) at `2b698e01cae5268998bc68837c9b06dd417e09ea` | GitHub Actions (`MayankAsutkar/kestrel-dast`) | **VERIFIED** (`local-gates` Check 1–6 incl. Docker Compose config `167 passed, 1 skipped`; `product-backend-and-ui` `128 + 22 passed`; `verification-and-benchmarks` `154 + 4 passed`; `warden-suite` `95 passed, 2 skipped`; `discovery-suite` `11 passed`). |
| Mayank's WSL two-file deny-all Docker provenance, localhost HTTPS, and desktop/mobile browser report (`SHA-256: cda37869e08674ab800238e1ebc14dad970f88b6a9a38a18ada94c07e1218f03`) | Reported in `Kestrel_Yasharth_Release_Handoff.md` (referencing external ChatGPT `libfile_*` attachments) | **NOT INDEPENDENTLY VERIFIED** — the referenced sanitized runtime JSON and command report are absent from this Git repository and local `D:\Downloads\KESTREL` workspace. Genuine `CandidateEvidence` flow is explicitly recorded as **SKIPPED**. |
| Earlier operator deny-all artifacts (`7ffedb5c...` at `ecb4f42`, `7aa08694...` at `a54116f`) and `d7bfab1` background D01/D05 review | Repo [`evidence/`](evidence/operator-final-technical-deny-all.json) / [FINAL_OWNER_REVIEW_PACKET.md](FINAL_OWNER_REVIEW_PACKET.md) | **HISTORICAL BACKGROUND ONLY** — predate `50c5782` and `2b698e0`; do not establish current image provenance or `2b698e0` behavior. |

---

## Service Role & Scope Matrix (`D01`)

| Boundary / Service | Enforced Mechanism | Configured Roles / Scopes | Rejection & Fail-Closed Behavior | Custody / Owner Notes |
|---|---|---|---|---|
| **Warden** (`integrated`) | [`components/warden/warden/auth.py`](../../components/warden/warden/auth.py) SHA-256 `principals.json`, constant-time compare | Least-privilege roles: `controller` (dispatch/halt/read), `discovery` (observe/evidence read), `verifier` (evidence read), `operator` (reconcile/halt), `reviewer` (approve/deny), `viewer` (read). Explicit `targets` list required (`*` forbidden). | Legacy `service` role rejected (`503 AUTH_UNAVAILABLE`) in `integrated` mode; missing/malformed principals fail closed (`503`); wrong role (`403 FORBIDDEN_ROLE`); missing target scope (`403`). | Operational custody of `.integration-local/principals.json` & Warden anchor/signing keys owned by **Mayank** (`integration/setup.py`). |
| **Verification** (`V1` API) | [`components/verification/verification/api.py`](../../components/verification/verification/api.py) `_build_principals`, `load_service_principals` | Supports SHA-256 digested `KESTREL_SERVICE_PRINCIPALS_FILE` / `KESTREL_SERVICE_TOKENS` with explicit `targets` (no `*`) and optional `runs`; `integration/setup.py` sets `principal_id="controller"`, `targets=[]`, `runs=[]`. | Unscoped env token fallback permitted in standalone/dev only; invalid JSON / wildcard `*` / missing targets in principals file fails closed (`503`); wrong target/run scope denied (`403`). | Operational principals/token files provisioned privately by **Mayank**. |
| **Controller** (`V1` API) | [`components/controller/controller/api.py`](../../components/controller/controller/api.py) `identities`, `authenticate`, `authorize` | Per-caller token dict mapping bearer token -> `identity_ref`, `roles` (`operator`, `reviewer`, `viewer`, etc.), explicit `targets`. Separate env peer tokens (`DISCOVERY`, `VERIFICATION`, `WARDEN`). | Missing/unknown bearer (`401`); missing role or un-enrolled target (`403`); distinct peer tokens required in integrated tests (`test_peers.py`). | Operator token provisioning & Secret env mounts owned by **Mayank**. |
| **Discovery** (`V1` vs `V1.1`) | `V1` (`discovery/api.py`) has no integrated bearer auth and stays `ready=false` in `integrated` mode; `V1.1` uses `ScopedIdentityRegistry`. | `V1`: standalone fixture only. `V1.1`: explicit roles `deployer` (record revision event), `controller` (refresh/impact), explicit `targets` & `runs` lists. | `V1` stays `503` unready in integrated mode (`INTEGRATION_BLOCKERS`). `V1.1` enforces SHA-256 digests, `expires_at`, `revoked`, and target+run equality (`401`/`403`/`PermissionError`). | Integrated `V1` Discovery auth remains blocked pending **D01**/**D05** ratification. |
| **Product** (BFF UI) | [`components/product/server/app.py`](../../components/product/server/app.py) + `auth.py` | Operator/viewer tokens proxied via CSRF-protected HTTP-only `Secure` cookies (over TLS in `integrated`); strict Controller readiness propagation. Never holds Warden/target tokens. | Upstream `401` destroys session; CSRF/Origin checks reject cross-origin POSTs (`403`); `viewer` blocked from mutations; integrated refuses fixture Controller (`503`). | Ingress TLS certs & cookie `Host`/`Origin` config owned by **Mayank**. |
| **V1.1 Candidate Shared Registry** | [`contracts/review_v11.py`](../../contracts/review_v11.py) `ScopedPrincipal`, `ScopedIdentityRegistry`; [`contracts/candidate_runtime.py`](../../contracts/candidate_runtime.py) | Roles `{"controller", "discovery", "warden", "verifier", "deployer"}`; duplicate principals/roles/targets/runs forbidden; optional UTC `expires_at` & `revoked` bool; durable SQLite monotonic config generation. | Rejects expired (`expires_at <= now`), `revoked=True`, wrong role, wrong `target_ref`, wrong `run_id`, config generation rollback, or invalid config mutation advancing generation. | Operational operator-key, `attestation_key`, and `acquisition_key` custody/rotation requires **Mayank confirmation**. |

---

## Reviewed Decision Register (`D01`–`D07` on `2b698e01cae5268998bc68837c9b06dd417e09ea`)

### D01 — Scoped Identity, Credential Lifecycle & Custody

| Field | Value |
|---|---|
| **Decision ID & Title** | `D01` — Scoped Service Identity, Credential Expiry, Rotation, Revocation & Operational Custody |
| **Reviewed SHA** | `2b698e01cae5268998bc68837c9b06dd417e09ea` (incorporating background context from `50c5782` and `d7bfab1`) |
| **Contract / Config Revision** | V1 `1.0` (`1df4c2bc...`); Candidate V1.1 (`contracts/review_v11.py` `ScopedPrincipal`, `contracts/candidate_runtime.py` `generation` anti-rollback); [`integration/setup.py`](../../integration/setup.py) deny-all principals |
| **Actual Implementation Behavior** | Warden rejects legacy `service` role in `integrated` mode and enforces SHA-256 digests + explicit target lists; Verification loads scoped `KESTREL_SERVICE_PRINCIPALS_FILE`/`KESTREL_SERVICE_TOKENS` without wildcards; Controller rejects duplicate peer tokens in integrated tests; V1.1 `ScopedIdentityRegistry` checks `token_sha256`, `expires_at`, `revoked`, `role`, `target_ref`, and `run_id`; `configure_candidate` rejects generation rollback or advancing generation on invalid config. Note: V1 Discovery (`discovery/api.py`) has no bearer auth and remains `ready=false` in integrated mode. |
| **Existing Supporting Tests** | [`components/warden/tests/policy/test_v4_hardening.py`](../../components/warden/tests/policy/test_v4_hardening.py) (`test_scoped_roles_are_least_privilege`, `test_integrated_mode_refuses_legacy_service_role`); [`integration/tests/test_candidate_blockers.py`](../../integration/tests/test_candidate_blockers.py) (`test_invalid_candidate_generation_does_not_prevent_valid_restart`, `test_candidate_credential_expiry_rotation_revocation_and_scope`); [`components/controller/tests/test_peers.py`](../../components/controller/tests/test_peers.py) (`test_integrated_rejects_reused_or_invalid_peer_credentials`); [`integration/tests/test_setup_deny_all.py`](../../integration/tests/test_setup_deny_all.py) |
| **Actual Evidence & Links** | CI run `48098243016` (`local-gates` `167 passed, 1 skipped`; `warden-suite` `95 passed, 2 skipped`); [`YASHARTH_COMPLETION.md`](YASHARTH_COMPLETION.md) §5–§6. `d7bfab1` background D01 notes checked: V1 Discovery integrated auth remains intentionally disabled; V1.1 candidate auth is opt-in and inactive by default. |
| **Missing Evidence** | Mayank's explicit confirmation of private host key/credential custody, key-rotation/revocation operational SOP, and runtime verification against `2b698e0` (reported WSL SHA `cda37869...` not independently verified on host); ratified policy for V1 Discovery integrated auth or formal V1.1 cutover. |
| **Proposed Disposition** | Approve current bounded synthetic candidate `ScopedPrincipal` / `setup.py` deny-all scopes for offline/controlled test only, while keeping integrated dispatch blocked until Mayank confirms custody/rotation SOP and Prem + independent reviewer approve production/lab enrollment. |
| **Authorized Signer** | **Prem** (decision authority), **Mayank** (operational custody confirmation), **Yasharth** (engineering), plus **Independent Safety Reviewer** (for live target enrollment) |
| **Signer Authority Confirmed?** | **NO — pending Prem confirmation** (confirm authority mapping after delegation from Ojayit/Tanishka). |
| **Current Decision Status** | `OPEN` (`PENDING_OWNER_REVIEW` / `PENDING_INDEPENDENT_REVIEW`) |
| **Exact Next Action** | 1) **Mayank:** confirm operational custody of `.integration-local` / HMAC keys and key-rotation SOP. 2) **Prem:** confirm signer authority & independent reviewer assignment. |

---

### D02 — Immutable Policy & Limits Binding

| Field | Value |
|---|---|
| **Decision ID & Title** | `D02` — Immutable Reviewed Limits, Expiry, Configuration Revision & Cross-Service Binding Equality |
| **Reviewed SHA** | `2b698e01cae5268998bc68837c9b06dd417e09ea` |
| **Contract / Config Revision** | V1 `1.0` (`Limits`); Warden [`policy.py`](../../components/warden/warden/policy.py) (`BINDING_VERSION = "1"`, `HARD_MAX_*` caps); Controller `controller_limits_registry`; Candidate [`ReviewedRunContext`](../../contracts/review_v11.py#L121) (`policy_revision`, `policy_digest`, `limits_ref`, `limits_revision`, `limits_digest`, `expires_at`); Verification [`ReviewResourcePolicy`](../../components/verification/verification/review_v11.py#L120) |
| **Actual Implementation Behavior** | Controller persists canonical `Limits` into `controller_limits_registry` SQLite table and refuses conflicting re-use of an existing `limits_ref` across restart. Warden pins `(policy_ref, revision)` by SHA-256 in DB, blocks revision rollback/mutation, enforces hard caps (`HARD_MAX_RPS=20`, `HARD_MAX_CONCURRENCY=8`, `HARD_MAX_RESPONSE_BYTES=1048576`, `HARD_MAX_TIMEOUT_S=30`), and checks bundle/limits/plan/approval expiry. Provisioner & `ReviewedRunContext` validate equality of `policy_digest`, `limits_digest`, and expiry. However, review finding `E01` notes Verification does not yet independently assert all `acquisition_meta` digest/policy/limits fields against `expected` / context! |
| **Existing Supporting Tests** | [`integration/tests/test_compatibility.py`](../../integration/tests/test_compatibility.py) (`test_limits_cannot_change_after_restart`); [`components/warden/tests/policy/test_v4_hardening.py`](../../components/warden/tests/policy/test_v4_hardening.py) (`test_policy_revision_is_immutable_and_cannot_roll_back`, `test_changed_limits_change_the_binding_digest`); [`integration/tests/test_candidate_blockers.py`](../../integration/tests/test_candidate_blockers.py) (`test_pinned_provisioning_rejects_assertions_and_mutations`) |
| **Actual Evidence & Links** | CI run `48098243016` (`local-gates`, `warden-suite`, `verification-and-benchmarks` green); [`components/warden/docs/lab-scope-register.md`](../../components/warden/docs/lab-scope-register.md). |
| **Missing Evidence** | Fix for **`E01`** (Verification checking signed `acquisition_meta` `policy_digest`, `limits_digest`, `context_digest`, `operation_id`, `authorization_digest`, `schema_version` against trusted expectations); Prem + independent reviewer ratification of concrete lab `pol-lab` / `lim-lab` manifests and operational rollout rules. |
| **Proposed Disposition** | Retain immutable fail-closed DB pinning and V1.1 `ReviewedRunContext` limits equality; adopt `E01` fix before candidate freeze; keep integrated activation pending concrete manifest sign-off. |
| **Authorized Signer** | **Prem**, **Mayank** (manifest provisioning), **Yasharth** (engineering), **Independent Safety Reviewer** |
| **Signer Authority Confirmed?** | **NO — pending Prem confirmation** (original Warden authority delegated to Yasharth/Mayank; independent safety reviewer not yet confirmed by Prem). |
| **Current Decision Status** | `OPEN` (`PENDING_OWNER_REVIEW` / `PENDING_INDEPENDENT_REVIEW`) |
| **Exact Next Action** | 1) **Yasharth:** reproduce & fix `E01` so Verification independently checks `policy_digest`/`limits_digest`/`context_digest` inside `acquisition_meta`. 2) **Prem & Reviewer:** ratify exact lab policy/limits digests. |

---

### D03 — Canonical Authorization Binding & Reviewer Delegation

| Field | Value |
|---|---|
| **Decision ID & Title** | `D03` — Canonical Plan/Policy/Scope Authorization Binding & Authenticated Reviewer Delegation |
| **Reviewed SHA** | `2b698e01cae5268998bc68837c9b06dd417e09ea` |
| **Contract / Config Revision** | V1 `1.0`; [`contracts/authorization_attestation.py`](../../contracts/authorization_attestation.py) (`schema_version: "1.1"`); [`contracts/v1_1_option_b.REVIEW.md`](../../contracts/v1_1_option_b.REVIEW.md); Warden `plan_binding` (`BINDING_VERSION = "1"`) |
| **Actual Implementation Behavior** | Controller (`peer_ready`) and Verification (`TestPlan` scope digest) maintain independent digests; Warden recomputes `plan_digest` across `{binding_version, run_id, identity_ref, plan, policy, limits, capability}` during `/v1/authorize` and `/v1/execute`. `attest_service_decision` wraps Warden's decision in an HMAC-SHA256 `PolicyDecision` attestation bound to `operation_id`, `context_digest`, `run_id`, `target_ref`, `revision`, `identity_ref`, `policy_digest`, `limits_digest`, `issued_at <= now < expires_at <= context.expires_at`. `produce_reviewed_acquisition` & `VerificationBackend` require `allowed is True` and matching `plan_id`/`plan_digest`. Reviewer relay via `X-Reviewer-Authorization` in Warden is disabled by default (`KESTREL_WARDEN_ALLOW_REVIEWER_RELAY=false`); Controller integrated approvals still fail closed (`503`) and reject asserted/forged reviewer headers (`X-Local-Reviewer`). **Critical distinction:** shared-secret HMAC attestation authenticates service origin/shape in tests; it does **NOT** constitute independent human/external reviewer consent or delegation! |
| **Existing Supporting Tests** | [`integration/tests/test_attestation_persistence.py`](../../integration/tests/test_attestation_persistence.py); [`integration/tests/test_y1_trusted_acquisition.py`](../../integration/tests/test_y1_trusted_acquisition.py); [`integration/tests/test_y2_y3_candidate_lifecycle.py`](../../integration/tests/test_y2_y3_candidate_lifecycle.py) (`test_reviewer_delegation_relay_denies_forged_and_unconfigured_requests`); [`components/warden/tests/policy/test_v4_hardening.py`](../../components/warden/tests/policy/test_v4_hardening.py) (`test_reviewer_relay_is_disabled_by_default`, `test_reviewer_identity_comes_from_the_relayed_credential_not_a_claim`); [`components/controller/tests/test_durable_approval.py`](../../components/controller/tests/test_durable_approval.py) |
| **Actual Evidence & Links** | CI run `48098243016` (`local-gates`, `warden-suite`, `verification-and-benchmarks` green); [`contracts/authorization_attestation.py`](../../contracts/authorization_attestation.py); [`contracts/candidate_runtime.py`](../../contracts/candidate_runtime.py). |
| **Missing Evidence** | Fix for **`E01`** (Verification library direct check of all signed context/binding digests rather than only wrapper-level checks); formal ratification of Option B schema (`02df5ac8...`), `plan_digest` canonicalization across Controller/Warden/Verification, key-trust boundary (`attestation_key` custody vs asymmetric signing), and Prem-approved external reviewer delegation workflow (direct Warden approval vs disabled-by-default relay). |
| **Proposed Disposition** | Keep integrated approval/dispatch disabled and `KESTREL_WARDEN_ALLOW_REVIEWER_RELAY` off; ratify canonical `plan_digest` alignment (`plan_id` + Warden `plan_digest` = `authorization_digest` carried through Controller) and require authenticated reviewer identity outside Controller/model assertions. |
| **Authorized Signer** | **Prem**, **Yasharth**, **Independent Safety Reviewer** |
| **Signer Authority Confirmed?** | **NO — pending Prem confirmation** (Prem must confirm reviewer identities/delegation model and independent safety reviewer). |
| **Current Decision Status** | `OPEN` (`PENDING_OWNER_REVIEW` / `PENDING_INDEPENDENT_REVIEW`) |
| **Exact Next Action** | 1) **Yasharth:** resolve `E01` direct context/binding validation inside Verification. 2) **Prem:** decide direct vs relayed reviewer protocol and appoint the independent safety reviewer. |

---

### D04 — Authoritative Receipts & Recovery Lifecycle

| Field | Value |
|---|---|
| **Decision ID & Title** | `D04` — Authoritative Durable Receipts, Reconciliation Ownership, Restart Recovery & No Auto-Replay |
| **Reviewed SHA** | `2b698e01cae5268998bc68837c9b06dd417e09ea` |
| **Contract / Config Revision** | V1 `1.0` (`Idempotency-Key` + `X-Request-ID`); Candidate [`contracts/review_v11.py`](../../contracts/review_v11.py#L194) `CandidateReceipt`; [`contracts/candidate_store.py`](../../contracts/candidate_store.py) `OperationReceiptRegistry`; Warden additive routes `GET /v1/runs/{run_id}/receipts`, `POST /v1/runs/{run_id}/receipts/{receipt_id}/reconcile`; [`components/verification/verification/review_v11.py`](../../components/verification/verification/review_v11.py#L291) `CandidateVerificationStore` |
| **Actual Implementation Behavior** | Warden binds `Idempotency-Key` to request body hash (`409` on conflict), marks interrupted/timed-out/transport-error dispatches as `uncertain`, blocks any fresh dispatch of the same `op_key` across restart until `operator` reconciles (`no_effect_confirmed` vs `effect_confirmed`), and sets `automatic_replay=False`. Controller `CandidateController.persist_receipt` & `OperationReceiptRegistry` verify `authorization_digest` and `plan_id` against persisted attestation and allow only forward reconciliation transitions (`uncertain -> reconciled_*` with non-empty `reconciled_by`). Verification `CandidateVerificationStore` persists `candidate_assessments` and `candidate_finding_heads` in SQLite; however, **`E02`** flagged potential stale/out-of-order replacement of `candidate_finding_heads` during retests! |
| **Existing Supporting Tests** | [`components/warden/tests/contract/test_request_integrity.py`](../../components/warden/tests/contract/test_request_integrity.py); [`components/warden/tests/policy/test_v4_hardening.py`](../../components/warden/tests/policy/test_v4_hardening.py) (`test_transport_failure_is_uncertain_and_blocks_replay_after_restart`, `test_uncertain_outcome_is_listed_blocks_replay_and_needs_operator_reconcile`, `test_restart_marks_in_flight_uncertain_and_blocks_replay`); [`integration/tests/test_attestation_persistence.py`](../../integration/tests/test_attestation_persistence.py); [`integration/tests/test_candidate_blockers.py`](../../integration/tests/test_candidate_blockers.py) (`test_actual_dispatcher_operation_key_binding`, `test_operation_binding_survives_restart_and_rejects_idempotency_conflict`); [`components/controller/tests/test_reconciliation.py`](../../components/controller/tests/test_reconciliation.py); [`components/verification/tests/test_review_v11.py`](../../components/verification/tests/test_review_v11.py) |
| **Actual Evidence & Links** | CI run `48098243016` (`local-gates`, `warden-suite`, `verification-and-benchmarks` green). |
| **Missing Evidence** | Reproduce/fix **`E02`** (out-of-order / concurrent / restart stale-revision replacement in `CandidateVerificationStore` / `candidate_finding_heads`); ratify additive Warden receipt endpoints in formal shared contract; independent operational recovery & reconciliation SOP verification during live restart/halt testing (plus `Kestrel_Mayank_...` runtime SHA `cda37869...` unverified on host). |
| **Proposed Disposition** | Preserve non-replayable uncertain receipts and operator-only reconciliation; resolve `E02` ordering/immutability safeguards; ratify Warden receipt endpoints + recovery SOP with Prem & independent reviewer. |
| **Authorized Signer** | **Prem**, **Mayank** (operational recovery SOP), **Yasharth** (engineering), **Independent Safety Reviewer** |
| **Signer Authority Confirmed?** | **NO — pending Prem confirmation** |
| **Current Decision Status** | `OPEN` (`PENDING_OWNER_REVIEW` / `PENDING_INDEPENDENT_REVIEW`) |
| **Exact Next Action** | 1) **Yasharth:** reproduce & fix `E02` ordering/conflict handling in `CandidateVerificationStore`. 2) **Prem & Reviewer:** ratify additive receipt routes and operational recovery test plan. |

---

### D05 — Evidence Provenance, Independence & Separation of Fixtures vs Acquired Proof

| Field | Value |
|---|---|
| **Decision ID & Title** | `D05` — Evidence Provenance, Capture/Control Independence & Fixture vs Genuine Acquisition Boundary |
| **Reviewed SHA** | `2b698e01cae5268998bc68837c9b06dd417e09ea` (re-checked against `d7bfab1` background) |
| **Contract / Config Revision** | V1 `1.0` (`http-observation.v1` unsupported for proof); Candidate V1.1 (`ownership-corroborated.v1`, `reviewed-observation.v1`); [`contracts/candidate_runtime.py`](../../contracts/candidate_runtime.py) (`synthetic_fixture` batch restriction) |
| **Actual Implementation Behavior** | Code strictly enforces three tiers: **(1) Synthetic fixtures** (`test_fixture` via `produce_synthetic_ownership` / `synthetic_only=True`): labelled `source="test_fixture"`, returns `eligible_for_review` / candidate synthetic verdict, rejects `live` promotion (`verified_live_finding=False`); **(2) Signed structured candidate captures** (`produce_reviewed_acquisition` for `actual_lab`/`approved_staging`): blocked if `live_execution_enabled=True` (`PermissionError`), rejects `test_fixture`, requires signed `PolicyDecision` attestation, two distinct keyed capture sources (`primary_source_ref != readback_source_ref` and distinct keys), UTC window ordering (`issued_at <= observed_at <= now < expires_at`), no `"unknown"` revision, secret/control-char rejection, and HMAC signature (`acquisition_key`); **(3) Independently acquired & observed live evidence**: **NONE EXISTS YET** — target dispatch/execution stays off (`INTEGRATION_BLOCKERS`, `live_execution_enabled=False`) and `http-observation.v1` is rejected as ownership proof. Review findings **`E01`** (Verification `acquisition_meta` field validation against expected context) and **`E03`** (Controller `persist_verification` scope/provenance/revision binding before persistence) apply directly here. |
| **Existing Supporting Tests** | [`integration/tests/test_y1_trusted_acquisition.py`](../../integration/tests/test_y1_trusted_acquisition.py); [`integration/tests/test_y2_y3_candidate_lifecycle.py`](../../integration/tests/test_y2_y3_candidate_lifecycle.py); [`components/verification/tests/test_review_v11.py`](../../components/verification/tests/test_review_v11.py); [`integration/tests/test_candidate_blockers.py`](../../integration/tests/test_candidate_blockers.py) (`test_two_signed_synthetic_sources_to_actual_verification`) |
| **Actual Evidence & Links** | CI run `48098243016` (`verification-and-benchmarks` `154 passed`, `local-gates` `167 passed, 1 skipped`, `discovery-suite` `11 passed`); [`YASHARTH_COMPLETION.md`](YASHARTH_COMPLETION.md) §3, §5, §8 (`#5`, `#6`, `#7`). |
| **Missing Evidence** | Fixes for **`E01`** (Verification complete `acquisition_meta` context/digest verification) & **`E03`** (Controller verification scope/run/target/revision validation before persistence); formal ratification of `ownership-corroborated.v1` + `reviewed-observation.v1`; approved real capture/control source mechanism inside isolated lab (`F07`); independent safety & evaluator observations. |
| **Proposed Disposition** | Keep `http-observation.v1` unsupported for proof, keep `test_fixture` non-promotable, keep `live_execution_enabled=False`; close `E01` and `E03` defensively offline; await Prem/Reviewer ratification before enabling any live acquisition adapter. |
| **Authorized Signer** | **Prem**, **Mayank** (Discovery/lab runtime), **Yasharth** (Verification/Warden code), **Independent Safety Reviewer**, **Independent Evaluator** |
| **Signer Authority Confirmed?** | **NO — pending Prem confirmation** |
| **Current Decision Status** | `OPEN` (`PENDING_OWNER_REVIEW` / `PENDING_INDEPENDENT_REVIEW`) |
| **Exact Next Action** | 1) **Yasharth:** reproduce & fix `E01` and `E03`. 2) **Prem & Reviewer:** ratify `ownership-corroborated.v1` / `reviewed-observation.v1` and genuine lab capture prerequisites. |

---

### D06 — Product Truthful Projection, HTTPS Browser & Unavailable States

| Field | Value |
|---|---|
| **Decision ID & Title** | `D06` — Product Readiness Propagation, Role Handling, Redaction & Truthful Candidate/Fixture Presentation |
| **Reviewed SHA** | `2b698e01cae5268998bc68837c9b06dd417e09ea` |
| **Contract / Config Revision** | V1 `1.0`; [`components/product/server/schemas.py`](../../components/product/server/schemas.py) (`CandidateEvidence` w/ `verified_live_finding: Literal[False]`); [`components/product/server/app.py`](../../components/product/server/app.py); [`components/product/ui/js/pages.js`](../../components/product/ui/js/pages.js) & [`logic.js`](../../components/product/ui/js/logic.js) |
| **Actual Implementation Behavior** | Product enforces upstream Controller V1 `ready=true`, refuses integrated-mode fixture Controller (`503`), protects cookies (`HttpOnly`, `SameSite`, TLS `Secure`) and CSRF/Origin, rejects incomplete findings pagination, redacts findings via `Sanitizer.deep`, validates strict `CandidateEvidence` (returning `502` if `verified_live_finding=True` or malformed upstream payload), renders `unavailable` cleanly (`"Evidence: unavailable. No verified live finding is asserted."`), and displays sanitized badges (`test_fixture`, `synthetic_candidate`, `review_required`, etc.) safely via DOM APIs (`renderCandidateEvidence`). Note: review finding **`E03`** covers ensuring Controller rejects mismatched run/target/revision verification payloads before Product sees them. |
| **Existing Supporting Tests** | [`components/product/tests/contract/test_product_api.py`](../../components/product/tests/contract/test_product_api.py) (incl. `test_candidate_projection_projects_sanitized_verification_and_refuses_live_claim`); [`components/product/tests/ui/logic.test.mjs`](../../components/product/tests/ui/logic.test.mjs) + `dom_safety.test.mjs`; [`integration/tests/test_y2_y3_candidate_lifecycle.py`](../../integration/tests/test_y2_y3_candidate_lifecycle.py); [`integration/tests/test_candidate_acceptance.py`](../../integration/tests/test_candidate_acceptance.py) |
| **Actual Evidence & Links** | CI run `48098243016` (`product-backend-and-ui`: `128 passed` Python, `22 passed` Node UI, Ruff/pip check clean). Handoff notes Mayank's WSL runtime report passed two-file deny-all Docker provenance, localhost HTTPS, and desktop/mobile browser checks (reported SHA-256 `cda37869e08674ab800238e1ebc14dad970f88b6a9a38a18ada94c07e1218f03` — **NOT independently verified** locally as artifact is unavailable on host). **Explicit Limitation:** the **genuine `CandidateEvidence` browser flow was SKIPPED**; local Playwright TLS test in `test_candidate_acceptance.py` also skips in headless CI (`167 passed, 1 skipped`). |
| **Missing Evidence** | 1) Independent verification of Mayank's runtime JSON (`cda37869...`) and WSL command report. 2) Deployed HTTPS desktop/mobile Chromium check exercising non-unavailable `CandidateEvidence` rendering after `E03` (and any new candidate SHA refresh). 3) Active report validation after safety gates (`F07`). |
| **Proposed Disposition** | Accept Product backend/UI contract & fixture rendering regressions locally/CI; record genuine `CandidateEvidence` deployed browser check as **SKIPPED / PENDING** until live candidate SHA refresh with Mayank. |
| **Authorized Signer** | **Prem**, **Yasharth** (Product UI/backend engineering), **Mayank** (deployed HTTPS/browser evidence) |
| **Signer Authority Confirmed?** | **NO — pending Prem confirmation** (confirm sign-off authority following Tanishka delegation). |
| **Current Decision Status** | `OPEN` (`PENDING_OWNER_REVIEW`) |
| **Exact Next Action** | 1) **Yasharth:** resolve `E03` Controller evidence scope validation cleanly. 2) **Mayank:** supply/attach sanitized runtime JSON + rerun deployed HTTPS browser check including `CandidateEvidence` flow against updated candidate SHA. |

---

### D07 — Network Topology Isolation, Deny-All Hardening & Operational Containment

| Field | Value |
|---|---|
| **Decision ID & Title** | `D07` — Network Zone Separation, Deny-All Hardening & Independent Operational Containment |
| **Reviewed SHA** | `2b698e01cae5268998bc68837c9b06dd417e09ea` |
| **Contract / Config Revision** | Root [`compose.yaml`](../../compose.yaml) + [`compose.candidate.yaml`](../../compose.candidate.yaml); `controller.compatibility.INTEGRATION_BLOCKERS`; [`components/warden/warden/limits.py`](../../components/warden/warden/limits.py) & `gateway.py` (CIDR allowlist, no redirects, host-pinned IP); [`components/warden/docs/lab-scope-register.md`](../../components/warden/docs/lab-scope-register.md) |
| **Actual Implementation Behavior** | `INTEGRATION_BLOCKERS` keeps integrated dispatch off regardless of env flags; `produce_reviewed_acquisition` raises `PermissionError` if `live_execution_enabled=True`. Warden enforces CIDR allowlisting, GET-only, no redirects, prohibited route/capability blocks (`/api/payments/*`, `/api/refunds/*`, `/api/suppliers/*`, `/api/messages/*`), streaming 64 KiB limits, halt propagation, and audit anchors. Compose places internal `agent_zone` vs `target_zone` with only Warden bridged to `target_zone`, non-root users, read-only roots, no Docker socket, and localhost-only TLS ingress for Controller/Product. **Mayank** owns operational `D07` deployment/Compose/smoke evidence; only an **authorized independent reviewer** may certify operational containment. |
| **Existing Supporting Tests** | [`components/warden/tests/isolation/test_netns_topology.py`](../../components/warden/tests/isolation/test_netns_topology.py) (2 tests — skipped on Windows & unprivileged Ubuntu CI runners; previously run in WSL2 kernel 6.18 per [`evidence/safety-report.md`](../../components/warden/evidence/safety-report.md)); [`components/warden/tests/policy/test_v4_hardening.py`](../../components/warden/tests/policy/test_v4_hardening.py); [`integration/tests/test_compatibility.py`](../../integration/tests/test_compatibility.py) (`test_integrated_scheduler_never_dispatches_with_pending_decisions`); [`integration/tests/test_smoke_provenance.py`](../../integration/tests/test_smoke_provenance.py) |
| **Actual Evidence & Links** | CI `local-gates` Check 6 validates combined `compose.yaml` + `compose.candidate.yaml` (`exit=0`); `warden-suite` passes `95 passed, 2 skipped` (`test_netns_topology.py`). Mayank's WSL two-file deny-all provenance report (`cda37869...`) is **NOT independently verified** on host; note also historical `smoke.py` `target_operations: 0` constant is not an independent packet/egress measurement. |
| **Missing Evidence** | Verified combined-overlay Docker provenance artifact on final frozen candidate SHA (`Mayank`); independent safety reviewer inspection & live packet/egress/effect/halt/reset measurements on the final Docker topology (`Independent Safety Reviewer`). Engineering cannot self-certify operational containment. |
| **Proposed Disposition** | Preserve all code enforcement gates and keep `INTEGRATION_BLOCKERS` active; hand engineering evidence to Mayank & independent reviewer; do not enable lab dispatch until Prem confirms reviewer & reviewer files independent containment pass. |
| **Authorized Signer** | **Mayank** (operational D07), **Independent Safety Reviewer** (containment acceptance), **Prem** (decision/release authority), **Yasharth** (code-level guards only) |
| **Signer Authority Confirmed?** | **NO — pending Prem confirmation** (independent safety reviewer not yet confirmed by Prem). |
| **Current Decision Status** | `OPEN` (`PENDING_OWNER_REVIEW` / `PENDING_INDEPENDENT_REVIEW`) |
| **Exact Next Action** | 1) **Prem:** appoint/confirm the independent safety reviewer. 2) **Mayank:** deliver frozen SHA, verified runtime JSON, and operational D07 package to the reviewer for independent egress/halt/reset observation. |

---

<details>
<summary>Historical V4 baseline register and addenda (retained intact for audit traceability)</summary>

Current owner requests and final operator evidence are consolidated in
[FINAL_OWNER_REVIEW_PACKET.md](FINAL_OWNER_REVIEW_PACKET.md), with Yasharth's `Y1`–`Y6` engineering closure notes in
[YASHARTH_COMPLETION.md](YASHARTH_COMPLETION.md) and Mayank's runtime notes in [MAYANK_COMPLETION_SUMMARY.md](MAYANK_COMPLETION_SUMMARY.md). D01-D07
remain pending (`PENDING_OWNER_REVIEW` / `PENDING_INDEPENDENT_REVIEW`); Docker deny-all acceptance and offline tests grant no dispatch or reviewer authority.

## Current integration addendum

This register's table below describes the original baseline mismatches and
proposals; it is retained as history, not as a current source inventory. On
the merged workstreams Verification supports scoped principal configuration,
Warden exposes scoped receipt endpoints and emits singular `measurement`, and
Product propagates Controller readiness. These changes do not constitute owner
ratification: D01–D07 remain pending. The current exact owner requests and
risks are in [FINAL_V4_AUDIT.md](FINAL_V4_AUDIT.md), and the unratified Option B
schema fragments and migration constraints are in
[v1_1_option_b.REVIEW.md](../../contracts/v1_1_option_b.REVIEW.md).

Baseline: `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9`.
V3 text SHA256: `1df4c2bcc08c6b95dfa9953a60c10558d7ea01ef1d1beca0ed59e41b351f4892`.
Executable candidate hash: `contracts/manifest.json`. No team ratification,
affected-owner approval or independent safety approval has been recorded.
All decisions below are **PENDING_OWNER_REVIEW**. This is not an activation permit.

| ID | Endpoints and observed mismatch | Safe implementation/proposal | Required reviewers |
|---|---|---|---|
| D01 | All service boundaries. Discovery has no authenticated integrated implementation; Verification environment token is globally scoped; Warden uses digested principal files. | Distinct per-service credentials, empty target scopes, no shared database. Controller transports Bearer tokens. Discovery and Verification owners must expose scoped service identity configuration. | Prem, Mayank, Yasharth, Ojayit; independent safety reviewer |
| D02 | Controller resolves Limits from configuration; Warden uses a richer policy-owned limits revision/digest. Equality and expiry are not jointly attested. | Controller persists immutable reference documents and rejects changed contents across restart. New contents require a new reference. Warden must independently resolve the same agreed immutable limits; do not send authority flags. | Prem, Ojayit; independent safety reviewer |
| D03 | `/authorize`, `/execute`, approval decision. Controller used `plan`, Warden expects `test_plan`. Warden's binding also includes capability digest. No authenticated reviewer delegation protocol exists. | Lossless controller wire adapter, strict alias conflict rejection. Keep integrated approval decisions and active dispatch disabled. Agree exact canonical binding and expiry, then authenticated reviewer delegation; never forward a caller-chosen reviewer identity. | Prem, Ojayit, Yasharth; independent safety reviewer |
| D04 | Execute/halt idempotency and uncertain recovery. Warden caches response envelopes; Controller formerly changed request IDs on retries. Warden has no authoritative reconciliation endpoint and restart stores a non-envelope interruption response. | Stable controller correlation and matching X-Request-ID. Persist uncertain executions and never replay automatically. Warden owner must define authenticated durable receipts; synthetic receipt helper remains fixture-only. | Prem, Ojayit; independent safety reviewer |
| D05 | Discovery `TargetProfile/Limits/ChangeEvent` aliases differ from controller domain names. Verification uses `test_plan/model_suggestion_refs`. Warden returns `record+measurements`; verifier expects `record+measurement` with a different measurement schema. Controller has no approved observation source. | Explicit lossless request adapters and actual DTO tests. Candidate schema exports retain each variant. No conversion of evidence/proof semantics. Owners must agree reviewed observation capability, measurement schema, provenance and run/revision binding. | All backend owners; independent safety reviewer |
| D06 | Verification health uses `readiness`; Product and Controller use `ready`. Product ignores Controller's ready flag. Product enforces secure cookies. | Controller accepts only exact booleans and rejects conflicting aliases. Product receives unchanged V1 projection shapes. Root TLS ingress uses fixed Controller/Product upstreams; health checks include upstream readiness. Product owner must repair its own readiness and verify browser sessions/reports. | Prem, Tanishka, Yasharth |
| D07 | Baseline lacks combined topology and independently verified lab enrollment. | Three internal zones; only Warden on reserved target zone. Separate ingress bridge for a fixed TLS reverse proxy, no service credentials there. Non-root services, read-only roots, bounded resources, private volumes, no Docker socket. No lab service/policy is enrolled. Independent egress/effect observation remains pending. | Prem, Ojayit; independent safety reviewer |

## Migration and rollback

Controller wire mappings are local to the integrated HTTP client. Standalone doubles
retain their explicit fixture protocol. Unknown fields remain visible to peer validators;
no fallback, evidence reinterpretation, or authentication weakening is introduced.
The V1 source text is unchanged. `contracts/schemas.json` is a candidate export of
actual models, not a claim that their differences are ratified.

`controller.compatibility.INTEGRATION_BLOCKERS` prevents API start/retest readiness
and scheduler dispatch, even if peers assert readiness. There is no environment bypass.
Removing these blockers requires a reviewed change citing owner decisions and the
independent safety evidence. Approval delegation remains separately disabled.

Stop the named Compose project to roll back deployment; preserve named volumes.
Do not downgrade an immutable limits document in place or delete uncertain receipts.
Use a new limits reference for changed caps. The additive registry table is retained
if source is rolled back; restoring old source removes its enforcement, so keep active
execution disabled during any rollback. Do not restore a stale DB over newer operations.

## Local evidence and limits

Tests exercise actual producer/consumer DTO classes, real controller state/ledger,
non-forwarding fixture peers, and actual networked service health. They do not prove
an integrated finding, Warden containment, reviewed approval authority or real billing.
Root Compose initially showed unavailable published ports on internal-only networks;
the separate TLS ingress was added from that observed failure, not as speculative scope.
Its fixed proxy configuration follows the [NGINX proxy module](https://nginx.org/en/docs/http/ngx_http_proxy_module.html).
Network design references [Docker bridge networking](https://docs.docker.com/engine/network/drivers/bridge/).

## Final integration candidate update

No D01–D07 decision has acquired recorded owner or independent safety approval.
The final branch now checks that Controller's three peer bearer tokens are
distinct, but provisioning, target/run scopes and credential lifecycle still
need D01 ratification. Product now refuses incomplete findings pagination;
D06 still needs connected TLS/browser and owner acceptance. Discovery rejects
ambiguous JSON, but remains offline-only in integrated mode.

For D05, Warden's existing `/v1/observe` output includes run, target, identity,
endpoint and evidence references with aggregate audit refs. It has no trusted
application revision in the request or result; the separate evidence record's
revision derives from a target response header. A versioned producer contract
must bind the independently reviewed run revision, resolved observation
capability and policy provenance before Discovery accepts observations.
Verification's new `review_v11.py` DTO only checks the proposed ownership
shape; it grants no trust or verdict. Reject `http-observation.v1` as ownership
proof. D02/D03/D04/D07 remain as stated above. All active gates stay closed.

</details>

### D01 implementation update — 2026-12-12

The closeout candidate adds constant-time bearer validation to integrated
Discovery V1 peer routes (`/v1/discover`, `/v1/impact`, and snapshot reads),
using the distinct `KESTREL_SERVICE_TOKEN` provisioned to Controller. Missing
integrated configuration fails closed. Health/capabilities remain diagnostic;
opt-in candidate routes retain their own scoped authorization. This closes the
older V1 bearer-auth code gap only. It does not provide independent D01
acceptance, credential custody/rotation evidence, or any approval to enable
integrated execution. Standalone Discovery remains a single-trusted-caller
synthetic fixture and must not be exposed as an operational service.
