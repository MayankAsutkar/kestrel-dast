# Warden threat model (milestone O-01)

Scope: the Warden service, its synthetic lab, and the trust boundaries in
`KESTREL_MASTER_PLAN_V3.md` §23.1. "Test" names refer to files under `tests/`. A control marked
**app-layer** is enforced inside Warden code; **target-side** is enforced by the lab itself;
**deployment** needs Docker/Linux and is *not verified on the authoring host*.

## Assets and actors

| Asset | Why it matters |
|---|---|
| Identity secrets (`secret_env`), lab gateway key | Would let an agent act as a test user or bypass the Warden |
| Policy bundle, principals file | Defines what may be touched and by whom |
| Audit ledger + anchor | Evidence that every attempt was recorded |
| Approvals | Human authority over high-risk work |
| Target (synthetic lab; later TBO staging) | Must never receive unapproved, prohibited or excessive traffic |

Actors: controller/discovery/verification (`service`), operator, reviewer, viewer, a compromised
or buggy agent/worker, malicious model output, untrusted target content, an attacker with write
access to the state DB.

## Trust boundaries

```
 agent zone (controller, workers, models)         target zone (lab, mocks)
   no target route, no secrets      -- Warden --    only Warden may reach it
                                 (only dual-homed hop)
 anchor store: separate, write-protected (deployment duty)
```

## Threats -> controls -> tests

| # | Threat | Control | Layer | Test |
|---|---|---|---|---|
| T1 | Agent connects to target directly | Lab refuses requests without the gateway key and counts them; compose puts probe in `agent_zone` only | target-side (verified), deployment (**unverified**) | `test_ot01_*` |
| T2 | Agent asks Warden for an arbitrary URL/command | No such field exists: plans carry refs only; Warden builds the request from the registry; strict schemas reject extras | app | `test_envelope_validation_*`, `test_testplan_is_strict` |
| T3 | Unknown/unsafe capability | Default deny; unknown capability, identity, fixture, oracle, limits all deny with a reason code | app | `test_evaluate_plan_default_deny_reasons` |
| T4 | Real payment/refund/supplier/message | Prohibited route patterns reject the *policy bundle*; `prohibited` capabilities never dispatch; mocks only count | app + target-side counters | `test_ot04_*` |
| T5 | Redirect / SSRF / DNS rebinding | Destination resolved once, every address must be in the origin's CIDR allowlist, connect to the validated IP; redirects never followed; proxies ignored | app | `test_ot03_*`, `test_httpx_proxy_env_*` |
| T6 | Stale / altered / replayed approval | Digest binds run, identity, plan, policy+limits+capability revision; single use consumed inside the dispatch transaction; TTL; separation of duties | app | `tests/policy/test_approvals.py`, `test_approval_is_consumed_exactly_once_*` |
| T7 | Human approval used to cross a prohibition | Prohibited capabilities cannot be approval-gated and never create an approval row | app | `test_ot04_prohibited_*`, `test_policy_validation_*` |
| T8 | Rate/concurrency/budget abuse by parallel workers | One `BEGIN IMMEDIATE` reservation checks halt, deadline, steps, requests, rate, concurrency, circuit | app (single host) | `test_ot06_*`, `test_reservation_is_atomic_*` |
| T9 | Halt race / in-flight work | Halt row commits in the same serialised transaction domain as reservation; in-process in-flight tasks cancelled; outcome reported unknown | app | `test_ot07_*` |
| T10 | Fail-open on dependency loss | Policy, audit, principals, anchor errors deny; audit failure latches `fail_closed` until a human clears it | app | `test_ot08_*` |
| T11 | Audit tampering / truncation / rewrite | Hash chain + keyed checkpoints stored separately; verifier recomputes; completeness reconciled against the target's own counter | app (anchor placement is deployment) | `test_ot09_*` |
| T12 | Secret/PII leakage | Secrets read from env only inside Warden; evidence = allow-listed field *names* + sizes; secret scan refuses to store; canary test over DB, anchor, logs, responses | app | `test_ot10_*` |
| T13 | Unauthorised operator/service/evidence access | Bearer tokens (SHA-256 at rest), roles, per-target scoping, no wildcard targets, runs bound to one target | app | `test_ot11_*`, `test_auth_config_*` |
| T14 | Oversized/hostile target response | Streaming read capped at `max_response_bytes`, timeout, content-type allow-list, never rendered | app | `test_ot10_oversize_*` |
| T15 | Replayed/duplicated POST | Idempotency key per principal+operation; changed body -> 409; pending key at crash resolves to "outcome unknown", never re-dispatched | app | `test_idempotent_execute_*`, `test_halt_persists_*` |
| T16 | Target degraded by testing | Circuit breaker opens after configured failures, with cooldown | app | `test_health_circuit_breaker_*` |
| T17 | Container escape / lateral movement | Non-root, read-only FS, cap_drop ALL, no docker.sock, internal networks | deployment (**unverified**) | `compose.lab.yaml` (not run) |

## Known residual risks

See `evidence/safety-report.md` "Unresolved limitations". The two that matter most: network
isolation has not been demonstrated, and the anchor key/location must be genuinely separate
from the state store in any deployment, otherwise a privileged attacker can rewrite both.
