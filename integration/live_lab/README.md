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

The live oracle checks an own-agency booking, a second agency's own booking, a legitimately shared booking, and two independent reads of the other agency's booking. A finding requires matching acquired synthetic booking, owner, and agency identifiers from both reads, valid control responses, matching Warden evidence digests, the pinned policy and identity, and matching completed execution receipts. V3 resolution requires a new secure outcome. V1 secure and V2 violation are determined from the application's actual response; the planner receives no vulnerability label. The Command Center polls the real lab Controller and shows UNAVAILABLE on a failed refresh.

This is a developer-performed laboratory validation. Discovery currently observes only `/api/me` and `/api/bookings` through Warden's approved observation capability; it does not establish unfamiliar application coverage, zombie or shadow classification, or broad API inventory. The only confirmed category is cross-agency access control. Fare/payment/refund logic, authentication/session abuse, data exposure, injection, server-side risks, a second fixture, a held-out benchmark, and independent containment review are not complete. The lab's Controller, Discovery, and Verification adapters use existing Warden and Product contracts; they are separate opt-in processes from the deny-all production components. Do not present the lab as unrestricted production scanning.

Five-minute demonstration: (1) start and show all seven containers and the live banner; (2) show V1 secure controls and two observed APIs; (3) run `v2`, show the automatic run and matching evidence/receipt IDs; (4) show the cross-agency finding and its measured latency; (5) run `v3`, show the new secure evidence and resolved finding, then show the target-only network boundary and zero sentinel hits. Close with the explicit coverage limits above.
