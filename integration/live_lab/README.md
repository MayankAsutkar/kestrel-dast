# V5 isolated live laboratory

From the `feature/live-demo-v5` worktree on Windows PowerShell, with Docker Desktop and Python installed:

```powershell
.\integration\live_lab\docker-demo.ps1 start
```

The command builds a pinned Python image, creates a new private session under ignored `.live-lab-local/docker/sessions/`, starts seven containers, checks the Controller and Product, and sends an authenticated V1 deployment event. It preserves prior sessions and Docker volumes. Open `http://127.0.0.1:8116/#/lab` and sign in with the operator or viewer token in the session's `operator.json` printed at startup. The Controller API is bound to `127.0.0.1:8112`. Only these two host ports are published.

```powershell
.\integration\live_lab\docker-demo.ps1 status
.\integration\live_lab\docker-demo.ps1 v2
.\integration\live_lab\docker-demo.ps1 v3
.\integration\live_lab\docker-demo.ps1 stop
```

Wait for each run to complete before switching again. The V2 command changes the separately running application to the planted vulnerable revision, then emits its revision to the Controller. The V3 command fixes the application and triggers a new retest. `stop` removes only this Compose project's containers and networks; it retains evidence and audit state. A currently running evaluation can be halted by an operator in the live Command Center. Viewer credentials can only read live results.

The target and sentinel are on an internal `172.30.55.0/24` Docker network. Warden alone bridges that network to the service network, and its policy pins `target:8199` to `172.30.55.10/32`. Target communication is limited to reviewed synthetic GET capabilities, a 25-request and 25-step per-run budget, rate 12/s, three-second request timeout, and Warden audit and receipts. The target requires a private gateway key. No real customer, payment, supplier, or messaging service is present. The production integrated mode and D01–D07 release gates are unchanged.

The live oracle checks an own-agency booking, a second agency's own booking, a legitimately shared booking, and two independent reads of the other agency's booking. It also compares read-only synthetic fare/payment/refund records, an expired session against a valid-session control, a fixed canary against an unaffected-user control, and a restricted ledger against an authorized-user control. Findings require acquired values, matching Warden evidence digests, pinned policy and identity bindings, and completed execution receipts. V3 resolution requires a new secure outcome. V1 secure and V2 violation are determined from the application's actual response; the planner receives no vulnerability label. The Command Center polls the real lab Controller and shows UNAVAILABLE on a failed refresh.

This is a developer-performed laboratory validation. Discovery currently observes only `/api/me` and `/api/bookings` through Warden's approved observation capability; it does not establish unfamiliar application coverage, zombie or shadow classification, or broad API inventory. The confirmed categories are cross-agency access control, fare/payment/refund logic, expired-session handling, synthetic canary exposure, and restricted-resource API hygiene. Injection, server-side risks, a second fixture, a held-out benchmark, and independent containment review are not complete. The lab's Controller, Discovery, and Verification adapters use existing Warden and Product contracts; they are separate opt-in processes from the deny-all production components. Do not present the lab as unrestricted production scanning.

Latest developer-run Docker trial (one V1→V2→V3 sequence): 19 target requests and one verification call per revision. The V2 change-to-first-test was 388 ms, change-to-first-confirmed-finding 3,447 ms, and total run 3,759 ms; V3 retest was 4,017 ms. Zero model calls, tokens, or external model cost were recorded. The sentinel had zero hits. The acceptance matrix recorded 19 PASS, 4 FAIL, and 2 NOT ASSESSED; inspect the active session's `acceptance.json` for each scenario and the exact measurements. This is a sample of one, so p95 and benchmark precision/recall are unavailable. Finding presentation time (T6) was not instrumented.

Five-minute demonstration: (1) start and show all seven containers and the live banner; (2) show V1 secure controls and two observed APIs; (3) run `v2`, show the automatic run and matching evidence/receipt IDs; (4) show the cross-agency finding and its measured latency; (5) run `v3`, show the new secure evidence and resolved finding, then show the target-only network boundary and zero sentinel hits. Close with the explicit coverage limits above.
