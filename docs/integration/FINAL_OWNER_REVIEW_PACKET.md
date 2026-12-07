# Final owner and independent acceptance packet

Status: **REVIEW REQUIRED; no activation permission**. Implementation checkpoint:
`ecb4f4296d289658f5f9f0ee2da61fa6f450286a` on `integration/final`.
The local checkout and existing `origin/integration/final` reference matched
that checkpoint during evidence review. The operator associates the final
build/run with this checkout. The runtime JSON contains no source SHA, dirty
tree record, image source labels or build log, so image IDs do not independently
prove that source association.

## Evidence and gate separation

| Gate | Evidence / current disposition |
|---|---|
| Local non-dispatching candidate | PASS at recorded implementation: 239 affected tests; Product 127 Python and 21 UI tests. No suites repeated for this evidence update. |
| Final Docker deny-all packaging | Operator confirms Engine 29.8.2, Compose 5.6.0, combined `compose.yaml` + `compose.candidate.yaml` config validation, five image builds and six containers started/remained running. Reviewed runtime report: PASS_DENY_ALL_PREFLIGHT at 2026-12-07 14:08:49 UTC; all five services unready/non-root, expected memberships, localhost ingress. |
| Configured candidate network/browser/persistence | Operator reran `python -m pytest -q integration/tests/test_candidate_acceptance.py integration/tests/test_attestation_persistence.py`: 3 passed, 1 warning in 16.72 seconds. These tests configure actual factories on isolated loopback sockets, including a local TLS Product/mobile browser; they do not test configured candidate routes in the six Docker containers. |
| Genuine evidence acquisition | NOT ACCEPTED. Corroboration inputs are signed synthetic structured captures; eligible-for-review is not a verified live finding. |
| Independent containment | NOT ACCEPTED. Report explicitly says PENDING; topology inspection and application checks are not independent egress/effect observation. |
| Active end-to-end release | BLOCKED. Dispatch, integrated approval and unratified capabilities remain disabled. No active synthetic vertical slice or release sign-off is claimed. |

Reviewed report: [operator-final-technical-deny-all.json](evidence/operator-final-technical-deny-all.json).
Original raw-file SHA256:
`7ffedb5ca96b17c8c1a64beb01c10361bc48472c37c3710dbd3c1cc7407bd561`.
Committed/staged blob SHA256 after Git line-ending normalization:
`85da7edcca5061ae0ed174f93b2a190c464d6d1e40f6f8aac67ba20773151247`.
Canonical JSON SHA256 (sorted keys, compact separators, UTF-8):
`2abf1a933b3709147f4fbe75d15d48377313a94b68d8d2f4e630336d9e4d2c68`.
The report was supplied by the operator, not independently signed by a reviewer.
Structural review found the expected service set, exact readiness booleans,
HTTP statuses, non-root UIDs, image ID shapes, memberships and ingress fields.
Every backend Docker healthcheck status is `starting` in this capture. Do not
claim settled Docker healthchecks from it. `target_operations: 0` is emitted as
a constant by smoke.py and is not an independent packet/effect measurement.

`integration/smoke.py` invokes `docker compose config --format json` without
`-f` arguments and hashes its stripped text output. Its inspect/exec commands
also use default Compose selection. With no `COMPOSE_FILE` override, this is
root Compose only. The report records neither Compose file selection nor that
environment variable; its hash equals the historical root-only digest
`fac0aa134ce90911416d898a1b421701a9c1fd4ab4bac0a8e6528f01eb774311`.
Thus the operator's combined-file validation/build is a separate operator
statement; this report does not attest the overlay hash, its shared-package
mounts or enabled signed candidate configuration. No overlay hash is invented.

The old Nginx read-only-filesystem message is historical. The current report
confirms the ingress process running and its localhost binding/user checks;
the operator confirms current startup success. No current timestamped Nginx
error log was supplied. Existing configuration uses /tmp for PID/temp paths.
Do not treat the old error as a present blocker or claim a fresh log review.

