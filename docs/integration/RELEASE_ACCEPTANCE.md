# Joint release and synthetic acceptance checklist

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
