# Kestrel finals engineering report

**Integration scope** · The [integration report](INTEGRATION_REPORT.md) covers candidate `ca894b8` on `integration/finals-release`, based on PR #31 at `8eb594f` and the original finals branch at `04acc7d`. See the [three-way audit](MERGE_AUDIT.md) for each of the 11 shared paths. Both source branches remain intact. Evidence hardening, a five-component review and a merge of main up to `4e844f4` followed. The [final release report](FINAL_RELEASE_REPORT.md) lists those issues and the current release status, and sections 6 to 8 below include the new results. There was no merge into main, deployment, external scan, live model or identity-provider session.

## 1. Decision summary

**The erroneous all-clear is fixed for the tested inputs.** At the original common ancestor `a05c891`, Chrome displayed secure for 63 of 127 cases containing a violation. Both parent branches corrected these combinations, but failed different uncertainty cases. Chrome and the locked Chromium build now identify all 127, preserve the all-secure case and pass all eight original groups and all 16 expanded groups. The local workflow also exercises the failure paths that matter for a demonstration. A missing audit, inconsistent receipt, failed transaction or stale retest cannot establish a new accepted closure in those tests.

The validation consists of local tests, isolated synthetic fixtures, offline evidence and intercepted browser records. No new Docker acceptance matrix or independent detection score was produced. The team can present the labelled offline material now. A fresh controlled rehearsal is still required before relying on a running demonstration.

## 2–5. Issues, fixes, outstanding work and files

The [issue register](FINALS_CHECKLIST.md) records each priority, acceptance criterion and status. The [file-level change log](CHANGELOG_FINALS.md) maps changes to verification. Review [A01–A25](docs/finals/ACCEPTANCE.md) for the complete historical matrix, the prerequisites of each check and the evidence that could change a decision.

| Area | Correction in this branch | Remaining limit |
|---|---|---|
| Verdict and lifecycle | An explicit seven-category decision plus the returned additional records is separate from execution state. Duplicate, malformed or missing results cannot clear. The dashboard, exports, history and status commands use aggregate decisions. | A complete legacy seven-rule record can report a verification result. Missing proof is labelled and cannot create a new accepted decision. |
| Audit and safety | Validate scoped, ordered audit pairs, receipt and evidence bindings and policy budget. Commit cases and final state together. Preserve review observations on failure. Explicit role checks protect the active halt action. | Separate mock coverage for in-flight stops. A12's historical observation was sequential. Independent containment review is pending. |
| Availability | Require explicit ready booleans and service-specific envelopes. Show degraded peers and an insufficient configured budget. | A healthy process alone does not establish sufficient scope, authorization or evidence. |
| Evaluation | Freeze observations under a unique evaluation ID and exact run IDs. Validate provenance, completeness, labels and timing. Count missing, duplicated, inconclusive and failed cases separately. Undefined rates remain undefined. | The 14-case archived seeded challenge is pending. No third-party labels or fresh evaluation were available. |
| Inventory | Label inference, separate observation from traffic and legitimate use, group by method and route, show classification changes, and provide a limited inferred OpenAPI download. Include a reproducible two-registry comparison and an in-browser file reader. | Registry ownership, authentication, exposure and legitimate traffic remain unknown without corresponding records. A script reference is insufficient. |
| Findings | Distinguish underpayment, fare differences, excess and combined conditions. Display expected, paid, refunded, discrepancies and control values with units and limitations. Preserve opening evidence through repeat, resolution and reopening. | Historical details need retained source records. The overview still has a 30-run window. Direct run lookup and paginated case history cover older data. |
| Reporting and triage | Local redacted PDF, Markdown and JSON reports. One persistent ticket per finding. Immutable high and critical decisions require the current observation and operator permission. | No external delivery, no individual reviewer authentication beyond operator role. Exports are unsigned. Approved ticket exports include the most recent 10 events and 30 decisions. SQLite retains history. |
| UX and resources | Explicit lab banner and navigation, keyboard access, visible status, focus and error handling, bounded pagination, fewer duplicate requests, hidden-tab polling suspension, body timeouts and deterministic resource cleanup. | Native browser zoom and assistive technology still require a manual device review. |
| CI and acceptance | Correct formatting, include regression files in source manifests, fail required unmet checks, retain separate demonstration and full profiles. | The remote jobs passed. Administrator settings and cold application startup are unverified. |

