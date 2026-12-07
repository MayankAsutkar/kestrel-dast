# V4 compatibility audit — working evidence, not activation approval

## Final operator evidence review - 2026-12-07

Implementation checkout: `ecb4f4296d289658f5f9f0ee2da61fa6f450286a`;
local HEAD and the existing remote-tracking integration/final ref matched.
Operator associates the build/run with this checkout. The JSON does not record
source SHA, dirty status or source labels, so it is not image-source attestation.
Reviewed report: [operator-final-technical-deny-all.json](evidence/operator-final-technical-deny-all.json),
observed 2026-12-07 14:08:49 UTC, PASS_DENY_ALL_PREFLIGHT. All five services
report ready=false, non-root UIDs, expected network memberships and localhost
only ingress. All backend Docker healthchecks were `starting` at capture.
Operator confirms Engine 29.8.2 / Compose 5.6.0, combined root+candidate config
validation, five successful image builds and six containers started/remained
running. The focused network/browser/persistence rerun reports **3 passed,
1 non-blocking Starlette warning in 16.72 s**. No builds/tests were repeated for
this evidence update.

Smoke's default `docker compose config` call has no explicit -f list; absent
COMPOSE_FILE it hashes root only. Its recorded digest equals the historical
root-only digest. Combined-overlay validation/build is operator-confirmed;
the JSON does not attest the combined overlay hash or candidate mount state.
`target_operations: 0` is a smoke constant, not independent traffic evidence.
Raw SHA256: `7ffedb5ca96b17c8c1a64beb01c10361bc48472c37c3710dbd3c1cc7407bd561`.
Committed blob SHA256 (Git newline normalization):
`85da7edcca5061ae0ed174f93b2a190c464d6d1e40f6f8aac67ba20773151247`.

Historical Nginx read-only errors are not a current reported failure. Current
process/ingress checks pass; no fresh timestamped Nginx logs were supplied.
The Starlette warning is a deprecation warning, not a test failure.

**Completed:** local non-dispatching candidate, isolated configured services,
actual Controller-backed Product mobile TLS view, persistent attestations and
receipts, and operator-confirmed final Docker deny-all packaging checks.
**Pending:** combined-overlay/source provenance attestation, D01-D07 ratification,
genuine acquired corroboration, independent final containment and authorized
active end-to-end acceptance. Dispatch and integrated approvals stay disabled.
See [FINAL_OWNER_REVIEW_PACKET.md](FINAL_OWNER_REVIEW_PACKET.md) for exact
owners/decisions, independent checklist, evidence scope and issue #5-#8 updates.
Older sections below retain historical evidence and do not override this update.


## Final Discovery delivery review

Issue #5 was re-read from GitHub: open, no comments. Commit `275222d` is an
offline fixture inventory delivery, not an integrated Discovery delivery.
The prior `test_discovery_offline_inventory.py` and review notes were already
committed at `e57ff44`; no tracked work was overwritten. Classifications below
are scoped to the stated behavior, not a claim of release readiness.

| Requirement | Status | Actual code and verification |
|---|---|---|
| Reviewed offline inventory | PASS | `discovery/inventory.py:4`, `contracts.py:86` and `catalog.py:16` classify synthetic fixtures using recorded window/review refs. `test_discovery_offline_inventory.py` checks shadow/active and missing registry evidence. This is not evidence of live review. |
| Authenticated target/run-scoped integrated Discovery (D01) | MISSING | `api.py:77` makes integrated mode unready; no service principal authentication is implemented. No claim of an authorization-denial implementation is made. |
| Warden-mediated observation (D05/D07) | MISSING | `api.py:163` accepts fixture refs only in standalone; there is no Warden client, observation capability or integrated producer. |
| Immutable snapshot/revision binding | PARTIAL | `catalog.py:16` hashes target, revision, run, observations and optional inventory context; `api.py:187` stores by ref with `INSERT OR IGNORE`. New actual-ASGI test validates persisted replay and refuses fixture refs from another revision. No reviewed integrated binding exists. |
| Observation provenance/evidence references | PARTIAL | `catalog.py:22` labels records `test_fixture`; `inventory.py:28` includes window, fixture and review refs in endpoint evidence. New test checks these refs survive the actual API and Controller DTO. Reviewed live provenance and capability semantics require D05 owner and safety approval. |
| Authenticated deployment events | MISSING | `api.py:173` explicitly rejects live change events; `api.py:194` impact accepts fixture metadata, without service authentication. |
| Conservative change impact | PARTIAL | `catalog.py:92` returns `partial` with prior snapshot and `unknown` without; `api.py:200` checks target/revision and event-id conflicts. Existing tests cover both. No authenticated integrated event source or complete impact proof exists. |
| Controller–Discovery contract compatibility | PARTIAL | `controller/compatibility.py:24` maps aliases with conflict rejection; new test submits mapped request to actual Discovery ASGI and validates its output with the actual Controller DTO and Verification `PlanInput`. The graph has no reviewed capability refs and is not evidence of a usable Verification plan. Fixture transport only; integrated interoperability is absent. |
| No unauthorized networking or integrated fixture fallback | PARTIAL | Integrated `api.py:77` skips `load_fixtures` and every operational endpoint returns 503; new test makes fixture loading fail if called. Source inspection finds no target/Warden HTTP client. This is not independent network containment proof (D07). |
| Positive and negative tests | PARTIAL | New actual-ASGI tests cover full reviewed fixture, subset degradation to unknown, revision mismatch, persisted snapshot and no integrated fixture loading; prior tests cover classification and missing review evidence. Genuine integrated authorization/observation examples do not exist. |

