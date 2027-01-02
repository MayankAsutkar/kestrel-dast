# Kestrel finals demonstration

**Five minutes · one refund · three recorded revisions**

> A travel booking can return a successful response while its ledger gives back more than the agency paid. We can show the difference, the evidence an engineer needs to fix it and the separate evidence required to close the case.

## Set up before the audience arrives

Use only the approved synthetic laboratory or a redacted recording of that laboratory. Confirm the permitted presentation format with the organizers. A recorded walkthrough and an operational demonstration are different claims. For a live lab, follow the team's [presentation runbook](docs/integration/JUDGE_PRESENTATION_RUNBOOK.md). This guide covers recorded material.

- For an available authorized lab session, sign in privately as a viewer. In **Retest History → Verdict per revision**, open the reports for `lab-rev-1`, `lab-rev-2` and `lab-rev-3` in order. Keep the V2 refund finding, Warden and Evaluation views ready. Check that the three run IDs are distinct and belong to the same session. Use the short IDs actually on screen.
- Check the saved build, base commit, local changes flag, selected revision, run ID, timestamps and evidence references. State any missing fields. Never attribute an earlier evaluation's build to the demonstration. Check the recorded audit and acceptance state separately for each run.
- Prepare offline copies of the three redacted report downloads and one finding's ticket Markdown if available. Verify that the PDFs open, review their content privately and keep the files local. A report can be reviewed without making a decision. An operator must confirm the current observation before anyone can download a high or critical ticket. A viewer may inspect an existing draft. Leave all unrelated accounts, credentials, logs and developer tools off screen.
- Rehearse once without network access. Start a timer and agree on a handoff cue at 150 seconds. If any source is unavailable, use the fallback below. No new deployment or target traffic is needed for this route.

The figures below come from the approved synthetic scenario. Match them to the selected records before speaking. If a run differs, explain the actual result. Legacy records may lack the newer audit fields. Show the gap and withhold sign-off.

## Timed route

| Elapsed seconds | Show | Say or demonstrate |
| --- | --- | --- |
| 0–40 | **Command Center** and V1 report | Name the environment, session and build. Explain the refund rule. In the recorded baseline, payment covers the fare and cumulative refunds stay within the amount paid. Point to the unaffected control. Scope a secure result to the seven reviewed checks. |
| 40–90 | **Deployment Intelligence** and **Activity Timeline** | Follow the deployment event into the Controller. Discovery compares observations across revisions. Impact evidence is partial, so the lab repeats the bounded suite. Warden mediates permitted requests. Verification checks the resulting evidence. Product presents the findings. Three of these roles use dedicated lab implementations. |
| 90–155 | **Retest History → lab-rev-2** and **Findings → refund** | Show the V2 violation and the ledger comparison below. Match the revision to one check, one control and their evidence and receipt references. Explain the critical severity, sample Payments team assignment and remediation. Use **Open local ticket** to show the draft and its decision history if available. Its acceptance criteria require a fresh verified result. |
| 155–215 | **Retest History → lab-rev-3** | Compare the corrected cumulative refund with V2. Point to a different run ID and fresh evidence references for the check and control. Show the original evidence in the finding history. The recorded scenario has seven V2 findings and seven V3 resolutions. The current findings catalogue may already show resolved status while the V2 report preserves the original violation. |
| 215–265 | **Warden Safety Center**, report audit section and **API Inventory** | Compare the selected run's request count, cap, receipts and audit result. Explain what happens if any of these disagree. Show a recorded halt outcome if available and label its session. Explain why a route referenced by a script still needs traffic evidence. |
| 265–300 | **Evaluation** and the V2 report download | State the sample size, who owned the labels, how latency was measured and the limits below. Offer to explain the judge-seeded lab challenge. A new seed changes combinations of known fixtures. Finish with the engineering decision to reconcile the ledger and require new evidence before closure. |

## The refund comparison

All amounts are synthetic minor units. The scenario does not establish a currency, a number of refund transactions or any customer loss.

| Observation | Fare | Paid | Cumulative refund | Above payment |
| --- | ---: | ---: | ---: | ---: |
| V2 affected booking | 12,000 | 12,000 | 15,000 | 3,000 |
| V2 unaffected control | 9,000 | 9,000 | 0 | 0 |
| V3 corrected booking | 12,000 | 12,000 | 3,000 | 0 |

The V2 excess is **15,000 − 12,000 = 3,000**, or **25%** of the paid amount. A booking with a payment below its fare would have a different problem even if the refund were small. Check both conditions. The suggested remedy is to enforce a cumulative cap in the ledger and reconcile payment against fare before fulfillment. A reviewer can approve or reject the local draft. Closure still depends on a new accepted retest.

## Read the evidence aloud

1. Identify the selected deployment and the business rule. Distinguish completed execution, rule result, audit integrity, evidence completeness and final acceptance.
2. Trace a redacted evidence reference to its role and receipt. Compare the request totals with the matching per-run audit attempts and results. A missing record, incomplete audit or interrupted run requires review. It cannot close an accepted finding.
3. Show an authentic stop outcome only when one is available. In the separate historical safety summary the halt recorded zero in flight and the subsequent attempt received HTTP 409. That observation belongs to its own historical record. The active lab control is restricted to operators.
4. State the boundary of the measurement. The [historical summary](components/product/ui/data/evaluation-summary.json) at `6504ef1` contains 28 developer-labelled decisions across four configurations, with 13 true positives, 15 true negatives and no recorded binary errors. The 6.54-second median is event to first confirmed finding across **three positive runs**. Independent evaluation and a production latency guarantee remain outstanding.
5. If asked about readiness, keep the separate historical acceptance snapshot at `dafe88a` distinct. It records 22 passes, A01 failed and A21/A23 unassessed. The Controller, Discovery and Verification roles use lab adapters. Production dispatch remains disabled.

## Backup order

1. Use the saved V1–V3 redacted reports, a redacted rehearsal video if one was prepared and the matching ticket. Announce the recording date and build. The optional `demo-rehearsal.webm` is a private session artifact, outside the committed source.
2. If those files are unavailable, walk through the table above and the checked-in [historical evaluation](components/product/ui/data/evaluation-summary.json). Label the table as the fixture scenario. The aggregate file cannot reconstruct a particular V2 receipt or establish current acceptance.
3. If the UI needs explaining, use the [standalone fixture screenshots](components/product/evidence/screenshots/final/README.md) as interface illustrations. They cannot substantiate a live run. The supplied browser regression also uses mocked outcomes.
4. If the environment degrades, state which step was unavailable and stop there. Keep all release gates intact. Do not substitute a public website, real account, customer data or an unrelated session.

The [lab guide](integration/live_lab/README.md) documents the historical rehearsal and adapter boundary. The [acceptance code](integration/live_lab/acceptance.py) defines the separate evidence checks. Use the [judge questions](JUDGE_QA.md) for follow-ups.
