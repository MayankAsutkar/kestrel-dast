# Handoff (actual evidence)

```text
Owner: Tanishka
Branch: feature/product
Base SHA / final SHA: b8685ca20b8fecefcc6ac31a41576a72ddea6fbe / 10db7827e1b624f8104c2955c7cc521b35c16042
Contract: 1.0
Component run/test commands (from components/product/):
  pip install -r requirements-dev.lock && npm ci
  python -m fixtures.controller.fixture_controller   (needs KESTREL_FIXTURE_TOKENS)
  python -m server.app                               (http://127.0.0.1:8105)
  python -m pytest -q ; python -m ruff check . ; python -m ruff format --check .
  npm test ; npm run test:e2e
Actual results (tests, pass/fail/not run):
  pytest 125 passed; ruff check clean; ruff format clean; node UI tests 20 passed;
  Playwright E2E (Edge) 4 passed; fresh-venv reinstall + all checks passed;
  live-process demo (scripts/demo_flow.py) passed; Docker build + container smoke test passed;
  integrated run vs real Controller NOT RUN (pending integration).
Real module behavior demonstrated:
  BFF with strict Contract V1 validation, session/CSRF/Origin/idempotency, 10-page UI,
  JSON/Markdown report + ticket export (sanitized, versioned), offline benchmark scorer
  with N/A denominators and fixture-contamination refusal.
Peer fixtures used (not live):
  fixtures/controller (scenarios valid/empty/delayed/denied/malformed/unavailable/stale_version),
  synthetic benchmark labels. All outputs labelled STANDALONE FIXTURE — NOT LIVE.
Integrated-mode prerequisites and unsupported capabilities:
  KESTREL_MODE=integrated, KESTREL_CONTROLLER_URL=<controller>, HTTPS (secure cookies forced);
  controller must report mode "integrated". Unsupported in V1: inferred OpenAPI,
  RetestResult records, evidence bodies, halt in-flight count, list runs.
Safety/cost/security observations:
  Product makes no model calls and no target/Warden calls; GET side-effect free;
  no credentials in browser storage; untrusted text inert (E2E verified).
Evidence file paths:
  evidence/test-report.md, evidence/security-review.md, evidence/contract-coverage.md,
  evidence/current-blockers.md, evidence/screenshots/, docs/claim-register.md,
  docs/demo-runbook.md, docs/submission-checklist.md, benchmarks/protocol.md,
  benchmarks/results/fixture-evaluation.md
Known blockers and limitations: see evidence/current-blockers.md
Reviewer requested: <team reviewer name>
```
