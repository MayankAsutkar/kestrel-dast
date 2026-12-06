# Kestrel 2.0 — Verification Service (`components/verification/`)

- **Owner:** Yasharth
- **Target Git Branch:** `feature/verification`
- **Service Port:** `8103` (configurable via `KESTREL_PORT`)
- **Shared Wire Contract:** Kestrel `v1.0` (`01_CONTRACT_V1.md`)
- **Current Readiness Status:** `LOCAL_READY` / `INTEGRATION_PENDING` (not `INTEGRATED_VERIFIED` — awaiting live peer integration and team contract/schema ratification)

---

## 1. What Verification Does & Architectural Boundaries

The **Verification** module owns invariant cataloguing, graph-grounded test-plan metadata generation (KTS), deterministic proof evaluation over sanitized evidence records, deduplicated revision-aware finding triage, and revision-bound retest lifecycle management.

### Strict Architectural Boundaries
- **Never directly contacts target applications** and **never executes arbitrary URLs, commands, or model-generated payloads**. Target-bound HTTP/browser execution belongs exclusively to **Warden** (`8104`).
- **Planner emits metadata only (`TestPlan`):** binds exact `run_id`, resolved actor `identity_ref`, `GraphSnapshot` digest, reviewed policy/limits revisions, and expiry into an immutable SHA-256 `plan_digest`. Model suggestions (`model_suggestion_refs`) are bounded same-tier tie-breakers only; they cannot expand scope, add capabilities, or bypass reviews.
- **Deterministic proof engine:** requires reviewed policy expectations, matching provenance (`run_id`, `revision`, `target_ref`, `plan_id`, `oracle_ref`, `snapshot_ref`, `plan_digest`), timestamp freshness, passing positive/negative/auth controls, `artifact_digest` verification, and independent read-back corroboration. HTTP status or summary prose never constitutes proof.
- **Triage & Retests:** high-severity (`sensitive`) findings automatically enter `review_required`. Complete/valid retests require a fresh approved retest review on a newer `revision_index`; incomplete, revoked, expired, or mismatched retests return `inconclusive` or `blocked` and never close a finding.
- **Fail-closed integrated mode:** missing Warden config, unready Warden `/v1/health` or `/v1/capabilities`, or unapproved integrated policy (`KESTREL_INTEGRATED_POLICY_APPROVED!=true`) keeps `readiness=false` and rejects mutations with HTTP `503 dependency_unavailable` — never silently falling back to fixtures.

---

## 2. Implemented vs Unsupported Capabilities

| Feature / Property | Priority | Status | Config / Notes |
| --- | --- | --- | --- |
| `BI-01` Tenant Isolation (`ownership-v1`) | P0 | **Implemented (fixture-supported)** | Default standalone capability (`fixture-ownership-measurements-v1`, `fixture-ownership-schema-v2`). |
| `BI-04` Fare Integrity (`fare-integrity-v1`) | P1 | **Implemented (opt-in mock-only)** | Enabled only when `KESTREL_ENABLE_P1_MOCK=true`. Uses integer minor-unit arithmetic & currency checks. |
| `BI-07` Refund Conservation (`refund-conservation-v1`) | P1 | **Implemented (opt-in mock-only)** | Enabled only when `KESTREL_ENABLE_P1_MOCK=true`. Enforces `refund <= paid - non_refundable_fee + approved_credit`. |
| Proof-Carrying Decision Explanations & Supplemental KBIS | P1 | **Implemented (internal decision log)** | Stored in SQLite `triage_decisions.body` (`proof_explanation`, `supplemental_kbis`) without adding undeclared fields to wire `Finding`. |
| Bounded `model_suggestion_refs` Tie-Breaking | P0/P1 | **Implemented** | Ranks within identical reviewed impact tier; unapproved suggestions listed in `unsupported_refs`. |
| `WardenClient` & `AsyncWardenClient` | P0 | **Implemented** | Fail-closed HTTP/ASGI evidence reader with streaming response byte limits, redirects disabled, and strict `1.0` envelopes. |
| `BI-02`, `BI-03`, `BI-05`, `BI-06`, `BI-08`–`BI-16` | P1/P2 | **Unsupported (catalogued only)** | Metadata documented in `policies/catalogue.json`; rejected if requested at runtime. |
| Live Target Execution / Auto-Remediation | N/A | **Prohibited / Not Implemented** | Out of Verification trust boundary; owned by Warden / human engineers. |

