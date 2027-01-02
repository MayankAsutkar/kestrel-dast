# Finals engineering checklist

Common baseline `a05c891`. The integration branch joins `8eb594f` from PR #31 with `04acc7d` from finals readiness. See the [merge audit](MERGE_AUDIT.md) and [integration report](INTEGRATION_REPORT.md). IDs A01–A25 refer to laboratory acceptance. The IDs below track fixes and evidence required by the finals audit. A code fix alone does not certify staging.

| ID | Priority | Audit issue and principal files | Acceptance criteria | Status |
|---|---|---|---|---|
| V1 | P0 | Mixed verdicts in Product `logic.js`, `lab_pages.js`, lab Controller | 128 combinations, malformed inputs and all lifecycle states tested. Both unchanged 8- and 16-group browser checks pass. | Implemented and tested offline |
| V2 | P0 | Missing integrity gate, non-atomic closures in `integration/live_lab/controller.py` | Any invalid, missing, inconsistent or failed evidence transaction preserves prior state and review observations. | Implemented and tested offline |
| V3 | P0 | Readiness coercion in Controller and `app.js` | Validate exact peer contracts. False, missing, malformed or unavailable cannot be healthy. | Implemented and tested offline |
| V4 | P0 | Hidden halt and incomplete stop evidence in Controller, Product BFF and dashboard | Authorized stop visible for latest active run, viewer denied, duplicate requests prevented, stop history persists. | Implemented and tested offline |
| V5 | P0 | Cross-evaluation leakage, missing decisions and unreliable metrics in `benchmarks/` | Exact run IDs, isolated timings, missing and duplicate decisions withhold scores. | Implemented and tested offline |
| V6 | P0 | Misleading A20 and required process exit in `acceptance.py` | Missing prerequisites fail closed or remain explicitly unassessed. | Implemented and tested offline |
| V7 | P0 | CI formatting and missing browser gates in `core-integration.yml`, `demo_record.py`, `challenge_run_v5.py` | Locked checks and synthetic Chrome regression pass locally. Distinguish remote CI. | Local gates and remote jobs passed |
| H1 | P1 | Lost repeat, resolution, reopening and old records in Controller, BFF, finding view | Retain original, latest and paged older evidence, distinguish review from verified resolution. | Implemented and tested offline |
| H2 | P1 | Misleading finance text in rule and finding records | Distinguish shortfall, over-refund, mismatches and unknowns. Amounts, controls, units, remedies and impact shown. | Implemented and tested offline |
| H3 | P1 | Local handoff and high or critical review | Redacted PDF, JSON, Markdown. One persistent local draft per case with authorized immutable decisions. | Implemented and tested offline |
| H4 | P1 | Inventory provenance in `discovery.py`, Discovery catalogue and Product dashboard | Source-backed review fields, historical traffic separated, no script-as-usage claim, revision changes and inferred download. | Implemented and tested offline |
| H5 | P1 | Mixed current and historical evaluation, challenge labels | Show separate developer-controlled results, sample sizes, clock boundaries, pending and independent status. | Implemented and tested offline |
| H6 | P1 | Hidden mode and navigation, device usability, polling | Visible origin, reachable lab and challenge, eight viewports plus zoom checks, no uncaught errors, measured request count. | Implemented and tested offline |
| H7 | P1 | Missing acceptance inputs, service differences, build and lab provenance | Account for all A01–A25 including A01, A12, A13, A19–A21, A23–A24. Separate quick demo and full rehearsal. | Checker tested offline. New rehearsal pending |
| H8 | P1 | Finals preparation, claims, evaluation boundaries and organizer questions | Compliance map, five-minute walkthrough, at least 30 questions, before/after results and separate readiness decisions. | Documented |
| Q1 | P2 | Administration and external dependencies | Verify required branch checks, organizer authorization, independent evidence, exact rehearsal build and fallback. | External |

## Integration checks

| ID | Priority | Reconciliation | Acceptance criterion | Status |
|---|---|---|---|---|
| I1 | P0 | Mandatory and additional records in Product, Controller and exports | Inconclusive or invalid records block an all-clear. Positives and terminal states stay visible. | Offline regressions passed |
| I2 | P0 | Finding decisions and ticket journal | Rollback is atomic. No duplicate sign-off. Reopening preserves earlier decisions and needs a new decision. | Temporary database and in-process Product checks passed |
| I3 | P0 | Linked stop and audit | Incomplete or unconfirmed work cannot be accepted or reported as a confirmed stop. | Mocked stop and restart passed |
| I4 | P1 | Sample log and Discovery | Keep separate provenance, unknowns, filters, sorting and matching safe download. | Local browser and unit checks passed |
| I5 | P1 | Plan and historical UI probe | 16 sidebar links. Current proof requires 62 checks and five screenshots. | All 62 passed against local services. Fresh Docker probe pending |
| I6 | P0 | Evaluation scope | Withhold rates on mixed profiles. Do not truncate or relabel records to qualify. | Negative tests passed. Combined profile decision pending |
| I7 | P0 | Run records that disagree with their evidence | A different run ID, revision or state withholds acceptance and resolutions. Recorded violations stay visible in the dashboard and all exports. | Offline regressions passed |
| I8 | P1 | Five-component review | Every issue in the [final release report](FINAL_RELEASE_REPORT.md) is fixed or listed as left unchanged with a reason. The report names the test for each fix that has one. | Completed. Independent approval pending |
| I9 | P0 | Later commits on main | Direct demo mode, the judge challenge runner and the new console links work with this branch. Signed-out visitors reach the sign-in form. | Local checks passed. Team decision on the frozen source pending |

## Outstanding validation and ownership

| ID | Priority | Area and dependency | Evidence required | Status |
|---|---|---|---|---|
| R1 | P0 | Integrated profile, A01, release decisions D01–D07 | Original services and authorization, independent containment and all release evidence reviewed | Blocked |
| R2 | P0 | Finals target, organizer authorization | Written decision on permitted demonstration, staging access and fallback, scope and evidence rules | External |
| R3 | P0 | Workflow and release candidate | An approved revision with all remote jobs green and enforcement verified by an administrator | Remote jobs passed. Approval and enforcement pending. See the [final release report](FINAL_RELEASE_REPORT.md) |
| R4 | P1 | A12–A14, A19–A20, A22, A24 | One clean cold rehearsal, image digests, prior shutdown, same-session failure, stop, timings, browser and evaluation artifacts | Pending |
| R5 | P1 | A21 and A23 | Real authorized identity evidence and agreed criterion with independent reviewer | Not assessed |
| R6 | P1 | Accuracy and inventory | Independently retained labels, fresh cases, a verified registry and legitimate activity window | External |
| R7 | P2 | Report and display QA | Independent handoff review, assistive technology and native zoom checks | Pending |

See the [change log](CHANGELOG_FINALS.md) for file-level scope, [engineering report](FINALS_READINESS.md) for test counts, and [acceptance table](docs/finals/ACCEPTANCE.md) for each prerequisite. The historical 22/1/2 matrix remains historical.
