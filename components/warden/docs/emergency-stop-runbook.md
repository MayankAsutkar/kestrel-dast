# Emergency stop runbook (Warden)

A stop **prevents new dispatch and cancels in-flight HTTP calls**. It cannot undo effects a target
already performed; in-flight calls are recorded as `cancelled_outcome_unknown` and become
*uncertain receipts* that block automatic replay (decision D04).

## 1. Stop one run (fastest, no restart)

```powershell
# operator token required (role operator); controller/service roles may also halt their own runs
curl -s -X POST http://127.0.0.1:8104/v1/runs/<run_id>/halt `
  -H "Authorization: Bearer $env:OPERATOR_TOKEN" -H "Idempotency-Key: halt-<unique>" `
  -H "Content-Type: application/json" `
  -d '{"schema_version":"1.0","request_id":"r-halt","data":{"reason_code":"operator_stop"}}'
```
Response `data`: `halt_ref`, `status: "halted"`, `in_flight_count`. Measured on the dev host:
halt call 5.9–11.8 ms, next dispatch refused in 5.7–10.3 ms, 0 requests reached the target after
the halt (`evidence/halt-measurements.json`; in-process ASGI, order-of-magnitude only).
Ordinary test runs leave that file untouched. To refresh it deliberately, run
`KESTREL_WARDEN_WRITE_EVIDENCE=1 python -m pytest tests/integration/test_limits_halt.py`.

## 2. Stop everything

Same call with `run_id` = `*` (operator role only). Persistent: survives restarts; it is stored in
the Warden DB and checked inside the atomic dispatch reservation.

## 3. Hard stop (process or host)

1. Stop the Warden process/container. In-flight requests end; no new traffic can leave because
   only the Warden has a route to the target zone.
2. If the target zone must be cut independently, remove the Warden's target-side interface /
   disconnect the `target_zone` network (Compose: `docker network disconnect`; the netns test shows
   the agent zone has no path without the Warden).
3. On restart the Warden marks anything that was in flight `interrupted` (uncertain) and never
   resumes it.

## 4. After a stop

1. `GET /v1/runs/<run_id>/audit/verification` — integrity must be `valid`; `completeness`
   `verified` only if the target-side observer count was available.
2. `GET /v1/runs/<run_id>/receipts` — list `uncertain` operations. A human checks the target
   (lab: `/__lab/observer/counters`, `/__lab/observer/ledger`) and reconciles each with
   `POST .../receipts/<receipt_id>/reconcile` (`no_effect_confirmed` | `effect_confirmed`).
3. A halted run stays halted. Continue with a **new** `run_id` after review; do not delete halt rows.
4. If `/v1/health` reports `fail_closed` (audit failure): review, then
   `python -m warden.admin clear-fail-closed --state-dir <dir>` — only after integrity is `valid`.
5. Lab reset: `POST /__lab/reset` (observer token). Real systems: never reset; reconcile instead.

## 5. Who can do what

| Action | Roles |
|---|---|
| halt a run | operator, controller (own targets), service (legacy) |
| halt all (`*`) | operator |
| reconcile a receipt | operator |
| decide an approval | reviewer (never the requester) |
