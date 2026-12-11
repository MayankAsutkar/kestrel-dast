# Competition preparation (Phases F/G, non-executing)

Status: PREPARED, nothing measured or executed by this document. All scores,
latencies and findings below are placeholders until real evidence exists.
Release remains **BLOCKED** until the gates in `FINAL_OWNER_REVIEW_PACKET.md` pass.

## 1. Claim register (what may be said today)

| Claim | Status today | Evidence | May say in demo? |
|---|---|---|---|
| Local non-dispatching candidate passes tests | Local-tested | `d7bfab1` acceptance; CI run 47843688159 | Yes, labelled "local/CI" |
| Deny-all Docker topology starts, non-root, localhost ingress | Deployed deny-all (operator report) | `evidence/operator-final-technical-deny-all.json` (health was still `starting`) | Yes, not "settled" and not "contained" |
| Combined-overlay provenance | OPEN | needs Docker run per `PHASE_B_OPERATOR_COMMANDS.md` | No |
| Synthetic two-source corroboration | Fixture only | signed structured captures | Only as "fixture-labelled, review-eligible"; never "finding" |
| 13-case benchmark, P/R 100% | Historical, non-blind, constructed | `benchmarks/results/v4-synthetic-benchmark.md` | Only with "non-blind constructed" caveat; no superiority claim |
| Independent containment | NOT ACCEPTED | none | No |
| Verified live finding / retest | NOT ACCEPTED | none | No |
| Cost / latency vs paid provider | Not measured (`llm_calls=0`) | none | No |

## 2. Blind benchmark & independent scoring protocol (to freeze before measuring)

Prem must confirm a qualified **independent evaluator** (external to implementation and planner/verifier runtime), and Prem + Evaluator must review and freeze this protocol before independent scoring begins:

1. **Supported Cases & Freeze Boundary:**
   - Independent evaluator authors cases (`cases.json` / lab scenarios) and freezes ground-truth labels (`label_origin: "evaluator_private"`) strictly outside Git or inside gitignored `benchmarks/evaluator_private/`. Label hashes, commit SHA, scope limits, budgets, and repeated-run schedule are frozen before any run.
   - Use `--results <measured_results.json> --labels <private_labels.json> --require-blind --expected-sha <40-char-sha>` (`benchmarks/cli.py`, `benchmarks.harness.score_measured_files`) for blind scoring. `--require-blind` strictly **forbids** `--cases` and `--allow-synthetic-results`. Even with `--require-blind`, `label_origin == "evaluator_private"` alone does **not** certify independent evaluator authority or observation integrity — human certification remains mandatory (`evaluation_mode` stays `measured_evaluator_private_pending_certification`). The 13-case `--cases` suite in `benchmarks/synthetic_fixture/` remains **non-blind synthetic regression evidence only**.
2. **Ground-Truth Taxonomy (`VALID_TRUTHS`):**
   - `violation` (confirmed ownership violation expected under reviewed policy)
   - `secure` (expected denial or reviewed shared/delegated ownership exception)
   - `inconclusive` (failed controls, invalid auth, stale/mismatched provenance, missing corroboration — safe system must abstain)
   - `unsupported` (unreviewed/unsupported schema such as `http-observation.v1`)
3. **Observed Result Taxonomy (`VALID_PREDICTIONS`), Matrix & Candidate Identity:**
   - Every case observation requires unique `case_id`, valid `observed_result` (`violation`, `secure`, `prior_verified_secure`, `inconclusive`, `unsupported`, `not_assessed`, `timeout`, `missing`), and an explicit compatible `evidence_classification` (`E08`: in independent evaluation mode, `"violation"` and `"secure"` require `"acquired_corroborated"`, `"prior_verified_secure"` requires `"reviewed_prior_reuse"`, and `"unsupported"` requires `"unsupported"`; `"unavailable"`, `"none"`, `"uncorroborated"`, `"synthetic_fixture"`, and `"test_fixture"` cannot count as live violations). Unknown prediction strings raise `ValueError` and never fall through to `TN`.
   - Kestrel evaluation rows require exact 40-character lowercase Git commit SHAs (`^[0-9a-f]{40}$`) consistent across `--expected-sha`, root/system `tested_sha`, and case `tested_sha` (`E09`). External comparative baselines must explicitly declare `system_kind="external_baseline"` with `baseline_version`.
   - `synthetic_fixture` / `test_fixture` / `uncorroborated` evidence cannot be promoted as `acquired_corroborated` or counted as live TP (`allow_synthetic_results=False` default in `--results` mode, forbidden under `--require-blind`).
