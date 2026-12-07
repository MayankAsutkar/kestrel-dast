# Prem V4 individual handoff

Owner: Prem. Assigned branch: `integration/core`. Repository: `MayankAsutkar/kestrel-dast`. Baseline full SHA: `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9`. This document records the local candidate before commit; the final local and remote SHAs must be recorded after the reviewed push. Status: **WORKSTREAM_READY for local owned gates; INTEGRATION_PENDING for combined operation**.

## Scope and interface

Changed only Prem's assigned `components/controller/`, `contracts/`, `integration/`, `docs/integration/`, root Compose/config/README/CI paths. The existing V3 source text is unchanged; SHA256 `1df4c2bcc08c6b95dfa9953a60c10558d7ea01ef1d1beca0ed59e41b351f4892`. Candidate executable schema: 46 model variants, digest `92c52038147024af8a6ee5b1acd09d9a4412e49e307a79415c2b51e6b7572811`, `ratified=false`. It preserves observed producer variants rather than claiming a frozen common wire protocol.

The Controller now uses lossless explicit wire adapters for Discovery and Warden, strict peer readiness, stable payload-bound request correlation and bounded full-response timeouts. It persists immutable limits references, validates a whole plan before any authorization, carries source references through events and scopes prior snapshots for change impact. Integrated dispatch has an unconditional blocker until D01–D07 and independent safety review are resolved; there is no fixture fallback. Actual endpoint inventory and source locations are in [ENDPOINTS.md](ENDPOINTS.md). D01–D07 and safe disabled behavior are in [DECISIONS.md](DECISIONS.md). Owner requests were published as GitHub issues [Mayank #5](https://github.com/MayankAsutkar/kestrel-dast/issues/5), [Yasharth #6](https://github.com/MayankAsutkar/kestrel-dast/issues/6), [Ojayit #7](https://github.com/MayankAsutkar/kestrel-dast/issues/7), and [Tanishka #8](https://github.com/MayankAsutkar/kestrel-dast/issues/8). No owner acceptance or independent review has been received.

The inherited P-01–P-06 controller implementation and P-T01–P-T13 regressions are covered locally; [REQUIREMENTS.md](REQUIREMENTS.md) distinguishes C01–C06 local evidence from combined acceptance. P1 fixture timing is in [COST_REPORT.md](COST_REPORT.md). P2 and live efficacy are unsupported.

## Evidence

| Gate | State | Exact command / exit | Evidence | Provenance / reviewer |
|---|---|---|---|---|
| Baseline V3 controller | PASS | `python -m pytest -q components/controller/tests` / 0 | `docs/integration/PROGRESS.md` | 75 tests + 7 subtests; local owner |
| C01 schema and adapters | PASS_LOCAL; peer ratification pending | `python integration/check.py` checks 1, 4 / 0 | `contracts/manifest.json`; `components/controller/evidence/v4-check-1.txt`, `v4-check-4.txt` | Actual peer DTO classes + fixture transport; local owner |
| C02/C04/C05 controller regressions | PASS_LOCAL; vertical slice pending | `python integration/check.py` check 1 / 0 | `components/controller/evidence/v4-check-1.txt` | 89 tests + 7 subtests; local owner |
| C03 Compose static/build | PASS_LOCAL | `docker compose config --quiet` / 0; `docker compose build` / 0 | `components/controller/evidence/v4-local-acceptance.json`; image IDs in `v4-runtime.json` | Actual five service images + fixed ingress; local owner |
| C03 deny-all runtime | PASS_LOCAL; containment pending | `python integration/smoke.py --output components/controller/evidence/v4-runtime.json` / 0 | `components/controller/evidence/v4-runtime.json` | Actual containers, health and networks; local owner |
| C06 code quality/dependencies | PASS_LOCAL | `python integration/check.py` checks 2, 3, 5, 6 / 0 | `components/controller/evidence/v4-check-2.txt` through `v4-check-6.txt`; `v4-dependency-inventory.json` | Ruff, pip, Compose; inventory is not independent license/security review |
| P1 measurement | PASS_FIXTURE_ONLY | `python integration/measure.py` / 0 | `components/controller/evidence/v4-measurements.json` | Five paired fixture trials; local owner |
| G1–G10 combined build | BLOCKED / NOT_RUN | No active target or joint run performed | `docs/integration/DECISIONS.md` | Needs owners and independent reviewers |

The local runner records full commands, exit codes, durations, source hashes and logs in `v4-local-acceptance.json`. Test warning: Starlette deprecates its current `httpx` TestClient integration. A previous restricted sandbox run failed to create temp paths; the unrestricted local rerun passed. There were no paid provider calls, active target operations, or findings. The dependency inventory is installed-package metadata, not a security audit or SBOM sign-off. No secret material belongs in committed evidence.

## Runtime and measured value

Follow [RUNBOOK.md](RUNBOOK.md) for setup, start, inspect and project-scoped stop. Local Docker Engine 29.8.2 and Compose 5.6.0 built actual service entrypoints; Controller, Discovery, Verification and Warden remained unready as designed. Product's API incorrectly reported ready while Controller was unready; the Compose health check marked it unhealthy and Tanishka's issue records the correction. The TLS ingress was verified on localhost ports 8101 and 8105 with the locally generated certificate. No target container was attached to the reserved target network. The current topology observation is not independent proof of safe egress.

Five fixture trials produced median full 106.727 ms and changed-event 101.157 ms. The impact was unknown and no work was pruned, so no speedup is claimed. Paid provider calls: 0; local compute cost unpriced; cost per verified finding undefined. See the raw measurements for each denominator and duration.

## Joint remaining work and Git

Mayank must implement authenticated integrated Discovery with real observation and impact. Yasharth and Ojayit must reconcile measurement/evidence and capability schemas. Ojayit must define shared limits binding, authenticated approval delegation and durable uncertain receipts, then obtain independent Warden containment review. Tanishka must correct Product readiness and verify a real TLS browser/report flow. All affected owners must ratify D01–D07. Only then may a reviewed controller change remove its activation blockers and the team run the combined G1–G10 gates on an authorized synthetic target. The next safe action is owner review of issues #5–#8 and the candidate schemas; no live scan should be attempted from this branch.

Staging, commit ID, push exit code and remote SHA verification are recorded in the final operator report after local acceptance. This branch is not merged into `main` by this workstream.
