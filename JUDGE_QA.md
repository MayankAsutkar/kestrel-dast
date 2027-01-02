# Kestrel finals questions and answers

Use the selected report for claims about a run. The [frozen evaluation summary](components/product/ui/data/evaluation-summary.json) and [lab guide](integration/live_lab/README.md) are historical sources. The [five-minute walkthrough](DEMO_GUIDE.md) uses an approved synthetic travel application.

## Architecture and business value

**1. What does Kestrel add when a team already monitors HTTP failures?**

A successful response can still contain a booking from another agency or show a refund above the amount paid. Kestrel compares the returned values and authorization context to an explicit business rule, then preserves evidence for the engineer responsible for a fix.

**2. Which part of this is autonomous?**

In the lab an authenticated deployment event initiates a bounded sequence of discovery, verification and recording. Fixed checks remain mandatory. Optional suggestions are limited to a reviewed list and cannot determine a verdict. People define policy and scope, decide on high and critical tickets and review release evidence. The historical benchmark recorded zero model calls.

**3. Which components actually run in the demonstration?**

The lab uses the original Warden and Product packages with dedicated [Controller](integration/live_lab/controller.py), [Discovery](integration/live_lab/discovery.py) and [Verification](integration/live_lab/verification.py) implementations. They share portions of the Warden and Product contracts. The three peer implementations and their evidence assumptions differ from the original components.

**4. Why does every change still run the full reviewed set?**

The inventory comparison is partial. An authorization decision can change without a new route or field. Repeating the small reviewed suite preserves coverage. Selective execution would require evidence that relevant changes and dependencies are reliably identified.

**5. Which travel risks do the seven rules cover?**

They check booking ownership, fare and refund integrity, expired sessions, a sensitive profile marker, restricted ledger access, search filter handling and resource selection. Specific controls make each meaningful in this fixture. Coupon abuse, supplier callbacks and comprehensive privilege escalation remain outside this demonstration.

**6. Does a search finding establish SQL injection or a resource finding establish code execution?**

No. The evidence shows a broader synthetic search result or a restricted resource returned by an approved fixture. It says nothing conclusive about the database engine, command execution or general server-side request forgery.

## Validity, financial interpretation and triage

**7. How was the refund discrepancy calculated?**

The recorded V2 scenario has 12,000 paid and 15,000 cumulatively refunded. The excess is 3,000 minor units, 25% of payment. The unaffected control has 9,000 paid and zero refunded. The V3 refund is 3,000 against 12,000 paid, leaving zero excess. The fixture establishes neither a currency nor actual loss.

**8. How do you distinguish underpayment, excess refund and a fare mismatch?**

Compare payment to fare and cumulative refund to payment separately. A 12,000 fare with 10,000 paid and 3,000 refunded has a 2,000 shortfall and zero excess. Both conditions can also occur together. Payment above fare is a mismatch that the current minimum-payment rule alone cannot establish as overcharging. A zero denominator leaves the corresponding percentage unavailable.

**9. Why is the refund case critical while the search case is medium?**

The refund case violates a ledger boundary with potential direct financial exposure. The search evidence shows an expanded result set with no demonstrated payment effect. These severities come from a reviewed synthetic catalogue and require reassessment against the real service's business context.

**10. What prevents a broken fixture from producing a false positive?**

Verification checks identity and policy bindings, evidence digests, expected synthetic identifiers and control observations. Missing or conflicting evidence can yield an inconclusive result. The Controller separately checks execution and audit records before accepting changes to the finding catalogue. A fixture can still omit real-world failure modes.

**11. How do you prevent one successful rule from masking another failure?**

The [shared dashboard logic](components/product/ui/js/logic.js) aggregates the seven required categories. In a completed run, a confirmed violation takes precedence. Missing, invalid, duplicate or conflicting rows preclude an all-clear. The UI tests cover all 128 secure/violation combinations. Execution status remains visible for stopped and incomplete runs.

**12. What if the security check succeeds but the audit fails?**

Keep the observed result for review and withhold acceptance. The [audit reconciliation](integration/live_lab/run_review.py) checks evidence, receipt and audit bindings. An incomplete observation cannot close an accepted case. A controller restart also leaves interrupted work incomplete until reviewed.

**13. What evidence closes a finding?**

