# Prem V4 integration checkpoint

Branch: integration/core. Baseline: d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9.
Origin and all five ancestors verified. No peer files are writable by this workstream.
V3 text SHA256: 1df4c2bcc08c6b95dfa9953a60c10558d7ea01ef1d1beca0ed59e41b351f4892.

2026-12-06 baseline controller: 75 tests and 7 subtests passed, Python 3.14.7,
11.42 seconds, one FastAPI/httpx deprecation warning. Initial restricted run
failed to create temporary database/pytest directories; unrestricted rerun passed.
Docker Desktop server 29.8.2, Compose v5.6.0 available.

Audit findings: Discovery only supports offline fixtures and uses capitalized
request aliases; Verification uses test_plan/model_suggestion_refs/readiness;
Warden uses test_plan and X-Request-ID for correlation. Controller had incompatible
request names and generated a new correlation ID for idempotent retries.

Local owner implementation complete: explicit baseline adapters, stable correlation,
fail-closed integrated dispatch gate, immutable limits registry, conservative change
impact, candidate schemas, real DTO compatibility tests, private Compose with
deny-all configuration, TLS ingress, runbook and owner handoff. All six local
acceptance commands passed: 89 tests, 7 subtests, Ruff lint/format, schema
consistency, pip check and Compose validation. All five actual service images
built. Six-container deny-all smoke passed, with Product's false ready response
recorded as D06. Five fixture trials measured; no speedup claim. No live target
activity or paid provider calls. No owner approvals are inferred.
