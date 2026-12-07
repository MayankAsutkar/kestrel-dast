# Joint release and synthetic acceptance checklist

## Final local non-dispatching technical acceptance

This section supersedes earlier unfinished technical items below. Base
`bf68071`; implementation commits `a16c75a`, `39fb3bb`, `65e7639`.

| Requirement | Implementation and observed evidence |
|---|---|
| Configured services | Signed synthetic configuration loads actual Warden, Discovery, Controller and Verification factories on four separate loopback sockets. Discovery calls Warden; Controller calls Discovery; Verification accepts explicitly fixture-labelled corroboration. Scoped credential denial and dependency loss fail closed. V1 remains unready; `/v1/verify` remains 503. |
| Attestation/receipt persistence | Actual Warden policy authorization is attested, independently checked by Controller with a pinned key, persisted and associated with an operation-key-resolved Dispatcher receipt. Restart, expired/missing/conflicting bindings, reconciliation and reverse-transition rejection pass. Reservations are synthetic storage records only; no execute/gateway call occurs. No automatic replay is queued. |
| Product | Actual Product proxies candidate HTTP state from actual Controller. Candidate inventory has explicit synthetic provenance; missing evidence remains unavailable; receipts are strictly decoded and paginated. The dedicated UI route `#/candidate?run=...` states that no acquired evidence or verified live finding is asserted. Mobile Edge over local TLS passed with secure cookies; certificate errors are ignored only in the isolated test browser context. |
| Lifecycle | Same signed config restarts; generation rollback, same-generation mutation and changed existing-run context are rejected. Disabling candidate registration removes routes without deleting candidate DBs or uncertain receipts. |

Validation: `integration/tests` + Discovery + Verification: **239 passed**, five
dependency deprecation warnings. After final lifecycle assertions, focused
network/browser and persistence tests: **3 passed**, one dependency warning.
Product unit/contract: **127 passed**; Node UI: **21 passed**. Earlier failed
attempts exposed the Verification V1 middleware/candidate integration defect
and test loop/lifespan setup; those were corrected. No assertions or safety
limits were relaxed. Tests use signed synthetic inputs, not acquired findings.

The final-image Docker/Nginx run is still pending. The prior operator
PASS_DENY_ALL_PREFLIGHT at a54116f does not validate these changes. From normal
operator PowerShell after reviewing the local commits:

```powershell
docker compose -f compose.yaml -f compose.candidate.yaml config --quiet
docker compose -f compose.yaml -f compose.candidate.yaml build controller discovery verification warden product
docker compose -f compose.yaml -f compose.candidate.yaml up -d
python integration/smoke.py --output .audit-tmp/operator-final-technical-deny-all.json
```

These commands keep candidate registration disabled and preserve volumes and
credentials. Configured synthetic-service acceptance is reproducible with
`python -m pytest -q integration/tests/test_candidate_acceptance.py
integration/tests/test_attestation_persistence.py` in the existing project test
environment. Browser acceptance requires local Playwright/Edge and the existing
private localhost TLS fixture; missing prerequisites are recorded as a skip.
No private signed configuration or keys are committed or overwritten.

Remaining external gates: final operator image/runtime evidence, affected-owner
D01–D07 ratification, reviewed key/provisioning lifecycle, genuine independent
corroboration acquisition and independent final containment acceptance. A
synthetic eligible-for-review result is not a verified live vulnerability.
Dispatch and integrated approvals remain disabled. Classification:
**LOCAL_NON_DISPATCHING_CANDIDATE_ACCEPTANCE_PASSED; RELEASE_BLOCKED**.

## Deployable candidate continuation

Actual Discovery, Warden, Controller and Verification factories now have
disabled-by-default candidate registration. Opt-in `synthetic` configuration
requires a signed operator document and pinned key file. The optional
`compose.candidate.yaml` mounts the shared package read-only; it does not set
registration or enroll a target. Existing V1 readiness stays unready.

Actual loopback HTTP validated the Discovery factory, scoped versioned calls,
Controller persistence, authentication denial and V1 deny-all readiness.
Signed synthetic configuration and tamper rejection were tested. Candidate
attestation preserves a denied policy decision and rejects altered, stale and
cross-operation attestations. The service wrapper obtains its decision from
actual Warden authorization; its full network/receipt path is not accepted yet.
Affected integration/Discovery/Verification: 236 passed, five dependency
warnings. Product UI: 21 passed. A prior combined attempt hit a Discovery
timestamp substring assertion; the unchanged capture suite rerun passed.

Remaining implementation/acceptance: final configured multi-service candidate
network test, Controller candidate inventory projection into Product's actual
HTTP/UI route, evidence/receipt pagination through that route, full attestation
handoff to operation persistence, and signed-config lifecycle/rollback handling.
New factory registration is not evidence these remaining paths work. Final TLS
browser, owner ratification, real corroboration acquisition and independent
containment acceptance remain outstanding. Historical Tanishka fixture and
standalone browser results do not verify this deployment.

