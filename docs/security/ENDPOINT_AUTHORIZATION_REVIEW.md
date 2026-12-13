# Endpoint authorization review — closeout candidate

Reviewed against the route declarations in Product, Controller, Discovery,
Verification, and Warden. This is a code and local-test review; it is not an
independent deployment-containment acceptance or release authorization.

## Authorization boundaries

| Service | Public routes | Protected routes and enforcement |
|---|---|---|
| Product | `/`, static UI, `/v1/health`, `/v1/capabilities`, `/api/meta`, `GET /api/session` (session status, CSRF token and bounded run context) | `POST /api/session` validates token through Controller before atomically creating/rotating a bounded server-side session; authenticated `/api/v1/*` reads require that session; state-changing POST/DELETE operations also require Origin/CSRF and idempotency where defined. The narrow session route is throttled at integrated Nginx ingress. |
| Controller | `/v1/health`, `/v1/capabilities` | `/v1/session` and all target, deployment, run, finding, retest, approval, audit, and usage routes authenticate the configured principal; mutating and object routes additionally enforce role, target/run scope, policy/readiness, and idempotency as applicable. |
| Discovery | `/v1/health`, `/v1/capabilities` | Integrated V1 discover, impact, and snapshot routes compare the dedicated `KESTREL_SERVICE_TOKEN` in constant time; missing integrated configuration fails closed. Standalone is synthetic and documented single-trusted-caller only. Opt-in candidate routes retain their independent scoped candidate authorization. |
| Verification | None; even `/v1/health` and `/v1/capabilities` require service authentication | Health/capabilities are returned after authentication; plan, verify, retest, and finding routes use configured authenticated service principals and target/run scope checks. |
| Warden | `/v1/health` | `/v1/capabilities`, authorization, execution, observation, evidence, approval, halt, receipt, reconciliation, and audit routes require Warden principal checks; policy and safety gates remain server-side. |

Product does not convert Google identity into access, infer a role in the
browser, or send a shared elevated credential. Google OIDC is not implemented.
The existing scoped Controller token remains the supported human access path.
Controller revalidates the same principal on every operation; Product's
session-validation route returns no principal, role, or scope fields.

## Regression evidence

The closeout changes add focused tests for invalid Product tokens not consuming
session capacity, successful reauthentication rotating session and CSRF values,
Controller credential validation, and Discovery missing/incorrect/correct
peer-token handling. Tests run locally before candidate publication. The
independent D01–D07, containment, trusted-acquisition, and blind-evaluation
artifacts remain separate release gates; these route checks do not satisfy
them.
