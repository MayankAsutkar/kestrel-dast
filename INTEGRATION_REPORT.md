# Kestrel finals integration report

**Decision** · Ready for team review and a labelled offline demonstration. The draft pull request is open. Hold merge, controlled rehearsal and staging. The historical fixed-suite acceptance profile cannot validate the combined deployment's additional work. No owner decision, live identity session, Docker runtime result or independent score is inferred.

Evidence hardening and a review of all five components followed this integration. The [final release report](FINAL_RELEASE_REPORT.md) lists the issues, the fixes and the current release status.

## Source and reconciliation

| Revision | Git SHA |
|---|---|
| Common base | `a05c891326179cfb75380c1da364436ce7cf9d22` |
| Teammate's `feature/finale-agentic` head from PR #31 | `0b004f1b07763808f81f11e4c1ac43351d152263` |
| `origin/main` at integration | `8eb594fc667c9e741de38fc3aa2b3ea1871dc78f` |
| Finals implementation | `39054f9d4822b12c8345514ed40ab2808a70652d` |
| `fix/finals-readiness` tip | `04acc7d26dec949e054ae96609af8024884d08b1` |
| Local integration merge | `6d886824f74db32d331fe476373bef452afc4e1b` |
| Integration validated at | `ca894b8ae45e8ff3de37a34eed69d56418b5e485` |
| Evidence hardening | `58f40fc185a1061b5dae8ee782da56420c44bb4b` |
| Later main, merged after the hardening | `4e844f4c18b85da8603413d5aaba1fc728d62313` |
| Current results measured at | `b75f58f711043e2b978a6ca434f78a17191d804c` |