The focused rerun has one non-blocking Starlette deprecation warning. The same
local test path previously identified the deprecated `anyio.abc.BlockingPortal`
alias; operator success is 3 passed, not a warning-free run. It does not change
the acceptance result and no dependency or test assertion was altered here.

## D01–D07: exact owner requests

All rows remain **PENDING_OWNER_REVIEW**. Proposed acceptance is of the bounded
candidate only; it does not activate dispatch. Safety-critical rows also need
independent review before enabling their affected operations.

| Decision | Implemented proposal, source and evidence | Exact approval / owner | Remaining risk and disabled operation |
|---|---|---|---|
| D01 | Digest-only scoped principals, signed provisioning, explicit service transport and candidate scope checks (`contracts/review_v11.py`, `candidate_provisioning.py`, `candidate_runtime.py`, `candidate_transport.py`). Four-service positive/negative network tests pass. | Prem, Mayank, Yasharth, Ojayit + independent reviewer: ratify role matrix, target/run enrollment, key custody, rotation/revocation and V1/candidate credential mapping. | Misprovisioned credentials or shared signing trust. No new target authority; integrated dispatch remains off. |
| D02 | Independently checked limits hashes, revision/expiry and durable immutable references (`contracts/candidate_store.py`, `candidate_provisioning.py`, Warden policy). Mutation tests pass. | Prem, Ojayit + independent reviewer: approve exact limits documents, canonical bytes, revision/expiry/cap equality and rollout rules. | Policy/limit drift across deployments. No activation with unratified references. |
| D03 | Separate Verification planning and Warden authorization digest domains; attestation of actual Warden authorization, Controller signature/binding validation (`warden/candidate_attestation.py`, `contracts/authorization_attestation.py`, `controller/review_v11.py`). Stale/conflicting/missing tests pass. | Prem, Ojayit, Yasharth + independent reviewer: ratify Option B, signed decision fields, clock/expiry rules and signing-key trust; approve a reviewer-authenticated delegation protocol separately if required. | Pinned HMAC verification is a shared-secret trust assumption, not independent reviewer approval. Reviewer delegation and integrated approvals remain disabled. |
| D04 | Operation-key-resolved Dispatcher receipts and Controller durable attestation/receipt chain, restart and no replay (`warden/candidate_receipts.py`, `candidate_store.py`, `controller/review_v11.py`). Positive and reversal/stale/conflict tests pass. | Prem, Ojayit + independent reviewer: accept authoritative association, reconciliation actor/evidence, terminal transitions and recovery policy. | False reconciliation or replay after uncertain effects. No automatic replay; no newly exposed reconciliation authority. |
| D05 | Versioned observations, signed revision context, immutable cross-run snapshots and synthetic two-source corroboration (`discovery/review_v11.py`, `warden/candidate_ownership.py`, `verification/review_v11.py`). Producer-consumer and freshness/tamper tests pass. | All backend owners + independent reviewer: ratify schema/canonicalization, resource/identity/revision semantics, actual source independence, controls and trusted acquisition. | Synthetic captures do not establish acquired ownership evidence; HTTP status/prose cannot be proof. Live proof capabilities remain unavailable. |
| D06 | Readiness propagation and explicit synthetic candidate HTTP/UI projection, strict receipt decoding/pagination (`product/server/app.py`, `server/schemas.py`, `ui/js/pages.js`). Operator focused tests include actual Controller-backed mobile TLS browser. | Prem, Tanishka, Yasharth: accept readiness, provenance labels, unavailable states and connected candidate projection; distinguish earlier owner fixtures from current loopback evidence. | Loopback browser does not prove final Nginx browser flow. Active finding/report acceptance still requires authorized evidence. |
| D07 | Deny-all Compose, non-root processes, reserved target zone and current topology preflight. | Prem, Ojayit + independent reviewer: approve exact synthetic enrollment, allowed/denied effects, observer independence, reset/revision procedure and measured containment. | No independent final egress/effect test or enrolled authorized target. Target dispatch stays disabled. |

