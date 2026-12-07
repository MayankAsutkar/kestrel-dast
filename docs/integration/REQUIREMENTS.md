# Prem owner acceptance matrix

Baseline `d8ee9d17442a3851fdf0b81f6d8b1415e9c9fdc9`; test provenance and exact commands are in `components/controller/evidence/v4-local-acceptance.json`. PASS here means **local owned evidence**, never a combined release pass.

| ID | Local state | Evidence and remaining dependency |
|---|---|---|
| C01 | PASS_LOCAL / INTEGRATION_PENDING | Baseline and ancestry verified; actual endpoint inventory, D01–D07 and owner issues; candidate executable schemas and compatibility tests. Ratification and peer fixes pending. |
| C02 | PASS_LOCAL / INTEGRATION_PENDING | P-T01–P-T13 inherited regressions plus transport, DTO, readiness and orchestration tests pass. Actual dispatch stays disabled. |
| C03 | PASS_LOCAL / INTEGRATION_PENDING | Compose config, all actual image builds, running six-container deny-all topology and smoke pass. True ready state is false; independent containment pending. |
| C04 | PASS_LOCAL / INTEGRATION_PENDING | Authenticated Controller GET/control projections and event references exercised with non-forwarding fixture peers. Real Product end-to-end and deploy/retest/halt vertical slice blocked by owners. |
| C05 | PASS_LOCAL | Controller's existing concurrent, restart, uncertain, zero-budget and malformed model regressions pass; rule-only default and no provider calls. No actual provider billing claim. |
| C06 | PASS_LOCAL / INTEGRATION_PENDING | Runbook, schema export, interface inventory, decision register, owner requests and exact gate evidence present. Joint driver and G1–G10 require final combined build. |

Original V3 P-01–P-06 and P-T01–P-T13 remain the acceptance baseline. The inherited controller tests cover all thirteen P-T IDs; V4 additions specifically exercise actual peer DTO variants, wrong revisions, strict readiness, stable request correlation, unknown outcomes and conservative change impact. Fixture tests are labeled in evidence. P1 measured five local fixture runs only; no live improvement or accuracy claim. P2 is unattempted.

All G1–G10 combined-build gates are **NOT_RUN / BLOCKED** on this owner branch. In particular G1/G2 need independent Warden containment, G5/G6 real vertical slice, G7 independent budget review, G8 blind benchmark, G9 UI fresh-clone and SBOM review, and G10 release approval.
