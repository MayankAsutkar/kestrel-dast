# Controller Contract V1 coverage audit

Source: `D:\TBO\01_CONTRACT_V1.md`, Controller-owned routes and transport conventions. The final local suite passed 75 tests and 7 subtests. This audit does not establish compatibility with actual teammate services.

| V1 route | Request data / response data | Auth | Implementation / tests | Local result and limitation |
|---|---|---|---|---|
| GET `/v1/health` | none / mode, revision, contract version, readiness | Public | `api.py:health`; `test_api.py` | V1 envelope. Readiness checks identities, unexpired limits, peers and worker liveness after startup. |
| GET `/v1/capabilities` | none / capabilities, mode, revision, version, readiness | Public | `api.py:capabilities`; `test_api.py` | Returns honest local capability list; real service compatibility unverified. |
| POST `/v1/targets` | `TargetProfile` / target_ref, readiness | operator + target | `api.py:register_target`, `contracts.py`; `test_api.py`, `test_contract_coverage.py` | Strict input, expiry and scope checks. |
| POST `/v1/events/deploy` | `ChangeEvent` / event_id, duplicate | deployer + target | `api.py:deploy`, `contracts.py`; `test_api.py`, `test_acceptance_api.py` | Authenticated source, replay and conflict tested. |
| POST `/v1/runs` | target_ref, revision, limits_ref, optional event_id / run_id, status | operator + target | `api.py:start_run`, `contracts.py`; `test_acceptance_api.py` | Fixture lifecycle; production limits resolution needs agreement. |
| GET `/v1/runs/{run_id}` | none / run record | viewer + target | `api.py:read_run`; `test_acceptance_api.py` | Authorized and cross-target reads tested. |
| GET `/v1/runs/{run_id}/events` | after_seq / bounded RunEvent page | viewer + target | `api.py:events`, `orchestration.py:list_events`; `test_acceptance_api.py` | Persisted monotonic fixture events, 100-item bound. |
| POST `/v1/runs/{run_id}/halt` | reason_code / status, halt_ref | operator + target | `api.py:halt`, `orchestration.py:halt`; `test_orchestration.py`, `test_durable_approval.py` | Halt and uncertain inflight handling tested; real Warden behavior unverified. |
| GET `/v1/runs/{run_id}/usage` | none / UsageRecord | viewer + target | `api.py:usage`, `model_runtime.py`; `test_acceptance_api.py`, `test_model_pipeline.py` | Rule-only and persisted TST fixture usage tested; no billed spend. |
| GET `/v1/runs/{run_id}/inventory` | none / GraphSnapshot | viewer + target | `api.py:inventory`, `orchestration.py`; `test_acceptance_api.py` | Validated fixture snapshot; real peer compatibility unverified. |
| GET `/v1/runs/{run_id}/findings` | cursor / bounded Finding page | viewer + target | `api.py:findings`; `test_acceptance_api.py`, `test_contract_coverage.py` | Fixture cursor page and invalid cursor 400 tested; stored result decoded before slicing. |
| GET `/v1/findings/{finding_id}` | none / Finding | viewer + target | `api.py:read_finding`; `test_acceptance_api.py` | Fixture lookup, target scope and ID collision handling. |
| POST `/v1/findings/{finding_id}/retest` | revision, limits_ref / run_id, status | operator + target | `api.py:retest`, `contracts.py`; `test_acceptance_api.py`, `test_orchestration.py` | Requires fresh revision and authorization; real policy evidence unverified. |
| GET `/v1/runs/{run_id}/audit` | cursor / AuditRecord page and verification | viewer + target | `api.py:audit`, `contracts.py`; `test_contract_coverage.py` | Strict record/run validation and cursor forwarding; real audit integrity unverified. |
| GET `/v1/runs/{run_id}/approvals` | cursor / Approval page | viewer + target | `api.py:approvals`, `contracts.py`; `test_approvals.py`, `test_contract_coverage.py` | Strict record/target validation and cursor forwarding; fixture state persists. |
| POST `/v1/approvals/{approval_id}/decision` | decision, plan_digest, reason_code / Approval | reviewer + target | `api.py:approval_decision`; `test_approvals.py`, `test_durable_approval.py` | Authenticated fixture reviewer, binding, replay and scheduler resumption tested; integrated delegation fails closed. |

Errors, including 404/405 router errors, use the Contract V1 envelope. POST response JSON echoes a validated request ID; its independently generated `X-Request-ID` header prevents injection. Duplicate JSON keys and wrong contract versions reject before mutation. `test_contract_coverage.py` originally exposed approval/audit cross-scope peer data leaks; strict response DTOs and binding checks now reject them, with negative regression tests.

Response DTO coverage remains selective. Peer compatibility, Warden's independent authorization and audit completeness require live integration. Contract V1 has no authoritative execution status reconciliation endpoint; uncertain real operations stay stopped until an agreed verifiable process exists.
