# Test report — product component

- Date: 2026-12-06 · Branch `feature/product` · Base SHA `b8685ca20b8fecefcc6ac31a41576a72ddea6fbe`
- Code SHA: `10db7827e1b624f8104c2955c7cc521b35c16042` (all results above were produced from this tree)
- Environment: Windows 11 Home 10.0.26200, Python 3.13.5, Node 22.20.0,
  Microsoft Edge (Playwright channel `msedge`)
- Classification (per task instructions): tests against the fixture peer are
  **contract tests**; tests of product logic are **component tests**. No test
  touches a live target, Warden or model.

## Results (actual runs)

| Check | Command (from `components/product/`) | Result |
|---|---|---|
| Python contract + unit | `python -m pytest -q` | **126 passed** (V4: added the readiness test) |
| Lint | `python -m ruff check .` | **All checks passed** |
| Format | `python -m ruff format --check .` | **all files formatted** |
| UI unit + DOM safety | `npm test` | **20 passed, 0 failed** |
| E2E (real browser) | `npm run test:e2e` | **4 passed** (Edge, product on 8306, fixture on 8296) |
| Fresh environment | copy without `.venv`/`node_modules` → new venv → `pip install -r requirements-dev.lock` → pytest, ruff, `npm ci`, `npm test` | **125 passed / lint clean / format clean / 19 passed** (run before the UI restyle added the stage-track test) |
| Live processes (T-T01) | fixture `python -m fixtures.controller.fixture_controller` + product `python -m server.app` + `scripts/demo_flow.py` | **pass**: run `fx-run-0001` completed after explicit approval; 9 ordered fixture events; audit 4 records `valid`/`unknown`; report.json 200 and report.md 200 |
| Controller outage (live processes) | killed fixture process, then `GET /api/meta`, `/v1/health` | **pass**: `reachable:false`, `ready:false`, no data |
| Docker build + container smoke | `docker build -t kestrel-product:local .` (Docker 29.8.2), then run with the fixture started inside the container | **pass**: image built; runs as uid 10001; `GET /` 200 with CSP + nosniff; `/api/meta` 200 `no-store`, fixture reachable/compatible, labelled STANDALONE FIXTURE — NOT LIVE; `KESTREL_MODE=bogus` and integrated without a Controller URL both exit 1 |
| Real Controller, standalone mode (V4) | Controller `integration/core` `51644fa` on 127.0.0.1:8101 + `scripts/real_controller_check.py` + `scripts/real_controller_browser.mjs` | **pass**: 20/20 API checks, 18/18 browser checks (`evidence/real-controller/`) |
| Joint five-service topology (T-T12 remainder) | — | **not run**: needs the team's Compose deployment |

## Acceptance matrix

