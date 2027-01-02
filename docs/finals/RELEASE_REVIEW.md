# Release review and rollback

The technical checks below were completed on 2 January 2027 by the author of the changes with an AI coding assistant. They are not independent approval, and this page records no sign-off. The results are in the [final release report](../../FINAL_RELEASE_REPORT.md).

## Review status

| Area | Technical check completed | Still open |
|---|---|---|
| Controller and evidence | Combined verdicts, one transaction per case update, receipt matching, interruption and restart. Older records without trusted evidence stay readable and cannot be approved. | Independent approval. |
| Warden and lab | No Warden file or execution limit differs from main at `4e844f4`. Stops reach a run and its linked runs. Request totals and audit checks match. | Decide which runs with additional checks can satisfy A12, A13, A19 and A20. No linked result may be removed to obtain a fixed-profile pass. |
| Product and identity | Operator and viewer rights, 409 replies to stale and duplicate decisions, required dismissal notes, redaction and approved ticket downloads. | Confirm that a viewer may read an approved ticket, as the current policy allows. Decide how to reconcile old journals that match no record. They stay read-only until then. |
| Discovery | Route identity, repeated records, missing owners, sample-only references and the OpenAPI export. An inferred path is never shown as evidence of legitimate use. | Independent approval. |
| Evaluation | Label coverage, time limits and individual run identities in the archived evaluation. Runs with additional checks cannot enter that score. | Approve a combined evaluation with independent labels before making a new accuracy or timing claim. |
| Presentation | Navigation, evidence labels, keyboard focus, layouts at emulated zoom, reports and tickets. | Check 125–200% native zoom and a screen reader. Repeat a cold rehearsal once the environment is approved. Bind the 62-check proof and five screenshots to one session and record its shutdown. |
| Repository | Every merged parent, the code changed since `8eb594f`, and all five remote jobs on `992b180`. | Repeat the remote jobs on the exact commit that is merged. GitHub requires no passing checks on `main` today and shows no review requirement, so confirm branch enforcement. Get approval from someone other than the author before merging. |
| Direct demo mode | Entry without sign-in, refusal of other origins, the access label, stop and approval. Off by default and limited to the local machine. | Decide whether to use it for the finals. Anyone at that machine gets operator access. |
| Frozen demonstration | The combined code works with the judge challenge runner and the probe in local runs without Docker. | The [runbook](../integration/JUDGE_PRESENTATION_RUNBOOK.md) treats main at `4e844f4` as frozen. Agree to reopen it before merging, then rebuild and rehearse. |
| Organizer | No local check can settle these questions. | Confirm whether offline evidence, a lab or staging is required, the permitted scope and data, evidence retention and scoring. Settle A21 identity verification and the undefined A23 criterion with named reviewers. |

A source review does not authorize a live operation.

## Rollback plan

1. **Before a merge**, leave the integration worktree in place and pause adoption. Both original worktrees and source refs are intact. Inspect `git log -1 backup/finals-main-8eb594f` and `git log -1 backup/finals-fix-04acc7d`. Compare with `git diff --stat 4e844f4 integration/finals-release`, where `4e844f4` is main before this change.
2. **For a clean comparison**, use a separate unused directory and a new local branch based on `4e844f4`. Example command below. This leaves all review work and the original checkouts intact.

   ```powershell
   git worktree add -b review/pre-integration ../kestrel-pre-integration 4e844f4
   ```

3. **After a merge**, first identify its exact integration commit on the destination and verify parent order. Use an owner-reviewed revert PR on a new branch from that destination. For a normal merge retain its pre-merge first parent. For a squash revert the squash commit. Include subsequent fixes if they landed separately. Re-run the same regression suites and review any conflicts manually. Do not rewrite shared history.
4. **Data compatibility** · No existing lab database was migrated by this review. For any later authorized adoption, preserve a consistent database snapshot, sidecar files, logs, audit records, image digests and code SHA before startup. Retain post-change records separately on rollback. Test recovery on a copy with the matching application version. Never point older code at a newer active journal or remove tables to make it start.
5. **Acceptance after rollback** · Recheck case counts and original evidence references, role restrictions, approval history, audit integrity, disabled production state and the two browser checks. The original main revision has known verdict failures. Returning to that revision restores its limitations and cannot constitute release approval.
