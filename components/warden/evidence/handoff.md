# Handoff — Ojayit / Warden (V4)

* Owner: Ojayit · branch `integration/warden` · repository `https://github.com/MayankAsutkar/kestrel-dast.git`
* Baseline (full): `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9`; all five component ancestors verified
  (`9b1b7ba eb34064 0bb3869 b803cdb c58092a`).
* **Tested commits:** `567bad94cab341c49b647778453e3514e2a86fe4` (first V4 delivery), then the issue-#7 follow-up commit (W-D11; see delivery message for its SHA). The pushed tip is this
  file's own docs-only commit on top of it; the exact pushed SHA and remote check are in the delivery
  message (a file cannot contain its own commit hash).
* **Status: `WORKSTREAM_READY`-with-gaps → reported as `LOCAL_READY`; integrated status `INTEGRATION_PENDING`.**
  Not `INTEGRATED_VERIFIED`. Not merged into main.

## Scope
* Changed only `components/warden/` (41 files, reviewed with `git diff --cached --name-only`; no root,
  peer, or shared files; `lab/` at repo root not needed).
* IDs: V3 O-T01–O-T13 and V4 W01–W06 — see `evidence/requirement-matrix.md` (honest PARTIALs there).
* P0: done locally except Docker-based isolation, ownership evidence schema (blocked, D05) and the
  independent review. P1: only revision-change support and fault/restart evidence; **extra mock-only
  invariants not implemented**. P2: none.
* Unsupported: mutating dispatch, browser traffic, HTTPS (code path never exercised), multi-process
  Warden, ownership measurement schema.

## Interface
* Contract text digest: not computed by me (Prem owns the ratified digest). Executable schema: none
  from Prem yet; Warden's side is checked against **strict mirrors** of peer parsers in
  `tests/contract/peer_mirrors.py` (copied from the baseline).
* Decisions: D01 ✔ (Warden side), D02 ✔, D03 binding ✔ / relay PROPOSED (off), D04 ✔ (new endpoints need
  ratification), D05 PARTIAL/BLOCKED, D06 n/a, D07 PARTIAL (Linux namespaces; Compose unverified).
  Details: `docs/integration-decisions.md`.
* **Open mismatches (owner → needed change; Warden stays fail-closed meanwhile):**
  M1 Prem: Controller `peer_ready` reads `ready`, contract says `readiness` → Controller will report Warden unready.
  M6 Prem/Yasharth: Controller sends `plan` to Verification `/v1/verify`, which requires `test_plan`.
  M7 Prem: Controller integrated approval decision is always 503 (relay proposal in D03).
  M8 Mayank: Discovery has no Warden client yet (`discovery` role + `/v1/observe` ready).
  M9 Prem: add receipts routes to the Controller's Warden allow-list if wanted.
  D05 Yasharth + Ojayit: agree an ownership measurement schema and the `plan_digest` semantics.

## Evidence table
| Gate | Status | Command / exit | Evidence | Tested SHA/config | Fixture or actual | Reviewer |
|---|---|---|---|---|---|---|
| V3 O-T02–O-T12 (local) | PASS | `python -m pytest -rs` → 94 passed, 2 skipped, exit 0 | `evidence/test-run.txt` | follow-up commit after 567bad9, Win11/Py3.14.3 | actual lab subprocess, in-process ASGI | none |
| V3 O-T01 direct access | PASS on Linux namespaces; Compose NOT_RUN | `bash scripts/netns/run_isolation.sh` → 13/13, exit 0 | `evidence/linux-netns-isolation.json` | WSL2 6.18, Py3.14.4 | actual sockets, scripted agent | none |
| Negative control | FAIL as intended | `KESTREL_NETNS_NEGATIVE_CONTROL=1 bash …` → exit 1 | `…-NEGATIVE-CONTROL.json` | same | actual | none |
| Linux wrapper tests | PASS | `pytest tests/isolation/test_netns_topology.py` in WSL → 2 passed | (console, not saved) | same | actual | none |
| V3 O-T13 / W06 independent review | **NOT_RUN** | — | — | — | — | **needed** |
| W02 D03 relay / D04 endpoints | PASS locally; peers do not call them | `tests/policy/test_v4_hardening.py` | test-run | 567bad9 | actual | review needed |
| W05 ownership evidence schema | **BLOCKED** | — | `docs/integration-decisions.md` D05 | — | — | — |
| Compose/Docker topology | **NOT_RUN** (no Docker) | — | — | — | — | — |
| Real peers (Controller/Discovery/Verification) | **NOT_RUN** | — | strict mirrors only | — | mirrors | — |

## Runtime and quality
* Setup: `cd components/warden; py -3.14 -m venv .venv; .venv\Scripts\python -m pip install -r requirements.lock; .venv\Scripts\python -m pytest -rs`.
  Host Python 3.12 is broken on this machine; 3.14 used (pack asks 3.12; unverified on 3.12).
* `ruff check .` and `ruff format --check .` clean. No type checker configured. Dependency
  licenses: `LICENSES.md` (not re-reviewed); no SBOM/Trivy/Bandit run. Secret scan of staged diff:
  pattern grep only, nothing found.
* Tests vs subtests: 96 test functions/cases collected; no subtests.
* Known warnings: none observed in the final test run.

## Measured value
* Halt: halt call 5.9 ms (V3 run) and 11.8 ms (V4 run); next dispatch refused in 5.7 / 10.3 ms; 0 requests to
  the target after halt; 3 in-flight cancelled (`evidence/halt-measurements.json`). Two samples, in-process ASGI.
* Isolation: 0/13 direct attempts reachable, 0 forwarded datagrams, target saw 3 requests all from the Warden address.
* No benchmark, accuracy or cost claims are made by this component.

## Joint remaining work
* Prem: M1, M6, M7, M9; root Compose with the two zones (requirements in `docs/lab-scope-register.md`); contract ratification of V4 additions; provision scoped principals.
* Yasharth + Ojayit: ownership schema + `plan_digest` (D05), then Warden capability (P1).
* Mayank: Warden observation client. Tanishka: nothing direct (Product must not call Warden).
* Independent reviewer: rerun `scripts/netns` + pytest, review `docs/lab-scope-register.md`, sign the gate.
* Pending G1/G2 on the final merged topology (retest required). **No known open safety blocker for the lab-only
  path; integrated active scanning stays disabled until the reviewer signs.**
* Next executable action: Prem merges and provides a Compose topology; Ojayit repeats `scripts/netns` equivalent there.

## Git
* Commits on `integration/warden`: `567bad9` (code/tests/evidence), then this docs-only handoff commit.
* Staged with literal pathspec `components/warden/` only; checked `git diff --cached --name-only`. Push with
  `HEAD:refs/heads/integration/warden`, no force. Not merged to main.
