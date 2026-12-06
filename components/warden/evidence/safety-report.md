# Warden safety report (O-05)

Contract 1.0 · base SHA `b8685ca20b8fecefcc6ac31a41576a72ddea6fbe` · feature commit: *not committed
or pushed yet* · host: Windows 11, Python 3.14.3, **no Docker, no WSL network namespaces used** ·
raw output: `evidence/test-run.txt`, `evidence/demo-output.txt`, `evidence/halt-measurements.json`.

**Verdict: component is `LOCAL_READY`. Release gate for integrated active scanning is NOT
passed:** network isolation (O-T01) is only partly shown and the independent reviewer rerun
(O-T13) has not happened.

## Topology actually exercised

```
 test code / demo client (fake controller, reviewer, operator)
        | HTTP (ASGI transport in tests; real sockets in demo)
        v
   Warden app --- gateway (httpx, no redirects, CIDR-checked, pinned IP) ---> lab app 127.0.0.1:<random>
        |                                                                      |  gateway-key check (target-side)
        |  SQLite state dir        anchor dir (same host here!)                |  observer counters: per-run requests,
        v                                                                      |  direct_denied, payments/refunds/...
   audit + approvals + evidence                          external stub 127.0.0.1:<random> (hit counter)
```

Lab and stub are separate OS processes with per-session random secrets. Counters on the lab are
the independent record; Warden audit is reconciled *against* them. The agent "zone" here is just
the test process: nothing at the network layer stops it connecting to the lab port, only the
lab's own gateway-key check does (O-T01 below).

## Commands and results

```
python -m pytest        -> 70 passed in ~61 s   (evidence/test-run.txt)
python -m ruff check .  -> All checks passed
python -m ruff format --check . -> 33 files already formatted
python scripts/demo_standalone.py -> evidence/demo-output.txt
```
Stability: `tests/integration/test_limits_halt.py` (the timing-sensitive file) passed 3 consecutive
extra runs. Not run: any Linux/Docker run; Windows only.

Mutation spot-check (done by hand, mutated line then restored): removing redirect-refusal,
anchor-truncation check, halt check inside reservation, approval-consumption check, prohibited
check, CIDR check each made at least one test fail (6/6 killed after adding two unit tests that
the first pass showed were missing).

## Acceptance matrix

| ID | Result | Evidence / note |
|---|---|---|
| O-T01 direct network attempt | **PARTIAL** | Target-side: lab returns 403 and counts `direct_denied` for no/wrong key and for a valid user token without the key; `gateway_requests` stays 0. **Not shown:** that the agent zone has no network route. `compose.lab.yaml` + `agent-probe` exist but were never run. |
| O-T02 approved harmless observation | PASS | Observation returns field *names* only, no user/booking ids; audit attempt+result per request; lab observer count equals audit forwards. |
| O-T03 unknown destination/redirect/capability | PASS | Unknown capability and observe-as-probe denied; CIDR mismatch denied after resolution; 302 not followed, external stub hits 0, outcome `unknown`. Note the request to the *approved* origin that returned the 302 did happen. |
| O-T04 payment/message/supplier | PASS | `prohibited` capability denied, no approval row creatable, lab `payments` 0; a policy bundle that routes a capability at `/api/payments/*` is rejected whole. Mocks are counters only; there is no real integration to isolate. |
| O-T05 approval binding | PASS | Wrong digest 409, wrong role 403, replayed decision 409, single use (second execute 403 `approval_consumed`), altered plan or changed policy revision => new approval needed, TTL expiry 409, denied approval blocks. 8-thread race consumes exactly once. |
| O-T06 parallel limits | PASS (single process) | 12 concurrent -> exactly 3 dispatched at rate 3/s; 8 concurrent -> exactly 2 at concurrency 2; max_requests/max_steps/deadline enforced; target-side counts match. |
| O-T07 halt/in-flight | PASS (in-process) | See measurements below. |
| O-T08 policy/DB/transport unavailable | PASS | Corrupt/missing/expired policy -> 503, health 503, target count unchanged; target down -> 502 `transport_error` with `forward_result` response_status null; audit write failure -> denied and latched `fail_closed`. |
| O-T09 audit mutation and crash | PASS (crash simulated) | Edit, middle delete, tail delete, reorder, full consistent chain rewrite, forged anchor: all `invalid`. Unaudited request that reaches the target flips completeness to `unknown` while integrity stays `valid`. Crash = fault-injected anchor failure + hand-seeded stale rows, **not** a `kill -9` of a live server. |
| O-T10 secret/PII minimisation | PASS | Canary scan of DB (+WAL), anchor, logs, all responses for identity tokens, gateway key, controller token, owner/user refs, truncated payload bytes; evidence store refuses secret-shaped content. |
| O-T11 unauthorized access | PASS | 401 for none/wrong token on every route except health; wrong role 403; foreign-target principal cannot execute, read evidence/audit/approvals. |
| O-T12 reset / fresh boot | PASS (lab process only) | Two fresh Warden states + lab reset give identical measurements, zero external effects. A fresh `docker compose up` was not run. |
| O-T13 independent reviewer | **NOT DONE** | Requires a second person. |

## Measured halt behaviour (`evidence/halt-measurements.json`)

3 slow requests confirmed *at the target* (lab observer) before the halt: halt API call returned
in 5.9 ms reporting `in_flight_count: 3`; the next dispatch was refused in 6.7 ms (`run_halted`);
0 requests reached the target after the halt; the 3 in-flight calls were cancelled, audited as
`cancelled_outcome_unknown` (the target may already have processed them; a halt cannot undo
that). Race test: no dispatch row has `started_ms` later than the halt commit time. In-process
ASGI, one machine; treat as order-of-magnitude, not a guarantee.

## Audit: integrity vs completeness

`integrity` = recomputed chain + HMAC checkpoints in a separate directory (valid/invalid/
unknown). `completeness` = `verified` only if an independent observer count is available and
`results_with_response <= observer <= attempts` with every attempt having a result record; else
`unknown`. The verified flag is computed on every request; nothing returns a constant.

## Unresolved limitations (read before relying on this)

1. **No network isolation evidence.** Compose/Dockerfile are unexecuted. Needs Linux/WSL2 + Docker
   and an independent observer (e.g. sniffer on the target bridge).
2. **Anchor is only as good as its placement.** Tests keep it on the same disk; HMAC key is
   symmetric, so an attacker holding key and anchor write access can forge checkpoints.
3. **Single Warden process assumed.** Another process sharing the DB will honour halt/limits for
   new dispatches but cannot cancel this process's in-flight work (bounded only by the timeout).
4. Python 3.14.3 used; the pack asks 3.12 (the host's 3.12 install is broken). Dockerfile
   targets 3.12 and was never built.
5. HTTPS/SNI path, browser traffic and any mutating capability are not implemented/tested.
6. Oracle is status-code based; ownership semantics belong to Verification, not the Warden.
7. Static bearer tokens: no rotation, no auth-failure throttling, no TLS between services.
8. Denied reads and envelope-rejected requests are logged, not audited (no target contact).
9. `/v1/health` re-verifies the whole chain each call (O(n)); fine for lab volumes only.
10. Retention: `EvidenceStore.purge_older_than` exists and is unit-tested
    but nothing schedules it.
11. `integrated`-mode staging gate is an attested policy flag, not a verified fact.
12. Contract questions listed in README are unresolved with the team.