| ID | Pass condition | Evidence | Result |
|---|---|---|---|
| T-T01 | Product + fixture launch with documented commands | live-process run above; fresh environment run | pass |
| T-T02 | GET never triggers work; start needs authenticated action | `test_get_requests_are_side_effect_free`, `test_start_requires_explicit_authenticated_post`, `test_mutation_requires_csrf_and_idempotency`, `test_cross_origin_post_refused`, E2E "reading pages never starts work" | pass (fixture) |
| T-T03 | Truthful pending / denied / unavailable / halted / empty | `test_scenario_denied`, `_unavailable_shows_no_data`, `_malformed_rejected`, `_stale_version_rejected`, `_empty_is_truthful`, `_delayed_times_out_truthfully`, `test_out_of_order_events_rejected`, E2E outage | pass (fixture) |
| T-T04 | Inventory / graph from responses; unknown not invented | `test_inventory_unknowns_preserved`, `inventoryFields`/`edgeEvidence` UI tests | pass (fixture) |
| T-T05 | Sanitized evidence, correct status, no fabricated severity | report / markdown / ticket tests, `test_finding_display_responses_are_redacted`, E2E findings | pass (fixture) |
| T-T06 | Actual cost fields; approval without bypass | `test_usage_fields_passed_with_measurement_source`, `test_approval_binds_exact_digest`, `test_viewer_cannot_approve` | pass (fixture) |
| T-T07 | Halt requested vs confirmed; safe retest | `test_halt_before_execution_confirmed`, `test_halt_during_execution_uncertain`, `test_retest_requires_new_revision`, `describeHalt` tests | pass (fixture) |
| T-T08 | Untrusted text safe; no credential exposure | `dom_safety.test.mjs`, `test_untrusted_text_returned_as_data_not_markup`, `test_login_cookie_flags_and_token_never_returned`, `test_upstream_401_destroys_session`, E2E storage + inert-text checks | pass |
| T-T09 | Integrated failure never shows fixture as live | `test_integrated_mode_refuses_fixture_controller`, `test_config_fails_closed` | pass |
| T-T10 | Benchmark counts, undefined denominators, duplicates | `tests/unit/test_benchmarks.py` (27 tests incl. denied scan, missing timestamps, partial coverage, contamination) | pass (synthetic) |
| T-T11 | Claim register / demo explicit about fixture vs actual | `docs/claim-register.md`, `docs/demo-runbook.md` | done (reviewer pending) |
| T-T12 | Same UI with real Controller; actual benchmark evidence | `evidence/real-controller/` (real Controller, standalone peers) | **partial**: UI verified against the real Controller code; joint topology and benchmark pending |

## Artifacts

- `evidence/screenshots/fixture-overview.png`, `fixture-findings.png`,
  `fixture-warden.png`: produced by the E2E run, **fixture mode** (banner
  visible).
- `benchmarks/synthetic_inputs/fixture_report.json`: report exported by the
  real product pipeline from the fixture.
- `benchmarks/results/fixture-evaluation.{json,md}`: **fixture evaluation**
  with synthetic labels (pipeline check, not an accuracy result).

## UI restyle (re-verified)

The UI was restyled as a dark operations console: hazard-striped fixture
banner, grouped navigation, a controller status pill, and a run summary with a
stage track. The stage track lists only stages the controller reported in run
events. Contract V1 has no stage list, so it never shows upcoming stages, and
earlier stages are labelled "reported", not "succeeded" (`stageTrail` unit
test). After the restyle: `npm test` 20 passed, `pytest` 125 passed, ruff
clean, E2E 4 passed. Screenshots in `evidence/screenshots/` were regenerated
by that E2E run.

## V4 integration (`integration/product`, 2026-12-07)

- Readiness (D06, Prem's request): the product reported ready whenever the
  Controller was reachable and compatible, ignoring its `ready` flag. Fixed in
  `server/app.py`. Verified with a new fixture scenario `not_ready`, and against
  the real Controller with empty identities: Controller `ready:false` now gives
  product `ready:false`, reason `controller_not_ready`
  (`evidence/real-controller/readiness-check.txt`).
- Real Controller compatibility: all projections decode with the product's
  strict DTOs. No mismatch found. Role denials (viewer 403), rejected-token 401
  and unchanged-revision retest 409 were all observed.
- Table headers no longer break mid-word.
- Docker image not rebuilt on this tree (engine not running).

## Bugs found and fixed while testing

- httpx timeouts are not enforced by in-process transports, and are
  per-phase anyway. Added one overall `asyncio.wait_for` deadline per
  upstream call (the delayed scenario now gives 504 `dependency_unavailable`).
- The 2 MB response cap was checked only after buffering the whole body. It
  is now enforced while streaming.
- FastAPI's default 422 response leaked a non-contract body. Added a
  `RequestValidationError` handler (400 `invalid_request` envelope).
- The report included only the first audit page. It now pages through all
  of them (bounded) and marks `truncated`.
- The secret redactor double-redacted `Authorization: Bearer …` and
  double-counted it. Fixed.
- Finding display responses passed synthetic secret strings to the browser.
  They are now redacted at the BFF (report exports still count their own
  redactions).
