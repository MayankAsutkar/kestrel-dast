# Kestrel finals change log

The entries below describe the original finals branch. The [integration report](INTEGRATION_REPORT.md) and [merge audit](MERGE_AUDIT.md) supersede the branch-specific review policy, navigation counts, eligibility and validation totals.

All paths below are relative to the local branch rooted at `a05c891`. Each section identifies the implementation, why it changed and how to verify it. See [test counts and reproduction](FINALS_READINESS.md) and the [issue register](FINALS_CHECKLIST.md).

## Evidence hardening and component review

These changes followed the integration. The [final release report](FINAL_RELEASE_REPORT.md) explains each numbered issue.

| Files | Purpose | Verification |
|---|---|---|
| `components/product/ui/js/{logic,lab_report,lab_pages}.js` | Withhold acceptance and resolutions when a run and its evidence disagree, and keep every recorded violation visible. Export the name of every lab check. Issues 1 to 3 and 7. | `tests/ui/{lab_state,lab_handoff}.test.mjs`, `tests/finals_browser.cjs` |
| `components/product/ui/js/{lab_pages,lab_handoff}.js`, `components/product/ui/css/app.css` | Keep stop requests and their answers, open tickets, typed notes, loaded history and the keyboard position while the page refreshes. Hide buttons that are marked hidden. Issues 4, 6 and 15. | `tests/finals_browser.cjs`, `tests/ui/handoff_browser.cjs` |
| `components/product/server/{app,controller_client}.py`, `components/product/ui/js/{pages,landing}.js` | Load the TLS certificates once, explain a refused stop, serve all console files without caching, refuse deeply nested JSON, limit polling after an event gap, and correct two warnings and one search highlight. Issues 5, 8 to 11, 14 and 16. | Product contract, unit and standalone browser tests |
| `components/discovery/discovery/api.py` | Refuse deeply nested JSON as invalid input. Issue 10. | `tests/test_service_auth.py` |
| `integration/live_lab/{run_review,verification}.py` | Round percentages as the dashboard does. Require the evidence format and policy revision for additional checks. Issues 12 and 13. | `integration/tests/{test_finals_controller,test_live_lab_linked_evidence}.py` |

## Later commits on main

