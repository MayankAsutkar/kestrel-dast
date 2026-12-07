# Inactive functional candidate checkpoint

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
