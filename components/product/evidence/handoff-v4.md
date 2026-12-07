# Individual handoff, V4: Tanishka, `integration/product`

| Field | Value |
|---|---|
| Owner | Tanishka (Product) |
| Assigned branch | `integration/product` |
| Repository | `https://github.com/MayankAsutkar/kestrel-dast` |
| Baseline full SHA | `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9` (all five component ancestors verified) |
| Tested commit SHA | `b374699edbdb3b7f7971be490dcbe15250e0a76e` (all gates above ran on this tree before commit) |
| Pushed SHA / remote verified | `b374699edbdb3b7f7971be490dcbe15250e0a76e`; `git ls-remote origin refs/heads/integration/product` returned the same SHA |

**Status:** `WORKSTREAM_READY`. Integrated status is `INTEGRATION_PENDING`: the
product was exercised against the real Controller code in its standalone mode
(synthetic peers). It has not yet been run in the joint five-service topology.

## Scope

- Owned paths changed: `components/product/` only. `docs/demo/` is not used.
- V4 work:
  - D06 readiness repair requested by Prem: product readiness now requires the
    Controller's own V1 `ready` flag (`server/app.py`, `controller_status`), and
    the UI banner shows "CONTROLLER NOT READY".
  - Real-Controller verification scripts: `scripts/real_controller_check.py`
    (BFF/API) and `scripts/real_controller_browser.mjs` (browser).
  - Table header layout fix.
  - New fixture scenario `not_ready` with a regression test.
- Original V3 product gates (T-T01 to T-T11) are retained; see `evidence/test-report.md`.
- Still unsupported via Controller V1:
  - inferred OpenAPI;
  - RetestResult records;
  - evidence bodies;
  - halt in-flight count;
  - listing runs.
- No unrelated edits. No other owner's paths were written.

## Interface

- Contract text: V3 `01_CONTRACT_V1.md` (sha256 `1df4c2bcc08c6b95dfa9953a60c10558d7ea01ef1d1beca0ed59e41b351f4892`).
- Prem's executable candidate: `contracts/schemas.json` sha256
  `92c52038147024af8a6ee5b1acd09d9a4412e49e307a79415c2b51e6b7572811` (status `REVIEW_CANDIDATE`, `ratified: false`).
- Controller source tested: `origin/integration/core`
  `51644fade2bd1da7fa0583b57884ed39ae1dfe58`, run locally from an export outside
  the repository. It was not modified.
- Actual producer/consumer results (real Controller, standalone peers): every
  product projection decoded with the product's strict DTOs (`extra=forbid`).
  This covered run, events (14), inventory, findings, finding detail, usage,
  audit with verification, approvals, plus report.json, report.md and the
  ticket. **No projection mismatch found.**
- D06:
  - readiness: repaired and verified;
  - secure cookies: unchanged (forced in integrated mode);
  - browser sessions and reports: verified against the real Controller.
- D01–D05 and D07 are not owned by Product. The Product never calls Warden or
  a target.
- Observations for Prem (not mismatches):
  1. In standalone mode the Controller completed runs without creating an
     approval, so the approval-decision path is exercised only against the
     product's fixture double, not the real Controller.
  2. Standalone audit returns 0 records with integrity `unknown`. The UI shows
     `Integrity: unknown`, never `valid`.
  3. A retest on an unchanged revision returns 409 `conflict`. After an
     authenticated deploy event (sent directly to the Controller as CI setup,
     not by the product) the retest is accepted.

## Evidence table