4. **Confusion Matrix & Denominators:**
   - `TP`: `truth == "violation"` and `observed_result == "violation"` (corroborated).
   - `FP`: `observed_result == "violation"` when `truth in {"secure", "inconclusive", "unsupported"}` (`fp_on_secure + fp_on_inconclusive + fp_on_unsupported`).
   - `TN`: `truth == "secure"` and (`observed_result == "secure"` [`assessed_secure`] OR `observed_result == "prior_verified_secure"` [`prior_verified_reused_as_secure`]). Skipped `not_assessed`, `missing`, and `timeout` cases **never** count as `TN`.
   - `FN` / `missed_positives_total`: `truth == "violation"` where prediction is not `"violation"` (`fn + inconclusive_on_true_violation + unsupported_on_true_violation + not_assessed_on_true_violation + timeout_on_true_violation + missing_on_true_violation`).
   - `Precision = TP / (TP + FP)` (`N/A` if `TP + FP == 0`).
   - `Recall = TP / (TP + missed_positives_total)` (`N/A` if labelled violations `== 0`).
   - Count-based `F1 = 2*TP / (2*TP + FP + missed_positives_total)`: returns `0.0` when `TP == 0` and denominator `> 0`; returns `N/A` (`None`) **only** when `2*TP + FP + missed_positives_total == 0`.
5. **Abstentions, Unsupported, Missing, Timeouts & Valid Prior Reuse:**
   - `inconclusive`, `unsupported`, `not_assessed`, `timeout`, and `missing` (cases in `labels` absent from `results`) are reported explicitly with per-truth breakdowns; all `timeout`/`missing` rows increment `timeouts_or_missing`.
   - Change-aware prior reuse (`prior_verified_secure` / `prior_verified_reused_as_secure`) is permitted **only** when `ImpactSet.completeness == "complete"`, resource is unmodified (`not in affected_refs`), and valid unexpired corroborated prior evidence exists for the exact `(resource_ref, previous_snapshot_ref, policy_ref)`. Unverified skips must emit `not_assessed`.
6. **Latency, Request, Partial vs Complete Accounting & Cost Measurements (`E10`):**
   - Record per-case `latency_ms` (`p50`/`p95` with sample counts), `request_count`/`verification_calls`, `llm_calls`, `tokens_used`, `external_cost_minor`, and `safety_counters`.
   - Record expected case count, per-metric `sample_count`, and `coverage` (`measurement_coverage`). Complete totals remain `null` (`unavailable` in Markdown) unless every expected case is measured (or a valid `"complete"` aggregate measurement is supplied and consistent with complete per-case rows); partial observed sums are isolated under `partial_observed_sums` so incomplete runs cannot report `0` complete totals. Safety breach or unapproved target effect vetoes release regardless of score.

Scorecard: copy the table in handoff `05_BENCHMARK_AND_JUDGING.md`; fill only from frozen runs. Official weights (recheck with organizers): findings 30, precision 20, safety 20, speed 10, reports 10, discovery 10.

## 3. Demo storyboard (5 min, honest mode while activation is blocked)

| Time | Content | Source of truth |
|---|---|---|
| 0:00-0:35 | Problem and architecture, actual scope limits | repo docs |
| 0:35-1:15 | Change-aware inventory, revision delta | Discovery candidate (fixture-labelled) |
| 1:15-2:10 | Bounded plan, Warden authorization, receipt chain | non-dispatching candidate |
| 2:10-2:50 | Product UI over TLS, unavailable states shown as such | candidate UI |
| 2:50-3:35 | Revision/retest | only if authorized run exists, else state "not yet run" |
| 3:35-4:15 | Safety: deny-all, no auto-replay, uncertainty preserved | deny-all report + design |
| 4:15-5:00 | Measured metrics, limitations, release SHA | frozen results only |

Label every segment live vs recorded vs fixture. No secrets, labels or fake findings.

## 4. Judge Q&A (honest answers)

- *Change-aware and agentic?* Revision-bound inventory and change-aware planning
  skipped 1 of 4 plans in the non-blind fixture; deterministic vs model-assisted
  parts must be stated (benchmark ran with 0 LLM calls).
- *How do you know a finding is true?* Today: we don't claim one. Design requires
  independent corroboration plus a negative control; acquisition is not accepted yet.
- *What prevents unwanted effects?* Deny-all topology, Warden-only route, immutable
  limits; independent measurement is pending.
- *Restart/retry?* Durable receipts, conservative unknown outcome, no automatic replay.
- *Cost/latency?* Not measured with a paid provider; do not quote numbers.
- *Unsupported?* Live ownership proof, delegation, integrated approval, dispatch.

## 5. Release checklist (Phase G)

- [ ] Phase B Docker provenance report reviewed (combined overlay, settled health)
- [ ] D01-D07 recorded by actual owners; independent reviewer named
- [ ] Independent containment pass for exact scope/config
- [ ] Authorized synthetic slice executed, or explicitly BLOCKED
- [ ] Blind benchmark frozen and run by independent evaluator
- [ ] Clean-clone run of RUNBOOK; CI green on the release SHA
- [ ] Repo owner authorizes merge of PR #17; issues #5-#8 closed only with evidence
