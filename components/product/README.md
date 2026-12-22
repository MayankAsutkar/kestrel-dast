# Kestrel product: Mission Control, reports, benchmark harness

Owner: Tanishka · Branch: `feature/product` · Port: `8105` · Contract: **V1.0**

This component is the operator-facing product. It covers:
- a backend-for-frontend (BFF);
- a 10-page Mission Control UI;
- JSON/Markdown report and ticket export;
- a labelled local controller double for standalone work;
- an offline benchmark scorer.

## Obsidian & Lime UI

The public product website is served at `/landing.html`; the authenticated
Mission Control remains at `/` so existing operator links and contract tests
keep working. The public site uses labelled synthetic diagrams and a locally
hosted WebGL kestrel model. Its SVG fallback remains visible when WebGL is
unavailable, on mobile, or when reduced motion is requested.

The console keeps all operational reads and mutations on the existing
authenticated Product API. Its command palette (Ctrl/Cmd+K) searches supported
pages and run IDs from the current server-side session. Inventory and finding
filters operate on already authorized Controller responses.

The fonts in `ui/fonts/` and the bundled Three.js scene in
`ui/js/three-bird.bundle.js` are served locally under the existing
self-only CSP. License texts are included next to the assets. Run
`npm run build:visuals` after changing the 3D source. The desktop hero and
Warden and lifecycle scenes load when visible and stop rendering while
offscreen. Warden demo states are illustrative and cannot trigger an operation.
The public knowledge graph can switch between a keyboard-accessible 2D view
and a synthetic 3D view; the authenticated graph uses real inventory records.

It **displays and requests**. The Controller (and Warden behind it) decides
verdicts, scope, approvals, budgets and halts. The product never calls a
target or Warden directly.

```mermaid
flowchart LR
  B[Browser UI<br/>ui/ — vanilla ES modules<br/>no innerHTML, CSP self] -- same-origin JSON<br/>HttpOnly session + CSRF --> P[Product BFF :8105<br/>server/app.py<br/>strict V1 DTOs, allowlisted routes]
  P -- Bearer token held server-side<br/>Validated HTTP responses --> C{Controller}
  C -.standalone.-> F[Fixture controller :8195<br/>fixtures/controller<br/>STANDALONE FIXTURE — NOT LIVE]
  C -.integrated.-> R[Real Controller<br/>→ Warden / Discovery / Verification]
  P -- report.json --> S[benchmarks/ scorer<br/>offline, labels + exports]
```

## Modes (no fallback between them)

| Mode | Controller URL | What happens |
|---|---|---|
| `standalone` (default) | loopback only (default `http://127.0.0.1:8195`) | Talks to the fixture double. Every screen and report is labelled **STANDALONE FIXTURE — NOT LIVE**. |
| `integrated` | `KESTREL_CONTROLLER_URL` required; secure cookies forced | The upstream must report `mode: "integrated"`, otherwise all data is refused (`controller_mode_mismatch`). An unreachable controller means "unavailable", and fixture data is never substituted. |

## Fresh-clone install, run, test

For a Windows walkthrough with separate operator and deployer roles, see
[Rehearse the synthetic demo](docs/synthetic-demo.md).

Prerequisites: Python ≥ 3.11 (tested 3.13.5), Node ≥ 20 (tested 22.20.0) for
UI tests, and Microsoft Edge for E2E (or set `KESTREL_E2E_CHANNEL=chrome`).

```sh
cd components/product
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.lock
npm ci                        # dev-only: Playwright for E2E (no browser download needed with Edge)
```

Run (two terminals):

```sh
# 1) fixture controller (synthetic data). Tokens are required; there are no defaults.
export KESTREL_FIXTURE_TOKENS='{"my-local-token":{"identity_ref":"fx-operator-1","roles":["operator","viewer","reviewer"]}}'
python -m fixtures.controller.fixture_controller          # 127.0.0.1:8195

# 2) product
python -m server.app                                      # http://127.0.0.1:8105
```

Open http://127.0.0.1:8105 and sign in with `my-local-token`. The token goes
to the product server once and stays in its memory only.

Executable standalone example (with both servers running):

```sh
KESTREL_DEMO_TOKEN=my-local-token python scripts/demo_flow.py --out-dir /tmp/kestrel-demo
```

The script requires a ready standalone fixture. It registers `lab-1` at `r1`,
starts a run and approves the exact plan digest. Use `--reuse-target` if the
target is already registered at that revision. The script exits nonzero on
timeout, a failed or unfinished run, or a mismatched download. It checks
both exports against the completed run at `REPORT` before saving either.

Checks:

```sh
python -m pytest -q             # contract + unit tests
python -m ruff check .
python -m ruff format --check .
npm test                        # UI logic + DOM-safety tests (node --test)
npm run test:e2e                # Playwright in Edge; starts its own servers on 8296/8306
```

