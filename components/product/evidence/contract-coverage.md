# Contract V1.0 coverage — product

| Controller route | Product use | DTO validated | Fixture double | Tested |
|---|---|---|---|---|
| `GET /v1/health` | controller status, mode check (5 s cache) | `Health` | yes (`standalone_fixture`) | yes |
| `GET /v1/capabilities` | shown on `/api/meta` | `Capabilities` | yes | yes |
| `POST /v1/targets` | Onboarding | `TargetProfile` → `TargetRegistered` | yes | yes |
| `POST /v1/events/deploy` | **not exposed** (CI-only) | — | yes (deployer role) | yes (404/405 via product) |
| `POST /v1/runs` | Start run | `RunRequest` → `RunStarted` | yes | yes |
| `GET /v1/runs/{id}` | all run pages | `Run` | yes | yes |
| `GET /v1/runs/{id}/events?after_seq` | Live scan, reports | `Page[RunEvent]` + order/run binding | yes | yes |
| `GET /v1/runs/{id}/inventory` | Inventory, graph | `GraphSnapshot` | yes (404 before DISCOVER) | yes |
| `GET /v1/runs/{id}/findings?cursor` | Findings | `Page[Finding]` | yes (page size 2) | yes |
| `GET /v1/findings/{id}` | Finding detail, ticket | `Finding` | yes | yes |
| `POST /v1/findings/{id}/retest` | Retest | `RetestRequest` → `RunStarted` | yes (new revision required) | yes |
| `GET /v1/runs/{id}/usage` | Cost console | `UsageRecord` | yes | yes |
| `GET /v1/runs/{id}/audit?cursor` | Warden console, reports | `AuditPage` + run binding | yes (real sha256 chain) | yes |
| `GET /v1/runs/{id}/approvals?cursor` | Warden console | `Page[ApprovalSummary]` | yes | yes |
| `POST /v1/approvals/{id}/decision` | Approve / deny exact digest | `ApprovalDecisionRequest` → `Approval` + binding check | yes | yes |
| `POST /v1/runs/{id}/halt` | Emergency halt | `HaltRequest` → `HaltResult` | yes (`halted` / `uncertain`) | yes |

Not in V1 (shown as unsupported):
- inferred OpenAPI;
- RetestResult records;
- evidence bodies;
- halt in-flight count;
- listing runs.

Error envelope codes handled:
- from the controller: `unauthenticated`, `denied`, `not_found`, `conflict`,
  `invalid_schema`, `dependency_unavailable`, `version_mismatch`;
- product-side: `invalid_upstream`, `controller_mode_mismatch`, `csrf_failed`,
  `invalid_request`.
