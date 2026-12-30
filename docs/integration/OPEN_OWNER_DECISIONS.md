# Open owner decisions

Recorded 24 Dec 2026 (IST) against `main` at `dc9491d` (PR #28 merge). This file records decisions that are still open. It approves nothing, changes no gate and does not alter any acceptance criterion. Dispatch, integrated approvals, `controller.compatibility.INTEGRATION_BLOCKERS` and `production_activation=false` are unchanged.

## Current acceptance record

The latest recorded live-lab acceptance is session `6c6ee0eb97f14a3eb07ae6c396164a2e`, built from clean implementation `dafe88a` (the PR #28 head, with the same tree as `dc9491d`). Its result is **22 PASS, 1 FAIL, 2 NOT ASSESSED**.

| Item | Status | Recorded reason |
|---|---|---|
| A01 | FAIL | Controller, Discovery and Verification are separate lab adapters, not the original service implementations. |
| A21 | NOT ASSESSED | Live Google OAuth is not configured. |
| A23 | NOT ASSESSED | `owner_review_required`: no qualifying runtime assertion or approved evidence. |

The Product's `ui/data/evaluation-summary.json` takes this matrix from that session, and its `acceptance_source` field records the file digest. Detection and safety figures there remain the frozen `6504ef1` evaluation from session `c57415c3`.

## Decisions required

| ID | Decision | Facts | Owners |
|---|---|---|---|
| OD-1 | **Define A23.** | No written definition of A23 exists in the repository. Until PR #28 it was an unconditional `True`; it is now NOT ASSESSED by design (`integration/live_lab/evidence_contract.py`, `a23_review_entry`). Owners must record its intent, its pass criterion and what counts as qualifying evidence: a runtime assertion, and/or a signed review record with reviewer, date and reviewed SHA. Implementation follows only after that, keeping NOT ASSESSED as the default. | All component owners; the independent reviewer if A23 is safety-related |
| OD-2 | **A21 Google OAuth enablement.** | The OIDC client code and its contract tests are on `main`, and OAuth is disabled by default. These are needed before A21 can be assessed: a project-owned Google web client with the exact callback registered; a reviewed way to enable it for a lab session (the current helper is local and gitignored); an evidence-based A21 check in place of the fixed value; and a decision on whether an enrolled Google subject maps to a **viewer** or an **operator** token. The lab README asks for viewer enrollment, but one local V5 session mapped the subject to operator. | Tanishka (Product), Prem (Controller tokens), Google Cloud project owner |
| OD-3 | **A01 scope.** | Either integrate the original services, which depends on D03 and D05 ratification, or record that the lab adapters are the accepted demonstration architecture for the hackathon track. A01 stays FAIL for production either way. | Prem, Mayank, Yasharth, Ojayit |
| OD-4 | **Name the independent reviewer.** | D01–D05 and D07 each require independent review ([FINAL_OWNER_REVIEW_PACKET.md](FINAL_OWNER_REVIEW_PACKET.md)). No reviewer is named. | All owners |
| OD-5 | **Ratify D01–D07.** | Every row is PENDING_OWNER_REVIEW. See [FINAL_OWNER_REVIEW_PACKET.md](FINAL_OWNER_REVIEW_PACKET.md) and [DECISIONS.md](DECISIONS.md). | As listed in the packet |
| OD-6 | **D03 attestation trust.** | Warden authorization attestation is verified with a pinned shared HMAC key. Owners must either accept that shared-secret trust explicitly or require asymmetric signing before independent acceptance. | Prem, Ojayit, Yasharth + independent reviewer |
| OD-7 | **Disposition of issues #5–#8.** | See below. | Prem, plus the issue owners Mayank, Yasharth, Ojayit and Tanishka |
| OD-8 | **Branch protection settings on `main`.** | See below. | Repository administrator |

## Issues #5–#8

GitHub history, read on 24 Dec 2026:

| Issue | Owner | History |
|---|---|---|
| [#5 Discovery](https://github.com/MayankAsutkar/kestrel-dast/issues/5) | Mayank | Closed 11 Dec; reopened 12 Dec to match the recorded "Keep OPEN" note; closed again 23 Dec 23:39 IST, reason `completed`, with no comment. |
| [#6 Verification](https://github.com/MayankAsutkar/kestrel-dast/issues/6) | Yasharth | Same sequence. The owner's last comments (8 and 10 Dec) say "Keep OPEN". |
| [#7 Warden](https://github.com/MayankAsutkar/kestrel-dast/issues/7) | Ojayit | Same sequence. Reopening comment: key custody and rotation, the approved lab overlay and independent containment remain. |
| [#8 Product](https://github.com/MayankAsutkar/kestrel-dast/issues/8) | Tanishka | Same sequence. Reopening comment: D06 approval and a deployed Docker/Nginx HTTPS browser check remain. |

All four 23 Dec closures came three minutes after the PR #28 merge. None of the remaining items in the reopening comments has been accepted, and `INTEGRATION_BLOCKERS` still lists D01–D05 and D07. A `completed` closure therefore reads as resolution that has not happened. [CLOSEOUT_STATUS_2026-12-12.md](CLOSEOUT_STATUS_2026-12-12.md) records the issues as OPEN; it is a dated historical record and is left unchanged.

**Recommendation (choose one):**

1. Reopen #5–#8 until their listed items are accepted. This is consistent with the owner packet.
2. Or keep them closed but change the reason to `not planned`. Add a comment to each saying the submission work is finished and production gates are not resolved, and link one tracking issue for D01–D07 and OD-1 to OD-8.

Either way, closing as `completed` should wait for the evidence named in each issue. No issue state was changed while preparing this record.

## Branch protection on `main`

The authenticated account (`Prem7105`) has push, triage and pull permission but not admin, so the detailed protection endpoint returns 404. That 404 is a permissions result and is not evidence either way. Endpoints readable without admin show:

| Source | Observed |
|---|---|
| `GET /repos/{repo}/branches/main` | `protected: true`, `protection.enabled: true`; `required_status_checks.enforcement_level: off`, with no required contexts |
| `GET /repos/{repo}/rulesets` | none |
| `GET /repos/{repo}/rules/branches/main` | no effective rules |
| Commits on `main` | `ddf8153`, `130375e` and `3bec912` were pushed directly to `main` with no associated pull request. `dafe88a` and `dc9491d` came through PR #28. |

So `main` has classic protection enabled. It requires no status checks, and it did not stop direct pushes from this account. Whether pull-request reviews are required, whether administrators are exempt and whether force pushes are blocked can only be confirmed by an administrator.

**Recommendation for the administrator:**
- Require pull requests with at least one approving review.
- Require the five `Core integration local acceptance` jobs as status checks.
- Block force pushes and deletion.
- Apply the rules to administrators.
- Enable secret scanning and private vulnerability reporting, which [SECURITY.md](../../SECURITY.md) assumes.

## Documentation notes not changed here

- `components/verification/evidence/verification-report.md` contains absolute `file:///D:/Downloads/...` links that work only on the original author's machine. It also has two `../../benchmarks/synthetic_fixture/` links, and `components/verification/evidence/handoff.md` has a `../../benchmarks/results/v4-synthetic-benchmark.json` link. These three resolve under `components/` and are one `../` short: the targets exist at the repository root. They are historical evidence records and were not edited.
- `demo-automation/PROPOSED_README_UPDATES.md` uses root-relative links inside a fenced proposal meant for the root README. They resolve correctly once placed there.
