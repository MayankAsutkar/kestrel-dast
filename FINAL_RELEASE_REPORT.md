# Kestrel final release report

**Recommendation** · Use this version for team review and for the labelled offline demonstration. Do not merge it, rehearse it on Docker or point it at staging yet.

All local work is finished and every offline check passed. The branch is on GitHub with an open draft pull request, [MayankAsutkar/kestrel-dast#32](https://github.com/MayankAsutkar/kestrel-dast/pull/32), and all five remote jobs passed.

| | |
|---|---|
| Branch | `integration/finals-release` |
| Checked code | `b75f58f711043e2b978a6ca434f78a17191d804c`. It contains `Harden evidence` (`58f40fc`), a merge of the latest main and two small fixes |
| Latest `origin/main` | `4e844f4c18b85da8603413d5aaba1fc728d62313`, fully contained in this branch |
| Remote checks | Passed on `992b180165dea4119ec59d86a9a9689526c61807`. Later commits change only documents |
| Checked on | One Windows machine on 2 January 2027, with two Linux-only tests run in WSL |
| Not done | No Docker image was built or started. Nothing was deployed. No staging system, external target, live AI model or live Google sign-in was used |

The review covered all five components and was followed by a second pass over the changes themselves. Both passes were done by the author of the changes with an AI coding assistant. They are technical validation and do not count as independent approval.

**Main changed during this work.** A teammate added a direct demo mode without sign-in, a judge challenge runner and a [presentation runbook](docs/integration/JUDGE_PRESENTATION_RUNBOOK.md). The runbook asks for no source changes after `4e844f4`, which is the current main. Merging this branch would therefore reopen a version the team treats as frozen. That version can still say secure when a check is unclear, and its emergency stop can miss a press. Section 8 gives the reasons to reopen it.

## 1. Component review

Kestrel has original component packages under `components/` and lab services under `integration/live_lab/`. The lab runs its own Controller, Discovery and Verification services around the original Warden and Product packages. Both layers were reviewed.

### Controller

| Area | Result |
|---|---|
| Lifecycle consistency | A saved run always carries the same run ID, revision and state as its evidence. New tests compare them at every save. In 94 records read from running local lab services, none disagreed. |
| Transactional integrity | A run, its findings and its history are accepted in one database transaction. Missing or invalid evidence undoes the whole step and leaves earlier findings unchanged. |
| Error handling | An unclear result never clears a run. Percentages are now rounded as the dashboard rounds them (issue 12). |
| State persistence | A restart marks unfinished runs incomplete. A stop request is saved before Warden is contacted and also reaches linked runs. |

The original Controller package is unchanged from main. Its integrated dispatch is still disabled.

### Warden

| Area | Result |
|---|---|
| Safety boundary | Every Warden file is identical to main. Request limits, target rules and network settings are unchanged. |
| Audit integrity | The audit is a hash chain with separately stored, keyed checkpoints. Tests alter both and Warden detects it. An invalid chain at startup blocks all requests. |
| Receipt reconciliation | Expected, received, attempted and completed counts must all match before a run is accepted. |
| Emergency stop | Tests cover a stop during a request, a race with a new request, a restart and a missing acknowledgement. An unconfirmed stop is recorded as incomplete, never as halted. The dashboard's stop button had two faults, both fixed (issues 4 and 8). |

### Verification

| Area | Result |
|---|---|
| Verdict correctness | A violation needs the protected record itself or two agreeing sources. Missing, duplicate or malformed results are inconclusive. All 128 combinations of the seven rules are tested. |
| Evidence consistency | Additional checks now have to match the evidence format and policy revision, as the main checks already did (issue 13). |
| Financial calculations | The V2 refund of 15,000 against 12,000 paid gives an excess of 3,000, or 25%. The Controller and the dashboard agree on the percentage for 87,500 test amounts. |
| Evaluation accuracy | Scores are tied to exact run IDs and withheld when any decision is missing. The archived 28 decisions belong to build `6504ef1`. This build has no new score. Main's judge challenge runner works with this branch's lab services. |

### Discovery

| Area | Result |
|---|---|
| Inventory consistency | Endpoints, roles and evidence references match across the inventory, graph and export. One input error was fixed (issue 10). |
| Historical records | Classification history now leaves out any run that disagrees with its evidence (issue 3). |
| Sample traffic | The 90-day sample and its owners stay labelled as synthetic and separate from observed routes. |
| Export | The OpenAPI download contains only routes backed by the selected run's evidence. |

### Product

| Area | Result |
|---|---|
| Dashboard | One conflicting run no longer makes the whole dashboard unavailable (issue 2). A refresh is about 13 times faster (issue 5). |
| Navigation and layout | All 16 sidebar pages, finding details and the candidate view passed at eight screen sizes and three emulated zoom levels. The public page leads to the sign-in form again (issue 17). |
| Approval workflow | The Controller rechecks the run, evidence and receipts before it accepts a decision. Viewers cannot decide. An open ticket now survives a page refresh (issue 6). |
| PDF, JSON and Markdown | All three come from one redacted record and always state the same verdict. Check names are no longer hidden (issue 7). |
| Findings and retests | Original evidence, repeats, resolutions and reviewer decisions are kept. A conflicting run cannot resolve a finding (issue 3). |

## 2. Issues found

Issue 1 came with the supplied patch. The review found the next fifteen. Issues 17 and 18 came with main's new links and were found while testing the combination.

| # | Component | Problem |
|---|---|---|
| 1 | Product | A run whose saved run ID, revision or state disagreed with its evidence could still be exported as accepted. |
| 2 | Product | One run with a mismatched run ID made every dashboard page unavailable, including its violation. |
| 3 | Product | Conflicting runs still showed and exported resolved findings, could drop recorded violations and could lend their receipts to another run. |
| 4 | Product | The page is rebuilt every second during a run. A press on the emergency stop that overlapped a rebuild sent nothing, and the warning about a failed stop disappeared. |
| 5 | Product | Every dashboard read loaded the TLS certificates again, which blocked the server. A refresh took 1.4 seconds with one open dashboard and 4.7 with four, and stop requests waited behind it. |
| 6 | Product | The same rebuild closed an open ticket and lost a typed reviewer note, loaded history, opened endpoint details and the keyboard position. |
| 7 | Product | Exports replaced 13 of the 39 possible check names with "Withheld", because the names contain "token" or a digit. One of them is in every run. A confirmed violation could have been exported without a name. |
| 8 | Product | A refused stop, for a run that is unknown or has already ended, was reported as an outage that could be retried. |
| 9 | Product | Four files used by the dashboard could be cached, which could mix old and new code after an update. |
| 10 | Discovery, Product | Extremely nested JSON caused an unhandled error. |
| 11 | Product | A gap in the event list caused constant requests, 366 in about 1.5 seconds. |
| 12 | Controller | Percentages exactly halfway between two values were rounded differently from the dashboard, such as 0.12% and 0.13%. |
| 13 | Verification | Additional checks did not confirm the evidence format or policy revision. |
| 14 | Product | Two warnings used a style that does not exist and lost their warning colour. |
| 15 | Product | Buttons marked as hidden stayed visible, and two-column sections touched the card below them. |
| 16 | Product | Searching the sample graph on the public page left earlier matches highlighted. |
| 17 | Product | Every console button on the public page sent signed-out visitors back to the same page. They could not reach the sign-in form. |
| 18 | Static preview | The build for the public preview site stopped with an error. Regular CI does not cover it. |

## 3. Issues resolved

All eighteen are fixed. Each test listed here fails on the earlier code.

| # | Resolution | Test |
|---|---|---|
| 1 | Any conflict withholds acceptance and asks for review. Recorded violations stay visible. | `lab_handoff.test.mjs` |
| 2 | The run is shown with its conflict and without acceptance. | `finals_browser.cjs` |
| 3 | A conflicting run keeps every violation filed under either run ID and reports no resolution. | `lab_state.test.mjs`, `lab_handoff.test.mjs`, `finals_browser.cjs` |
| 4 | A press always reaches the stop button, and its answer stays visible until the run ends. | `finals_browser.cjs` |
| 5 | The Product server loads the certificates once, as the lab services already did. Verification settings are unchanged. | `test_lab_history.py` |
| 6 | All of these survive a refresh. A new observation still resets the ticket. | `handoff_browser.cjs`, `finals_browser.cjs` |
| 7 | All names on the lab's own check list are exported. The credential filter still applies to everything else. | `lab_handoff.test.mjs` |
| 8 | The dashboard says the run is already stopping or has ended. | `test_lab_history.py`, `finals_browser.cjs` |
| 9 | Everything the dashboard loads is served without caching. | `test_challenge_api.py` |
| 10 | The input is refused as invalid. | `test_service_auth.py`, `test_units.py` |
| 11 | One immediate retry, then the normal two-second interval with a limit. | `mission_control.spec.mjs` |
| 12 | Both sides round exact halves up. | `test_finals_controller.py`, `finals.test.mjs` |
| 13 | Both values are required. | `test_live_lab_linked_evidence.py` |
| 14 | The correct style name is used. | No separate test |
| 15 | Hidden buttons disappear. The missing space was added. | `finals_browser.cjs` for the button |
| 16 | Only the current match is highlighted. | `landing.spec.mjs` |
| 17 | The console address shows the sign-in form, then the requested page. | `mission_control.spec.mjs` |
| 18 | The build rewrites the new links. | `static_preview.spec.mjs` |

**Effect on reports.** One of the three identifying values was altered in copies of three completed local runs, which gave 18 conflicting records.

| Of 18 conflicting records | Before | Supplied patch | Now |
|---|---:|---:|---:|
| Exported as accepted | 5 | 0 | 0 |
| Shown as secure | 2 | 0 | 0 |
| Marked as needing no review | 5 | 0 | 0 |
| Still listing resolved findings | 5 | 5 | 0 |
| Missing recorded violations | 1 | 1 | 0 |

**Effect on speed.** Median time for one dashboard refresh through the real Product server and local lab services, from five refreshes per dashboard.

| Open dashboards | Before | Now |
|---:|---:|---:|
| 1 | 1,360 ms | 102 ms |
| 4 | 4,705 ms | 305 ms |

**Effect on the emergency stop.** The stop button on the page of an active run was pressed for about a tenth of a second at a time. The records were synthetic and changed on every refresh.

| Presses that sent nothing | Main `4e844f4` | Now |
|---|---:|---:|
| Light load, two browsers open | 15 of 120 | 0 of 120 |
| Heavy load, six browsers open | 27 of 120 | 0 of 120 |

### Left unchanged on purpose

- Evidence that does not state its revision or state is treated as an older record and is not a conflict. The supplied patch allows this. The run ID is always required.
- Runs older than the latest 30 arrive without their summary row, so only a wrong run ID can be detected for them.
- After an unconfirmed stop, a second stop request is refused. The run ends as incomplete and the dashboard says that Warden did not confirm the stop.
- Warden reports zero requests in flight for a stop that covers every run. Fixing the count would change Warden, which has to stay identical to main.
- If the database fails while an interruption is being recorded, the run stays active until the Controller restarts.
- One malformed path in an inventory record makes the Inventory page unavailable instead of showing partial data.
- Stopping a run while Discovery waits for Warden writes an error trace to the Discovery log. The run still ends halted and not accepted.
- Main's direct demo mode is kept as the team wrote it. It is off by default and works only on the local machine. Anyone using that machine can then stop runs and approve tickets, and those decisions record only the operator role.

## 4. Remaining blockers

| Blocker | Who can clear it |
|---|---|
| No independent approval has been given | A reviewer other than the author |
| GitHub requires no passing checks on `main` and shows no review requirement for the pull request. The intended rules need confirming | A repository administrator |
| A01 remains a failed acceptance check, because the lab uses its own Controller, Discovery and Verification services | The component owners |
| A21, live Google sign-in, has not been assessed | Someone authorized to use the Google client |
| A23 has no agreed criterion | The organizer or a named reviewer |
| The older acceptance profile covers only the fixed seven rules and cannot validate runs with additional checks | The component owners |
| The team's runbook treats main at `4e844f4` as frozen for the demonstration | The team, together |

None of these can be closed by more local engineering work.

## 5. Regression results

| Check | At `ca894b8` | Now | Failed |
|---|---:|---:|---:|
| Controller and integration | 429 | 441 | 0 |
| Product server | 308 | 328 | 0 |
| Verification | 157 | 157 | 0 |
| Benchmarks | 117 | 131 | 0 |
| Discovery | 13 | 14 | 0 |
| Warden on Windows | 111, 2 skipped | 111, 2 skipped | 0 |
| **Python total on Windows** | **1,135** | **1,182** | **0** |
| The two skipped Warden tests, run in WSL | 2 | 2 | 0 |
| Node | 64 | 70 | 0 |
| Standalone browser tests | 17 | 19 | 0 |
| Static preview tests | Not run | 2 | 0 |

With only the supplied patch applied, Node passed 67 of 67. Main's two commits added 28 Python tests, and all of them pass.

| Browser check | Chrome | Chromium |
|---|---|---|
| `Kestrel_UI_Check.cjs` | 8 of 8 | 8 of 8 |
| `Kestrel_Merge_Check.cjs` | 16 of 16 | 16 of 16 |
| Layouts in `finals_browser.cjs` | 198 of 198 | 198 of 198 |
| Exports, approval and rejection in `handoff_browser.cjs` | Passed at 1366×768 and 390×844 | Passed at 1366×768 and 390×844 |

Both supplied scripts are unchanged. Lint, formatting, dependency, contract and whitespace checks passed. The Compose files parse. The protected evidence folders are unchanged.

**Real local services.** The actual Product server was also run against real lab services on this machine, with temporary data and no Docker.

| Check | Result |
|---|---|
| Every dashboard page, finding and test view | 29 pages at desktop size and 29 at phone size, with no layout, script or network error |
| Ticket review | One approval, one rejection and one ticket download succeeded. A viewer could not decide |
| Reports | Four runs exported. V1 was secure, V2 had seven findings, V3 resolved all seven, and a later release had two findings from its additional checks |
| Emergency stop | Pressed in the dashboard during a run. Warden confirmed it, and the run ended halted and not accepted |
| Dashboard probe | 62 of 62 checks passed, both with sign-in and in direct demo mode |
| Judge challenge runner | Two challenges with seven and six planted faults. All 13 were found with no false alarm, and both retests were clean |

The optional AI planner was replaced by a local stand-in. For the probe and the challenge runner, the fixed ports, the container lookups and Python's browser library were replaced too. These runs do not replace the Docker rehearsal, and the two challenges are not an accuracy score.

## 6. GitHub Actions results

| Version | Result |
|---|---|
| This branch at `992b180`, run for the push | [Passed](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/53286607397) |
| This branch at `992b180`, run for the pull request | [Passed](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/53286641059) |
| `main` at `4e844f4` | [Passed](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/53283516968) |

| Job | Passed on Linux |
|---|---|
| Local gates | Controller and integration tests, lint, formatting, contracts, dependencies and parsing of the Compose files |
| Product server and interface | 328 Python and 70 Node tests, lint, and all four browser scripts in Chromium |
| Verification and benchmarks | 157 and 131 tests, lint and the synthetic calculation |
| Warden | 111 tests and lint, with 2 tests skipped |
| Discovery | 14 tests and lint |

The remote jobs use Python 3.11 and 3.12. This machine used Python 3.13. **No remote job builds or starts a Docker image.** The two skipped Warden tests check network isolation. They need a prepared Linux environment and were run only in WSL. The 19 standalone browser tests and the two static preview tests are not part of CI and were run only here. The team's runbook uses Python 3.14. Every Python file compiles under it, and the 49 tests for the judge runner and the evidence contract pass.

## 7. Pull request status

**Open as a draft.** [MayankAsutkar/kestrel-dast#32](https://github.com/MayankAsutkar/kestrel-dast/pull/32) targets `main` and has no reviews yet. Its text is also in [the repository](docs/finals/PULL_REQUEST.md).

## 8. Merge readiness

**Not ready.** The technical checks are complete. These still have to happen:

1. All five remote jobs pass on the exact commit that is merged.
2. A repository administrator confirms the rules on `main`. GitHub requires no passing checks there today and shows no review requirement.
3. Someone other than the author approves the change.
4. The component owners decide which runs with additional checks can count towards A12, A13, A19 and A20.
5. The team agrees to reopen the frozen source. After a merge, the lab has to be rebuilt from the new commit and rehearsed again.

**Why reopen it.** Main at `4e844f4` passes 5 of 8 and 10 of 16 of the supplied browser checks, which use synthetic results. It can still show an overall result of secure when one of the seven checks is inconclusive, missing or duplicated, or when the run is marked for review. It shows a halted or incomplete run as in progress. This branch passes every one of these checks. Main's emergency stop can also miss a press during a run. Under light load it lost about one in eight, and this branch lost none (section 3).

The [release review](docs/finals/RELEASE_REVIEW.md) lists what has been checked in each area, what still needs a decision, and how to roll back.

## 9. Offline demonstration readiness

**Ready, with labelled material.** Follow the [five-minute guide](DEMO_GUIDE.md).

| Material | Status |
|---|---|
| Console with standalone synthetic records | Works without a network. The 19 browser tests use it |
| V1, V2 and V3 reports, and one stopped run | Saved as PDF, JSON and Markdown on the build machine, outside Git. They come from a local run on 2 January 2027 with the AI planner stand-in. Build and commit show "Not recorded", because only the Docker launcher records them |
| Historical evaluation and screenshots | In the repository |
| Ticket from a genuine review | None saved. An operator has to make that decision in a lab session |

Say which material is recorded and which is a fixture. None of it measures this build's accuracy.

## 10. Remaining rehearsal requirements

1. Time the five-minute walkthrough once on the presentation laptop with the network off. Open each saved PDF.
2. Ask the organizers whether offline material, a running lab or staging is expected, and what evidence they accept.
3. Agree how to validate runs that include additional checks.
4. For a running demonstration, follow the team's [runbook](docs/integration/JUDGE_PRESENTATION_RUNBOOK.md) on an approved machine with Docker and a clean build. It also needs Python 3.14 with `httpx` and Playwright. The build machine used here has neither Docker nor those two packages. Record the image digests. Collect the 62-check dashboard probe, stop, failure, evaluation and shutdown evidence in one session.
5. Use the Docker lab for the three-revision sequence. It needs 29 requests per run, and the command-line lab allows 25.
6. Check native browser zoom and a screen reader on a real device.

## 11. Final recommendation

| Use | Decision |
|---|---|
| Team review | **Ready** |
| Draft pull request | **Open** |
| Merge into main | **Not ready** |
| Offline demonstration | **Ready** with labelled material |
| Docker rehearsal | **Not ready** |
| Organizer staging | **Not ready** |
| Production | **Not ready**. It stays disabled |

Ask the team to review the draft pull request and to decide whether these fixes justify reopening the frozen main. If they do, allow time for an independent approval, a rebuild and a Docker rehearsal. Otherwise keep main as it is for the finals and merge afterwards.