A later accepted run must return a secure result for the same rule with fresh evidence. [Finding history](integration/live_lab/finding_history.py) retains the opening observation, each accepted recurrence, resolution references and subsequent reopenings. A ticket decision has no authority over closure.

**14. How do repeated findings avoid duplicate engineering work?**

In the single-target lab a stable finding ID maps to one local ticket. Each high or critical decision is associated with the relevant violation run. A new violation requires its own review. Generalizing the identity across customers and applications would require explicit tenant and resource boundaries.

**15. Can a reviewer silently reverse a decision?**

The [local ticket ledger](integration/live_lab/handoff.py) accepts an operator decision once per ticket and violation run. The ticket endpoint accepts an identical retry without a second entry. The finding decision endpoint returns a conflict on a second decision. A conflicting decision or stale run is rejected. The reviewer is known by role only. Named reviewers, independent approval and tamper-resistant external retention remain future requirements.

**16. Can judges inspect older evidence after many deployments?**

The interface can request an older run by ID and page through finding observations. The ticket export shows up to ten recent observations and thirty recent decisions, with explicit bounds. Old records may lack newer fields. A missing historical record stays unavailable.

## Safety and evidence quality

**17. Who can communicate with the target?**

The isolated [Compose topology](compose.live-lab.yaml) places Warden between the service and target networks. The approved lab uses synthetic identities and read-only capabilities. Historical isolation checks are developer observations. An independent review of any new environment would still be needed.

**18. How is request load bounded?**

The recorded lab configuration specifies a 30-request and 30-step budget per run, 12 requests per second and a three-second request timeout. A historical budget exercise refused attempt 31 with HTTP 429. Read the selected deployment policy before quoting its limit. The 29 requests in the historical fixed run exclude any additional linked work, which has separate receipts and limits.

**19. Can a viewer halt work or change a ticket?**

No. The Controller checks the authorized operator role. The normal active-run dashboard exposes the halt control to an operator. A request enters a stopping state while acknowledgement is pending. The recorded time, remaining checks and available receipts matter more than the button press.

**20. Does a valid audit chain prove that every request was logged?**

No. Integrity and completeness are distinct. The Controller reconciles expected observations, actual receipts, forward attempts, results and per-plan references for the selected run. The chain-wide count is a different quantity. Missing mandatory verification or inconsistent records prevent acceptance.

**21. What happens when a dependency returns HTTP 200 but says it is unready?**

The lab checks the expected payload for each peer, including Warden's own readiness envelope. An explicit false value, incompatible structure, timeout or unavailable dependency means the lab cannot claim readiness.

**22. Are you storing customer information in reports?**

The approved lab uses synthetic data. The [exporter](components/product/ui/js/lab_report.js) selects bounded reference types, amounts, timestamps and reviewed explanations. It excludes raw requests, arbitrary peer messages and credentials. Keep the resulting files private. This design has not been certified for customer data.

**23. Can a PDF establish evidence authenticity by itself?**

No. PDF, Markdown and JSON are unsigned local projections. Use the deployment identity, build metadata, receipt IDs and evidence references to reconcile a report with the retained source. A digest in a report alone does not authenticate the sender or storage system.

**24. Can the system approve risky behavior if a critical draft is accepted?**

No. Draft review affects only the local record. The permitted scope, Warden checks, operator permissions and integrated release restrictions remain independent. The lab provides no mechanism to authorize external testing through a ticket.

## Measurement and transferability

**25. What exactly was evaluated in the 28-case result?**

The historical developer-run build `6504ef1` used four configurations of a known synthetic application. Each contributed seven rule decisions. The sample contains 13 true positives, 15 true negatives, zero false positives, zero false negatives and zero inconclusive decisions. The 28 decisions are clustered within four configurations.

**26. How do you calculate precision, recall and F1?**

Precision is `TP / (TP + FP)`. Recall is `TP / (TP + FN)`. F1 is `2TP / (2TP + FP + FN)`. All three equal 1.00 for that historical binary sample. A zero denominator is undefined. Incomplete evaluation evidence prevents a headline score. Report the counts and coverage alongside any rate.

**27. Does zero observed false positives imply a zero false-positive rate elsewhere?**

No. There were only 15 negative decisions and the team controlled both the application and the labels. Real agencies, suppliers, exceptions and data distributions may differ. A credible external estimate needs independent labels, representative negatives, failure cases and enough independent trials.

