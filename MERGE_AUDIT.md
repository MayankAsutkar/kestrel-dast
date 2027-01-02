# Kestrel three-way merge audit

## Revision boundary

| Role | Revision |
|---|---|
| Common ancestor | `a05c891326179cfb75380c1da364436ce7cf9d22` |
| Fetched `origin/main`, first parent of this integration | `8eb594fc667c9e741de38fc3aa2b3ea1871dc78f` |
| [PR #31](https://github.com/MayankAsutkar/kestrel-dast/pull/31) head, second parent of the upstream merge | `0b004f1b07763808f81f11e4c1ac43351d152263` |
| Finals implementation | `39054f9d4822b12c8345514ed40ab2808a70652d` |
| `fix/finals-readiness`, second parent of this integration | `04acc7d26dec949e054ae96609af8024884d08b1` |

GitHub reported PR #31 merged. At that time, fetch found no later changes after `8eb594f`. The [last section](#later-commits-on-main) covers two that followed. Main's other parent `e403fe6` formatted the challenge runner. Both original checkouts were clean at inspection. Local refs `backup/finals-main-8eb594f` and `backup/finals-fix-04acc7d` preserve their respective source commits. The separate `integration/finals-release` worktree began at the upstream merge. Local `main` was not checked out or updated.

Each side was compared to the merge base. Main touched 37 files, finals touched 78, and 11 paths overlap. Git's temporary three-way tree showed 34 conflict regions in eight paths. Three other shared paths have no markers, including one byte-identical change. The working merge was paused before committing and each conflicting region reviewed by purpose. Counts are conflict regions, not a count of behavioral defects.

## All overlapping paths

| File | Blocks | Main intent | Finals intent | Compatibility risk and resolution | Required regression |
|---|---:|---|---|---|---|
| `README.md` | 1 | Describe existing planner and historical costs | Explain offline scope and evidence gates | A future-only description is stale. Describe optional recorded behavior, keep the frozen trial separate and disclose unverified execution. | Compare docs to the disabled default and archived results |
| `benchmarks/challenge_run_v5.py` | 2 | Formatting only | Select exact completed run, reject duplicates, capture session and build | Taking the first matching ID or the latest run could score unrelated data. Retain exact binding and formatting. | Challenge import, duplicate and cross-session cases, Ruff |
| `components/product/server/app.py` | 1 | Decision endpoint and ticket delivery | Ticket, role, halt and older record endpoints | Resist duplicate handlers or unguarded attachments. Retain both request contracts and authorize downloads against the current finding. | Auth, CSRF, operator, viewer, stale evidence, attachment and signed-out cases |
| `components/product/ui/js/app.js` | 1 | Test Plan navigation | Lab and challenge links, selection, status, focus and refresh | Dropping a route or recreating a polling loop loses access. Keep the combined order and shared run-list read. | Exact navigation, 16 links, keyboard and per-render request count |
| `components/product/ui/js/lab_pages.js` | 20 | Optional results, plan, sample use, finding decisions and deployment history | Aggregate status, audit, historical lookup, stop, inventory, finance, exports | Preserve both result shapes and their separate evidence. Use one review panel, keep the plan and synthetic traffic visibly distinct. | Browser matrix, older observation, linked outcomes, filters, history, halt and handoff |
| `components/product/ui/js/logic.js` | 1 | Additional results and review state | Exact seven-rule catalogue, terminal states and invalid proof | A single-category shortcut or dropping returned optional results can clear an invalid run. Combine the two without treating absent rounds as returned results. | Both supplied scripts, binary combinations, malformed and linked outcomes |
| `integration/live_lab/README.md` | 0 | Lab-specific additional records, owner list and request accounting | Scope, acceptance and replay limits | A fixed-run budget does not describe a whole multi-run deployment. Label fixed evidence, separate linked work and preserve owner gates. | Check against metrics, source and restricted evaluation |
| `integration/live_lab/controller.py` | 7 | Recorded linked results, pacing, sample context, finding decisions | Transactional lifecycle, evidence review, readiness and halt | Separate stores could close a finding early or disagree on approval. Keep one journal per observation, validate root and linked evidence independently and preserve open history. | Controller fixtures, existing isolated loopback integration tests, rollback, migration and permission cases |
| `integration/live_lab/demo_record.py` | 0 | Formatting | Identical formatting | Identical blob on both tips. Update the stale resolution selector after integration, retain seven primary findings and require accepted records and distinct retest evidence. | Blob comparison, selector review and static checks. No video or Docker run claimed |
| `integration/live_lab/discovery.py` | 0 | Script-referenced booking views | Inference and confidence fields | Sharing a script reference cannot prove a route was visited. Retain separate paths, source and unknown reachability. | Shared-script projection, observed records, missing ownership and sample data |
| `integration/live_lab/docker_cli.py` | 1 | Counts for open findings plus existing lab commands | Central verdict and readiness handling | Do not print booking ownership as the whole result. Share status interpretation and retain open counts. | Mocked CLI, malformed record and readiness tests |

## Semantic checks outside the conflict regions

- **Authorization and migration.** A human decision and a ticket draft used different records on the source branches. Bind the decision to the observation. A review is distinct from resolution. Inconsistent or historical evidence can be read without granting new authorization. Browser tests exercise denied, stale, rejected and successful downloads. Product contract tests check the server independently.
- **Inventory.** Two identities may share a route. A destructive lookup of sample counts could leave the second identity without the first one's provenance. Use the same sample lookup for both, preserve existing registered owners, and label sample-only routes separately. The OpenAPI export only includes paths corroborated by selected inventory references.
- **Evaluation.** The seven-rule, 29-request archive has no labels for linked work. Keep it reproducible. Preserve a scope mismatch through projection and reject out-of-profile scoring, including challenge imports. A component owner must review how to account for linked work before claiming combined acceptance. No new metric or quota was introduced.
- **Navigation and evidence.** The route and origin checks for Test Plan raise the current evidence requirement from 60 to 62. The other 60 checks and five PNG bindings remain. Existing files stay intact. A previously valid 60-check record cannot certify this build.
- **Browser tests.** The prior handoff fixture expected a downloadable rejected draft. The integration checks both reviewer journals on screen and requires the current server decision before an actual ticket download. Report JSON, PDF and Markdown tests remain. The supplied checks are unchanged.
- **Unchanged boundaries.** Warden, the existing planner, release-check engine, pacing policy and test target packages are inherited from main. No new address, plan, provider, credential or permission is configured here. Live acceptance, independent review and remote CI remain separate decisions.

## Later commits on main

Main gained `bbe7ee4` and `4e844f4` on 2 January 2027. They add a direct demo mode without sign-in, a judge challenge runner, new console links and a presentation runbook. They changed 20 files, and this branch had also changed 12 of them. Four had conflicts.

| File | Resolution |
|---|---|
| `benchmarks/README.md` | Keep this branch's text on offline replay. Give the judge rehearsal its own heading, because it needs a running lab. |
| `integration/live_lab/README.md` | Keep both new sections. |
| `integration/live_lab/ui_probe.py` | Keep this branch's page title and banner check, and main's addresses. |
| `integration/tests/test_live_lab_evidence_contract.py` | Keep this branch's assertion, which includes main's. |

Testing the combination showed two faults in the new links. Signed-out visitors could not reach the sign-in form, and the static preview build stopped. Both are fixed in a separate commit, which changes no access rule, Warden file or execution limit.

See the [integration report](INTEGRATION_REPORT.md) for observed results and the [owner checklist and rollback plan](docs/finals/RELEASE_REVIEW.md) for the remaining decisions.
