# Component-owner review and rollback

These items remain open for the team. Local regression results are recorded in the [integration report](../../INTEGRATION_REPORT.md). A source review does not authorize a live operation.

## Review checklist

- [ ] **Controller and evidence owner** · Check the combined record decisions, one transaction per case update, strict receipt bindings, interruption and restart behavior. Confirm legacy records without trusted evidence stay readable without gaining approval.
- [ ] **Warden and lab owner** · Compare the exact candidate to `8eb594f`. Confirm unchanged Warden and execution limits. Review root and child stop acknowledgements, per-run totals and deployment-wide accounting. Define which combined records can satisfy A12, A13, A19 and A20. No linked result may be removed to obtain a fixed-profile pass.
- [ ] **Product and identity owner** · Verify operator and viewer rights. A viewer may read a current approved ticket under the existing policy. Decisions and stops require an operator. Check the 409 response to stale and duplicate finding decisions, required dismissal notes, redaction and approved draft retrieval. Agree how to handle unmatched old journals. Preserve them as read-only until reconciled.
- [ ] **Discovery owner** · Compare route identity, sample-only references, repeated identities, missing owner and usage fields, and OpenAPI export against selected records. Check that an inferred path is never presented as evidence of legitimate activity.
- [ ] **Evaluation owner** · Inspect label coverage, time boundaries and individual run identities. The archived fixed profile cannot score linked work. Decide on a separately reviewed combined evaluation before making a new accuracy or timing claim.
- [ ] **QA and presentation owner** · Review the combined navigation, evidence labels, keyboard focus, 125–200% native zoom, screen reader behavior, ticket and report PDFs. Repeat a cold rehearsal only after the profile and environment are approved. Bind the current 62-check proof and five screenshots to one session and record predecessor shutdown.
- [ ] **Repository owner** · Review both parents and follow-up commits. Check required remote jobs on the proposed SHA and branch enforcement before merging. Publishing requires separate authorization. The current task authorized local changes only.
- [ ] **Organizer liaison** · Confirm whether offline evidence, a lab or organizer staging is required, permitted scope and data, evidence retention and scoring rules. Resolve A21 identity verification and the undefined A23 criterion with named reviewers.

## Rollback plan

1. **While local**, leave the integration worktree in place and pause adoption. Both original worktrees and source refs are intact. Inspect `git log -1 backup/finals-main-8eb594f` and `git log -1 backup/finals-fix-04acc7d`. Compare with `git diff --stat backup/finals-main-8eb594f integration/finals-release`.
2. **For a clean comparison**, use a separate unused directory and a new local branch based on `backup/finals-main-8eb594f`. Example command below. This leaves all review work and the original checkouts intact.

   ```powershell
   git worktree add -b review/pre-integration ../kestrel-pre-integration backup/finals-main-8eb594f
   ```

3. **If a future PR has been merged**, first identify its exact integration commit on the destination and verify parent order. Use an owner-reviewed revert PR on a new branch from that destination. For a normal merge retain its pre-merge first parent. For a squash revert the squash commit. Include subsequent fixes if they landed separately. Re-run the same regression suites and review any conflicts manually. Do not rewrite shared history.
4. **Data compatibility** · No existing lab database was migrated by this review. For any later authorized adoption, preserve a consistent database snapshot, sidecar files, logs, audit records, image digests and code SHA before startup. Retain post-change records separately on rollback. Test recovery on a copy with the matching application version. Never point older code at a newer active journal or remove tables to make it start.
5. **Acceptance after rollback** · Recheck case counts and original evidence references, role restrictions, approval history, audit integrity, disabled production state and the two browser checks. The original main revision has known verdict failures. Returning to that revision restores its limitations and cannot constitute release approval.