**28. Does letting judges choose a seed make the challenge blind?**

A seed selects a combination of known lab cases. The team still owns the fixture and decision rules. The checked-in challenge record is pending and unscored. An independent result would require separate control over scenario selection, labels, evidence custody and scoring.

**29. How do two evaluations in one session stay separate?**

The [evaluation code](benchmarks/evaluation_v5.py) associates a distinct evaluation ID with exact run records. It validates provenance, decision identities and measurements, rejects duplicates and surfaces incomplete inputs. Do not use the latest dashboard window as the population for an evaluation.

**30. What did the historical 6.54 seconds measure?**

The median from deployment receipt to the first confirmed finding among three positive runs was 6,538.357 ms. Verification completion, the first finding, dashboard presentation and total evaluation duration are different boundaries. Three observations cannot substantiate a production tail-latency guarantee.

**31. Can a separate browser timing be added to that median?**

No. It belongs to another session and measurement method. A presentation time requires a matching run and a recorded display observation. Leave the value unavailable when those are missing.

**32. Are browser regression cases additional evidence of detector accuracy?**

No. [The browser check](Kestrel_UI_Check.cjs) supplies known results to the actual frontend. It tests presentation and state handling. Detection requires independently justified observations and labels.

## Inventory, deployment and economics

**33. How do you decide whether an API is active, shadow or zombie?**

The bounded lab uses navigation, script references, prior observations, retirement markers and observed reachability. A script reference indicates a candidate for review. Establishing undocumented legitimate use or inactivity over 30–90 days requires appropriately scoped traffic history. Keep ownership, authentication and data sensitivity unknown unless supported.

**34. Can engineering use the inferred OpenAPI file as a complete contract?**

It is an inventory aid. The projection describes observed method and route combinations and includes evidence references. It cannot establish every schema, authorization rule, client or version. A second small fixture is useful evidence of bounded discovery across two layouts, with no guarantee of broader coverage.

**35. What does the historical acceptance matrix say?**

The separate `dafe88a` record has 22 passes, one failure and two unassessed checks. A01 fails because of the three lab implementations. A21 lacks a demonstrated Google sign-in. A23 lacks agreed acceptance criteria. The counts describe a prior session and are separate from the historical detection score.

**36. Why can a quick demonstration succeed while full acceptance fails?**

The [acceptance matrix](integration/live_lab/acceptance.py) has additional prerequisites, including same-session failure evidence for A13, the expected 29 reconciled requests under the 30-request cap and timing sample for A19, a bound evaluation archive for A20 and a named predecessor shutdown record for A24. A19 establishes no speed target. Missing or failed required checks prevent a successful validation exit.

**37. Is the demonstration ready for an organizer's platform or production?**

The current evidence supports a bounded synthetic workflow only. Original service integration, environment-specific approval, review of the evidence contract, safety validation and independent acceptance remain unresolved. Confirm whether the organizer accepts a team-run lab, supplies staging or requires both. Production release restrictions remain in place.

**38. Will this design scale to hundreds of services?**

That has not been measured. The current lab uses SQLite, a bounded catalogue, recent-run pages and indexed observation history. A larger system would need measured queue delay, storage growth, isolated tenants, access controls, retention policy and failure recovery. Preserve enforcement and per-service budgets when evaluating any scaling proposal.

**39. What would a pilot cost?**

The checked-in planning estimate rounds to INR 9,600 per month for 100 deployments, about INR 96 per deployment. Its compute, engineering/support and storage/monitoring lines total INR 9,598 before rounding. It excludes one-time costs and GST. This is a historical planning assumption. Validate it with current pricing and measured utilization before budgeting.

**40. Does zero model spend mean the lab is free?**

The historical run recorded zero external model charges. It consumed compute and operator time. [Earlier fixture measurements](docs/integration/COST_REPORT.md) did not assign rates to workstation or labor usage. Cost per independently verified finding remains unknown.

**41. What would you prioritize next?**

First settle the original-service evidence contract and agree on the organizer's environment and judging inputs. Then collect independently labelled controlled examples, verify safety and recovery with the same build, and measure end-to-end reporting latency. A pilot decision should follow that evidence and the remaining owner reviews.
