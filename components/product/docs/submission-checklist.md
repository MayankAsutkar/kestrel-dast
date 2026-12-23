# Submission checklist — product component

Covers this component's share of the team release gates (Master Plan V2 §17.2),
PS traceability, Q&A, cost, limitations and the evidence template. Gate
ratings are pass / partial / fail / pending **for this component only**. Team
release needs every component and the integrated run.

## 1. Release gates (product contribution)

| Gate | Product responsibility | Rating | Evidence |
|---|---|---|---|
| G1 Scope / synthetic only | UI never calls target or Warden; standalone mode loopback-only; fixture labelled everywhere | partial (team gate) | `server/config.py`, `test_config_fails_closed`, banner E2E |
| G2 Independent Warden | Show approvals, halt and audit integrity truthfully; never override Warden | partial (Warden owned elsewhere) | `test_approval_binds_exact_digest`, `describeHalt` tests |
| G3 Dynamic inventory / graph | Render Controller inventory; unknowns preserved; no static rows | partial (needs live discovery) | `test_inventory_unknowns_preserved` |
| G4 Verified findings + negatives | Separate confirmed from candidate / inconclusive / review_required | partial (needs live verification) | findings E2E, report grouping tests |
| G5 Change → ticket → retest | Ticket export; retest requires a new revision | partial (needs live deploy/retest) | `test_retest_requires_new_revision`, `test_ticket_download` |
| G6 Model constrained | Product makes **no model calls**; renders model output as inert text | pass (product scope) | `dom_safety.test.mjs`; no model client in code |
| G7 Cost / bounded loops | Show actual / reserved / uncertain; bounded polling (600 polls, backoff ≤30 s) | partial (ledger owned by Controller) | `nextDelay` tests, cost console |
| G8 Blind benchmark | Harness + scoring + contamination refusal ready | pending (needs evaluator labels + live runs) | `benchmarks/`, `tests/unit/test_benchmarks.py` |
| G9 Product secured, fresh clone | BFF session, CSRF, Origin, CSP, strict DTOs, pinned deps, fresh-venv install executed | partial (no external review) | `evidence/security-review.md`, `evidence/test-report.md` |
| G10 Claims evidenced | Claim register with statuses; fixture vs live labelled | partial (reviewer pending) | `docs/claim-register.md` |

**No-go checks for this component:** no target interaction from the product
(code has no target client); no secrets committed (`.env.example` holds dummy
values; `git diff --cached` is reviewed before commit); no fake metrics (fixture
values labelled; benchmark refuses fixture input with `--require-live`).

## 2. PS / backlog traceability

| ID | Requirement | Where implemented | Test / evidence | Status |
|---|---|---|---|---|
| K01 | Freeze baseline, real vs illustrative | `docs/claim-register.md` §A | — | done |
| K13 | Proof lifecycle, report export, retest | `server/reports.py`, Reports + Retest pages | report / ticket / retest tests | done for fixture; live pending |
| K14 | Live persisted records, no fake KPI, safe rendering | `ui/`, `server/app.py` | contract + UI + E2E suites | done for fixture |
| K15 | Blind evaluation and baseline comparison | `benchmarks/` | `tests/unit/test_benchmarks.py` | harness done; evaluation pending |
| K17 | Measured cost / performance report | Cost console, benchmark cost metrics | cost tests | display done; measured data pending |
| K18 | Research / dependency verification | `evidence/security-review.md` (deps, licenses) | — | partial |
| K19 | Fresh clone, demo rehearsal, submission | `README.md`, `docs/demo-runbook.md` | fresh-venv run in test report | partial (rehearsal pending) |
| R09 | Owner + ticket with fix | Finding ticket Markdown | `test_ticket_download` | done |
| R10 | Retest and close | Retest request, scripted outcome on timeline and in both reports | `test_synthetic_retest_outcome_survives_both_exports_and_scoring` | fixture only (V1 lacks RetestResult) |
| R11 | Active / zombie / shadow inventory | Inventory page | inventory tests | done |
| R12 | Six fields per zombie / shadow endpoint | `inventoryFields()` | `logic.test.mjs` | done |
| R13 | OpenAPI by-product | — | marked unsupported | not_supported (Contract V1) |
| R14 | Human approval / high-severity review | Warden console | approval tests | done |
| M01 | Cost and loop control | Cost console, bounded polling | cost + backoff tests | done (display) |
| M02 | LLM and product security | Sanitizer, safe DOM, CSP, BFF | security tests | done (product scope) |
| M03 | Real implementation and innovation | Real UI / BFF / scorer | all suites | partial (live demo pending) |