No authorization, delegation or dispatch gate changed. Owner decisions D01,
D05 and D07 and an independent containment review remain required. The original
V4 package text is not present in this checkout; this review uses issue #5,
the available V4 integration requests, decision register and handoffs.
Focused results: Discovery suite 11 passed; integration suite 55 passed before
the final additional Verification DTO assertion, then all four focused
Discovery compatibility tests passed with that assertion. Candidate export
drift, Ruff and formatting checks passed. These are synthetic local tests.

## Discovery delivery update

Mayank's `integration/discovery` commit `275222de8f352c5a341bf7a67df61f3696432365`
was merged into this integration branch. GitHub PR #15 merged it separately
into `feature/controller`. It adds reviewed **offline fixture** inventory
classification and capture normalization; it does not implement integrated
Warden observation or authenticated deployment events. Integrated Discovery
still fails closed and issue #5 remains open. Discovery's existing 11 tests and
the merged integration suite passed; synthetic checks exercised the new
inventory and Product DTO. The previously recorded Docker preflight used images
built before this merge and does not validate the updated Discovery image.

## Operator deny-all runtime preflight

The operator's 2026-12-07 08:07:36 UTC report records
`PASS_DENY_ALL_PREFLIGHT` for the five real services and ingress. A reviewed
copy is [operator-deny-all-runtime.json](evidence/operator-deny-all-runtime.json).
The original file's SHA-256 is
`13493330f929f31f41d794321b4320ee1cf120d0704a1cb482a0edb1c8b87be8`; Git
normalizes its line endings, producing committed-blob SHA-256
`8c51f7e77e368b64b38a3ba7a991e7beac1a12cb17526e1ee0bbe3d24862a2fa`.
The report's Compose configuration digest matches the configuration rendered
locally; the service set and recorded network memberships match that config.
All five report V1, unready and non-root; ingress reports localhost-only binding
and user `101:101`. All five container health checks are `unhealthy`, consistent
with the intended unready state. Image IDs and exact HTTP statuses are in the
report. The operator also reports successful builds and six running containers.

This is operator-provided evidence, not a signed build attestation: the report
does not identify a source commit or independently prove image-to-source
correspondence. Its `target_operations: 0` is set by the smoke script, not an
independent network observation. The smoke checks configured and inspected
topology but does not test egress or prohibited effects. Independent containment,
owner decisions, connected browser flows, persistence/restart and the joint
synthetic acceptance remain outstanding. Dispatch and integrated approvals stay
disabled.

## Final integration work, 2026-12-07

Warden now treats HTTP transport errors during outbound operations as unknown,
persists an uncertain receipt and denies replay after restart; unknowns also
count toward its circuit breaker. This conservative choice may require operator
reconciliation even if a request never reached the target. Warden regression:
95 passed, two Linux namespace skips. This does not ratify D04 or establish
independent safety acceptance.

