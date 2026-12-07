# Requirement matrix (V4 Ojayit / Warden)

Status: PASS / PARTIAL / NOT_RUN / BLOCKED. "Local" = this component with its own lab; no real peer
was run. Nothing here is `INTEGRATED_VERIFIED`. Priority: P0 unless marked.

| ID | Requirement (V4 prompt) | Implementation | Test / evidence | Status |
|---|---|---|---|---|
| P0-1 | Audit policy, auth, validation, scope, network, limits, approval, halt, audit, evidence; run baseline | audited all of `warden/`; baseline 70/70 + ruff clean before changes | `evidence/test-run.txt` | PASS |
| P0-2a | D01 service auth + real operator/reviewer identity | scoped roles; legacy `service` refused when integrated; reviewer = own credential | `test_scoped_roles_*`, `test_integrated_mode_*` | PASS (Warden side) |
| P0-2b | D02 immutable policy/limits revisions + expiry | revision pinning by digest, rollback refused, expiry on bundle/limits/plan/approval | `test_policy_revision_*`, `test_changed_limits_*` | PASS |
| P0-2c | D03 run/identity/plan/policy/limits binding; no caller flags | existing canonical binding re-verified; authorize+execute both recompute | `tests/policy/test_approvals.py`, unit binding tests | PASS |
| P0-2d | Approval nonce / durable state / authenticated reviewer delegation | approvals durable, single-use; relay proposal off by default | `test_reviewer_*` | PARTIAL (relay needs Prem + independent review) |
| P0-2e | D04 operation receipts / reconciliation; uncertain never auto-replayed | `op_key`, `uncertain_prior_outcome`, receipts + operator reconcile | `test_uncertain_*`, `test_confirmed_effect_*`, `test_restart_marks_*` | PASS (endpoints need ratification) |
| P0-2f | D05 sanitized evidence schemas compatible with peers | shape fixed; schema `http-observation.v1` only | `tests/contract/` (mirrors) | PARTIAL — **BLOCKED** on ownership schema + plan_digest (see decisions D05) |
| P0-3 | Documented lab scope, no privileged container / Docker socket | `docs/lab-scope-register.md`; compose hardening (unverified) | doc review only | PARTIAL (no independent review) |
| P0-4 | Deny-by-default, bounded requests, redirect-safe, rate/concurrency/deadline, replay, halt, durable audit, redacted evidence, observer | pre-existing and re-run; observer extended (source IPs, ledgers) | `docs/negative-test-report.md`; `evidence/linux-netns-isolation.json` | PASS locally |
| P0-5 | Synthetic lab: vulnerable/secure/legit/inconclusive, controlled revisions, mock-only effects, no real integration, reset | lab variants, shared + held fixtures, `/__lab/patch`, ledgers, reset | `tests/isolation/test_lab_revisions.py` | PASS |
| P0-5b | Held-out labels owned by independent evaluator | none in this component by design | n/a | NOT_RUN (evaluator's job) |
| P1 | Reviewable extra mock-only invariants after safety review | **not implemented** (ownership probe waits on D05) | — | NOT_RUN |
| P1 | Bounded fault / restart / audit completeness with observer | existing fault, restart, circuit-breaker tests; netns audit completeness `verified` | `test_ot08_*`, `test_ot09_*`, netns run | PASS locally |
| P1 | Support application revision change without widening scope | lab patch bumps revision; policy scope unchanged; evidence carries revision | `test_vulnerable_secure_*` | PASS |
| W01 | Original V3 local gates | O-T02–O-T12 PASS locally; O-T01 PASS on Linux namespaces only; **O-T13 NOT_RUN** | `docs/negative-test-report.md` | PARTIAL |
| W02 | Policy/limits binding, authenticated reviewer, durable idempotency, uncertain semantics; independent review before real integration | as P0-2 | tests above | PARTIAL (review pending) |
| W03 | Isolated lab, mock-only, controlled revisions, safe config, **reproducible Docker setup** | all but Docker; netns script is the reproducible setup actually run | `scripts/netns/` | PARTIAL (Docker NOT_RUN) |
| W04 | Observer evidence of isolation + denials; local vs final topology distinguished | `linux-netns-isolation.json` + negative control; final topology explicitly NOT_RUN | evidence files | PARTIAL |
| W05 | Audit integrity/completeness, halt, bounded recovery, evidence schema compatible or exact blocker | audit/halt/recovery PASS; schema: exact blocker recorded | tests + decisions D05 | PARTIAL |
| W06 | Scope register, negative report, safety review, limitations, e-stop runbook, handoff, independent sign-off | all written; **sign-off NOT_RUN** (no self-certification) | `docs/`, `evidence/` | PARTIAL |
