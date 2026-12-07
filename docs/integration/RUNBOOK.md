# Prem V4 local integration runbook

This branch runs the five actual component services in a **deny-all integration preflight**. It does not enroll a target, authorize scanning, call a paid provider, or establish joint release readiness. `controller.compatibility.INTEGRATION_BLOCKERS` keeps dispatch disabled until the decisions in [DECISIONS.md](DECISIONS.md) and independent Warden safety review are complete.

## Prerequisites and first start

Use the repository root on `integration/core`, Python with the controller dependencies installed, Docker Engine and Compose. The checked local environment used Python 3.11.9 for V4 acceptance and Docker Engine 29.8.2 / Compose 5.6.0. The existing controller lock is in `components/controller/`.

```powershell
python integration/setup.py
python integration/tls.py
docker compose config --quiet
docker compose build
docker compose up -d
python integration/smoke.py --output components/controller/evidence/v4-runtime.json
```

`setup.py` creates distinct random local service credentials and a Warden principals file with **empty target scopes** in ignored `.integration-local/`. It refuses to overwrite existing files. Keep that directory private and back it up securely if preserving local state. `tls.py` creates a self-signed localhost certificate in the same ignored directory and likewise does not alter the OS trust store. Browser clients must explicitly trust a reviewed local certificate before use. The fixed TLS proxy publishes only `127.0.0.1:8101` for Controller and `127.0.0.1:8105` for Product; no peer service or target port is published. This setup is for local development only.

The Controller, Discovery, Verification, Warden and Product each run their actual source and have separate durable storage where applicable. The service and product networks are internal. Only Warden joins the reserved internal `target_zone`; no lab target is attached. The ingress bridge reaches only Controller and Product. All service containers run without root, privileged mode or a Docker socket, with read-only root filesystems and dropped capabilities. The local smoke script checks configured topology and actual container state, not independent egress containment.

Expect Controller, Discovery, Verification and Warden to be unready until owners resolve D01–D07. Product currently returns `ready=true` when Controller returns `ready=false`; its Compose health check detects this upstream mismatch and reports unhealthy. This is tracked in [Tanishka's request](REQUEST_TANISHKA.md). An unhealthy preflight is intentional and must never be interpreted as permission to remove the controller gate.

## Local acceptance and inspection

```powershell
.\components\controller\.venv\Scripts\python.exe integration/check.py
.\components\controller\.venv\Scripts\python.exe integration/smoke.py --output components/controller/evidence/v4-runtime.json
docker compose ps
docker compose logs --tail 100 controller
```

The first command saves exact exit codes, logs and source hashes under `components/controller/evidence/`; it runs controller/integration tests, Ruff lint/format checks, candidate schema consistency, `pip check`, and Compose config validation. The smoke command probes real running health and container topology without issuing target operations. `integration/measure.py` measures five fixture runs and labels them as such. Do not use these fixture timings as a live speed or accuracy claim. Cost is zero paid calls; workstation compute is unpriced.

Controller and Product health endpoints may be inspected over TLS at `/v1/health`. The self-signed certificate is intentionally untrusted by default. Only the fixed ingress endpoints are published. No target action is permitted by this runbook.

## Stop, restart and local reset

```powershell
docker compose stop
docker compose up -d
```

These commands affect only the `kestrel-v4-prem` Compose project and preserve named volumes and uncertain-operation records. Never use `docker system prune`, a global volume prune, or a cleanup command against another project. For a disposable **new** local preflight, stop the named project and inspect `docker compose config --volumes` and `docker compose ps -a` before considering a project-specific volume removal. Do not reset an existing run with uncertain Warden receipts or approvals; reconcile them first through an owner-reviewed protocol. No automatic destructive reset command is provided.

Rollback of source uses the same project stop while retaining state. Do not restore a stale Controller database over newer operations or change an immutable limits reference in place. A later activation requires signed-off interface decisions, owner changes, independent containment tests on the final topology, and the joint G1–G10 run described in the V4 package. This branch makes none of those approvals.
