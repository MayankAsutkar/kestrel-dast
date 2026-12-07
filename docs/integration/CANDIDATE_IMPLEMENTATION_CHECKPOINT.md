# Inactive functional candidate checkpoint

## Functional blocker continuation after 8e70554

Implemented isolated ASGI V1.1 Discovery transport and Controller consumer;
explicit media/version negotiation rejects V1 on candidate endpoints and leaves
V1 routes unchanged. Transport has no outbound target client. Provisioning uses
a pinned operator HMAC key, monotonic durable generations and immutable run
contexts, independently matching policy, identity, limits and capability hashes.
This authenticates candidate configuration; a signature is not owner ratification.

Warden now produces fixture-labelled corroborated ownership measurements from
two separately keyed structured synthetic captures; Verification accepts them
only through its explicit synthetic validator and checks bindings, freshness,
controls and artifact digest. It returns eligibility/inconclusive, not a finding.
Separate keys authenticate distinct fixture sources; independent real-world
acquisition and containment have not been established.

Discovery can compare snapshots across explicitly authorized runs only when the
authenticated current event names the prior revision. Missing history stays
unknown; present evidence remains partial. Operation registration pins context,
policy/limits hashes, plan, authorization digest and idempotency key. Warden's
adapter resolves the actual Dispatcher row by operation key before attaching
its receipt. Reconciliation updates never queue execution; rollback is rejected.

Tests: affected integration/Discovery/Verification suite 232 passed with five
dependency warnings before the final Dispatcher-key test; final ten focused
tests passed after adding that test. Controller transport persistence and Product
graph DTO decoding passed. Ruff lint/format checks passed on changed files.
Commits: ac02261 transport/provisioning, b1f1f40 corroboration, 7b4b3d3 history
and receipt binding. These supersede the corresponding offline gaps below.

Remaining acceptance: deployable candidate service registration/packaging and
network transport, operator key lifecycle, signed approved reviewed contexts,
ratified schema/version and canonicalization, real independent corroboration,
runtime authorization decision-to-operation attestation and final containment.
Candidate operation registration binds the supplied authorization digest but
does not prove that a live Warden decision authorized it. No active dispatch or
reviewer delegation is enabled. The operator preflight at a54116f remains valid
for its old images only; Docker was not rebuilt during this continuation.

Base: a54116f. Runtime evidence supplied by the operator at this base is
`evidence/operator-final-deny-all-runtime.json`, observed 2026-12-07 08:50:32 UTC.
Raw SHA256: 7aa086944e2debb04f119eead410bb8ddc0cac7028b63418ad5834b23eecdbde.
It reports PASS_DENY_ALL_PREFLIGHT, five unready services, non-root UIDs and
localhost ingress. Independent review remains pending; several Docker health
states were still starting. No builds were repeated during this implementation.

Implemented inactive modules: shared scoped digest authentication and candidate
DTOs; Warden observation adapter bound to a separately provisioned context;
Discovery authenticated revision recording, fixed observation-source ingestion,
immutable snapshots and conservative impact; Controller durable inventory and
Product DTO projection; immutable limits pinning and authenticated receipt
inbox with no automatic replay; Verification binding/digest/freshness eligibility
validation. Synthetic observations retain fixture provenance. The actual V1
Warden observation item builder is reused by the offline handoff test.

Validation: integration + Discovery + Verification 227 passed (5 dependency
deprecation warnings). Four offline cross-component tests cover producer
measurement/store, scoped Discovery, Controller/Product projection, limits and
actual Dispatcher uncertain/reconciled receipts. No target I/O is performed.

Remaining: these modules have no active HTTP registration or negotiated runtime
transport; deployment images do not package shared root candidate modules.
Discovery candidate currently accepts synthetic fixture provenance only.
Cross-revision impact currently requires snapshots in one run, so new-run retest
history needs an explicitly reviewed scope interface. A real corroborated
ownership acquisition producer is missing: current HTTP observations cannot
supply independent controls/readback or authentication proof. Verification's
eligibility validator still requires a separately authenticated trusted loader
and reviewed expectations; it does not issue findings. Live context provisioning,
reviewer delegation, operation-to-receipt identity binding and authenticated
reconciliation authority remain incomplete. D01–D07 and independent containment
approval remain pending. Dispatch and integrated approval gates remain closed.
