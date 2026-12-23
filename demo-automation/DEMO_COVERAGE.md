# Kestrel demo — coverage

What `output/Kestrel_Full_Live_Demo.mp4` actually shows. It comes from the take report
(`output/Kestrel_Full_Live_Demo.json`), which the automation writes as each step completes. Offsets are
seconds into the video, at the moment the step finished. Every state below was read from the running
application through its own API and also confirmed in the rendered DOM before the automation went on.

Recorded 2026-12-23, 09:44–09:52 local time, from the `feature/live-demo-v5` worktree against the Docker
live lab (8 containers). One continuous OBS take of 8 min 13 s, with no cuts.

## Revision coverage (V1 → V2 → V3)

| Revision | How it happened | Verified state on screen | Offset |
|---|---|---|---|
| `lab-rev-1` (baseline) | Already present at start (session baseline) | completed · secure · 0 findings | 1:44–2:16 |
| `lab-rev-2` | `docker-demo.ps1 v2` run by the automation during the recording | completed · **violation** · 7 findings (7 open) | 3:21–5:00 |
| `lab-rev-3` | `docker-demo.ps1 v3` run by the automation during the recording | completed · **secure** · 7 findings (0 open, 7 resolved) | 5:00–6:41 |

The automation ran each transition while the Command Center stayed on screen. The dashboard picked up
the new revision through its normal 5-second refresh: lab-rev-2 appeared 14.8 s after the deployment
event and lab-rev-3 appeared 9.5 s after. The final overview (8:13) lists all three runs:
`lab-rev-3 secure`, `lab-rev-2 violation`, `lab-rev-1 secure`.

## Features demonstrated

| Offset | Shot | Feature | What is shown |
|---|---|---|---|
| 0:00 | 01 | Landing hero | Branding and value proposition, hover on the primary CTA |
| 0:23 | 01 | Architecture explorer | Real clicks on the Controller, Warden and Product modules |
| 0:29 | 01 | Capabilities | Section overview |
| 0:50 | 01 | Change-aware story | Scroll-driven story scenes |
| 1:06 | 01 | Eight-stage security loop | PLAN, VERIFY and RETEST stage selection |
| 1:16 | 01 | Governed autonomy (Warden) | BUDGET and EMERGENCY HALT policy views |
| 1:28 | 01 | Evidence pipeline | Observation → evidence → verification → verdict |
| 1:39 | 01/02 | Call to action → console | "Launch KESTREL" click goes into the signed-in console |
| 1:56 | 03 | Command Center baseline | Current revision, run state, verified findings, Warden request cards |
| 2:00 | 03 | Component health | product, controller, discovery, verification, warden |
| 2:16 | 03 | Recent runs and selected run | Target, impact completeness, selection reason, latency metrics |
| 2:47 | 04 | API Inventory | Typed search (`legacy`), classification filter (zombie → all) |
| 2:58 | 04 | Inferred OpenAPI projection | Derived from observed endpoints |
| 3:05 | 04 | Knowledge Graph | Clicking a node opens its evidence in the inspector |
| 3:11 | 04 | Deployment Intelligence | Revision impact and test selection |
| 3:21 | 04 | Warden Safety Center | Production activation disabled, dispatch receipts |
| 4:01 | 05 | **Live V2** | New run appears; 7 open findings; violation outcome |
| 4:37 | 05 | Findings list | Severity, status and evidence; typed search (`fare`) |
| 4:52 | 05 | Finding detail | Evidence references, business impact, remediation |
| 5:00 | 05 | Activity Timeline | Run boundaries and Warden dispatch receipts |
| 5:34 | 06 | **Live V3** | Retest run; secure outcome; 0 open findings |
| 6:00 | 06 | Findings after V3 | Status and latest revision updated by the retest |
| 6:14 | 06 | Per-finding revision history | lab-rev-2 open → lab-rev-3 resolved |
| 6:41 | 06 | Retest History | Evidence-backed resolutions and per-revision outcomes |
| 7:08 | 07 | Reports | Run report and remediation records |
| 7:24 | 07 | Budget & Cost | Measured requests, latencies, AI model usage |
| 7:33 | 07 | Mission Replay | Stepping through persisted events |
| 7:39 | 07 | Targets & Runs | Target identity and all runs |
| 7:55 | 07 | Command palette | Search `retest` and open Retest History from it |
| 8:13 | 08 | Final overview | Command Center at lab-rev-3; held for about 5 s |

## Deliberately not shown

| Item | Reason |
|---|---|
| Google sign-in screen | Done by the operator before recording. No account details appear in the take |
| Blind Challenge and Live Lab pages | Removed from the sidebar in today's UI polish (still reachable by URL), so they are not part of the product story |
| Read-only synthetic demo (`/demo.html`) | Synthetic data. Leaving it out keeps the video to live evidence only |
| Landing sections: console preview, API city, rule lab, budget lab, FAQ | Scrolled past or skipped to keep the length reasonable. All are synthetic illustrations |
| Emergency halt button | Appears only while a run is queued or running. Using it would interrupt a real run |
| Evidence bodies | The product contract exposes evidence references only (by design) |
| Report export / signed report | The lab backend exposes no export endpoint, so none was invented |
| New scans or offensive testing | Out of scope. Only the documented V2/V3 lab deployments were triggered |
