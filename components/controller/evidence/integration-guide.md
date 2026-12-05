# Integration prerequisites

Contract V1 is the local working specification; integration owner review and
ratification of executable schemas remain necessary. Controller must call
Discovery, Verification and Warden over authenticated private HTTP only.
Real target execution and scope decisions belong exclusively to Warden. A test
double supplies synthetic evidence and is never evidence of actual integration.

Configure the controller explicitly via `KESTREL_MODE`, `KESTREL_STATE_DIR`,
`KESTREL_IDENTITIES` and `KESTREL_LIMITS`, and configure peer endpoints and
secrets through protected deployment settings. In integrated mode,
`KESTREL_DISCOVERY_URL`, `KESTREL_VERIFICATION_URL`,
`KESTREL_WARDEN_URL` and their corresponding `_TOKEN` values are required.
The peer client has an allowlist of Contract V1 paths, bounded responses,
timeouts, no redirects and no environment proxy inheritance. It refuses
standalone fixture transport in integrated mode. Identity delegation, production
resolution and expiry of `limits_ref`, authoritative reconciliation of
uncertain operations, and cross-service schema/version compatibility must be
agreed before integrated deployment. Do not place secrets in `.env.example` or
in committed fixtures.

Standalone mode persists fixture peer approvals in `fixture-peers.sqlite3`,
controller runs and approval checkpoints in `controller.sqlite3`, and optional
fixture model accounting in `fixture-model.sqlite3` under
`KESTREL_STATE_DIR`. Keep this directory writable by the service identity and
persist it across restarts. The controller revalidates a pending decision and
requests a new Warden authorization when it resumes. Real Warden execution
reconciliation has no Contract V1 endpoint. The fixture-only signed receipt
helper is not a substitute; uncertain real operations must remain stopped.

An external provider is not enabled. `KESTREL_FIXTURE_MODEL` is an optional
standalone-only JSON object with `daily_cap` and `approved_refs`; its
`TST` prices and usage are synthetic and do not establish permission to use
a real provider. Omit it for rule-only operation.
Network isolation, Warden's own enforcement and peer credentials require an
independent integration review; a container image does not prove isolation.
