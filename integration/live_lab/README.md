# V5 isolated live laboratory

From the `feature/live-demo-v5` worktree in Windows PowerShell, with Docker Desktop and Python installed:

```powershell
.\integration\live_lab\docker-demo.ps1 start
```

This builds the pinned image, creates a private session under ignored `.live-lab-local/docker/sessions/`, starts eight containers, checks Controller and Product health, and sends an authenticated V1 deployment event. It preserves prior sessions and Docker volumes. Open `http://127.0.0.1:8116/#/lab` and sign in with the operator or viewer token in the session's `operator.json` printed at startup. The Controller API is bound to `127.0.0.1:8112`. Only those two host ports are published.

```powershell
.\integration\live_lab\docker-demo.ps1 status
.\integration\live_lab\docker-demo.ps1 v2
.\integration\live_lab\docker-demo.ps1 v3
.\integration\live_lab\docker-demo.ps1 stop
```

Wait for each run to complete before switching revisions. V2 changes the separately running main application to its planted vulnerable revision and emits a deployment event. V3 fixes it and triggers a fresh retest. `stop` removes only this Compose project's containers and networks while retaining evidence and audit state. The operator can halt a current run in the Command Center; viewer credentials are read-only.

Both targets and the sentinel are on an internal `172.30.55.0/24` Docker network. Warden alone bridges the target and service networks. Its policy pins `target:8199` to `172.30.55.10/32` and `fixture2:8200` to `172.30.55.13/32`. Target communication uses reviewed synthetic GET capabilities, a 30-request and 30-step per-run budget, rate 12/s, a three-second request timeout, and Warden audit and receipts. Both targets require a private gateway key. No real customer, payment, supplier, or messaging service is present. The production integrated mode and D01-D07 release gates remain unchanged.

The live oracle checks own-agency and cross-agency bookings, a legitimate sharing exception, read-only fare/payment/refund records, an expired session, a fixed data canary, a restricted ledger, a harmless search input, and a synthetic resource selector. Findings require acquired values, matching Warden evidence digests, pinned policy and identity bindings, and completed execution receipts. V3 resolution requires a new secure outcome. V1 secure and V2 violation come from actual application responses; the planner receives no vulnerability label. The Command Center polls real lab state and shows UNAVAILABLE on a failed refresh.

Discovery follows actual navigation and JavaScript links, then confirms routes through Warden's fixed allowlist. The main fixture exposes six observed API routes: four active, one shadow, and a route that changes from active to zombie after retirement. With no historical active observation, the retired route stays unknown. The separately running second fixture uses `/travel/` routes; Discovery observes all four expected routes without an API specification. This is bounded evidence-based discovery within approved fixtures, not general external-target crawling.

The seven confirmed finding categories are cross-agency access control, fare/payment/refund logic, expired-session handling, synthetic canary exposure, restricted-resource API hygiene, harmless search input validation, and inert server-resource restriction. The last two are narrow laboratory representatives, not general SQL injection or SSRF detection. Controller, Discovery, and Verification are opt-in lab adapters using existing Warden and Product contracts; the original production service implementations are not yet wired to this lab. Independent containment review and live Google OAuth were not performed.

Latest developer-run Docker trial (one V1/V2/V3 sequence): 29 target requests and one verification call per revision. V2 change-to-first-test was 1,705 ms, change-to-first-confirmed-finding 5,849 ms, and total run 6,135 ms; V3 retest was 5,960 ms. Zero model calls, tokens, or external model cost were recorded. The sentinel had zero hits. Before the held-out benchmark, the acceptance matrix recorded 21 PASS, 2 FAIL, and 2 NOT ASSESSED; inspect the active session's `acceptance.json` for each scenario and exact measurements. One trial does not establish p95. Finding presentation time (T6) was not instrumented.

For a five-minute jury demonstration: (1) start and show eight containers and the LIVE LAB banner; (2) show V1 secure controls, six observed APIs, and the second fixture's four-route coverage; (3) run `v2` and show the automatic run, zombie/shadow classification, and matching evidence/receipt IDs; (4) show seven findings and measured change-to-finding latency; (5) run `v3`, show new secure evidence and resolved findings, then show Warden's target-only network boundary and zero sentinel hits. Present the remaining service-integration and UI/authentication limits above plainly.
After freezing the implementation in a clean commit, run python -m benchmarks.live_v5_eval for 28 developer-controlled held-out cases across seven categories. Labels and observations stay in the ignored host session directory, outside every service container. The evaluator records the implementation SHA, confusion counts, precision, recall, F1, requests, latency, and model cost. This is developer-performed evaluation, not independent blind certification.
