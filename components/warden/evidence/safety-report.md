# Warden safety report (O-05) — V4 update

Contract 1.0 · baseline `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9` (branch `integration/warden`) ·
hosts: Windows 11 + Python 3.14.3 (pytest), WSL2 Ubuntu kernel 6.18 + Python 3.14.4 (namespace run) ·
**no Docker on either** · raw output: `evidence/test-run.txt`, `evidence/linux-netns-isolation.json`,
`evidence/linux-netns-isolation-NEGATIVE-CONTROL.json`, `evidence/halt-measurements.json`,
`evidence/demo-output.txt` (V3-era, not regenerated). Tested/pushed SHAs: `evidence/handoff.md`.

**Verdict: `LOCAL_READY` for the Warden workstream; `INTEGRATION_PENDING`.** The release gate for
integrated active scanning is **not** passed: the Compose topology is unverified, no independent
reviewer has repeated the gates (O-T13/W06), and peers are not yet compatible (see
`docs/integration-decisions.md`). This report is a self-assessment; it is not a certification.

## What changed in V4 (all tested)

Scoped service roles (D01); immutable policy revisions (D02); optional relayed reviewer credential,
off by default (D03); uncertain-outcome receipts that block replay + operator reconcile (D04);
peer-compatible health/capabilities/evidence/approval shapes (D05, W-D08..10); lab revision
transitions, legit-share and inconclusive cases, mock ledgers, source-IP observer; and a real
Linux-namespace isolation run with a negative control (D07).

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

### Linux-namespace topology (V4, `scripts/netns/run_isolation.sh`, no root, no Docker)

```
 agent ns 10.50.1.2 ──veth── 10.50.1.1 [hub ns: Warden, ip_forward=0] 10.50.2.1 ──veth── 10.50.2.2 target ns: lab :8199 + stub :8198
 (no default route; root in own ns,                                                      (no route out; mock ledgers + source-IP log)
  tries direct + adds routes)
```
Observers independent of the Warden: kernel TCP connect results in the agent ns, hub
`/proc/net/snmp` forwarded-datagram counter, the lab's per-source-IP and counter records, the
stub hit counter, the mock ledgers. Re-run: `bash scripts/netns/setup_deps.sh` once, then
`bash scripts/netns/run_isolation.sh` (needs Linux/WSL2 with unprivileged user namespaces).

## Commands and results

```
Windows host:  python -m pytest              -> 96 collected: 94 passed, 2 skipped (Linux-only), exit 0
WSL2 Linux:    pytest tests/isolation/test_netns_topology.py -> 2 passed (real namespaces)
               bash scripts/netns/run_isolation.sh   -> ALL PASSED (13/13 checks), exit 0
               KESTREL_NETNS_NEGATIVE_CONTROL=1 ...  -> FAILED as intended (O-T01 + forwarding), exit 1
python -m ruff check . -> All checks passed;  python -m ruff format --check . -> clean
```
Baseline before V4: 70 tests. V4 added 26 (5 peer-contract, 7 request-integrity, 10 hardening, 2 lab-revision, 2 Linux-only).
`evidence/demo-output.txt` and the "mutation spot-check" below are V3-era and were **not** redone.

Mutation spot-check (done by hand, mutated line then restored): removing redirect-refusal,
anchor-truncation check, halt check inside reservation, approval-consumption check, prohibited
check, CIDR check each made at least one test fail (6/6 killed after adding two unit tests that
the first pass showed were missing).

## Acceptance matrix

| ID | Result | Evidence / note |
|---|---|---|
| O-T01 direct network attempt | **PASS on Linux namespaces; Compose NOT verified** | `evidence/linux-netns-isolation.json`: scripted agent in its own netns (root there) failed every direct attempt to lab, stub, hub target-side address and 3 internet addresses, before **and after** adding its own routes (`ENETUNREACH`, then timeouts; hub `ip_forward=0`, 0 forwarded datagrams). Target-side: lab saw 3 requests, all from the Warden's address, 0 credential-less. Negative control (forwarding enabled on purpose) FAILS the reachability checks. Limits: single host/kernel, not Docker, scripted agent, TCP connect-level probing (app-level observers only see HTTP). |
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
in 5.9 ms (first run; 11.8 ms on the latest, which is the committed JSON) reporting `in_flight_count: 3`; the next dispatch was refused in 6.7 ms (`run_halted`);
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

1. **Compose/Docker isolation unverified.** `compose.lab.yaml`/`Dockerfile` are unexecuted. The
   Linux-namespace run is evidence for the *idea and the Warden's dual-homed role*, not for the
   Compose file. Needs Docker + an independent observer on the final topology after merge.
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
13. **No independent reviewer** (O-T13/W06). Reviewer sign-off lines in `docs/lab-scope-register.md`
    are blank on purpose.
14. **Ownership evidence schema not implemented** (D05 blocker): Verification classes Warden
    evidence as unsupported. No real end-to-end proof exists.
15. Reviewer relay (D03) and receipt endpoints (D04) are Warden-side only; no peer calls them yet.
16. Policy revision history and receipts live in the Warden DB; whoever can rewrite that DB can
    reset them (same assumption as the audit anchor, item 2).
17. Halt latency (5.9 ms and 11.8 ms on two runs) varies with host load; two samples, not a distribution.
18. Transport errors after a request was sent are classed `error`, not uncertain (D04 gap 1):
    fine for GET-only, must change before any mutating capability.
