# Claim register — product component (Tanishka, `feature/product`)

Status vocabulary (Master Plan V2 §25.2): `proposed`, `in_progress`,
`implemented_unverified`, `verified`, `blocked`, `not_supported`.
A claim becomes `verified` only after a named reviewer checks it against
observable output. No product claim is `verified` yet: tests pass, reviewer
pending.

- Baseline SHA: `b8685ca20b8fecefcc6ac31a41576a72ddea6fbe` (`working prototype`)
- Product code SHA: `10db7827e1b624f8104c2955c7cc521b35c16042` on `feature/product`.
- Environment: Windows 11, Python 3.13.5, Node 22.20.0, Microsoft Edge (E2E).

## A. Audit of the existing prototype (root files, unchanged)

Source: root `README.md`, `app.py`, `*.html`, `common.js`, `charts.js`,
`audit.jsonl`, `findings.md` at the baseline SHA. Reviewed read-only.

| ID | Prototype claim / behaviour | Evidence (file:line at baseline) | Classification | Carried into product? |
|---|---|---|---|---|
| P-01 | S1 cross-agency IDOR found with real HTTP traffic | `app.py` scan flow, `findings.md` F-0001 | Real (single hardcoded scenario against own target) | No. Findings now come only from Controller V1 |
| P-02 | S4 fare tampering found with real HTTP traffic | `app.py` scan flow, `findings.md` F-0002 | Real (single hardcoded scenario) | No |
| P-03 | Discovery / inventory (zombie, shadow rows) | `app.py:17` ("illustrative scaffolding"), `app.py:173` `INVENTORY = [...]` constant | **Illustrative**: static list | No. Inventory is read from `/v1/runs/{id}/inventory`; unknowns stay unknown |
| P-04 | Per-agent narration and timings in Live Scan | `app.py:17`, `scan.html:48` `sleep()` paced feed | **Illustrative**: animated replay, not live events | No. Live scan polls persisted RunEvents only |
| P-05 | "Audit chain verified" KPI | `app.py` `metrics["chain"] = "verified"` (constant) | **Fabricated constant**: never computed | No. UI shows Warden's integrity and completeness verbatim, including `unknown` and `invalid` |
| P-06 | Hash-chained audit is recomputable | `app.py:149-150` stores `hash[:12]`, chains the full hash | **Not verifiable from file**: stored hashes are truncated | No. Fixture double stores full sha256 and the test recomputes the chain independently |
| P-07 | Reading the dashboard is safe | `app.py:417-421` `GET /api/state` runs a full scan when cache is empty | **Violation**: a GET triggers live traffic | No. GET is side-effect free (contract test + E2E counter check) |
| P-08 | Severity shown as "CRITICAL 8.3" | `findings.md` header 8.3 (KBIS) vs `CVSS: 8.1` | **Inconsistent**: two scores, one label | No. Severity shown exactly as Verification reports; `unknown` means not assessed |
| P-09 | Server data rendered in pages | `findings.html:51`, `inventory.html:65`, `graph.html:85`, `common.js:23` use `innerHTML` with server strings | **XSS risk** | No. No `innerHTML` anywhere; enforced by a static test |
| P-10 | Scan trigger | `app.py:410` `POST /api/run-scan`, no authentication | Unauthenticated mutation | No. Every mutation needs session + CSRF + Idempotency-Key, and the Controller authorizes |
| P-11 | Audit timestamps | `audit.jsonl` `"ts": "19:38:52"` | No date or timezone | No. UTC ISO-8601 timestamps validated |
| P-12 | Replay command shown in finding drawer | README "replay command" | Unsafe replay instructions | No. No replay commands; retest is a policy-checked Controller request |

## B. Product claims

Test IDs refer to the acceptance matrix (T-T01 … T-T12). Evidence is in
`evidence/test-report.md`.

