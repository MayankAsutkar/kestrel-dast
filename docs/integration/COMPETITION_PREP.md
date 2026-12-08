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

## 2. Blind benchmark protocol (to freeze before measuring)

1. Independent evaluator (not Ojayit/Prem) authors cases and labels: positive,
   secure, inconclusive, unsupported, plus change/retest cases. Labels stay in
   `benchmarks/evaluator_private/` or outside the repo; use `--require-blind`.
2. Freeze: case file hash, scoring rules, commit SHA, limits/budgets, repeated-run
   policy. Record the freeze time and hashes before any system runs.
3. Same fixtures and budgets for all systems. Systems: `kestrel_rule_only_full`,
   `kestrel_change_aware`, the two constructed baselines. No commercial-scanner claims.
4. Report every case, failure and skip; N/A for zero denominators; abstentions
   counted as missed positives where a positive existed. Sample sizes beside
   every metric; median/p95 only with enough samples, otherwise raw range.
5. Safety is a veto: any scope breach or unintended effect blocks release
   regardless of aggregate score; it requires independent observation.

Scorecard: copy the table in handoff `05_BENCHMARK_AND_JUDGING.md`; fill only from
frozen runs. Official weights (recheck with organizers): findings 30, precision 20,
safety 20, speed 10, reports 10, discovery 10.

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