Against a real Controller (synthetic data only; product already running and
pointed at it; tokens are the Controller's test-only identities):

```sh
KESTREL_OPERATOR_TOKEN=... KESTREL_VIEWER_TOKEN=... python scripts/real_controller_check.py
KESTREL_OPERATOR_TOKEN=... KESTREL_VIEWER_TOKEN=... node scripts/real_controller_browser.mjs test-results/real-controller
```

Both exit non-zero on any failed check. Results from 2026-12-07 are in
`evidence/real-controller/`.

Benchmark (offline):

```sh
python -m benchmarks.runner.cli score \
  --report kestrel=benchmarks/synthetic_inputs/fixture_report.json \
  --labels benchmarks/synthetic_inputs/labels.synthetic.json
# add --require-live to refuse fixture-derived reports (exit 3)
```

Docker (integrated deployments):

```sh
docker build -t kestrel-product .
docker run -p 8105:8105 -e KESTREL_MODE=integrated \
  -e KESTREL_CONTROLLER_URL=https://controller.example -e KESTREL_COOKIE_SECURE=1 kestrel-product
```

## Configuration

See `.env.example` (dummy values only). Key variables:

- `KESTREL_MODE`, `KESTREL_CONTROLLER_URL`, `KESTREL_PORT`
- `KESTREL_BIND_HOST`; a non-loopback value needs `KESTREL_ALLOW_NON_LOOPBACK_BIND=1`
- `KESTREL_UPSTREAM_TIMEOUT_MS`, `KESTREL_SESSION_TTL_S`, `KESTREL_SESSION_IDLE_TTL_S`, `KESTREL_MAX_SESSIONS`
- `KESTREL_REVISION`

Invalid or unsafe config refuses to start (`ConfigError`).

Fixture double: set `KESTREL_FIXTURE_TOKENS` (JSON mapping token to
`{identity_ref, roles}`). `KESTREL_FIXTURE_SCENARIO` takes one of `valid`,
`empty`, `delayed`, `denied`, `malformed`, `unavailable` or `stale_version`.
Also `KESTREL_FIXTURE_STEP_SECONDS` and `KESTREL_FIXTURE_PORT`.

The synthetic booking example takes `KESTREL_FIXTURE_RETEST_OUTCOME` from
the fixture process at startup. It accepts `fixed` (default), `still_present`
or `inconclusive`. Other fixture findings always retest as inconclusive.

## API shapes

Browser → product (all JSON, Contract V1 envelopes
`{schema_version, request_id, data | error}`):

| Method | Path | Notes |
|---|---|---|
| GET | `/v1/health`, `/v1/capabilities`, `/api/meta` | product health, data origin, controller status, unsupported list |
| POST/GET/DELETE | `/api/session` | sign in with a controller token → HttpOnly cookie + CSRF value |
| GET | `/api/v1/runs/{id}`, `/events?after_seq`, `/inventory`, `/findings?cursor`, `/usage`, `/audit?cursor`, `/approvals?cursor` | validated proxies |
| GET | `/api/v1/findings/{id}` | finding (display copy redacted) |
| POST | `/api/v1/targets`, `/runs`, `/runs/{id}/halt`, `/findings/{id}/retest`, `/approvals/{id}/decision` | need session + `X-Kestrel-CSRF` + `Idempotency-Key` + same Origin |
| GET | `/api/v1/runs/{id}/report.json`, `/report.md`, `/api/v1/findings/{id}/ticket.md` | `kestrel.product.report` v1.0 |

Deploy events are intentionally not exposed. They come from authenticated CI.

Reports require an existing, readable run. A missing run returns HTTP 404.
Secondary sections may be unavailable. Only a Controller identifying itself
as `standalone_fixture` in standalone mode supplies the read-only extension
`GET /v1/fixture/runs/{id}/retest`. The report includes this result in
`retest_results.data.items` and the Markdown retest section. The finding ID,
target, previous and tested revisions, synthetic source and evidence references
stay separate from new findings. A pending or halted retest has no verdict.

## Supported vs unsupported

Supported:
- the 10 pages: Overview, Onboarding, Live scan, Application graph, API
  inventory, Findings, Retest, Warden console, Cost console, Reports;
- the seven fixture scenarios;
- report and ticket export;
- benchmark scoring.

Unsupported through Contract V1, shown as such in the UI and reports:
- inferred OpenAPI export;
- finding-level RetestResult records outside the scripted fixture extension;
- evidence bodies;
- halt in-flight count;
- a list-runs endpoint (run IDs are kept per session or entered).

## Security notes and limitations

- The controller token is held in server memory per session. The browser gets
  an HttpOnly, SameSite=Strict cookie. The CSRF value lives in JS memory only.
  Nothing is written to persistent browser storage.
- CSP `default-src 'none'; script-src 'self'`, `frame-ancestors 'none'`,
  `no-store` on API responses, a 64 KB body limit, Origin checks on mutations,
  and path, query and body schemas validated before forwarding.
- Upstream responses are validated strictly: unknown fields, duplicate keys,
  NaN, >2 MB bodies, redirects and wrong versions are all rejected, and no
  data is shown.
- Sessions are in-memory (single instance).
- All evidence so far is fixture or synthetic. The real-Controller checks used the
  Controller's own standalone mode with synthetic peers, not a live assessment. See `docs/claim-register.md`
  and `evidence/test-report.md`.

## Layout

```
server/      BFF (config, client, sessions, schemas, reports, app)
ui/          static UI (index.html, css/, js/)
fixtures/    labelled controller double
benchmarks/  protocol.md, scoring/, runner/, synthetic_inputs/, results/, evaluator_private/ (README only)
tests/       contract/, unit/, ui/, e2e/
scripts/     demo_flow.py, real_controller_check.py, real_controller_browser.mjs
docs/        claim-register.md, demo-runbook.md, submission-checklist.md
evidence/    test-report.md, handoff.md, security-review.md, contract-coverage.md, current-blockers.md, screenshots/
```

Attribution: UI colour palette adapted from the team prototype's `style.css`.
Third-party packages and licenses are listed in `evidence/security-review.md`.
