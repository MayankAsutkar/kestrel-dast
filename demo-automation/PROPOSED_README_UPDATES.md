# Proposed README updates (not applied)

These are suggested changes to the repository `README.md` and `integration/live_lab/README.md`, matched to
what the 2026-12-23 recording actually shows. Nothing here has been applied. Prem and Mayank should review
them before the final push.

## 1. `README.md`: add after "V5 isolated live laboratory (developer validation)"

```markdown
### Recorded live demonstration

`demo-automation/` records a continuous, real-time walkthrough of the V5 live lab (see its
[runbook](demo-automation/DEMO_RUNBOOK.md)). A full-screen Edge window is driven with native Windows input,
and OBS records it at 1920×1080, 60 fps, in a single take. The 2026-12-23 take (8 min 13 s) shows:

- the landing page and its interactive architecture, security-loop, Warden-policy and evidence sections;
- Google sign-in into the console, then the Command Center at the `lab-rev-1` baseline (completed, secure, 0 findings);
- API Inventory search and classification filter, the inferred OpenAPI projection, Knowledge Graph
  inspection, Deployment Intelligence and Warden receipts;
- a live V2 deployment that produced `lab-rev-2` (violation, 7 open findings), shown in Findings, finding
  detail and the Activity Timeline;
- a live V3 fix that produced `lab-rev-3` (secure retest, 7 findings resolved), shown in per-finding revision
  history and Retest History;
- Reports, Budget & Cost, Mission Replay, Targets & Runs and the command palette.

Coverage and technical verification: [DEMO_COVERAGE.md](demo-automation/DEMO_COVERAGE.md),
[DEMO_VERIFICATION.md](demo-automation/DEMO_VERIFICATION.md). Video files are not committed.
```

## 2. `integration/live_lab/README.md`: the Google OAuth paragraph is out of date

The current text says Google OAuth "remains disabled in the running lab (`/api/meta` reports false)". In the
recorded session, `/api/meta` reported `google_auth_enabled: true`. Google sign-in was enabled with the
local `.live-lab-local/enable-google.py` helper, and the operator signed in interactively with an enrolled
Google account. Suggested replacement sentence:

> In the 2026-12-23 recorded session, Google sign-in was enabled locally with an authorized web client and a
> single enrolled operator subject, and the operator signed in interactively before recording. This is an
> operator-run local configuration and not an independent assessment, so acceptance item A21 is unchanged
> until it is reviewed.

(Whether A21 can move from NOT ASSESSED is a decision for the owners. This proposal does not claim it.)

## 3. `integration/live_lab/README.md`: the jury-demo paragraph

The paragraph that begins "For a five-minute jury demonstration" mentions the **LIVE LAB banner**. Today's UI
polish hides that banner when the lab is healthy, and moves Live Lab and Blind Challenge out of the
sidebar. Suggested edit: replace "show eight containers and the LIVE LAB banner" with "show eight containers
and the Command Center's component-health card".

## 4. Measured transition-to-screen times (optional)

The recording measured how long each new revision took to appear on the Command Center after its deployment
event: 14.8 s for V2 and 9.5 s for V3. These include the dashboard's 5-second refresh and the cursor's
polling, so they are presentation timings. They are not Controller latencies, and they do not replace the
measurements already in the runbook.
