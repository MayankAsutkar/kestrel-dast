# Ojayit: trust-boundary decisions and lab overlay

Requested on baseline d8ee9d1; owner branch `integration/warden`.
Please coordinate with an independent safety reviewer and return owned-path SHA,
reviewed schemas, bounded test evidence and explicit decision approvals.

Required before activation:

- D01/D02: scoped service principals and independently resolved immutable limits
  with revision/expiry/caps matching Controller references.
- D03: canonical plan/run/identity/policy/limits/capability binding; authenticated
  reviewer delegation. Controller cannot assert reviewer identity for real approvals.
- D04: authoritative durable uncertain-operation receipt/reconciliation. `service.py`
  startup marks pending operations interrupted using a non-envelope response; API
  caches response envelopes with old request IDs. Prem now sends stable correlation
  IDs in both envelope and X-Request-ID. No uncertain execution is automatically retried.
- D05: agree observation outputs and structured measurements with Mayank/Yasharth.
  `get_evidence` currently returns `record+measurements`, incompatible with verifier's
  `record+measurement` type and measurement fields. Review rather than just rename.
- D07: provide an owned lab overlay/config with exact synthetic scope, denied effects,
  separate observer, reviewed capabilities, fresh revision changes and safe reset.
  Root Compose reserves a target network accessible only to Warden; no target is started.
- Confirm `/authorize` and `/halt` immutable idempotency semantics and duplicate JSON
  field rejection/body streaming bounds. These must not grant authority on replay.

Root integration/Dockerfile.warden initializes non-root-owned state/anchor directories;
your code is unchanged. All five real services can start in deny-all mode. This is
not independent isolation proof. Approval and target dispatch stay disabled.
