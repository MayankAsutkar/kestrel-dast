# Compatibility decisions and activation blockers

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
