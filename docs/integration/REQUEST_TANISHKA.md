# Tanishka: dependency readiness and actual Controller validation

Requested on baseline d8ee9d1; owner branch `integration/product`.
Please return an owned-path SHA, actual Controller-backed test results and examples.

Observed at `server/app.py:288` and `:301`: Product marks itself ready when Controller
is reachable and compatible, even when Controller's V1 `ready` is false. This was
reproduced in the actual five-service Compose deployment. Please propagate readiness
without converting unavailable data to zero or success. Root Docker health checks
temporarily check Controller readiness as well.

Prem provides actual run/event/inventory/finding/audit/approval/usage projections,
stable event evidence refs, authenticated deploy/retest/halt, and candidate schemas.
Product DTO decoding is tested against Controller-generated fixture results; those
results remain labelled fixture. Please verify connected UI/report/pagination flows,
role denials, and the actual unavailable state. No direct Warden/target access.

Root TLS ingress is localhost-only and preserves secure cookies and Host/Origin.
Local CA certificate trust remains an operator action; no secure-cookie weakening.
Integrated target operations remain disabled pending D01-D07. Review D06 and report
any exact controller projection mismatch for Prem to fix.
