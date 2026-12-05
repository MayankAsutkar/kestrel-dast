# Test and demonstration evidence

Final status on 2026-12-05: **LOCAL_READY; INTEGRATION_PENDING**. The current
final run passed 75 tests and 7 subtests in 15.55 seconds, Ruff lint and format,
mypy on 11 source files, pip check and pip-audit (no known vulnerabilities).
All P-T01-P-T13 local gates passed; see `implementation-checklist.md`.
Docker build, image inspection, forbidden-content check, non-root runtime,
ready health, authenticated synthetic operation, in-container demo, graceful
stop and restart persistence passed. Exact Docker commands, exit codes,
image digest and source fingerprints are in `final-docker-verification.txt`.
Historical blocked attempts below predate the final successful run.

Windows, Python 3.11, component-local virtual environment. Commands are run from `components/controller` unless noted.

## Final local execution after the latest model-failure and pagination edits

| Command | Exit/result | Scope |
|---|---|---|
| `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider` | exit 0; **75 passed, 7 subtests passed**, one Starlette deprecation warning, 15.34 seconds on 2026-12-05 | Final suite includes halt while awaiting approval and read-only model behavior |
| `.venv\Scripts\python.exe -m ruff check .` | exit 0 | Latest source and tests |
| `.venv\Scripts\python.exe -m ruff format --check .` | exit 0 | Final check reported 38 files already formatted |
| `.venv\Scripts\python.exe -m mypy --no-incremental controller` | exit 0; no issues in 11 source files | Latest source |
| `.venv\Scripts\python.exe -m pip check` | exit 0 | Existing component environment |
| External fresh Python 3.11 venv `.tmp/fresh-final-5729ce7be45844cb9b44cd589320ed81` | Actual installer transcript not supplied; environment contains all 24 pinned packages with exact version matches | Fresh dependency set verified by metadata, `pip check` and the complete suite below |
| `.tmp/fresh-final-5729ce7be45844cb9b44cd589320ed81/Scripts/python.exe -m pip check` | exit 0; no broken requirements | Fresh environment |
| `.tmp/fresh-final-5729ce7be45844cb9b44cd589320ed81/Scripts/python.exe -m pytest -q -p no:cacheprovider` | exit 0; **75 passed, 7 subtests passed**, one Starlette deprecation warning, 14.71 seconds | Fresh environment and current source |
| `.venv\Scripts\python.exe -m pip_audit -r requirements.lock --disable-pip --no-deps --cache-dir .tmp\audit-fresh-20261205` | exit 0; no known vulnerabilities found | New cache directory; pinned dependency advisory check passed, without artifact hashes or license audit |

Test temporary files use the component's `.tmp` directory. A targeted `rg` scan for common private-key, API-key and GitHub-token patterns returned exit 1 with no matches; it is not a complete secret audit. The 20-process budget reservation test observed ten successful and ten rejected claims at the configured cap.

Earlier Git staging review on 2026-12-05 staged 45 files, all under
`components/controller/`. `git diff --cached --check` exited 0. The staged
path filter found no `.env`, database, cache, temporary state, virtual
environment, key or certificate files. A staged-content scan for common
private-key, API-key and GitHub-token patterns found no matches. These are
targeted checks, not a complete secret audit. The stage contains no teammate
paths. The final evidence files require a new staging review before commit.

The updated `.venv\Scripts\python.exe scripts/demo.py` returned exit 0 in 6.8 seconds. It covered the fixture pipeline, deployment deduplication, persisted run/events, pending approval across restart, authenticated decision and resumption, fixture-model accounting and exhaustion inside orchestration, uncertain operation with signed synthetic receipt, retest, halt, dependency failure and missing integrated peers. It does not exercise real peers or a paid provider. A real uvicorn process previously bound `127.0.0.1:8101`: health and capabilities returned HTTP 200 with unconfigured readiness false; a configured local process reported ready and accepted a synthetic target over loopback.

## Final Docker and dependency results

From `components/controller`, `docker version`, `docker build -t kestrel-controller:local .`, `docker image inspect kestrel-controller:local`, the separate runtime-user inspection, and the forbidden-content shell test each exited 0. The tested image index is `sha256:386ece257269f2eb2fe0aa505d7a367ad6d3ed6b543060b5c27fd56601b1e36c`, linux/amd64, 286244296 bytes, runtime user 10001. The image had none of `/app/.env`, `/app/.venv`, `/app/.tmp/controller.sqlite3` or `/app/tests`. The build reused cached source and dependency layers; the runtime was retested against the resulting tag.

The first isolated runtime harness exposed a PowerShell env-file concatenation error; the next used a stale ephemeral host port after Docker restart. After correcting the harness, the third run exited 0: ready health and capabilities, Docker health `healthy`, UID/GID 10001, container `pip check`, container standalone demo, authenticated synthetic target and run creation, graceful stop with inspected exit code 0, restarted authenticated run lookup of the same ID, and Docker health `healthy`. No unrelated Docker resource was changed. See `final-docker-verification.txt` for actual output and source fingerprints.

The current full suite exited 0 with **75 tests and 7 subtests** in 15.55 seconds and one Starlette deprecation warning. Ruff check, Ruff format check (39 files), mypy (11 source files), pip check, and renewed `pip-audit` all exited 0; the audit reported no known vulnerabilities but warned that the lock lacks artifact hashes. The existing fresh Python 3.11 environment contains 24 pinned packages and `pip check` exited 0; its full suite passed earlier. The P-T01-P-T13 matrix is in `implementation-checklist.md`. No external penetration test, provider billing test, live peer integration or real target assessment was performed. Fixture-origin findings are synthetic.