## 3. Innovation evidence (product)

| Idea | Why it matters | Evidence |
|---|---|---|
| Fail-closed mode separation (no fixture fallback) | A demo can't silently show fake data as live | `test_integrated_mode_refuses_fixture_controller` |
| Contamination-aware benchmark (`--require-live`) | Fixture numbers can't be reported as results | `test_cli_require_live_refuses_fixture` |
| N/A-with-reason ratios carrying numerator/denominator | No 100 % from 0/0 | `test_ratio_na_never_zero`, `test_empty_labels_give_na` |
| Token-free browser (BFF + HttpOnly session + in-memory CSRF) | Controller token never exposed to page scripts | E2E storage check |
| Contract-faithful fixture double with 7 scenarios | Every failure state is testable before peers exist | `tests/contract/` |

## 4. Cost table (product)

| Item | Value | Source |
|---|---|---|
| Model calls made by the product | 0 (no model client in the code) | code review: `server/`, `ui/` |
| Network calls | Product → configured Controller only (allowlisted routes); browser → product only (CSP `connect-src 'self'`) | `server/app.py`, CSP header test |
| Displayed run cost | Exactly the Controller UsageRecord; fixture values labelled `fixture` | cost console |
| Benchmark cost per TP | `actual_minor / TP`, N/A when TP = 0 | `benchmarks/scoring/metrics.py` |

No ROI or savings figures are claimed.

## 5. Limitations

- All test evidence uses the labelled fixture double (contract tests) or
  synthetic labels. No live-target result is claimed.
- Contract V1 gaps shown as unsupported: inferred OpenAPI, RetestResult
  records, evidence bodies, halt in-flight count, list-runs (run IDs are kept
  per session or entered).
- Sessions are in process memory (single instance; restart signs everyone out).
- No external security review yet.

## 6. Q&A preparation

- **What is actually implemented?** A FastAPI backend-for-frontend with strict
  Contract V1 validation, a 10-page dependency-free UI, JSON/Markdown reports,
  a contract-faithful fixture controller, and an offline benchmark scorer.
  All tested; see `evidence/test-report.md`.
- **Novel vs alternatives?** Most dashboards trust their backend and show
  whatever arrives. This one validates every response, refuses mode
  mismatches, labels data origin on every screen, and its scorer refuses
  fixture-contaminated inputs.
- **Why safe?** No target or Warden access from the product; GET is
  side-effect free; mutations need session + CSRF + Origin + Idempotency-Key
  and the Controller authorizes; untrusted text never becomes HTML; CSP blocks
  inline script.
- **How are costs bounded?** The product makes no model calls. Polling is
  bounded with backoff. Run budgets are enforced by the Controller and only
  displayed here.
- **How adaptable?** Pointing `KESTREL_CONTROLLER_URL` at any Contract V1
  controller is enough; no business-logic changes needed.
- **What is unsupported?** See Limitations. Each unsupported item is shown
  in the UI and reports with its reason.

## 7. Submission evidence template

Copy one block per evidence item into `evidence/` (fill with actual values):

```text
Evidence ID:
Claim ID(s):              (from docs/claim-register.md)
Command(s) run exactly:
Code SHA:
Environment:              (OS, Python, Node, browser, product mode)
Source mode:              actual | recorded | fixture | synthetic
Result:                   pass | fail | not run (with reason)
Artifacts:                (paths, sha256)
Reviewer / date:
Notes / limitations:
```