## Independent safety acceptance checklist (not executed by this update)

- Name an independent reviewer and record reviewed source/image/config digests,
  including the combined Compose overlay and signed fixture manifest, without
  publishing credentials. Resolve discrepancies before any target enrollment.
- Approve exact owned synthetic scope, identities, immutable limits and separate
  observation/control sources. Confirm no real customer data, production access,
  paid calls or prohibited external effects.
- Independently observe final network egress and target effects with positive
  and negative controls; prove only the permitted Warden route can reach the
  approved synthetic application. Container startup is insufficient.
- Observe authentication denials, halt during activity, budget/rate enforcement,
  ambiguous outcome, restart, reconciliation and replay denial. Preserve all
  uncertain records and volumes; no automatic retry or destructive reset.
- Verify controlled revision changes and fresh retests, acquired corroboration
  provenance, artifact integrity and truthful Product/report states.
- Record reviewer findings and explicit acceptance/rejection for D01–D05/D07.
  Only then consider a separate reviewed activation change and an authorized
  active synthetic vertical slice. Obtain D06 owner and final release sign-off.

## Issue updates prepared for owner review

### Issue #5 — keep open

Mayank's offline inventory is merged. Discovery now also has opt-in V1.1
synthetic scoped authentication, Warden-mediated configured observation,
authenticated revision events, immutable cross-run snapshots and conservative
partial/unknown impact. Actual configured loopback producer-consumer tests pass.
See `discovery/review_v11.py`, shared candidate modules and acceptance tests.
Final Docker deny-all packaging passes; it does not activate candidate routes
or prove live discovery. Remaining: D01/D05/D07, reviewed enrollment and genuine
observation acquisition/independent containment. No fixture fallback in V1
integrated mode is authorized. Original baseline claims are historical.

### Issue #6 — keep open

Warden's singular `measurement` compatibility and readiness aliases are fixed.
Verification has scoped identity and an explicit synthetic corroborated-evidence
candidate consumer, with provenance, digest, revision/freshness and binding
checks. Configured network tests return fixture-labelled eligibility and no
finding. `http-observation.v1` remains unsupported as ownership proof. Remaining:
D01/D02/D03/D05, ratified two-digest semantics and genuine independent capture
acceptance. Current Docker unready state is expected, not evidence acceptance.

### Issue #7 — keep open

Scoped principals, immutable limits, correlation/idempotency, bounded bodies,
durable receipts and conservative unknown outcomes are implemented. Candidate
attestation-to-operation/receipt persistence and restart/reconciliation tests
pass without execution or replay. Docker deny-all preflight passes with non-root
UIDs and expected networks. Remaining: D01–D05/D07 ratification, signing-key
and reconciliation trust, reviewer delegation if required, exact approved lab
scope and independent containment. No independent acceptance or target dispatch
is claimed; singular `measurement` supersedes the old plural-envelope finding.

### Issue #8 — keep open

Controller readiness now propagates. Product has actual Controller-backed
synthetic candidate inventory/receipt HTTP and mobile TLS UI projection with
explicit provenance, pagination and unavailable evidence. Current focused
operator rerun: 3 passed, 1 Starlette warning, 16.72 s. Final Docker deny-all
startup passes; the browser test uses isolated loopback services, not final
Nginx. Remaining: D06 owner acceptance and evidence-backed active/reporting
acceptance after the safety gates. Secure cookies, Host/Origin and no direct
Product-to-Warden/target access remain required. Earlier readiness defects are
historical, not current implementation status.

## Issue description publication record

GitHub issue descriptions #5, #6, #7 and #8 were updated with the current
candidate/evidence status; their complete original requests are preserved in
collapsed historical sections. All four were re-read and verified OPEN. No
issue was closed, no approval recorded and no comment sent on behalf of an
owner. The separate issue-update text above remains available for human review.