| ID | PS / backlog | Claim | Evidence (test or artifact) | Source mode | Status |
|---|---|---|---|---|---|
| C-01 | K01 | Prototype real vs illustrative features recorded | Section A above | recorded | implemented_unverified |
| C-02 | K14 | No fabricated KPI: missing data shows `unknown` / `unavailable`, never 0 | `tests/ui/logic.test.mjs`, `tests/contract/test_product_api.py::test_scenario_empty_is_truthful` | fixture | implemented_unverified |
| C-03 | K14, M02 | Untrusted text rendered as text; no HTML sinks | `tests/ui/dom_safety.test.mjs`, E2E "untrusted text inert" (0 `<img>` in DOM) | fixture | implemented_unverified |
| C-04 | M02 | Controller token never reaches browser storage or responses | `test_login_cookie_flags_and_token_never_returned`, E2E storage check | fixture | implemented_unverified |
| C-05 | K14 | GET never starts work | `test_get_requests_are_side_effect_free`, E2E "reading pages never starts work" | fixture | implemented_unverified |
| C-06 | K14 | Integrated mode never shows fixture data as live | `test_integrated_mode_refuses_fixture_controller`, `test_config_fails_closed` | fixture | implemented_unverified |
| C-07 | K14 | Malformed / stale-version / unavailable / denied upstream → explicit error, no data | `test_scenario_*` contract tests, E2E outage test | fixture | implemented_unverified |
| C-08 | R11, R12 | Inventory shows four classes and the six PS fields with explicit unknowns | `tests/ui/logic.test.mjs` inventoryFields, `test_inventory_unknowns_preserved` | fixture | implemented_unverified |
| C-09 | R13 | Inferred OpenAPI export | Controller V1 exposes no route; UI and report mark it `unsupported` | — | not_supported (contract) |
| C-10 | K13, R09 | JSON/Markdown report + finding ticket, versioned schema, sanitized, grouped by status | `test_report_json_sections_and_redaction`, `test_markdown_report_escapes_untrusted`, `test_ticket_download` | fixture | implemented_unverified |
| C-11 | R10 | A separate deployment advances the revision. The fixture exports a scripted, finding-level outcome. | `test_retest_requires_new_revision`, `test_synthetic_retest_outcome_survives_both_exports_and_scoring` | fixture only | implemented_unverified |
| C-12 | R14 | Approval binds exact plan digest; reviewer from auth; no double decision | `test_approval_binds_exact_digest`, `test_viewer_cannot_approve` | fixture | implemented_unverified |
| C-13 | M01, K17 | Cost shows actual / reserved / uncertain + measurement source; never relabels fixture as spend | `test_usage_fields_passed_with_measurement_source`, `formatMinor` tests | fixture | implemented_unverified |
| C-14 | R14 | Halt distinguishes requested / confirmed / uncertain; in-flight count shown as unknown when not exposed | `describeHalt` tests, `test_halt_during_execution_uncertain` | fixture | implemented_unverified |
| C-15 | K15 | Benchmark scoring with explicit TP/FP/FN/TN, N/A denominators, duplicates, contamination refusal | `tests/unit/test_benchmarks.py` (incl. denied scan, missing timestamps, partial coverage) | synthetic | implemented_unverified |
| C-16 | K15 | Blind labels kept out of the repo | `.gitignore`, `test_cli_refuses_private_labels_inside_repo` | — | implemented_unverified |
| C-17 | K19 | Fresh-clone install and run commands documented and executed | `README.md`, `evidence/test-report.md` (fresh venv run) | fixture | implemented_unverified |
| C-18 | K15, M03 | Benchmark results from a real application | Needs integrated Controller + evaluator labels | — | blocked (peers) |
| C-19 | T-T12 | Same UI works against the real Controller | Real Controller code (`integration/core` `51644fa`) in its standalone mode: `evidence/real-controller/bff-check.txt` (20/20), `browser-check.txt` (18/18). Joint five-service topology not yet run | actual Controller, synthetic peers | implemented_unverified (integrated topology pending) |
| C-20 | K19 | Docker image builds and runs | `docker build` + container smoke test (non-root, headers, fixture-labelled meta, fail-closed config), `evidence/test-report.md` | fixture | implemented_unverified |
| C-22 | D06 | Product readiness follows the Controller's own `ready` flag; not-ready and unavailable are never shown as ready | `test_controller_not_ready_propagates_to_product_readiness`; `evidence/real-controller/readiness-check.txt` | fixture + actual Controller | implemented_unverified |
| C-23 | U02 | Viewer role cannot start, halt, retest or register through the product; a rejected token cannot read | `evidence/real-controller/bff-check.txt`, `browser-check.txt` | actual Controller, synthetic peers | implemented_unverified |
| C-21 | K18 | Dependencies pinned and licenses recorded | `requirements.lock`, `package-lock.json`, `evidence/security-review.md` | — | implemented_unverified |

Reviewer: _pending_ (requested in `evidence/handoff.md`).
