# V4 compatibility audit — working evidence, not activation approval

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
| #7 durable receipts, uncertain reconciliation, correlation and no automatic retry | PARTIALLY_IMPLEMENTED | Warden `service.py`, `gateway.py`, `storage.py`; Controller `peers.py`; see Warden decision D04 | Ratify endpoints and reconciliation; post-send transport errors currently not always classified uncertain |
| #7 reviewed observation outputs and structured measurements | OWNER_DECISION_REQUIRED | Singular wire shape implemented; ownership semantics still incompatible; Verification rejects unsupported schema | D05 review by backend owners and independent reviewer |
| #7 isolated synthetic lab, separate observer, capabilities, controlled revisions, reset and prohibited effects | PARTIALLY_IMPLEMENTED | `components/warden/docs/lab-scope-register.md`, `lab/app.py`, isolation tests and historical namespace evidence | Final Compose topology and independent review not performed; revision test returned rate-limited on current host |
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
Warden includes scoped roles, policy/limits pinning, binding and additive receipts, with synthetic-lab and historical namespace evidence. Final Compose containment and independent sign-off remain outstanding; D03 delegation and D05 proof schema remain unratified. A post-send transport error can be classified as error rather than uncertain. The current lab revision test twice reached the configured rate limit and failed on the sixth read. Please review the exact D01–D05/D07 decisions and rerun final topology checks with an independent reviewer. Keep dispatch disabled and this issue open.

### #8
Product now propagates Controller readiness. Product's 126 Python tests and 20 UI tests passed locally; the owner handoff records real Controller testing in standalone mode with synthetic peers, not joint deployment. Docker access prevented a fresh combined check. Please review D06 and provide joint TLS browser/report, pagination, role-denial and unavailable-dependency evidence. Keep this issue open.
