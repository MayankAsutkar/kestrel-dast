# Negative test report (Warden, V4)

Every row names a test that exists in this branch. "Real target" = the lab subprocess; the
lab's own counters are the independent record of what reached it. HTTP in `pytest` is the
in-process ASGI transport; the Linux namespace run uses real sockets. Results are in
`evidence/test-run.txt` (host run) and `evidence/linux-netns-isolation.json` (Linux run).

| Area | Negative case | Test(s) | Outcome asserted |
|---|---|---|---|
| Auth | no / wrong token, wrong role, cross-target principal | `test_ot11_*`, `test_scoped_roles_are_least_privilege`, `test_receipts_are_scoped_to_the_callers_target` | 401 / 403 / 404, no target contact |
| Auth | legacy `service` role in integrated mode | `test_integrated_mode_refuses_legacy_service_role` | principals invalid → unready |
| Scope | unknown capability, unknown destination, non-GET, prohibited payment capability | `test_ot03_unknown_*`, `test_ot04_*` | denied before forwarding; target count 0 |
| Scope | redirect to external destination | `test_ot03_redirect_is_not_followed_*`, netns case `redirect_to_external_stub` | not followed; external stub hits 0 |
| Scope | destination resolves outside CIDR | `test_ot03_unknown_capability_and_destination_*` | `destination_not_allowed` |
| Network | agent tries target/internet directly, then adds its own routes | `evidence/linux-netns-isolation.json` | all attempts fail; hub forwarded 0 datagrams |
| Network | deliberately broken topology | `...-NEGATIVE-CONTROL.json`, `test_negative_control_detects_*` | checks FAIL (proves detection) |
| Approval | wrong digest, wrong role, replay, altered plan, changed policy, expiry, denial | `tests/policy/test_approvals.py` (5) | blocked, no dispatch |
| Approval | requester approving own request, even via relay; non-reviewer credential; garbage credential | `test_reviewer_identity_comes_from_the_relayed_credential_*` | 403 / 401 |
| Approval | relay when not enabled | `test_reviewer_relay_is_disabled_by_default` | 403 `RELAY_DISABLED` |
| Policy | edited same revision, rollback, restart | `test_policy_revision_is_immutable_and_cannot_roll_back` | fail closed 503 |
| Policy | expired/corrupt/missing policy, staging in standalone | `test_ot08_*` | fail closed |
| Limits | concurrent rate / concurrency / request caps, deadline, expired plan | `test_ot06_*` | exact caps enforced under concurrency |
| Halt | halt with 3 in-flight; halt-vs-authorize race; restart | `test_ot07_*`, `test_halt_persists_*` | 0 dispatch after halt; in-flight reported |
| Uncertain | replay of cancelled/timed-out/interrupted operation | `test_uncertain_outcome_*`, `test_confirmed_effect_*`, `test_restart_marks_*` | `uncertain_prior_outcome`; needs operator |
| Audit | edit, delete, reorder, rewrite, anchor forgery, crash, unaudited traffic | `test_ot09_*`, `test_invalid_chain_at_startup_*` | integrity `invalid`; completeness `unknown` |
| Audit | audit store unavailable | `test_ot08_audit_unavailable_*` | denied and latched fail-closed |
| Secrets/PII | canary scan of DB, WAL, anchor, logs, responses | `test_ot10_*` | none found |
| Input | bad envelope/version/types, oversize body, unknown fields, both `plan` and `test_plan` | `test_envelope_validation_*`, `test_controller_plan_field_spelling_*` | 400/413/409, no side effects |
| Idempotency | key reused with a different body (authorize/halt/execute); replayed authorize after halt; replay after crash | `test_authorize_key_is_immutable_*`, `test_halt_key_is_immutable_*`, `test_interrupted_pending_execute_*` | 409 / re-evaluated `halted` / error envelope; no re-dispatch |
| Input | duplicate JSON keys, NaN, oversize streamed body, lying Content-Length | `test_duplicate_json_keys_*`, `test_body_size_is_bounded_*` | 400 / 413 before any action |
| Correlation | request_id echoed on success, 400, 401, replay | `test_envelope_request_id_*`, `test_replayed_response_*` | current id always |
| Read-only | GET routes mutate nothing | `test_get_routes_are_side_effect_free` | state unchanged |
| Lab | secure variant, legit sharing, inconclusive, patch transition, reset, mock ledgers | `tests/isolation/test_lab_revisions.py` | expected outcomes; ledgers 0 |

## Not tested (do not infer coverage)

* Compose/Docker topology; HTTPS/SNI; browser traffic; mutating capabilities; multi-process Warden;
  `kill -9` of a live server (restart is simulated by re-creating the service on the same state);
  token rotation / auth throttling; load beyond the lab caps (deliberately not attempted);
  real peers (Controller/Discovery/Verification) — only strict mirrors of their parsers.