Fresh deny-all `integration/setup.py` credentials use Warden's integrated
`controller` and `verifier` roles and Verification's target/run-scoped token
configuration, each with empty scopes. Previously generated files are not
overwritten or migrated. A regression validates the actual principal parsers.
Preflight smoke now rejects Product reporting ready while dispatch is gated;
`probe.py` rejects missing or conflicting readiness data instead of silently
converting a successful malformed response to unready. Integration tests:
24 passed, including actual DTO/candidate, readiness and setup checks. The Option B schema
has a separate unratified manifest, a proposed full VerifyInput data shape and
tests using actual Warden measurement output. Runtime support, authority and
complete wire negotiation remain pending.

Product: 126 Python and 20 UI tests passed. A local actual-process integrated
Controller/Product check observed both unready with empty scopes, and Product
reported Controller unreachable after shutdown. Fixture Controller browser
tests: 4 passed. Against the actual current Controller with standalone synthetic
peers, Product's API script passed 20/20 checks and its browser script passed
18/18 over loopback HTTP. These are not combined Docker, TLS, mobile or
independent acceptance.
Docker configuration passes but access to the engine/buildx remains denied
inside this sandbox. `RELEASE_ACCEPTANCE.md` and `RUNBOOK.md` record remaining
gates and exact operator commands. All issue closure recommendations stay open.

## Joint-merge update

Warden `b66e343` and Verification `e4e5ed7` are present in the integration
branch through `e535924` and `e4bccae`; prior local test pacing is preserved.
On this merged tree, Warden 94 passed / 2 Linux skips, Verification 149 passed,
Controller 76 passed / 7 subtests, Discovery 11 passed, Product 126 passed,
integration 18 passed and benchmark 4 passed. These are local component and
fixture tests, not a joint deployment or safety acceptance. Warden's owner
change adds request correlation, strict JSON/body handling and idempotency
hardening; Verification adds integrated evidence-loader and fail-closed tests.

The offline Option B candidate is in `contracts/v1_1_option_b.candidate.schema.json`
and `contracts/v1_1_option_b.REVIEW.md`. It separates the existing planning
digest from Warden's authorization digest, and explicitly leaves provenance,
scope, evidence truth and all runtime gates for joint review. The real V1
consumer rejects the proposed extra field, so version negotiation is required.
No owner or independent reviewer has approved the candidate. Docker access is
still denied in this environment; final topology containment remains untested.

## Remaining-blocker review, 2026-12-07

The revision test failure was a test pacing defect, not a shared test database:
`Dispatcher.reserve` counts all target dispatches in a rolling 1,000 ms window;
the laboratory policy allows five per second and the sixth fresh read arrived
within that window. The test now waits 1.05 seconds before the sixth operation;
the policy and its assertions are unchanged. Warden regression: 87 passed, two
Linux namespace tests skipped. These skips do not establish Docker containment.

Controller's peer route allowlist now admits only `GET /v1/runs/{run_id}/receipts`.
The Warden route authenticates a run-read role and checks target scope; Controller
has no new public receipt endpoint, no automatic consumption of receipts, and no
reconciliation POST or recovery/dispatch path. A mock transport test exercises
GET and rejects receipt detail and reconciliation paths. The real peer contract
and authoritative recovery semantics still require D04 agreement and joint tests.

### D05 producer–consumer comparison for Yasharth and Ojayit

| Field or semantic | Warden producer | Verification fixture ownership consumer | Decision required |
|---|---|---|---|
| Envelope/schema | `service.py:get_evidence`: `{record, measurement}`; `evidence.py:measure`: `http-observation.v1` | `core.py:FixtureEvidence` requires `fixture-ownership-schema-v2`; `warden_client.py` rejects unknown schemas | Define a separately versioned reviewed live schema and capability; never rename observation into proof |
| Measurement content | status, content type, byte count, truncation, redirect flag, allowlisted field names | resource, identity, snapshot and plan digest; positive and negative controls, valid authentication and completeness | Specify actual independently captured controls and resource/identity semantics |
| Corroboration | One HTTP observation; no independent readback fields | two distinct source refs, two timestamps and matching access results | Agree separate reviewed sources and acquisition procedure; never synthesize missing observations |
| Binding and revision | record has run, target, plan, oracle and observed revision; artifact digest hashes canonical observation | exact run/target/revision/plan/oracle plus resource/identity/snapshot and Verification binding digest | Agree authoritative revision provenance and canonical binding; Warden and Verification plan digests currently differ |
| Provenance and digest | record contains source, audit/provenance refs, digest of its measurement | fixture-only `source=test_fixture`, unique audit and provenance refs containing both sources, digest of exact ownership measurement, timestamps between issuance and record time | Define trusted live provenance, artifact canonicalization and freshness without relabelling live records as fixtures |
| Verdict | reviewed status-based oracle supplies `pass`, `fail` or `unknown` | fixture `control_outcome=pass`, both controls and valid auth, complete agreeing readback; inconclusive otherwise | Resolve semantic distinction between Warden's oracle result and control validity; add legitimate/inconclusive and unsupported schema tests |