Operator deny-all packaging check after review (preserve credentials and volumes):

```powershell
docker compose -f compose.yaml -f compose.candidate.yaml config --quiet
docker compose -f compose.yaml -f compose.candidate.yaml build controller discovery verification warden
docker compose -f compose.yaml -f compose.candidate.yaml up -d
python integration/smoke.py --output .audit-tmp/operator-deployable-deny-all.json
```

These commands leave candidate registration disabled. Do not enable target
dispatch or integrated approvals. Signed synthetic fixture configuration needs
separately mounted private files and owner review; none were generated or
committed. No post-change Docker or connected TLS browser pass is claimed.

Status: **BLOCKED; not competition-ready or independently accepted.** This
checklist prepares the joint run; it does not authorize target operations.
Decision packet: [FINAL_V4_AUDIT.md](FINAL_V4_AUDIT.md); historical and current
decision state: [DECISIONS.md](DECISIONS.md). Contract review candidate:
`contracts/v1_1_option_b.REVIEW.md`. No owner consent has been inferred.

| Gate | Required evidence | Current state |
|---|---|---|
| D01–D07 | Affected owners approve identity, limits, binding, receipts, evidence, Product and topology decisions; independent reviewer approves safety-critical decisions | PENDING |
| Discovery | Mayank's authenticated run/target-scoped Warden observation and deployment-event implementation; positive, negative and revision examples | Offline inventory commit `275222d` merged and its actual fixture API/Controller DTO reviewed; integrated authentication, Warden mediation, event ingestion and live examples remain missing. See Discovery matrix in `FINAL_V4_AUDIT.md` |
| Contract | Ratified version negotiation, actual cross-service producer/consumer validation, digest canonicalization, scope and evidence provenance | REVIEW_CANDIDATE, not active |
| Runtime | Five actual images, deny-all startup, authenticated health, persistence, restart and dependency-failure behavior | PARTIAL: operator report `PASS_DENY_ALL_PREFLIGHT` at 2026-12-07 08:07:36 UTC predates the Discovery merge; [runtime evidence](evidence/operator-deny-all-runtime.json). Rebuild/retest updated Discovery; persistence, restart and broader failure handling remain unverified |
| Product | Connected TLS browser, role denials, readiness, event, inventory, finding, audit, approval, usage, pagination and report flows | Prior owner standalone evidence; joint browser NOT RUN |
| Containment | Independent observer exercises final approved synthetic network including prohibited effects, negative control, halt and reset | NOT RUN; historical namespace evidence is not final topology acceptance |
| End-to-end | Only after approvals: signed synthetic change → scoped discovery → reviewed planning → authorization → bounded execution → corroborated evidence → verification and human review → report → revised target and fresh retest → halt/recovery | BLOCKED; current safe test is disabled-path behavior only |
| Benchmark | Reproducible precision, recall, F1, false positives, abstentions, coverage, changes, latency, budget/cost and halt measurements with label provenance | Existing constructed synthetic benchmark only; blind evaluator and real-world superiority claims unavailable |

Keep hidden evaluator labels outside planner/verifier inputs and do not commit
them. No paid provider calls, real target traffic, production access or active
dispatch are authorized by this checklist. Do not remove or replay uncertain
receipts. Stop the named Compose project without deleting volumes if a preflight
fails. Rollback and approval conditions are in `DECISIONS.md` and `RUNBOOK.md`.

## Issue disposition drafts

* **#5 — leave open.** Integrated authenticated observation, deployment events,
  snapshot binding and owner-provided actual examples are missing. D01/D05/D07
  and Mayank's delivery remain required.
* **#6 — leave open.** Ownership evidence and distinct authorization/planning
  bindings remain unratified; Warden HTTP observations are not proof. See the
  Verification joint proposal and Option B candidate. D03/D05 approval and
  actual reviewed producer/consumer evidence are required.
* **#7 — leave open.** Warden hardening and local tests are available; final
  topology, cross-service limits and receipt/reviewer contracts need owner and
  independent safety review. Never retry ambiguous operations automatically.
* **#8 — leave open.** Product readiness propagation and local Controller-backed
  testing are available; final integrated TLS/browser and error-state evidence
  remain outstanding. D06 owner acceptance is required.

## Final branch acceptance delta

The current branch adds strict local compatibility checks for peer credential
separation, Discovery JSON integrity, a disabled V1.1 Verification review DTO,
and complete Product findings pagination. These do not change any activation
gate. The previous operator deny-all preflight is valid evidence for its
recorded images only; it predates the Discovery merge and current changes.

Final acceptance remains **BLOCKED**. An operator must rebuild affected images
and rerun the deny-all preflight on the final source, preserving state. Then
the D01–D07 owners must ratify the shared contract and an independent reviewer
must accept synthetic scope, provenance and containment before any dispatch or
integrated approval is enabled. A post-approval synthetic vertical slice and
connected TLS browser checks have not been performed. No real target or paid
provider operation is authorized by this document.