---

## 3. Installation & Environment Configuration

### Prerequisites
- Python `>=3.12` (verified in this workspace on **CPython 3.13.15**; CPython 3.12 compatibility checked statically, fresh 3.12 execution pending on a 3.12 host).
- Optional: Docker Engine (`Dockerfile` provided; `docker build` unverified on current host without Docker).

### Windows PowerShell Setup
From `components/verification/`:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python -m pip install --no-deps -e .
```

### Linux / macOS Setup
```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install --no-deps -e .
```

### Environment Variables (see `.env.example`)
| Variable | Default | Purpose |
| --- | --- | --- |
| `KESTREL_MODE` | `standalone` | `standalone` (local fixtures) or `integrated` (requires verified Warden peer + approved integrated policy). |
| `KESTREL_PORT` | `8103` | Loopback listening port (`127.0.0.1`). |
| `KESTREL_CONTRACT_VERSION` | `1.0` | Must equal `1.0` for readiness. |
| `KESTREL_STATE_DIR` | `.state` | Directory containing `verification.sqlite3`. |
| `KESTREL_SERVICE_TOKEN` | *(required)* | Bearer token required on all endpoints (`401` if missing/invalid). Never commit real tokens. |
| `KESTREL_ENABLE_P1_MOCK` | `false` | Set `true` to enable opt-in mock-only P1 invariants (`BI-04`, `BI-07`). |
| `KESTREL_WARDEN_URL` | *(empty)* | Base `http(s)://` URL for integrated Warden (`http://127.0.0.1:8104`). |
| `KESTREL_WARDEN_TOKEN` | *(empty)* | Bearer token used by `WardenClient` in integrated mode. |
| `KESTREL_INTEGRATED_POLICY_APPROVED` | `false` | Must be explicitly `true` (alongside healthy `WardenClient`) for `integrated` readiness. |

---

## 4. Starting the Service

### Local Standalone Loopback
```powershell
Copy-Item .env.example .env
$env:KESTREL_MODE = 'standalone'
$env:KESTREL_CONTRACT_VERSION = '1.0'
$env:KESTREL_PORT = '8103'
$env:KESTREL_STATE_DIR = '.state'
$env:KESTREL_SERVICE_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(32))"
python -m verification.api
```

Verify in a second terminal:
```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8103/v1/health -Headers @{Authorization="Bearer $env:KESTREL_SERVICE_TOKEN"}
```

### Docker (Not Executed on Docker-less Host)
```sh
docker build -t kestrel-verification:local .
docker run --rm -p 8103:8103 -e KESTREL_SERVICE_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')" kestrel-verification:local
```

---

## 5. Automated Testing, Linting, Demo & Evaluation

Run all commands from `components/verification/`:

```powershell
# Complete pytest suite (unit, property, contract, security, Warden doubles, demo, sealed holdout)
.\.venv\Scripts\python.exe -m pytest -v

# Linting and formatting checks
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .

# Standalone end-to-end fixture lifecycle demo
.\.venv\Scripts\python.exe -m pytest -qs tests/test_standalone_demo.py

# Sealed held-out ownership evaluation (18 synthetic observations)
.\.venv\Scripts\python.exe -m pytest -v -s tests/holdout/

# Reproducible non-holdout performance + baseline ablation benchmark
.\.venv\Scripts\python.exe evidence/run_benchmarks.py --label local-check
```

---

## 6. HTTP API Reference (`v1.0`)

All requests require `Authorization: Bearer <token>`. Every `POST` request requires:
- Header: `Idempotency-Key: <1..200 non-blank chars>` (scoped per authenticated caller and operation; conflicts return `409`).
- Envelope: `{"schema_version": "1.0", "request_id": "<Ref>", "data": {...}}` (max `262,144` bytes; duplicate JSON keys and `NaN`/`Infinity` rejected with `400`).

