# Kestrel controller

This component coordinates the Contract V1 services. Standalone peers return
synthetic fixture data; they are not a live security assessment. Integrated
operation requires separately authenticated real services, independently
reviewed Warden scope controls, and a team-reviewed contract. Do not point the
controller at application targets. Model use is rule-only by default; the
optional metered test provider is local and has no network or payment access.

## Local setup (PowerShell, Python 3.11)

From this directory:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m ruff check controller tests
.\.venv\Scripts\python.exe -m ruff format --check controller tests
```

An externally created fresh Python 3.11 venv installed all 24 pinned versions;
`pip check` and the complete 75-test/7-subtest suite passed in it. The lock
does not include distribution hashes. A
2026-12-05 `pip-audit` found no known vulnerabilities in the pinned set;
artifact and transitive license review remains required. No `.env` file is
automatically loaded.

Configure a synthetic identity and limits for isolated local use. Replace the
example token with a securely generated test-only secret; never commit real
credentials. Roles and target permissions are explicit, and the configured
`identity_ref` is the authenticated principal identity.

```powershell
$env:KESTREL_MODE = 'standalone'
$env:KESTREL_STATE_DIR = '.tmp/state'
$env:KESTREL_IDENTITIES = '{"replace-with-local-test-token":{"identity_ref":"operator-1","roles":["operator","viewer","deployer","reviewer"],"targets":["lab-1"]}}'
$env:KESTREL_LIMITS = '{"lab-limits":{"limits_ref":"lab-limits","deadline_at":"2099-01-01T00:00:00Z","max_steps":20,"max_requests":20,"max_retries":1,"max_model_calls":0,"max_cost_minor":0,"currency":"USD"}}'
.\.venv\Scripts\python.exe -m uvicorn controller.api:app --host 127.0.0.1 --port 8101
```

`GET /v1/health` and `/v1/capabilities` return versioned envelopes. Mutations
use a bearer token, an `Idempotency-Key` header and a JSON envelope:

```json
{"schema_version":"1.0","request_id":"example-request","data":{"target_ref":"lab-1","policy_ref":"fixture-policy","revision":"r1","identity_refs":["fixture-identity"],"expires_at":"2099-01-01T00:00:00Z","environment":"synthetic_lab","authorized":true}}
```

POST the example to `/v1/targets`. This registers metadata; it cannot grant
target scope or override Warden. The default empty identity/limits configuration
denies authenticated operations. See `evidence/integration-guide.md` for
required production agreements and `evidence/test-report.md` for actual tests.

With an authorized local bearer token and `Idempotency-Key`, a successful
registration responds with the envelope below. The JSON request ID echoes
the supplied ID; the HTTP `X-Request-ID` header is independently generated
so untrusted request text cannot become a header value:

```json
{"schema_version":"1.0","request_id":"example-request","data":{"target_ref":"lab-1","readiness":"registered"}}
```

To start the synthetic revision, POST an envelope with data
`{"target_ref":"lab-1","revision":"r1","limits_ref":"lab-limits"}`
to `/v1/runs`, then use its `run_id` with the authenticated
`GET /v1/runs/{run_id}` and `/v1/runs/{run_id}/events` endpoints. Fixture
findings have synthetic provenance. The standalone Warden's reviewer decisions
are authenticated, target-scoped and persisted in the component state directory.
A pending run resumes from its durable checkpoint after a valid decision and
asks Warden to authorize the exact plan again. Integrated reviewer delegation
is not configured and decisions fail closed.

To test optional local fixture metering, set
`KESTREL_FIXTURE_MODEL='{"daily_cap":1,"approved_refs":["fixture-capability"]}'`
and configure a `TST` limits entry with a positive `max_model_calls` and
`max_cost_minor`. The provider is deterministic and local; `TST` costs are
artificial. Omit this setting for rule-only operation. A model suggestion
cannot authorize, execute or verify a plan. `GET /v1/runs/{run_id}/usage`
returns the persisted synthetic ledger for fixture-model runs.

For integrated mode set `KESTREL_MODE=integrated` and provide each of
`KESTREL_DISCOVERY_URL`, `KESTREL_VERIFICATION_URL`, `KESTREL_WARDEN_URL` and
the corresponding `_TOKEN` securely. Never rely on standalone fixture results
as live evidence. Availability, protocol compatibility and security controls
must be independently verified with the actual peer services.

## Offline demonstration

Run `.\.venv\Scripts\python.exe scripts/demo.py`. It drives the actual API and
standalone worker through in-process HTTP with synthetic peers. The current
demo includes deployment deduplication, persisted runs and events,
fixture-origin findings, retest, halt, pending approval across restart,
authenticated reviewer decision and resumption, metered fixture model use
inside orchestration and exhaustion, signed synthetic reconciliation of an
uncertain operation, dependency failure, and integrated readiness without
configured peers. All peer results, receipt evidence and costs are synthetic.
This does not test real network deployment, real provider billing or a target.

The Dockerfile installs the pinned dependencies, specifies UID 10001 and uses
`/state` for persistence. The final local build, image inspection and
forbidden-path checks passed. A new isolated container passed non-root runtime,
ready health/capabilities, authenticated synthetic operation, the demo,
graceful stop (exit 0), restart persistence and Docker health. The tested image
index is `sha256:386ece257269f2eb2fe0aa505d7a367ad6d3ed6b543060b5c27fd56601b1e36c`.
Commands, source fingerprints and actual results are in
`evidence/final-docker-verification.txt`. To start it locally:

```powershell
docker build -t kestrel-controller:local .
docker run --rm --name kestrel-controller-local -p 127.0.0.1:8101:8101 -e KESTREL_MODE=standalone -e KESTREL_IDENTITIES='{}' -e KESTREL_LIMITS='{}' kestrel-controller:local
```

From another shell, `Invoke-RestMethod http://127.0.0.1:8101/v1/health`
should return a V1 envelope with `ready=false` until identities and limits
are configured. Mount a component-local state directory at `/state` to
test persistence. The offline demo entrypoint is
`docker run --rm --entrypoint python kestrel-controller:local scripts/demo.py`.
The first two commands above are startup examples. The demo entrypoint,
container runtime and persistence were verified with an isolated random name,
random loopback port and component-local state mount. The complete sequence
is in `evidence/manual-verification.md`; actual results are in
`evidence/test-report.md` and `evidence/final-docker-verification.txt`.
