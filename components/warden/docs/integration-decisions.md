# Warden decision records and peer change requests (V4, branch `integration/warden`)

Baseline `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9`. Contract text: `references/V3/01_CONTRACT_V1.md`
(unchanged; wire format untouched). Status values: **IMPLEMENTED** (in this branch, tested),
**PROPOSED** (needs the named owner), **BLOCKED**. Nothing here was verified against a *running*
peer: peer behaviour below is from reading their code at the baseline; Warden's side is tested
against strict mirrors of the peers' parsers (`tests/contract/peer_mirrors.py`), not the peers.

No trust change in this document is active until an independent security reviewer has signed it
(none has; see `evidence/handoff.md`). Where a feature widens trust it is **off by default**.

## Response to issue #7 (Prem's request list)

| Issue #7 item | Status | Where |
|---|---|---|
| D01/D02 scoped principals, immutable limits with revision/expiry/caps | done (Warden side). Limits are resolved from the pinned policy bundle; Controller `limits_ref` must equal a Warden limits ref (`lim-lab` in the lab) | D01, D02 |
| D03 canonical binding, reviewer delegation, Controller cannot assert reviewer | binding done; relay by reviewer's **own credential** implemented, off by default; Controller still 503s (their side) | D03 |
| D04 uncertain receipts; startup stub was not an envelope; replayed envelopes carried old request IDs | **fixed (W-D11)**: startup stub is now a full error envelope; every replay rewrites `request_id` to the current call; request id = envelope `request_id`, else `X-Request-ID`, echoed even on 400/401/413; receipts + operator reconcile | D04, W-D11 |
| D05 `record+measurements` vs `record+measurement` — "review, don't just rename" | reviewed: shape renamed **and** field-by-field compared. Verification's `OwnershipMeasurement` needs controls/auth/two-source fields that `http-observation.v1` does not and cannot carry. Result: Verification safely classes it *unsupported*. Real proof needs the ownership schema (Yasharth + Ojayit) | D05 |
| D07 owned lab overlay with exact scope, denied effects, observer, capabilities, fresh revisions, reset | done: `docs/lab-scope-register.md`, lab `/__lab/patch`, `/__lab/reset`, ledgers, source-IP observer; Linux namespace evidence. Compose still unverified | D07 |
| `/authorize` and `/halt` immutable idempotency; duplicate JSON fields; body streaming bounds | **fixed (W-D11)**, below | W-D11 |

## W-D11 request integrity — IMPLEMENTED

* `/authorize`, `/halt`, receipt reconcile now bind the `Idempotency-Key` to the first request body:
  same key + different body → `409 IDEMPOTENCY_CONFLICT`. A replay with the same body is **always
  re-evaluated, never answered from cache**, so a replayed authorize can never turn into authority
  (tested: allowed → run halted → replay returns `halted`, new `decision_id`). Halt is naturally
  idempotent (same `halt_ref`). `execute`/`observe`/approval decisions keep cached replay
  (`request_id` rewritten) and never re-dispatch.
* POST bodies are read as a **stream** and aborted at 64 KiB (declared `Content-Length` over the
  limit rejected first); duplicate JSON keys (top level or nested) and `NaN`/`Infinity` → `400`.
* Tests: `tests/contract/test_request_integrity.py` (7).
* Not covered: HTTP/2, slow-loris style timeouts (left to the ASGI server / proxy).

## D01 service identity and scoped credentials — IMPLEMENTED (Warden side)

* Original: one `service` role for every peer (authorize, execute, observe, halt, read all).
* Now: least-privilege roles — `controller` (authorize, execute, halt, read run data/evidence),
  `discovery` (observe, read evidence), `verifier` (read evidence only), plus `operator`,
  `reviewer`, `viewer`. `service` is a **legacy** role: allowed in `standalone`, and **rejected in
  `integrated` mode** (principals file invalid → `/v1/health` 503, every call 503).
* Authenticating never authorizes: policy, identity binding, limits and approval still decide every
  dispatch. Principals are also scoped to explicit targets (no wildcard).
* Tests: `tests/policy/test_v4_hardening.py::test_scoped_roles_are_least_privilege`,
  `::test_integrated_mode_refuses_legacy_service_role`.
* Needed from others: Prem provisions one principal per peer with the scoped role
  (`python -m warden.admin new-principal controller controller tgt-synthetic-lab`, etc.).

## D02 immutable policy / limits revisions — IMPLEMENTED

* Original: the policy file was re-read on change; a silently edited file with the same
  `revision` took effect, and an older file could be put back.
