# Kestrel Warden (`components/warden`)

Independent safety boundary for Kestrel v1.0: policy evaluation, human approval, bounded
execution, kill switch, hash-chained audit and minimal evidence, plus a synthetic lab to prove it.

**Status (V4, branch `integration/warden`, baseline `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9`):
`LOCAL_READY`, `INTEGRATION_PENDING` — not `INTEGRATED_VERIFIED`.** Contract v1.0, port 8104. Real
Linux-namespace isolation evidence exists (`evidence/linux-netns-isolation.json`); the Docker Compose
topology is **unverified**; no independent reviewer has repeated the gates (O-T13/W06). Integrated
active scanning stays blocked until they do. Decisions and peer change requests:
`docs/integration-decisions.md`. Other docs: `docs/lab-scope-register.md`,
`docs/negative-test-report.md`, `docs/emergency-stop-runbook.md`, `THREAT_MODEL.md`,
`evidence/safety-report.md`, `evidence/handoff.md`.

## Quick start (Windows PowerShell; commands below were run on Python 3.14.3)

```powershell
cd components\warden
py -3.14 -m venv .venv            # any Python >= 3.11 works; pack asks for 3.12
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pytest                       # 89 collected (2 are Linux-only), ~1.5 min, loopback only
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe scripts\demo_standalone.py      # real lab + real Warden server
```

Linux/WSL2 isolation run (real network namespaces, no root, no Docker):
`bash scripts/netns/setup_deps.sh` once, then `bash scripts/netns/run_isolation.sh`
(add `KESTREL_NETNS_NEGATIVE_CONTROL=1` to see it fail on a deliberately broken topology).

Unix: `python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.lock && python -m pytest`.

## Run it yourself

```sh
python -m warden.admin lab-policy --port 8199 --out policies/lab-policy.json
python -m warden.admin new-principal controller service tgt-synthetic-lab   # prints token once
python -m warden.admin new-principal reviewer-1 reviewer tgt-synthetic-lab
python -m warden.admin new-principal operator-1 operator tgt-synthetic-lab
# lab (separate terminal): needs LAB_GATEWAY_KEY LAB_OBSERVER_TOKEN LAB_TOKEN_ALICE LAB_TOKEN_BOB
python -m lab.app
# warden: configuration in .env.example (secrets via real environment, never committed)
python -m warden
```

Configuration (all env): `KESTREL_MODE` (`standalone`|`integrated`), `KESTREL_PORT`,
`KESTREL_STATE_DIR`, `KESTREL_WARDEN_ANCHOR_DIR` + `KESTREL_WARDEN_ANCHOR_KEY` (anchor must be on
separate protected storage in real use), `KESTREL_WARDEN_POLICY_FILE`,
`KESTREL_WARDEN_PRINCIPALS_FILE`, optional `KESTREL_WARDEN_OBSERVER_URL/TOKEN`,
`KESTREL_WARDEN_ALLOW_REVIEWER_RELAY` (default `false`; see decision D03). Missing anchor,
principals or policy => `/v1/health` is 503 and every dispatch is denied.

## Modes

* `standalone`: only `synthetic_lab` policies load; peers are simulated by whoever calls the API.
  Never deployable to TBO.
* `integrated`: `approved_staging` policies additionally load, but only with
  `organizer_authorization_ref` and `isolation_release_gate_passed: true`. **Nothing here proves
  that gate; it is a human-attested flag.** No fixture fallback exists in either mode: a missing
  policy/audit/peer produces a denial or `503`, never a substituted result.

## API (contract v1.0)

Envelope `{"schema_version":"1.0","request_id":...,"data":{...}}`; bearer auth; every POST needs an
`Idempotency-Key` header. Implemented: `GET /v1/health` (open), `GET /v1/capabilities`,
`POST /v1/authorize`, `POST /v1/execute`, `POST /v1/observe`, `GET /v1/evidence/{ref}`,
`GET /v1/runs/{id}/approvals`, `POST /v1/approvals/{id}/decision`, `POST /v1/runs/{id}/halt`,
`GET /v1/runs/{id}/audit`, `GET /v1/runs/{id}/audit/verification`. Warden-owned additions beyond the
contract text (need ratification): `GET /v1/health/details` (operator/viewer/reviewer),
`GET /v1/runs/{id}/receipts`, `POST /v1/runs/{id}/receipts/{receipt_id}/reconcile` (operator).
`/v1/health` and `/v1/capabilities` return exactly the contract fields (`mode`, `revision`,
`contract_version`, `readiness`, `supported_capabilities` [+ `evidence_schema_ids`]); peers parse
them strictly. `/v1/authorize`/`/v1/execute` accept the plan as `test_plan` or `plan` (one of).