The branch is `integration/finals-release`. Use `git rev-parse HEAD` for its tip including this report. Main and finals were preserved in local backup refs. Git and [PR #31](https://github.com/MayankAsutkar/kestrel-dast/pull/31) both confirmed the upstream merge. The fetch at that time showed no subsequent commits. Main gained two more on 2 January 2027, and the [merge audit](MERGE_AUDIT.md#later-commits-on-main) covers them. No merge into main or deployment was performed.

**11 shared paths. 34 conflict regions across eight files, 34 resolved, zero remaining.** The [merge audit](MERGE_AUDIT.md) covers each overlapping file, including the three paths without markers. The integration merge keeps both parents. Follow-up commits separate evaluation isolation, record integrity, CI coverage and presentation checks. The [finals change log](CHANGELOG_FINALS.md) describes the original work.

## Preserved behavior and corrections

| Area | Integrated result |
|---|---|
| Deployment and verdicts | Preserve main's Test Plan, revision history, additional results and follow-ups. Keep seven mandatory rules, explicit missing, duplicate and inconclusive handling, lifecycle status, visible positives and review requirements. An absent optional group differs from a returned uncertain one. |
| Review and tickets | Keep both endpoint contracts with one decision per ticket and observation. An operator confirms or dismisses a high or critical finding. The current approved ticket can be read by authenticated operators and viewers. A stale or inconsistent record, rejection or failed response prevents delivery. Dismissal in the current workflow needs a note. Draft-only historical approvals are never promoted to current finding sign-off. |
| Audit and lifecycle | Require independent receipt and audit reconciliation before accepting changes. Preserve repeated and reopened cases, first evidence, retests, reviewer decisions and atomic rollback. A stop request alone cannot mark linked work halted. The CLI reports the aggregate outcome and Docker status retains the open count. |
| Inventory | Keep the synthetic 90-day sample and sample owner list distinct from observed fields, legitimate use and reviewed ownership. Keep script-only reachability unknown until evidence supports it. Multiple identities receive consistent sample counts. Search, sorting and filters use the same records as the safe OpenAPI projection. Traffic-only routes stay outside observed paths. |
| Handoff | Keep financial amounts, control comparison, original evidence and actionable findings. Validate PDF, JSON and Markdown download and redaction in synthetic browser tests. Server ticket eligibility is checked separately through the actual in-process Product and lab Controller using a disposable SQLite database. |
| Security boundary | Warden, the target implementation, planner, release-check engine, pacing policy, service dependency locks and existing network configuration have no changes against the fetched main. No external targets or live model were used. The supplied regression scripts have unchanged expectations. |

### Regressions found while integrating

- The original branches each cleared different uncertain records. Main failed six expanded groups. The finals branch failed the three additional-result groups. The merged UI now passes both sets including the all-secure control.
- An early migration test found the ticket tables missing on database reopen without router registration. Initialization now creates the tables before reading history. Repeated initialization, ticket-only, finding-only, conflicting journal, rollback, stale and reopened cases passed. No historical user database was opened for these tests.
- The old draft test expected a file after rejection. The integration checks both histories, verifies approval before delivery, tests the dismissal note and blocks a second download after a stale response. A direct download link could save an error response. The UI now checks the server response before saving Markdown.
- The old probe missed Test Plan. The acceptance requirement grew from 60 to 62 checks. The rehearsal recorder used a retired resolution label. It now looks for the current label and checks accepted records and fresh retest evidence. No video or live probe was produced.
- A second review found that a failed linked stop could appear confirmed, a contradictory review could appear approved, root-only counts were ambiguous, and a malformed unused round could lose its evidence flags during benchmark projection. The fixes keep unconfirmed stops incomplete, withhold conflicting approvals, label fixed-run counts, preserve linked timeline receipts and refuse mixed-profile scores. The result of one linked run cannot stand in for the whole deployment.

## Measured regression results

The two parent revisions were checked in separate local comparison copies using the same installed dependencies. Main's original browser config required an isolated local environment at its expected path. The first launch failed before test collection. A local directory junction to the prepared environment resolved this without editing main. All three standalone suites then passed. Counts exclude duplicate reruns and seven nested Python subtests.

| Check | Main `8eb594f` | Finals `04acc7d` | Integration `ca894b8` | Now | Failed now | Skipped now |
|---|---:|---:|---:|---:|---:|---:|
| Controller and integration | 279 | 394 | 429 | 441 | 0 | 0 |
| Product backend and contracts | 291 | 295 | 308 | 328 | 0 | 0 |
| Verification | 157 | 157 | 157 | 157 | 0 | 0 |
| Benchmark calculations | 58 | 101 | 117 | 131 | 0 | 0 |
| Discovery | 13 | 13 | 13 | 14 | 0 | 0 |
| Warden on Windows | 111 | 105 | 111 | 111 | 0 | 2 |
| **Windows Python total** | **909** | **1,065** | **1,135** | **1,182** | **0** | **2** |
| Linux-only namespace tests rerun in WSL | — | — | 2 | 2 | 0 | 0 |
| Node | 35 | 51 | 64 | 70 | 0 | 0 |
| Standalone browser tests | 17 | 17 | 17 | 19 | 0 | 0 |
| Original Chrome regression groups | 5/8 | 8/8 | 8/8 | 8/8 | 0 | 0 |
| Expanded Chrome regression groups | 10/16 | 13/16 | 16/16 | 16/16 | 0 | 0 |

**1,184 distinct Python passes** across Windows and WSL, compared with 1,137 at `ca894b8`. Five upstream deprecation warnings remained on Windows. The two Windows skips require Linux namespaces and both passed there. The original and expanded checks each passed again in Playwright Chromium. In each browser, zero of the 127 violating combinations received an incorrect secure headline, and the secure control passed. These inputs establish presentation behavior only.

### Browser coverage

Chrome 159.0.8154.113 and Chromium 159.0.8154.6 each passed **198/198 layout checks** with zero recorded console, page or unexpected request errors. The matrix comprises 16 sidebar destinations, finding detail and candidate view across eight viewports and three emulated zoom settings, versus 187 checks in the prior finals build. Each browser captured 55 screenshots. Desktop approval and mobile rejection both passed in each browser. History, mixed evidence, inventory controls, keyboard focus, viewer restrictions, stop, unavailable and empty-state checks passed.

The same intercepted overview, report, inventory and finding were compared at 1366×768 and 390×844 on both source versions and the integration. Navigation increased from 14 on main and 15 on the finals branch to 16. Main's phone overview exceeded the viewport by 46 CSS pixels. The finals branch and integration measured zero page-width overflow in those comparisons. Kestrel branding and the visible lab boundary are retained. Browser zoom was emulated through CSS viewport and device scale. Native zoom and screen-reader review remain open.

### Performance investigation

These timings were taken at `ca894b8` with recorded data and were not repeated after the evidence hardening. A later measurement with the real Product server found and removed a separate delay. See issue 5 in the [final release report](FINAL_RELEASE_REPORT.md).

The original paired observation was 81 ms at the common ancestor and 93 ms on the finals branch. This review used three batches of seven sequential Chrome loads for each version, with version order varied. The same intercepted overview was loaded at 1366×768. Each timing includes navigation and Playwright waiting for the heading. The run-list column counts requests across the 21 loads.

| Version | Three batch medians in ms | Median in ms | Run-list reads |
|---|---|---:|---:|
| Common ancestor | 82, 81, 83 | 82 | 42 |
| Main | 77, 77, 85 | 77 | 42 |
| Finals | 94, 79, 95 | 94 | 21 |
| Candidate | 92, 95, 95 | 95 | 21 |

The candidate was 1 ms slower than the finals branch and 18 ms slower than main in this end-to-end local measurement. A separate ten-load browser diagnostic recorded a median 53.35 ms to heading insertion on both main and candidate. The candidate fetched 12 JavaScript resources totalling 268,506 decoded bytes versus eight totalling 197,952 on main. API reads fell from six to five. The interval from the last API response to the heading was 3.25 ms on the candidate and 8 ms on main. These diagnostics include different timing boundaries and do not isolate a cause. They provide no basis for a speedup claim or a redesign during the freeze. The local three-peer readiness replay correctly returned degraded, with a 31.72 ms median over 12 samples.

### Other gates and reproducibility

- Ruff lint and format checks passed in all six scopes. The integrated format checks covered 291 files. Main's broader Discovery check flagged ten files, now clean. All five dependency checks, contract export verification and the existing 13-case synthetic calculation command passed.
- Combined Compose configuration parsed successfully under WSL. The CI-equivalent commands were run separately. No images were built and no container rehearsal took place. The remote jobs passed later, with the results in the [final release report](FINAL_RELEASE_REPORT.md).
- The ordinary whitespace check against main passed. Against the older finals parent, Git flagged 264 carriage returns in four Warden files inherited byte-for-byte from main. The comparison passed with CRLF recognized as a line ending. No Warden files were reformatted.
- The second review checked marker and index state, imports, syntax, duplicate definitions and route registrations, conflicting status fields, credential patterns, debug statements, unchanged protected evidence and unchanged Warden code. These checks are bounded review evidence.
- See [reproduction commands](FINALS_READINESS.md#14-reproducing-the-checks) for the complete local suite. Compare each checked-out UI using `KESTREL_UI_ROOT` and the same `--measure` command. The local comparison logs and screenshots are outside Git under the sibling `integration-validation` directory. Synthetic examples are not detector evidence.

## Outstanding decisions and readiness

| Priority | Remaining work |
|---|---|
| P0 | Get an independent approval, a decision on the boundary between fixed and linked evidence, passing CI on the exact revision that is merged and confirmed branch enforcement before merging. Retain the current release restrictions. A01 remains a historical failure. Original-service compatibility and independent containment evidence remain outstanding for release. |
| P1 | Agree how to validate the combined deployment, approve the environment and perform a clean, digest-bound Docker rehearsal with current stop, audit, lifecycle, UI and shutdown evidence. A21 live Google identity is unverified. A23 lacks its agreed criterion. Obtain organizer scope and independent labels before evaluating staging. |
| P2 | Review the timing variance, native zoom and assistive technology. Have a reviewer independently reconstruct one case from its redacted report. |

| Decision | Status | Reason |
|---|---|---|
| Team review | **READY** | Local history and evidence are available. |
| Pull request | **OPEN as a draft** | [MayankAsutkar/kestrel-dast#32](https://github.com/MayankAsutkar/kestrel-dast/pull/32) has no reviews yet. |
| Merge | **NOT READY** | Independent approval and the owner decisions remain pending. The team's runbook treats main as frozen. |
| Offline demonstration | **READY** | Use labelled fixtures and historical evidence with the [demo guide](DEMO_GUIDE.md). |
| Controlled laboratory rehearsal | **NOT READY** | Combined acceptance scope and an approved clean environment are unresolved. |
| Organizer staging | **NOT READY** | Scope, environment, identity, containment and organizer acceptance are unverified. |

The [release review and rollback plan](docs/finals/RELEASE_REVIEW.md) describe the remaining review and how to return to preserved source without deleting data. Production remains disabled.
