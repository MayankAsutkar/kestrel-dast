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

For developer validation after V3 completes, run `python -m integration.live_lab.regression`, `python -m integration.live_lab.ui_probe`, then `python -m integration.live_lab.acceptance`. The rendered UI probe needs local Playwright and Chrome or Edge; it writes a screenshot only to the ignored session directory. The acceptance report prints its own path.

Wait for each run to complete before switching revisions. V2 changes the separately running main application to its planted vulnerable revision and emits a deployment event. V3 fixes it and triggers a fresh retest. `stop` removes only this Compose project's containers and networks while retaining evidence and audit state. The operator can halt a current run in the Command Center; viewer credentials are read-only.

Both targets and the sentinel are on an internal `172.30.55.0/24` Docker network. Warden alone bridges the target and service networks. Its policy pins `target:8199` to `172.30.55.10/32` and `fixture2:8200` to `172.30.55.13/32`. Target communication uses reviewed synthetic GET capabilities, a 30-request and 30-step per-run budget, rate 12/s, a three-second request timeout, and Warden audit and receipts. Both targets require a private gateway key. No real customer, payment, supplier, or messaging service is present. The production integrated mode and D01-D07 release gates remain unchanged.

The live oracle checks own-agency and cross-agency bookings, a legitimate sharing exception, read-only fare/payment/refund records, an expired session, a fixed data canary, a restricted ledger, a harmless search input, and a synthetic resource selector. Findings require acquired values, matching Warden evidence digests, pinned policy and identity bindings, and completed execution receipts. V3 resolution requires a new secure outcome. V1 secure and V2 violation come from actual application responses; the planner receives no vulnerability label. The Command Center polls real lab state and shows UNAVAILABLE on a failed refresh.

Discovery follows actual navigation and JavaScript links, then confirms routes through Warden's fixed allowlist. It saves an inferred OpenAPI 3.1 projection of observed routes with evidence references; response schemas and authentication are explicitly unknown. The main fixture exposes six observed API routes: four active, one shadow, and a route that changes from active to zombie after retirement. With no historical active observation, the retired route stays unknown. Change impact compares observed route and field signatures across revisions, marks completeness partial, and runs the bounded full suite because response-level security changes can occur without an inventory change. The separately running second fixture uses `/travel/` routes; Discovery observes all four expected routes without an API specification. This is bounded evidence-based discovery within approved fixtures, not general external-target crawling.

The seven confirmed finding categories are cross-agency access control, fare/payment/refund logic, expired-session handling, synthetic canary exposure, restricted-resource API hygiene, harmless search input validation, and inert server-resource restriction. The last two are narrow laboratory representatives, not general SQL injection or SSRF detection. Controller, Discovery, and Verification are opt-in lab adapters using existing Warden and Product contracts; the original production service implementations are not yet wired to this lab. Independent containment review and live Google OAuth were not performed.

Latest developer-run Docker trial (one V1/V2/V3 sequence): 29 target requests and one verification call per revision. V2 change-to-discovery was 1,698 ms, change-to-first-test 1,772 ms, change-to-first-confirmed-finding 5,951 ms, and total run 6,248 ms; V3 retest was 6,641 ms. Zero model calls, tokens, or external model cost were recorded. The sentinel had zero hits. A rendered Chrome check showed the live revision, inventory, receipts, and findings without page errors. The acceptance matrix recorded 23 PASS, 1 FAIL (original Controller/Discovery/Verification service integration), and 1 NOT ASSESSED (live Google OAuth); inspect the scored session's `acceptance.json` for exact results. One V2 trial does not establish p95. Finding presentation time (T6) was not instrumented.

For a five-minute jury demonstration: (1) start and show eight containers and the LIVE LAB banner; (2) show V1 secure controls, six observed APIs, and the second fixture's four-route coverage; (3) run `v2` and show the automatic run, zombie/shadow classification, and matching evidence/receipt IDs; (4) show seven findings and measured change-to-finding latency; (5) run `v3`, show new secure evidence and resolved findings, then show Warden's target-only network boundary and zero sentinel hits. State the original-service integration and live Google OAuth limits plainly.

At frozen implementation `6504ef1`, `python -m benchmarks.live_v5_eval` completed 28 developer-controlled held-out cases across seven categories: TP 13, FP 0, TN 15, FN 0, inconclusive 0; precision, recall, and F1 were 1.00. Four runs made 116 target requests and four verification calls, with zero model calls and zero external model cost. Change-to-finding latency among three positive runs had median 6,538 ms and nearest-rank p95 6,678 ms (n=3, too small for a stable tail estimate). Labels and observations stayed in ignored host session files outside every service container. This is a known synthetic application with randomized fault combinations and developer-owned labels, not independent blind certification.
