# Integration handoff

Status: **LOCAL_READY; INTEGRATION_PENDING**. Branch `feature/controller`; baseline `b8685ca20b8fecefcc6ac31a41576a72ddea6fbe`. The user corrected the authorized origin to `https://github.com/MayankAsutkar/kestrel-dast.git`. All P-T01-P-T13 local gates, Docker build/image-content inspection, non-root runtime, authenticated synthetic operation, restart persistence, fresh locked installation, full suite and dependency audit passed. `final-docker-verification.txt` records the image digest and actual command results. Commit, push and remote SHA must be recorded after final staged review. Contract V1 is the authorized local working specification; formal ratification remains pending.

Startup and synthetic demo commands are in `README.md`. `contract-coverage.md` maps each Controller-owned route to its schema, implementation and tests. `implementation-checklist.md` and `test-report.md` record completed local gates and remaining integration-only requirements. Standalone findings, audit data, approval decisions and cost values are fixture data; no actual vulnerability or provider bill is asserted.

The integration owner must agree peer authentication and executable schemas, production `limits_ref` resolution/expiry, trusted reviewer identity delegation, and authoritative reconciliation for uncertain Warden executions. Verify Warden's own scope enforcement and network isolation independently. Configure explicit private peer URLs and credentials; integrated mode must reject missing or incompatible services. Keep paid model dispatch disabled until separately authorized and priced. Do not treat local fixture receipts as real Warden receipts.

| Teammate | Controller integration handoff |
|---|---|
| Mayank (Discovery) | Confirm authenticated `/v1/discover`, snapshot and impact response schemas, revision and snapshot references, source confidence, and unavailable/incompatible behavior against `controller/peers.py` and the route matrix. |
| Yasharth (Verification) | Confirm typed plan, deterministic verification, evidence/finding references and fresh retest results; only Verification can establish confirmed findings. |
| Ojayit (Warden) | Confirm policy decision, exact plan binding, reviewer identity delegation, execution idempotency, halt/audit integrity, isolation, and an authoritative process for uncertain execution; no new endpoint is assumed. |
| Tanishka (Product) | Use `contract-coverage.md` and README envelopes for authenticated routes, cursor pagination, safe errors and synthetic provenance; render fixture findings and `TST` costs as test data. |

The team must test actual peers end to end and ratify Contract V1 before any
`INTEGRATED_VERIFIED` claim. The local tests do not establish those results.