### Separate decisions for owner review

* **D01 — Prem, Mayank, Yasharth, Ojayit + independent reviewer:** approve distinct per-service target/run scope provisioning and lifecycle (`warden/auth.py`, `verification/api.py`, Discovery API). Evidence: scoped role tests and Discovery's unready integrated state. Risk: cross-target access; dispatch stays disabled.
* **D02 — Prem, Ojayit + independent reviewer:** approve independent immutable limits resolution, digest, revision, expiry and caps (`controller/orchestration.py`, `warden/limits.py`, `warden/service.py`). Evidence: Warden pinning tests, Controller immutable-reference tests; cross-service agreement remains unproven. Risk: divergent caps; dispatch stays disabled.
* **D03 — Prem, Ojayit, Yasharth + independent reviewer:** approve exact canonical plan binding and authenticated reviewer delegation (`warden/policy.py`, `warden/approvals.py`, `controller/api.py`); relay remains off. Evidence: scoped and relay tests. Risk: forged identity or binding mismatch; approvals and dispatch stay disabled.
* **D04 — Prem, Ojayit + independent reviewer:** approve durable scoped receipt DTO, operation identity, trust, reconciliation and handling of all ambiguous transport failures (`warden/limits.py`, `service.py`, `gateway.py`, `controller/peers.py`). Evidence: Warden receipt tests and read-only transport regression. Risk: mistaken replay after an effect; automatic execution and unapproved reconciliation stay disabled.
* **D05 — Mayank, Yasharth, Ojayit, Prem + independent reviewer:** approve the live evidence and observation schema described above (`warden/evidence.py`, `verification/core.py`, Discovery contracts), with reviewed capabilities and provenance. Evidence: Verification rejects unsupported schemas. Risk: unsupported data promoted to proof; live proof and dispatch stay disabled.
* **D06 — Prem, Tanishka, Yasharth:** approve readiness and Product projection semantics after real combined TLS/browser and dependency-failure checks (`product/server/app.py`, `controller/compatibility.py`). Evidence: Product and Controller local regressions. Risk: unavailable service presented as success; execution remains disabled for other decisions.
* **D07 — Prem, Ojayit + independent reviewer:** approve final synthetic lab scope, observer separation, denied effects, reset and independently measured network containment (`compose.yaml`, `warden/docs/lab-scope-register.md`). Evidence: Warden local suite and historical Linux namespace evidence, not final Compose review. Risk: prohibited egress or effects; dispatch stays disabled.

Status labels follow the requested audit vocabulary. Local tests do not prove
joint operation or independent safety review. Source references below are relative
to the repository root. Issue text is at GitHub issues #5–#8; no comments existed
when checked. `FINAL_V4_CHECKPOINT.md` records execution restrictions.

## Issue requirements