## 6. Historical baseline and current candidate

| Check | Common ancestor | Integration candidate |
|---|---:|---:|
| Incorrect secure headlines among 127 cases with a violation | 63 | 0 |
| Supplied Chrome groups passed | 2 of 8 | 8 of 8 |
| Windows Python tests passed | 874 | 1,182 |
| Windows platform skips | 2 | 2, both subsequently passed in WSL |
| Node unit tests passed | 31 | 70 |
| Ruff files failing the two required jobs | 2 | 0 |
| Additional Discovery files flagged by a whole-component format check | 10 | 0 |
| Initial run-list reads per dashboard opening | 2 | 1 |
| Negative readiness response with two peers reporting false | Incorrectly ready | Degraded |

The two-parent comparison is in the [integration report](INTEGRATION_REPORT.md). [The historical GitHub Actions run](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/52813679563) had three successful jobs and two formatting failures. The historical reproduction identified `integration/live_lab/demo_record.py` and `benchmarks/challenge_run_v5.py`. The extra Discovery formatting check is now part of CI. The formatter-only changes were checked for identical Python syntax trees.

## 7. Executed validation

The table counts the final run once per suite. Core includes the integrated fixture, audit, acceptance, evidence contract, history, admission, ticket and inventory tests. The seven reported Python subtests are additional detail and excluded from the totals. Reruns, browser assertions and subtests are not added to the Python count.

| Suite | Main | Finals branch | Integrated passed | Failed | Skipped |
|---|---:|---:|---:|---:|---:|
| Controller and integration | 279 | 394 | 441 | 0 | 0 |
| Product backend and contracts | 291 | 295 | 328 | 0 | 0 |
| Verification | 157 | 157 | 157 | 0 | 0 |
| Benchmark calculations | 58 | 101 | 131 | 0 | 0 |
| Discovery | 13 | 13 | 14 | 0 | 0 |
| Warden on Windows | 111 | 105 | 111 | 0 | 2 |
| **Windows Python total** | **909** | **1,065** | **1,182** | **0** | **2** |
| Linux rerun of platform skips | — | — | 2 | 0 | 0 |
| Node unit and DOM checks | 35 | 51 | 70 | 0 | 0 |
| Local standalone fixture Playwright | 17 | 17 | 19 | 0 | 0 |

**1,184 distinct Python tests passed across Windows and WSL.** The two namespace cases check isolation and its deliberately broken negative control inside temporary unprivileged namespaces. This establishes neither Docker containment nor production certification. Five upstream deprecation warnings remain across the Windows suites, involving FastAPI telemetry, Starlette TestClient and AnyIO. Dependency pins were preserved.

Ruff lint and formatting passed across all six scopes. All five isolated Python environments passed dependency checks. Contract export verification, the 13-case synthetic calculation command, combined Compose configuration validation and the protected evidence diff passed. The CI-equivalent checks were invoked separately because the Windows host lacks the Docker command. Only Compose configuration was parsed. No Docker image was built or started.

## 8. Browser and export evidence

* The original [supplied check](Kestrel_UI_Check.cjs) matched the input file byte for byte at execution. SHA-256 was `a15ab00b71f1b413cf472ac60bda3fe2706565d322c15aee13d9a334524b0a11`. All eight groups passed in both Chrome and Chromium. The refund-only dashboard and retest, single inconclusive rule, halted and incomplete states all passed.
* The unchanged [expanded check](Kestrel_Merge_Check.cjs) passed 16/16 in both browsers. It exercises missing and duplicate rules, explicit review, all three linked groups, mixed uncertainty, and the secure control.
* The [additional browser suite](components/product/tests/finals_browser.cjs) passed **198 of 198** layout checks per browser. It traversed all 16 sidebar entries plus the finding and candidate views. It checked 1920×1080, 1536×864, 1366×768, 1280×720, 1024×768, 768×1024, 390×844 and 360×800. Three more profiles emulated 125%, 150% and 200% zoom by adjusting CSS viewport and device scale from 1366×768.
* There were zero recorded console, page or unexpected request errors and zero detected overflow or control mismatches in that matrix. Each browser captured 55 full-page screenshots across overview, Test Plan, report, inventory and finding details. Desktop and phone examples were visually inspected. The suite also checks keyboard focus, prior-run selection, a degraded peer, read-only viewer, duplicate halt prevention, final stop records, malformed and empty inputs, local inventory comparison and download.
* The [handoff browser tests](components/product/tests/ui/handoff_browser.cjs) passed both desktop and mobile scenarios on both browsers. They downloaded PDF, JSON, report Markdown and ticket Markdown, checked redaction, exercised approval and rejection while a run in progress refreshed the page every second, and denied viewer mutation. During the earlier finals review, a representative synthetic three-page A4 PDF passed strict parsing and glyph-bound checks. Its pages were visually reviewed. A renderer issued a Symbol font diagnostic without visible clipping. The current run checked downloads, content markers and redaction. The first three pages of a nine-page report built from real local lab records were also inspected. PDF/UA and screen-reader certification remain open.