* Now: every policy bundle `(policy_ref, revision)` is pinned to its SHA-256 on first use in the
  Warden DB. Same revision + different content → fail closed (`policy_unavailable`, health 503);
  a lower revision than one already seen (rollback) → fail closed. Limits live inside the bundle,
  so they are covered; `limits_ref` revision and digest are also bound into the approval/plan
  digest (existing). Expiry is enforced on the bundle, the limits deadline, the plan and the
  approval. Renewing an expired policy therefore requires publishing a **higher revision**.
* Tests: `test_policy_revision_is_immutable_and_cannot_roll_back` (incl. restart),
  `test_changed_limits_change_the_binding_digest`.
* Limit: the revision history lives in the Warden DB; someone who can rewrite that DB can reset it
  (same trust assumption as the audit anchor; see safety report).

## D03 canonical binding + authenticated reviewer — IMPLEMENTED (binding) / PROPOSED (relay)

* Binding (existing, re-verified): `plan_digest` = SHA-256 over canonical JSON of
  `{binding_version, run_id, identity_ref, plan, policy{ref,revision,digest},
  limits{ref,revision,digest}, capability{ref,digest}}`. `authorize` **and** `execute` recompute it;
  no caller-supplied flag is trusted. Reviewer identity is derived from the reviewer's own
  credential, separation of duties (requester ≠ reviewer) is enforced, approvals are single-use.