| Issue requirement | Status | Implementation and evidence | Remaining correction / owner agreement |
|---|---|---|---|
| #5 authenticated target/run scoped integrated Warden observations, no fixture fallback | MISSING | `components/discovery/discovery/api.py:77` gates readiness to standalone; Discovery suite 11 passed | Mayank + Ojayit: implement and review scoped observation mediation; no direct target path |
| #5 observation/evidence references, capabilities, provenance and immutable snapshot/revision | OWNER_DECISION_REQUIRED | `components/discovery/discovery/contracts.py`; existing fixtures are not integrated provenance | Mayank, Ojayit, Yasharth, Prem: agree D05 schema and produce actual examples |
| #5 authenticated deployment events, conservative complete/partial/unknown impact and unknown preservation | PARTIALLY_IMPLEMENTED | `components/discovery/discovery/api.py`, `catalog.py`; local fixture tests pass | Mayank: integrated authenticated event source and real prior context needed |
| #5 positive/negative actual producer examples and readiness | MISSING | Current examples are fixture-only; integrated readiness fails closed | Mayank: deliver actual scoped examples and tests |
| #6 reviewed capability/measurement schema including controls, binding, revision and digest | OWNER_DECISION_REQUIRED | Warden `service.py` emits singular `measurement`; Verification `warden_client.py` rejects unsupported observation schema. Verification suite 134 passed | Ojayit + Yasharth + Prem: ratify ownership proof and canonical plan digest; no prose coercion |
| #6 readiness compatibility and scoped identity | PARTIALLY_IMPLEMENTED | Verification `api.py`, `warden_client.py`; Warden `service.py`; integration readiness regression passes | Review actual deployment provisioning and cross-service scopes under D01 |
| #6 immutable planning bindings without caller authority | OWNER_DECISION_REQUIRED | Verification `planning.py` binds reviewed fixture context; Warden binding differs, see `components/warden/docs/integration-decisions.md` D03/D05 | Owners and independent reviewer must agree provisioning and digest |
| #6 compatible evidence, legitimate/inconclusive, fresh retest, unsupported-schema rejection | PARTIALLY_IMPLEMENTED | Verification tests cover fixture proofs and rejections; 134 passed | Actual Warden ownership producer does not exist; jointly review live examples and retest |
| #7 scoped principals and independently resolved immutable limits matching references, expiry and caps | PARTIALLY_IMPLEMENTED | `components/warden/warden/auth.py`, `limits.py`, `service.py`; `tests/policy/test_v4_hardening.py` | Prem/Ojayit + independent reviewer must verify shared resolution and cross-service binding |
| #7 canonical binding and authenticated reviewer delegation | OWNER_DECISION_REQUIRED | Warden `policy.py`, `approvals.py`; relay disabled; Controller integrated approval disabled | Agree authenticated delegation; never trust caller-asserted reviewer |
| #7 durable receipts, uncertain reconciliation, correlation and no automatic retry | PARTIALLY_IMPLEMENTED | Warden `service.py`, `gateway.py`, `storage.py`; Controller `peers.py`; transport errors now become uncertain and block replay | Ratify cross-service receipt endpoints and reconciliation; independent review required |
| #7 reviewed observation outputs and structured measurements | OWNER_DECISION_REQUIRED | Singular wire shape implemented; ownership semantics still incompatible; Verification rejects unsupported schema | D05 review by backend owners and independent reviewer |
| #7 isolated synthetic lab, separate observer, capabilities, controlled revisions, reset and prohibited effects | PARTIALLY_IMPLEMENTED | `components/warden/docs/lab-scope-register.md`, `lab/app.py`, isolation tests and historical namespace evidence | Final Compose topology and independent review not performed; revision test now paces reads within the unchanged rate limit |
| #7 authorize/halt immutable idempotency, duplicate JSON rejection, bounded streaming | IMPLEMENTED_BUT_UNVERIFIED | `components/warden/warden/api.py`, `service.py`, `tests/policy/test_v4_hardening.py` | Complete final topology and independent safety assessment; no authority on replay |
| #8 propagate Controller readiness and unavailable information | PARTIALLY_IMPLEMENTED | `components/product/server/app.py:167`; Product 126 Python and 20 UI tests passed | Joint deployment unverified; D06 owners review |
| #8 connected runs/events/inventory/findings/audit/approvals/usage/reports/pagination and role denial | PARTIALLY_IMPLEMENTED | `components/product/evidence/handoff-v4.md`: actual standalone Controller with synthetic peers, approval decision fixture-only; Product contract suite passes | Joint connected flows, pagination and unavailable cases need actual combined execution |
| #8 TLS, secure cookies, Host/Origin, no Product access to Warden/targets | IMPLEMENTED_BUT_UNVERIFIED | `components/product/server/config.py`, `app.py`, `integration/nginx.conf`; Product suite passes | Final topology and browser TLS validation required |

## Decision requests