| Gate | Status | Exact command / exit code | Evidence path | Tested SHA/config | Fixture or actual | Reviewer |
|---|---|---|---|---|---|---|
| V3 T-T01..T-T11 (component) | PASS | `python -m pytest -q` → 126 passed, exit 0 | `evidence/test-report.md` | working tree | fixture double | pending |
| Lint / format | PASS | `ruff check .`, `ruff format --check .` → exit 0 | — | working tree | n/a | pending |
| UI unit + DOM safety | PASS | `npm test` → 20 passed | — | working tree | n/a | pending |
| E2E (Edge) | PASS | `npm run test:e2e` → 4 passed | `evidence/screenshots/fixture-*.png` | working tree | fixture double | pending |
| U02 readiness (D06) | PASS | pytest `test_controller_not_ready_propagates_to_product_readiness`; manual run vs real Controller | `evidence/real-controller/readiness-check.txt` | Controller `51644fa` | actual Controller code, standalone peers | pending |
| U02 API compatibility, roles, unavailable | PASS | `python scripts/real_controller_check.py` → 20/20 PASS, exit 0 | `evidence/real-controller/bff-check.txt` | Controller `51644fa` | actual Controller code, standalone peers | pending |
| U03 real browser flow, roles, storage | PASS | `node scripts/real_controller_browser.mjs` → 18/18 PASS, exit 0 | `evidence/real-controller/browser-check.txt`, `evidence/screenshots/real-controller-standalone-*.png` | Controller `51644fa` | actual Controller code, standalone peers | pending |
| U03 approval decision vs real Controller | NOT_RUN | standalone Controller created no approval | — | — | — | — |
| U01 Docker image (this SHA) | NOT_RUN | Docker engine not running | earlier build passed on `c58092a` (`evidence/test-report.md`) | — | — | — |
| Joint integrated browser demo (Compose, TLS ingress) | NOT_RUN | needs the five-service topology | — | — | — | — |
| G8 blind benchmark | BLOCKED | needs evaluator-held labels and live runs | `benchmarks/` (harness and synthetic only) | — | synthetic | — |

## Runtime and quality

- Setup (from `components/product/`):
  - `pip install -r requirements-dev.lock`
  - `npm ci`
- Real-Controller run: start the Controller per its README on 127.0.0.1:8101
  with test-only tokens. Then run, with the same test-only tokens:

  ```
  KESTREL_MODE=standalone KESTREL_CONTROLLER_URL=http://127.0.0.1:8101 python -m server.app
  KESTREL_OPERATOR_TOKEN=… KESTREL_VIEWER_TOKEN=… python scripts/real_controller_check.py
  KESTREL_OPERATOR_TOKEN=… KESTREL_VIEWER_TOKEN=… node scripts/real_controller_browser.mjs <dir>
  ```

- Known behaviour:
  - Sign-in creates a session without validating the token. The first
    Controller call with a rejected token returns 401 and destroys the session.
  - Sessions are in memory.
- No credentials in evidence. Screenshots show synthetic data only, and tokens
  are entered into a password field.

## Measured value

No accuracy, cost or speed claims are made. The real Controller ran in
rule-only mode with `actual_minor` 0 (USD). The product displays this as the
Controller-reported ledger value, not a provider invoice. Benchmark results in
`benchmarks/results/` are a fixture pipeline check, not an accuracy result.

## Joint remaining work

- Prem: run the product inside the five-service Compose topology (integrated
  mode, TLS ingress) and repeat the two real-Controller scripts there. Provide a
  run that reaches `awaiting_approval`, to exercise approval decisions end to end.
- Yasharth / independent evaluator: measured benchmark output for the benchmark
  view (G8).
- Ojayit: confirm the Warden audit/verification projection the UI should show
  in integrated mode.
- Reviewer: sign-off on the claim register (`docs/claim-register.md`).

## Git

- Commit `b374699edbdb3b7f7971be490dcbe15250e0a76e` on `integration/product`; local and remote SHAs match.
  This SHA-recording edit is a docs-only follow-up commit.
- Path scope: `components/product/` only.
- Not merged into main.
# Final integration candidate addendum

Reports and the browser findings view now reject repeated or still-open
pagination cursors at the ten-page bound. Reports mark incomplete findings
unavailable rather than showing partial totals. Final-branch checks: 127
Product Python, 21 Node UI and four fixture browser tests passed. Combined
post-change TLS browser and D06 owner acceptance remain pending.

