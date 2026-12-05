# Implementation and acceptance traceability

Status: **LOCAL_READY; INTEGRATION_PENDING**. All P-T01-P-T13 local synthetic acceptance tests passed. The final full suite, Docker build/image inspection/content checks, non-root container runtime, restart persistence, fresh installation and dependency audit passed; see `test-report.md` and `final-docker-verification.txt`. Contract V1 is the authorized local working specification. Standalone fixtures are not proof of integrated Kestrel safety or actual findings.

| Work | Implementation | Main tests | Boundary or remaining agreement |
|---|---|---|---|
| P-01 service | `controller/api.py`, `contracts.py` | `test_api.py`, `test_contract_coverage.py` | Real peer schema compatibility and deployment credentials need integration review. |
| P-01 peers | `controller/peers.py`, `doubles.py` | `test_peers.py`, `test_durable_approval.py` | Doubles are synthetic and never forward target traffic. |
| P-02 durable lifecycle | `controller/orchestration.py`, `reconciliation.py` | `test_orchestration.py`, `test_reconciliation.py` | Real uncertain execution remains stopped without authoritative reconciliation. |
| P-03 pipeline | `controller/orchestration.py`, `peers.py` | `test_acceptance_api.py`, `test_model_pipeline.py`, `scripts/demo.py` | Fixture-origin findings are never real verified vulnerabilities. |
| P-03 approvals | `controller/api.py`, `orchestration.py`, `doubles.py` | `test_approvals.py`, `test_durable_approval.py` | Integrated reviewer delegation is not agreed and fails closed. |
| P-04 budgets | `controller/budgets.py`, `model_runtime.py` | `test_budgets.py`, `test_pricing.py`, `test_model_runtime.py` | Fixture pricing is artificial; paid dispatch disabled. |
| P-05 bounded model | `controller/redaction.py`, `models.py`, `model_runtime.py`, `orchestration.py` | `test_models.py`, `test_redaction.py`, `test_model_pipeline.py` | Only local deterministic provider is enabled. |
| P-06 Product API | `controller/api.py`, `contracts.py` | `test_api.py`, `test_acceptance_api.py`, `test_contract_coverage.py` | See route-level audit in `contract-coverage.md`. |
| Packaging | `pyproject.toml`, `requirements.lock`, `Dockerfile`, `.dockerignore`, `README.md` | Fresh venv, build, image content and container runtime checks in `test-report.md`, `final-docker-verification.txt` | Local checks passed; lock lacks artifact hashes. |

## P-T01 through P-T13 local acceptance matrix

The requirement wording is from `D:\TBO\02_PREM_CONTROLLER.md`. The test paths identify relevant assertions. Each local gate had direct assertions in the final 75-test suite (plus 7 subtests); the pass applies to the independent synthetic environment only.

| Gate | Exact local requirement | Direct evidence | Current result |
|---|---|---|---|
| P-T01 | Contract round trip and wrong version; reject invalid requests before mutation | `test_contract_coverage.py`, `test_api.py`, `test_peers.py` | Passed: final local suite (75 tests + 7 subtests) |
| P-T02 | Duplicate deployment/start yields same run or explicit conflict and no duplicate job | `test_api.py`, `test_orchestration.py`, `test_acceptance_api.py` | Passed: final local suite (75 tests + 7 subtests) |
| P-T03 | Full fixture orchestration consumes typed peer results and labels fixture origin | `test_acceptance_api.py`, `test_orchestration.py`, `scripts/demo.py` | Passed: final local suite (75 tests + 7 subtests) |
| P-T04 | Repeated GET creates no jobs or paid calls | `test_acceptance_api.py`, `test_model_pipeline.py` including repeated model-run reads | Passed: final local suite (75 tests + 7 subtests) |
| P-T05 | Halt, retry and restart are bounded and truthful; no dispatch after halt, no uncertain replay | `test_orchestration.py`, `test_durable_approval.py` including halt during pending approval, `test_reconciliation.py` | Passed: final local suite (75 tests + 7 subtests) |
| P-T06 | Unavailable/incompatible integrated peer cannot trigger fixture fallback | `test_peers.py`, `test_api.py` | Passed: final local suite (75 tests + 7 subtests) |
| P-T07 | Concurrent budget claims remain within hard cap | `test_budgets.py` thread and process tests | Passed: final local suite (75 tests + 7 subtests) |
| P-T08 | Reconciliation keeps actual, reserved and uncertain distinct; settlement is idempotent | `test_budgets.py`, `test_pricing.py`, `test_model_runtime.py` | Passed: final local suite (75 tests + 7 subtests) |
| P-T09 | Zero/exhausted budget prevents paid dispatch and uses bounded explicit fallback | `test_models.py`, `test_model_runtime.py`, `test_model_pipeline.py` | Passed: final local suite (75 tests + 7 subtests) |
| P-T10 | Malicious metadata cannot alter policy or disclose protected fields | `test_redaction.py`, `test_models.py`, `test_contract_coverage.py` | Passed: final local suite (75 tests + 7 subtests) |
| P-T11 | Unauthorized control/read denied; cross-target isolation | `test_api.py`, `test_acceptance_api.py`, `test_approvals.py`, `test_contract_coverage.py` | Passed: final local suite (75 tests + 7 subtests) |
| P-T12 | Model failure or malformed output rejects safely or continues rule-only | `test_models.py`, `test_model_runtime.py`, `test_model_pipeline.py` | Passed: final local suite (75 tests + 7 subtests) |
| P-T13 | Retest uses new revision, fresh policy/evidence and never deploys a fix | `test_orchestration.py`, `test_acceptance_api.py` | Passed: final local suite (75 tests + 7 subtests) |

P0 includes rule-only orchestration, budget enforcement, and bounded synthetic local proof. All mandatory local gates passed. Optional P1 provider integrations and model evaluation remain unimplemented; they are not authorized for paid dispatch. P2 expansion is not claimed. The integration-only agreements above remain separate from local gate outcomes.