| Decision | Status and exact decision / recommendation | Owners and approvals | Evidence and risk; execution |
|---|---|---|---|
| D01 | OWNER_DECISION_REQUIRED: ratify distinct target/run-scoped credentials across Discovery, Verification, Controller and Warden; provision with no wildcards | Prem, Mayank, Yasharth, Ojayit and independent safety reviewer | `warden/auth.py`, `verification/api.py`; partial scoped implementation. Mis-scoping grants excess authority. Keep disabled. |
| D02 | OWNER_DECISION_REQUIRED: agree independently resolved immutable limits ref, revision, digest, expiry and caps across Controller/Warden | Prem, Ojayit and independent safety reviewer | `controller/compatibility.py`, `warden/limits.py`, `warden/service.py`; local tests only. Divergent limits permit policy drift. Keep disabled. |
| D03 | OWNER_DECISION_REQUIRED: ratify canonical plan binding and a reviewer-authenticated delegation protocol; relay remains disabled until reviewed | Prem, Ojayit, Yasharth and independent safety reviewer (Product owner if relay affects UI) | `warden/policy.py`, `approvals.py`, `controller/api.py`; false identity or mismatched bindings could authorize execution. Keep disabled. |
| D04 | OWNER_DECISION_REQUIRED: ratify durable scoped receipt lookup/reconciliation and classify ambiguous post-send errors as uncertain before mutating capability | Prem, Ojayit and independent safety reviewer | `warden/gateway.py`, `service.py`, `controller/peers.py`; incomplete classification risks replay. Keep disabled. |
| D05 | OWNER_DECISION_REQUIRED: agree versioned observation and corroborated ownership schema, artifact digest, controls, provenance, revisions and canonical plan digest | All backend owners and independent safety reviewer | `verification/warden_client.py`, `warden/service.py`, Discovery contracts; unsupported schema rejected. No proof may be inferred from prose. Keep disabled. |
| D06 | OWNER_DECISION_REQUIRED: approve readiness semantics and actual Product/Controller browser, projections and reports | Prem, Tanishka, Yasharth | `product/server/app.py`, Product handoff; correction tested but joint deployment unavailable. Active execution remains disabled for other decisions. |
| D07 | OWNER_DECISION_REQUIRED: approve exact synthetic scope, denied effects, observer and isolation evidence on final topology | Prem, Ojayit and independent safety reviewer | `warden/docs/lab-scope-register.md`, `compose.yaml`, historical namespace negative control; final containment not established. Keep disabled. |

## Draft comments (not posted)

### #5
Discovery remains standalone-only at `discovery/api.py:77`; its 11 local tests pass, but those tests do not establish integrated Warden-mediated observations or authenticated deployment events. No `integration/discovery` branch appeared in the current GitHub API listing. Please provide the scoped implementation, immutable observation/provenance examples and conservative impact tests, and review D01/D05/D07. Keep this issue open.

### #6
The merged Warden now emits the singular `measurement` envelope. Its `http-observation.v1` still lacks the ownership controls and corroboration required by Verification; the latter must reject it as unsupported. Verification's 134 local tests passed. Please jointly review a versioned ownership capability/schema and canonical binding with Ojayit and Prem, then supply actual producer examples and fresh retest evidence. Keep integrated policy disabled and this issue open.

### #7
Warden includes scoped roles, policy/limits pinning, binding and additive receipts, with synthetic-lab and historical namespace evidence. Final Compose containment and independent sign-off remain outstanding; D03 delegation and D05 proof schema remain unratified. HTTP transport failures now produce uncertain receipts that block replay, including across restart; Warden's current suite reports 95 passed and two Linux tests skipped. Please review the exact D01–D05/D07 decisions and rerun final topology checks with an independent reviewer. Keep dispatch disabled and this issue open.

### #8
Product now propagates Controller readiness. Product's 126 Python tests and 20 UI tests passed locally; the owner handoff records real Controller testing in standalone mode with synthetic peers, not joint deployment. Docker access prevented a fresh combined check. Please review D06 and provide joint TLS browser/report, pagination, role-denial and unavailable-dependency evidence. Keep this issue open.

## Final branch technical addendum (after `71f788d`)

Branch `integration/final` incorporates all five owner deliveries. The original
VoyageHack statement and full V3/V4 plan text are not in this checkout; their
hash and derived requirements in the existing register remain the available
local reference. GitHub issues #5–#8 were re-read and remain open. This section
records new work only; earlier matrices remain historical evidence, not current
test counts.