| Method & Path | Request `data` | Response `data` | Notes |
| --- | --- | --- | --- |
| `GET /v1/health` | — | `Health` (`mode`, `revision`, `contract_version`, `readiness`, `supported_capabilities`) | Side-effect-free readiness probe. |
| `GET /v1/capabilities` | — | `Capabilities` (`Health` + `evidence_schema_ids`) | Advertises `BI-01` by default; adds `BI-04`/`BI-07` only if `KESTREL_ENABLE_P1_MOCK=true`. |
| `POST /v1/plan` | `run_id`, `target_profile`, `graph_snapshot`, `limits`, optional `impact_set`, optional `model_suggestion_refs` | `{plans: [TestPlan], unsupported_refs: [Ref], reason_codes: [Ref]}` | Binds graph, actor, reviewed policy/limits, expiry; caps at `min(max_steps, max_requests, 20)`. |
| `POST /v1/verify` | `run_id`, `test_plan`, `evidence_refs`, `revision` | `{finding: Finding \| null, status, reason_code}` | Evaluates provenance, controls, freshness, corroboration; distinguishes `unknown_plan`, `blocked/revoked`, `expired`, `unsupported`, `not_observed`. |
| `POST /v1/retest-plan` | `finding`, `graph_snapshot`, `target_profile`, `limits` | `{plans: [TestPlan], unsupported_refs: [Ref], reason_codes: [Ref]}` | Requires single fresh approved retest review on newer `revision_index` and matching property. |
| `POST /v1/retest-result` | `finding`, `test_plan`, `evidence_refs`, `revision` | `RetestResult` (`fixed`, `still_present`, `inconclusive`, `blocked`) | Updates finding (`resolved`/`reopened`/head) only on corroborated proof. |
| `GET /v1/findings/{finding_id}` | — | `Finding` | Validates `finding_id` (`400` if malformed), enforces active binding (`404` if revoked/absent) and caller scope (`403` if outside allowed target/run). |

---

## 7. Integration Guide & Remaining Peer Dependencies

### Peer Interfaces
- **Controller (`8101`):** Supplies `run_id`, `TargetProfile`, `Limits`, optional `ImpactSet`, and bounded `model_suggestion_refs` to `POST /v1/plan`; retrieves sanitized `evidence_refs` via Warden and submits `POST /v1/verify`, `/v1/retest-plan`, `/v1/retest-result`, and `GET /v1/findings/{finding_id}`.
- **Discovery (`8102`):** Produces `GraphSnapshot` and `ImpactSet`. Verification expects `protected_resource` nodes, `policy` node (`fixture-ownership-policy-v1` or agreed production taxonomy), and `governed_by` edges backed by `observation_refs` with `confidence > 0`.
- **Warden (`8104`):** Authorizes and executes approved capabilities (`TestPlan`), stores immutable reviewed policies/approvals/audit trails, and serves `GET /v1/evidence/{evidence_ref}` + `/v1/health` + `/v1/capabilities` to `WardenClient`.
- **Product (`8105`):** Consumes `Finding` and `RetestResult` via Controller (never queries Verification directly or treats fixture verdicts as live findings).

### Unresolved Teammate / Integrator Decisions (Integration Pending)
1. **Wrapper keys & Graph taxonomy ratification:** Agree final `PlanInput`/`VerifyInput` wrapper keys (`target_profile`, `graph_snapshot`, `limits`, `test_plan`) and Discovery node/edge vocabulary (`protected_resource`, `governed_by`) across Prem, Mayank, and Ojayit.
2. **Live Policy & Evidence Registry:** Replace local `FixtureReview` / `fixtures` SQLite provisioning with Warden-served reviewed live policies, limits revisions, and live capability evidence schemas before setting `KESTREL_INTEGRATED_POLICY_APPROVED=true`.
3. **Canonical Approval Binding Digest:** Confirm `ResolvedScope` + `TestPlan` SHA-256 canonicalization fields against Warden's `/authorize` and `/execute` implementation.

---

## 8. Safety Restrictions & Known Limitations

- **Fixture-only verification is not live security proof:** All current end-to-end checks run against synthetic local fixtures or offline ASGI/HTTP Warden doubles (`source="test_fixture"`).
- **No external scanning or target writes:** Verification performs zero target network I/O (`WardenClient` speaks only to configured `KESTREL_WARDEN_URL` with `follow_redirects=False` and streaming byte bounds).
- **Host gaps:** Runtime tests ran on **CPython 3.13.15** on Windows (not CPython 3.12) and `docker build` was not run because Docker is absent on this host.
- **No Git history in workspace:** Prepared inside `components/verification/` for transfer onto `feature/verification` once base commit SHA is resolved.
