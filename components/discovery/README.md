# Kestrel Discovery

Mayank's offline API inventory component for the proposed v1.0 wire contract. It consumes component-local synthetic route metadata and builds a role-labelled inventory, evidence graph, durable snapshots, revision diffs and an inferred OpenAPI preview.

## Run locally

Run from `components/discovery/` with Python 3.12.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-test.lock
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python demo.py
.\.venv\Scripts\python capture_demo.py
.\.venv\Scripts\python -m discovery.api
```

Both demos use the actual HTTP application through an in-process ASGI client. The capture demo runs a fixed read-only journey through a synthetic app, normalizes the recorded requests and builds two snapshots. It records stage durations and peak traced Python allocations. The service binds to `127.0.0.1:8102` by default. Set environment variables from the examples in `.env.example` through your shell. Snapshots and idempotency records persist in the configured state directory. Standalone assumes a single trusted local caller. Integrated V1 peer routes (`/v1/discover`, `/v1/impact`, and snapshot reads) require the distinct `KESTREL_SERVICE_TOKEN` provisioned to Controller; missing integrated configuration fails closed. Health and capabilities remain unauthenticated diagnostics, and candidate routes retain their separate scoped authorization. The Dockerfile runs the loopback service inside its container and requires a separate review for any deployment exposure.

## Contract subset

| Route | Result |
|---|---|
| GET /v1/health and GET /v1/capabilities | Standalone readiness and capability manifest |
| POST /v1/discover | Builds and persists a snapshot from selected fixture evidence references |
| POST /v1/impact | Compares observations between two same-target snapshots |
| GET /v1/snapshots/{snapshot_ref} | Returns a stored snapshot |
| GET /v1/snapshots/{snapshot_ref}/openapi | Returns an inferred OpenAPI preview |

POST requests use `schema_version`, `request_id` and `data` in the JSON envelope, with an `Idempotency-Key` header. The discover body uses `run_id`, `TargetProfile`, `Limits`, and `approved_observation_refs`. See `fixture_requests.py` for a working request. Capture normalization uses relative paths and infers numeric placeholders only after distinct values appear at the same position within the same method and path shape. It discards raw paths and query values, and reports evidence references for unresolved one-off numeric paths. It runs against the fixed fixture app from the demo, with no public ingestion route. Each normalized or authored fixture observation supplies its synthetic identity, role, HTTP method, declared path template, field names, UTC time and evidence reference. Distinct methods, versions and declared templates have distinct endpoint references. Declared templates are preserved in inventory. Ambiguous equivalent templates are omitted from the OpenAPI projection.

Impact compares observed role, identity and field-name signatures, with stable method-and-template references scoped to the fixture target. Fixture diffs are partial and missing history yields unknown completeness. Event data only identifies the fixture comparison scope. Reusing a fixture event ID with conflicting metadata returns HTTP 409. The standalone service does not authenticate deploy events or schedule jobs.

Captured traffic supplies the latest observed visit within the fixture journey. Inventory keeps reachability, auth exposure, sensitive data categories, version risk and ownership unknown when evidence is absent. An empty category list means no categories were supplied. Observed roles describe fixture metadata. Capability references remain empty. Synthetic evidence labels and source records are stored alongside each snapshot.

## Scope and release status

This component runs on captured synthetic HTTP observations and offline fixture metadata. Live collection, raw HAR/JS ingestion, Warden communication, autonomous DAST, producer/consumer inference, and historical zombie/shadow classification are outside this delivery. Integrated mode returns 503. The service has no outgoing target client. The OpenAPI preview has no server addresses, credential values or inferred field types.

Final integration review added duplicate-field, non-finite-number and malformed
JSON rejection to the bounded request parser. These checks do not turn this
offline service into an integrated observation client. Warden's current
observation does not carry an independently reviewed run revision; D01/D05/D07
must be resolved before integrated Discovery can become ready.

See `evidence/discovery-report.md` for the recorded verification and limitations. The team contract freeze, baseline SHA and release checks remain integration items.

## Add to the existing repository

On your team's agreed `feature/discovery` branch, copy this bundle's `components/discovery/` into the repository root. Review the diff and stage the owned component path. The repository's other components and shared root files are outside this bundle.