| Role | May |
|---|---|
| `controller` | authorize, execute, halt, read approvals/audit/receipts/evidence of its targets; may *relay* a reviewer credential if enabled |
| `discovery` | observe, read evidence |
| `verifier` | read evidence only |
| `service` | **legacy**, all of controller+discovery; allowed in `standalone` only (rejected in `integrated`) |
| `reviewer` | decide approvals (never the requester), read approvals/audit/evidence |
| `operator` | halt (including global `*`), read audit/evidence/approvals |
| `viewer` | read audit/evidence |

Outcome mapping for `execute`/`observe` (**proposal, see open questions**): success `200`;
`denied` 403; `awaiting_approval`/`halted`/`expired` 409; `budget_exhausted` 429;
`invalid_schema` 400; `dependency_unavailable` 503; `failed` 502. The error envelope's `message`
carries `reason_code=...; audit_refs=...`. `authorize` always answers `200` with a
`PolicyDecision`.

## Capabilities

Supported: GET-only, reviewed, read-only probe capabilities and observation capabilities against
a pinned origin; `http-observation.v1` evidence. **Unsupported**: any mutating dispatch, browser
traffic, free-form URLs/payloads, HTTPS (code path exists, never exercised), plan fields beyond
the contract, per-run Warden-side budget in money (Controller owns that ledger).

## Fixture vs real coverage

All tests exercise real Warden logic against a **real lab subprocess** (loopback). Fake peers are
just test code calling the Warden API. Nothing is a fixture-as-live: evidence `source` is
`actual_lab`, the Warden never emits `test_fixture`. One caveat: the HTTP layer in tests is
`httpx.ASGITransport` (in-process); `scripts/demo_standalone.py` is the only run over real
sockets for the Warden's own API, and `scripts/netns/run_isolation.sh` (Linux only) runs the real
Warden + lab + a scripted agent over real sockets in separate network namespaces. Peer contract
tests (`tests/contract/`) use **strict mirrors** of the Controller's and Verification's parsers
copied from the baseline; they are not runs against the real peers.

## Layout

`warden/` service (`api`, `service`, `policy`, `capabilities`, `auth`, `approvals`, `limits`,
`halt`, `audit`, `evidence`, `gateway`, `storage`, `admin`), `lab/` synthetic target + external
stub, `tests/{unit,policy,isolation,integration,contract}`, `scripts/netns/` (Linux namespace
isolation run), `docs/`, `evidence/`, `THREAT_MODEL.md`,
`compose.lab.yaml` + `Dockerfile` (**untested as Docker, no Docker on the authoring host**),
`requirements.lock`, `LICENSES.md`.

## Open questions for a contract change proposal (we continue on v1.0 meanwhile)

1. `execute` success status: v1.0 lists no success value; we return `completed`.
2. Non-completed `execute` as non-2xx error envelope (above) vs `200` with `status`.
3. Audit chain is global (single order), `AuditRecord.sequence` is global; per-run reads filter it.
   `record_count` in verification is the whole verified chain.
4. `EvidenceRecord.revision` is the target's `X-App-Revision` header else `"unknown"`
   (TestPlan carries no revision).
5. Observation `source` uses `traffic`; observe response adds `audit_refs` next to `items`.
6. `Idempotency-Key` is required on every POST including `authorize`/`halt`.
7. Halting a run Warden has not seen yet is allowed (halt only removes authority).
8. V4 additions needing ratification: health/capabilities exact shape, `measurement`/`schema_ref`
   evidence naming, `plan`/`test_plan` alias, `awaiting_approval` list status, receipts endpoints,
   relayed reviewer credential (`docs/integration-decisions.md`).