The [merge audit](MERGE_AUDIT.md#later-commits-on-main) explains how `bbe7ee4` and `4e844f4` were combined with this branch.

| Files | Purpose | Verification |
|---|---|---|
| `components/product/ui/js/app.js` | Show the sign-in form when a signed-out visitor opens the console from the public page. Issue 17. | `tests/e2e/mission_control.spec.mjs` |
| `deployment/build_static_preview.mjs` | Rewrite the new console links for the static preview. Issue 18. | `deployment/static_preview.spec.mjs` |

## Run decisions, safety and provenance

| Files | Purpose | Verification |
|---|---|---|
| `integration/live_lab/controller.py`, `run_review.py` | Separate lifecycle, seven-rule outcome, observations, audit, evidence and sign-off. Bind receipt IDs, plans, target, status, policy, ordering and audit counts. Withhold ambiguous records. Check explicit readiness contracts concurrently. Persist requested and acknowledged stop state, uncertain restarts and redacted failure reasons. | `integration/tests/test_finals_controller.py`, existing admission, failure and catalogue tests |
| `integration/live_lab/finding_history.py`, Controller persistence | Use one database transaction for accepted cases, events and terminal snapshot. Roll back interrupted writes, preserve opening evidence and keep rejected retests in a separate review history. Migrate old records conservatively. Page through occurrences by cursor. Close SQLite handles. | Restart, rollback, cross-run reuse, concurrent stop and recurrence cases in the Controller suite |
| `integration/live_lab/cli.py`, `docker_cli.py` | Display aggregate decisions, check service-specific health and expose existing allowance. Attach available build ID, SHA, dirty flag and image digest to Docker lab records. | Mocked CLI health and record tests. No container startup in this review |
| `components/product/server/app.py`, `tests/contract/test_lab_history.py` | Guard role, stop and paged history routes. Forward only authenticated lab requests, handle malformed responses, check IDs and avoid stale UI assets. | In-process Product tests with fake upstream, rejected credentials, cross-origin and malformed response cases |

## Product and reporting

Paths in this section use `components/product/` except where otherwise indicated.

| Files | Purpose | Verification |
|---|---|---|
| `ui/js/logic.js`, `lab_pages.js`, `pages.js` | One dashboard decision for all seven rules and all run pages. Remove the stale duplicate lab renderer. Preserve incomplete findings, show separate evidence state, business amounts, controls and lifecycle. Load older run IDs directly and keep unrelated historical selections out of revision comparisons. | `tests/ui/finals.test.mjs`, existing `lab_state.test.mjs`, supplied browser audit |
| `ui/js/app.js`, `api.js`, `dom.js`, `ui/css/app.css`, `ui/index.html` | Show laboratory origin and degraded health, expose Lab and Challenge, reuse run data, limit hidden polling, include response bodies in timeouts, support keyboard navigation and wrap long records. | Browser layout, focus, sidebar, emergency halt, empty and error tests |
| `ui/js/lab_handoff.js`, `lab_report.js`, `lab_pdf.js`, `ui/css/handoff.css` | Produce allowlisted PDF, Markdown and JSON reports, business and control evidence, decision, severity and prior loaded run. Make local drafts and reviewer actions visible. | `tests/ui/lab_handoff.test.mjs`, `tests/ui/handoff_browser.cjs`, PDF structure and pagination inspection |
| `server/lab_tickets.py`, `server/app.py`, `integration/live_lab/handoff.py` at repo root | Store a single draft per case and immutable critical decisions bound to the observation. Verify current accepted evidence before a decision. Restrict updates to the operator. | `tests/contract/test_lab_tickets.py`, `integration/tests/test_lab_tickets.py` at repo root, desktop approval and mobile rejection |
| `ui/js/lab_inventory.js`, `ui/data/inventory-review.json`, inventory and graph views in `lab_pages.js` | Group methods and templates, distinguish inference from traffic, show recorded review alternatives and allow local JSON inspection. Rebuild downloadable OpenAPI from matching inferred operations and evidence. | Fixture regeneration test, local file import, keyboard graph, search and export checks |
| `ui/js/challenge_page.js`, `server/challenge_public.py`, `ui/data/evaluation-summary.json` | Distinguish pending and developer-run scores, remove unsupported independence language, expose sample and completion information while withholding private labels. The archived numerical results retain their original attribution. | Product challenge contract and UI tests, summary recalc tests |

## Inventory, evaluation and acceptance

| Files | Purpose | Verification |
|---|---|---|
| `components/discovery/discovery/inventory.py`, `integration/live_lab/discovery.py`, `integration/tests/test_finals_inventory.py` | Restrict the traffic calculation to the review cutoff. Preserve unknown usage, ownership and version facts. Record classification basis and confidence. | Future and metadata rows, incomplete windows, shadow inference, regenerated synthetic comparison |
| `components/discovery/{capture_demo,demo,fixture_requests}.py`, `discovery/{api,catalog,contracts,normalize}.py`, `tests/{test_capture,test_discovery}.py` under that component | Apply only the pinned formatter's flagged edits so Discovery can enforce the same formatting gate. | Compared parsed Python syntax trees before and after formatting. Discovery unit and integration suites |
| `benchmarks/{evaluation_v5,live_v5_eval,challenge_v5,challenge_run_v5}.py`, `tests/{test_evaluation_v5,test_challenge_v5}.py` under benchmarks | Isolate trials and measurements, freeze records by evaluation ID, check exact run and build provenance, per-category outcomes, coverage, denominators and latency boundaries. Correct the flagged benchmark formatting. | Synthetic repeat, overlap, corruption, absent decisions, duplicate and large-history scenarios |
| `integration/live_lab/{acceptance,evidence_summary,ui_probe}.py`, `integration/tests/{test_acceptance_finals,test_live_lab_evidence_summary}.py` | Check full and demo prerequisites, bind A20 to its own evidence, make missing requirements fail the command and preserve unassessed results. Align probe with the actual dashboard. | Offline A01–A25 checker, evidence contract and summary tests. The authenticated Docker browser probe was not run |
| `integration/live_lab/demo_record.py` | Correct the local gate's original formatting failure. | Locked Ruff formatting check |

## Validation infrastructure and documentation

* `.github/workflows/core-integration.yml`, `components/product/package.json`, `Kestrel_UI_Check.cjs` and `components/product/tests/finals_browser.cjs` add CI coverage using the locked browser dependency, intercepted responses and the unchanged supplied test. The remote jobs passed, as the [final release report](FINAL_RELEASE_REPORT.md) records.
* `integration/check.py` and `integration/tests/test_check_manifest.py` cover the new CommonJS regression sources in the provenance manifest. `integration/tests/conftest.py` gives the root benchmark package precedence over Product's namesake.
* `components/product/playwright.config.mjs` accepts an explicit Python executable. The four `components/product/tests/e2e/{landing,mission_control,redesign,refinement}.spec.mjs` files put new fixture evidence in ignored test output. No archived screenshot or evidence report was replaced.
* `README.md`, `integration/live_lab/README.md` and `benchmarks/README.md` separate historical results, quick demonstration and independent acceptance. `docs/finals/ACCEPTANCE.md` lists all 25 prerequisites and replay boundaries.
* `FINALS_CHECKLIST.md`, `FINALS_READINESS.md`, `PS_COMPLIANCE.md`, `DEMO_GUIDE.md`, `JUDGE_QA.md` and this log cover issue status, measured results, the participant requirements, the five-minute presentation, 41 questions and the change inventory.

No active test plans, Warden budgets, external destinations, integrated execution authorization, production credentials or hosted services were added or changed.