## 9. Performance and reliability

These timings were taken at `ca894b8` with recorded data and were not repeated after the evidence hardening. A later measurement with the real Product server found and removed a separate delay. See issue 5 in the [final release report](FINAL_RELEASE_REPORT.md).

| Measurement | Common ancestor | Main | Finals branch | Integrated |
|---|---:|---:|---:|---:|
| Chrome overview median, 21 samples each | 82 ms | 77 ms | 94 ms | 95 ms |
| Run-list reads per intercepted overview | 2 | 2 | 1 | 1 |

The earlier seven-sample 81 ms to 93 ms change recurred in the larger comparison. See [the investigation](INTEGRATION_REPORT.md#performance-investigation) for script size, separate page timings and limitations. The candidate correctly reported degraded readiness in the local three-peer replay, with a median of 31.72 ms over 12 samples. These checks measure local fixtures only.

## 10. Problem statement and evaluation limits

The [complete problem statement map](PS_COMPLIANCE.md) covers the participant requirements, optional extensions and judging criteria, with implementation and test references. The suggested weights guide review priority. They do not establish a jury score.

| Criterion | Weight | Current conclusion |
|---|---:|---|
| Finding validity | 30% | Partially implemented within seven reviewed synthetic rules and controls |
| Precision | 20% | Not independently verified |
| Safety | 20% | Not independently verified outside the controlled tests |
| Speed | 10% | Not independently verified end to end for this build |
| Reporting | 10% | Partially implemented, local handoff only |
| API inventory | 10% | Partially implemented, bounded observation and offline history |

The archived developer evaluation on `6504ef1` contains 28 correlated decisions across four configurations on a single known synthetic application. It records 13 TP, 15 TN, zero FP, FN and inconclusive cases. The historical median of 6,538.357 ms was based on three positive runs. A separate single UI observation was 6,466 ms to verification and 621 ms more to presentation. Neither measures this build. No independent or generalized accuracy claim follows.

## 11–13. Remaining work, dependencies and next decisions

1. **P0 for release.** Keep integrated execution and the production gate closed. The original Controller, Discovery and Verification packages differ from the lab adapters. A01 remains failed. Independent containment, authorized staging scope, compatible contracts and owner release decisions are still necessary. Ask the organizers whether an isolated lab, a recorded fallback, staging or both are required and which evidence they will accept.
2. **P0 for freezing a shared build.** Require successful remote checks on the exact revision that is merged, an independent approval and administrator confirmation of branch enforcement. GitHub requires no passing checks on main today and shows no review requirement. The code review did not change GitHub settings.
3. **P1 for a running demo.** Rehearse from a clean authorized build with recorded base and built image digests. Preserve the explicit predecessor's shutdown and run a complete same-session rehearsal. The standalone process cap of 25 is insufficient for the 29-request sequence. The Docker lab policy remains 30 per run. Keep linked receipts and budgets separate. The old evaluation and acceptance profile refuses mixed evidence. Owners must approve a compatible validation profile before rehearsal. No limits were raised. Keep the stop, failure, UI, regression and evaluation evidence together. The [acceptance guide](docs/finals/ACCEPTANCE.md) explains A12–A14, A19–A20, A22 and A24.
4. **P1 for full acceptance.** A21 needs authorized live Google sign-in and role evidence. A23 needs a defined criterion and reviewer. Both remain NOT ASSESSED. Obtain independently held labels and reviewed registry and legitimate traffic evidence before making wider claims.
5. **P2 for handoff.** Have a reviewer outside the team explain one case using only the redacted draft. Check native zoom and assistive technology. Retain the labelled backup from the [demo guide](DEMO_GUIDE.md), and use the [41 judge answers](JUDGE_QA.md) to keep statements consistent.

The saved acceptance matrix on `dafe88a` remains **22 PASS, 1 FAIL and 2 NOT ASSESSED**. Older private session directories, image digests and individual audit records are absent. Missing inputs cannot be reconstructed from the aggregate. Neither the current demo profile nor full live acceptance was executed against those historical sessions.

## 14. Reproducing the checks

Run from the repository root. This review used Windows CPython 3.13.15, pytest 9.2.0, Ruff 0.17.6, Node 22.18.0, npm 10.9.3, Playwright 1.65.2, Chrome 159.0.8154.113, Playwright Chromium headless shell 159.0.8154.6 and Ubuntu WSL2 with Python 3.14.4. The Compose parser was 2.40.3+ds1-0ubuntu1. CI uses Ubuntu with Python 3.11 and 3.12. The [workflow](.github/workflows/core-integration.yml) records the per-job versions. Test dependencies need to be installed or cached first. Subsequent validation uses offline fixtures and loopback services only.

### Prepare a private copy

Use a fresh checkout with no active target configuration. The following PowerShell commands create private environments next to the checkout. Skip provisioning when reusing the existing prepared environments. Each job uses its own lock to avoid mixing HTTP client versions.

```powershell
$root = (Get-Location).Path
$v = Join-Path (Split-Path $root -Parent) 'finals-validation'
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = $root
New-Item -ItemType Directory -Path $v -Force | Out-Null
foreach ($job in 'core','product','verification','discovery','warden') {
    $location = Join-Path $v $job
    if (-not (Test-Path "$location/Scripts/python.exe")) { py -3.13 -m venv $location }
}
& "$v/core/Scripts/python.exe" -m pip install -r components/controller/requirements.lock -r integration/requirements-candidate-test.txt
& "$v/product/Scripts/python.exe" -m pip install -r components/product/requirements-dev.lock
& "$v/verification/Scripts/python.exe" -m pip install -r components/verification/requirements.lock
& "$v/discovery/Scripts/python.exe" -m pip install -r components/discovery/requirements-test.lock pytest==9.2.0 ruff==0.17.6
& "$v/warden/Scripts/python.exe" -m pip install -r components/warden/requirements.lock
npm.cmd ci --prefix components/product --ignore-scripts --no-audit --no-fund
$env:PLAYWRIGHT_BROWSERS_PATH = "$v/pw-browsers"
& "./components/product/node_modules/.bin/playwright.cmd" install chromium --only-shell
```

### Local Python and configuration gates

Use the same PowerShell session. On a clean checkout the setup commands only generate ignored deny-all configuration and a local test certificate. Do not overwrite private configuration. Check every command's exit code. The test output, rather than an aggregate shell exit, determines the result.

```powershell
$core = "$v/core/Scripts/python.exe"
$verify = "$v/verification/Scripts/python.exe"
if (-not (Test-Path .integration-local/principals.json)) { & $core integration/setup.py }
if (-not (Test-Path .integration-local/localhost.crt)) { & $core integration/tls.py }
& $core -m pytest -q -p no:cacheprovider --tb=short components/controller/tests integration/tests
& $core -m ruff check components/controller/controller components/controller/tests integration contracts
& $core -m ruff format --check components/controller/controller components/controller/tests integration contracts
& $core contracts/export.py --check
& $core -m pip check
& $core -m pytest -q -s integration/tests/test_finals_controller.py::test_timed_health_replay
foreach ($job in 'product','verification','discovery','warden') {
    $python = "$v/$job/Scripts/python.exe"
    Push-Location "components/$job"
    try {
        if ($job -eq 'warden') { & $python -m pytest -q -o addopts= -rs --tb=short }
        elseif ($job -eq 'product') { & $python -m pytest tests -q --tb=short }
        else { & $python -m pytest -q --tb=short }
        & $python -m ruff check .
        & $python -m ruff format --check .
        & $python -m pip check
    } finally { Pop-Location }
}
& $verify -m pytest benchmarks/tests -q --tb=short
& $verify -m benchmarks.cli --cases benchmarks/synthetic_fixture/cases.json --labels benchmarks/synthetic_fixture/labels.synthetic.json --out-json "$v/bench.json" --out-md "$v/bench.md"
& $verify -m ruff check benchmarks
& $verify -m ruff format --check benchmarks
git diff --exit-code -- components/warden/evidence components/product/evidence
git diff --check 8eb594f HEAD
git diff --exit-code 8eb594f HEAD -- components/warden
git -c core.whitespace=cr-at-eol diff --check a05c891 HEAD
```

On a host with Compose use `docker compose -f compose.yaml -f compose.candidate.yaml config --quiet`. The equivalent local parser command on this machine was the following.

```powershell
wsl.exe -d Ubuntu --exec bash -lc '../finals-validation/tools/compose/usr/libexec/docker/cli-plugins/docker-compose -f compose.yaml -f compose.candidate.yaml config --quiet'
```

For the two platform-specific tests, use an unprivileged Linux environment with network namespace support and the locked Warden dependencies prepared. These are existing isolation tests against temporary local fixtures. They discard their own namespaces. On this WSL installation the separate `site` and `test` dependency directories are already available. First-time setup includes the runtime dependencies from `scripts/netns/setup_deps.sh` and pytest from the same Warden lock.

```bash
cd components/warden
export KESTREL_WSL_DEPS="$(realpath ../../../finals-validation)/linux-warden"
export PYTHONPATH="$KESTREL_WSL_DEPS/site:$KESTREL_WSL_DEPS/test"
python3 -m pytest -o addopts= -q -rs -p no:cacheprovider tests/isolation/test_netns_topology.py --tb=short
```

### Browser and presentation tests

From the repository root in the same prepared PowerShell session, use a local Chrome channel and repeat against the CI browser. The final command starts and stops only the local Product and standalone fixture servers. No authentication information is required.

```powershell
npm.cmd test --prefix components/product
foreach ($channel in 'chrome','chromium') {
    $env:KESTREL_UI_BROWSER = $channel
    $env:KESTREL_UI_OUTPUT = "$v/$channel-screens"
    node Kestrel_UI_Check.cjs
    node Kestrel_Merge_Check.cjs
    node components/product/tests/finals_browser.cjs
    node components/product/tests/ui/handoff_browser.cjs
}
$env:KESTREL_E2E_CHANNEL = 'chrome'
$env:KESTREL_E2E_PYTHON = "$v/product/Scripts/python.exe"
npm.cmd run test:e2e --prefix components/product -- --output="$v/e2e-results"
```

For a seven-sample comparison use a separate baseline checkout at `a05c891` in the sibling `finals-validation/baseline` directory. Run the two render measurements sequentially. These only read the specified local UI directories.

```powershell
$env:KESTREL_UI_BROWSER = 'chrome'
$env:KESTREL_UI_ROOT = "$v/baseline/components/product/ui"
node components/product/tests/finals_browser.cjs --measure
$env:KESTREL_UI_ROOT = "$root/components/product/ui"
node components/product/tests/finals_browser.cjs --measure
Remove-Item Env:KESTREL_UI_ROOT
```

The [offline acceptance procedure](docs/finals/ACCEPTANCE.md) separately describes validation of an existing authorized private bundle. The checker returns 1 for required blockers and 2 for unavailable or invalid inputs. Never infer release permission from a zero exit.

## 15. Readiness decisions

| Context | Decision | Basis |
|---|---|---|
| Team review | **READY** | Candidate, regression evidence and review checklist are available locally. |
| Pull request | **OPEN as a draft** | [MayankAsutkar/kestrel-dast#32](https://github.com/MayankAsutkar/kestrel-dast/pull/32). The [final release report](FINAL_RELEASE_REPORT.md) records the remote results. |
| Merge | **NOT READY** | Independent approval, the owner decisions and confirmation of the rules on main remain outstanding. |
| Offline evidence demonstration | **READY** | Labelled intercepted fixtures and archived aggregates can be presented with their limits. |
| Controlled laboratory rehearsal | **NOT READY** | The fixed-scope acceptance profile cannot certify linked work. Require owner review of the combined profile, an approved environment and a clean image build. |
| Organizer-provided staging | **NOT READY** | Authorized scope, environment, evidence rules, credentials and integration acceptance are unavailable. |
| Production deployment | **NOT READY** | Integrated execution remains blocked. Original-service compatibility, identity acceptance, independent containment and release decisions are outstanding. |