| Issue | New implementation and actual check | Status and remaining blocker |
|---|---|---|
| #5 | Discovery's bounded V1 parser now rejects duplicate JSON fields at either envelope depth, non-finite constants and malformed JSON. Four negative requests run through its actual ASGI API; integrated mode continues to reject fixture access. | PARTIALLY_IMPLEMENTED. No authenticated run/target scoped Warden observation, trusted run revision, authenticated deployment event or live snapshot. D01/D05/D07 and independent containment remain required. |
| #6 | `verification/review_v11.py` adds an offline-only strict Option B VerifyInput and proposed corroborated-ownership DTO, with shape and V1 rejection tests. It is not imported into active verification. | OWNER_DECISION_REQUIRED. Warden's `http-observation.v1` still cannot establish ownership or trusted revision; no real reviewed producer or approved trust validation exists. D03/D05. |
| #7 | Controller now rejects reused and malformed integrated peer credentials before creating clients; no Warden wire or policy activation changed. | PARTIALLY_IMPLEMENTED. Distinct tokens do not prove target/run scope. Warden observation's `revision` derives from a target header, and `/v1/observe` has no independently bound run revision. D01–D05/D07 and independent review remain. |
| #8 | Product report and browser findings collection now refuse a repeated cursor or a nonterminal cursor at the ten-page bound; reports mark findings unavailable instead of giving partial totals. | PARTIALLY_IMPLEMENTED. Actual combined TLS browser and post-change Docker evidence remain absent. D06 owner acceptance remains. |

The Warden observation producer supplies run/target/identity, endpoint and
evidence refs, and aggregate audit refs. Its target application revision is
not a trusted run binding. A future versioned observation must carry a
policy-resolved capability and independently reviewed run revision, with
authenticated provenance; Discovery must validate these before making an
immutable graph. Do not synthesize that revision from the caller, HTTP header,
or offline fixture. The reviewed ownership schema additionally needs distinct
control and readback sources before Verification can produce a finding.

### Updated GitHub issue comment drafts (not posted)

* **#5:** Mayank's `275222d` offline inventory is merged. Actual ASGI tests
  confirm immutable fixture snapshots, conservative partial/unknown impact and
  integrated no-fixture fallback. The final branch additionally rejects
  duplicate/non-finite JSON. Integrated scoped Warden observation, trusted
  revision binding and authenticated deployment events remain missing; D01,
  D05 and D07 require owner and safety review. Keep open.
* **#6:** A strict offline Option B DTO and negative V1/schema tests now exist.
  Warden `http-observation.v1` lacks independently corroborated ownership
  controls and trusted run revision; Verification must keep rejecting it.
  D03/D05, authenticated producer provenance and real fresh-retest examples
  remain outstanding. Keep open.
* **#7:** Warden local regressions passed 95 with two Linux skips. Controller
  now refuses duplicate peer tokens, but server-side scopes, immutable shared
  limits, reviewer delegation, authoritative reconciliation and trusted
  observation revision need D01–D05/D07 decisions. No independent final
  containment acceptance exists. Keep dispatch off and issue open.
* **#8:** Product passed 127 Python, 21 Node UI and four fixture browser tests.
  Findings now fail closed when pagination is incomplete, including reports.
  The earlier deny-all preflight predates these changes; combined TLS browser,
  real Controller pagination and D06 owner acceptance remain. Keep open.

Local regression on this branch: Controller 77 passed plus 7 subtests;
Verification 152 passed; Warden 95 passed with two Linux namespace skips;
Product 127 Python, 21 Node UI and 4 fixture Edge browser tests passed;
integration plus Discovery 70 passed; benchmark 4 passed. These
component and fixture checks do not constitute active execution or independent
containment. A Docker daemon connection from Codex was denied; the prior
`PASS_DENY_ALL_PREFLIGHT` evidence predates Mayank's merge and these changes.

## Final local non-dispatching technical acceptance

Implementation commits a16c75a, 39fb3bb and 65e7639 complete the configured
four-service loopback handoff, Controller attestation/receipt persistence,
Product candidate HTTP/UI projections, and signed-config lifecycle checks.
See RELEASE_ACCEPTANCE.md for the current evidence and operator commands.
Affected integration/Discovery/Verification: 239 passed; Product Python 127
passed; UI 21 passed. Final focused tests: three passed, including mobile Edge
with actual Product over local TLS. No target execute/gateway calls occurred.
Final Docker images remain unverified; operator preflight at a54116f is historical.
D01-D07, genuine corroboration acquisition and independent containment remain
pending. Dispatch and integrated approvals remain disabled. No keys, private
configuration or temporary evaluator files were committed.