* **Mismatch found:** the Controller's integrated mode answers `503 Reviewer delegation is not
  configured` for every approval decision; its standalone path sends an `X-Local-Reviewer` header
  that Warden (rightly) ignores. So no approval can be recorded through the Controller yet.
* **Proposal W-D03 (disabled by default):** the Controller may *relay* a reviewer's own Warden
  credential in `X-Reviewer-Authorization: Bearer <reviewer token>`. Warden authenticates that token
  itself, requires role `reviewer`, requires the **caller** to hold role `controller`, applies
  separation of duties, and audits `approval_<decision>_relayed`. A bare asserted name is never
  accepted. Enable with `KESTREL_WARDEN_ALLOW_REVIEWER_RELAY=true`. Trade-off: the Controller
  transiently handles a reviewer credential — needs Prem + Tanishka agreement and an independent
  security review before anyone enables it. Alternative with no relay: reviewers call
  `POST /v1/approvals/{id}/decision` on Warden directly (Product must not talk to Warden, so this
  needs an operator path outside Product).
* Tests: `test_reviewer_relay_is_disabled_by_default`,
  `test_reviewer_identity_comes_from_the_relayed_credential_not_a_claim`.
* **Request to Prem (Controller):** implement the relay or an agreed alternative; stop sending
  `X-Local-Reviewer` outside standalone.

## D04 durable operation identity and uncertain receipts — IMPLEMENTED (additive endpoints)

* Original: dispatches were recorded; after a crash they were marked `interrupted`; a *fresh*
  idempotency key could still replay the same plan automatically.
* Now: every dispatch carries the plan binding digest (`op_key`). An earlier attempt of the same
  operation that is **uncertain** (interrupted by restart, cancelled in flight by halt, or timed
  out) blocks any new dispatch of that operation: `denied / uncertain_prior_outcome`. Only an
  `operator` may reconcile it; `no_effect_confirmed` unblocks, `effect_confirmed` keeps it
  blocked. Reconciliation never dispatches anything and is audited.
* Additive Warden-owned endpoints (not in contract v1.0; need Prem to ratify):
  `GET /v1/runs/{run_id}/receipts`, `POST /v1/runs/{run_id}/receipts/{receipt_id}/reconcile`.
* Tests: `test_uncertain_outcome_is_listed_blocks_replay_and_needs_operator_reconcile`,
  `test_confirmed_effect_keeps_replay_blocked`,
  `test_restart_marks_in_flight_uncertain_and_blocks_replay`, `test_receipts_are_scoped_to_the_callers_target`.
* **Request to Prem:** the Controller's Warden route allow-list does not include these routes;
  add `receipts` (GET) if the Controller should surface uncertain operations. Replay of an
  uncertain `execute` must stay disabled in the Controller (it already marks Warden execute as
  `uncertain`).
* **Known gaps (honest):** (1) a transport error *after* the request was sent (e.g. connection
  reset mid-response) is classed `error`, not uncertain, so it does not block replay; harmless for
  GET-only capabilities, **must be tightened before any mutating capability exists**. (2) For
  `observe`, the operation key is the synthetic `obs-<run>-<capability>` id, so one interrupted
  observation blocks that capability for that run until reconciled.
* Known cost: a plan that timed out is blocked until an operator reconciles it, even though the
  current capabilities are GET-only. Deliberate (the rule must hold when mutating capabilities
  exist).

## D05 sanitized evidence and observation schemas — PARTIAL (compatible shape; schema BLOCKED)

* Fixed on Warden's side (W-D09): `GET /v1/evidence/{ref}` now returns `{record, measurement}`
  (was `measurements`) and `measurement.schema_ref` (was `schema_id`), which is what
  Verification parses; provenance refs no longer contain `@`.
* **BLOCKER (Yasharth ↔ Ojayit, then Prem):** Verification's oracle only accepts
  `fixture-ownership-schema-v2` (resource/identity/snapshot, positive+negative control,
  authentication validity, two independent sources with timestamps, `plan_digest`). Warden today
  only produces `http-observation.v1` (status, size, allow-listed field names). Verification
  therefore classes real Warden evidence as *unsupported* — the safe outcome — and **no real
  ownership proof is possible yet**. Two things are needed:
  1. an agreed, versioned ownership measurement schema produced by a Warden capability
     (Warden can implement a reviewed two-identity, two-route probe against the lab; this is P1
     and was not started because the schema is not agreed);
  2. an agreed `plan_digest`: Verification's `plan_digest` is its own hash over
     `ResolvedScope` (graph/review digests Warden cannot see), while Warden's digest is the
     binding above. They cannot be equal. Proposal: Warden's `authorize` digest is canonical; the
     Controller passes it to Verification; Verification stores it in the measurement binding.
* Observation DTO: `POST /v1/observe` returns `Observation` items (field names only, `source:
  "traffic"`, `confidence: null`). Discovery has no Warden client at the baseline (INTEGRATION_PENDING).

## D06 product operator authentication — not Warden's

Product never calls Warden. Warden exposes no browser-facing route and sends `Cache-Control:
no-store`.

## D07 Warden-only reachability and isolated target scope — PARTIAL (Linux namespaces; Compose unverified)

* Real Linux evidence (WSL2 kernel 6.18, no Docker, unprivileged user+network namespaces):
  `evidence/linux-netns-isolation.json` — all 13 checks pass; the negative control
  (`...-NEGATIVE-CONTROL.json`) fails the reachability and forwarding checks as it must.
  Details and limits: `evidence/safety-report.md`.
* **Not verified:** the Docker Compose topology (`compose.lab.yaml`) — no Docker on this host. It
  remains untested. Prem owns the root Compose; the Warden requirements are in
  `docs/lab-scope-register.md` §Network.
* Final integrated topology must be retested after merge (acceptance W04).

## Peer mismatches found while auditing (owner must fix; Warden did not touch their files)

| # | Where | Mismatch | Warden-side handling | Owner |
|---|---|---|---|---|
| M1 | Controller `peer_ready` | checks `capability["ready"] is True`; contract/Verification use `readiness`. Warden follows the contract, so Controller reports Warden **not ready** in integrated mode (fails safe) | none possible without breaking Verification's strict model | Prem |
| M2 | Controller → `/v1/authorize`,`/v1/execute` | sends the plan as `plan`; Warden's field was `test_plan` | accepts exactly one of `plan` / `test_plan` (W-D08) | resolved on Warden side; Prem may align |
| M3 | Controller approvals match | requires item `status == "awaiting_approval"`; Warden returned `pending` | now returns `awaiting_approval` (W-D10) | resolved |
| M4 | Verification Health/Capabilities | strict models (`extra=forbid`): Warden returned extra `service/ready/checks/...` | peer-facing endpoints now return exactly the contract fields; diagnostics moved to `GET /v1/health/details` | resolved |
| M5 | Verification evidence reader | expects `measurement`/`schema_ref` and an ownership schema | shape fixed; schema BLOCKED (D05) | Yasharth + Ojayit |
| M6 | Controller → Verification `/v1/verify` | Controller sends `plan`, Verification's `VerifyInput` requires `test_plan` (`extra=forbid`) | not Warden's | Prem / Yasharth |
| M7 | Controller approval decision (integrated) | always 503 | relay proposal W-D03 | Prem |
| M8 | Discovery | no Warden client; observation path to Warden absent | `discovery` role + `/v1/observe` ready | Mayank |
| M9 | Controller route allow-list | no `receipts` routes | endpoints exist | Prem |
