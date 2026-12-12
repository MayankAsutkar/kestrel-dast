# KESTREL closeout status — 2026-12-12

> **Historical snapshot:** The status below reflects the pre-publication check
> and is superseded by the publication reconciliation at the end of this file.

This record reconciles the local final candidate with the GitHub state observed
before the local GitHub CLI credential was revoked. It does not grant release
approval or enable integrated execution.

## Candidate and repository state

| Item | Verified state |
|---|---|
| Default branch | `feature/controller` at `698a74ae7b435ec2c2cd8a0f5b4c4f3c79b37105` (`Feature/UI redesign`, PR #24) |
| PR #22 | Open draft, `security/hardening-de5eecf` at `3d7318a889b5bf6c6658cc83c84989773d8d00d2`; no submitted reviews; five remote CI jobs passed on this source SHA |
| PR #23 | Open draft, `feature/ui-redesign` at `c89d4427f656a07c9ef4383665165118ec37c9ac`, based on stale `integration/final`; no submitted reviews or CI results |
| PR #24 | Merged to `feature/controller` at `698a74ae7b435ec2c2cd8a0f5b4c4f3c79b37105`; its redesign baseline is already integrated |
| Local candidate | `closeout/final-candidate`, `ddb1e04550bc7d2944da8ba3367b0fe6c9ad15ff`; includes the PR #22 security changes, UI refinement commit `c89d442`, playback test `502eabc`, and fresh browser evidence. It has not been pushed or reviewed. |

The original dirty workspace was left untouched. The closeout candidate is in
the isolated `Kestrel-closeout` worktree.

## Issues #5–#8 reconciliation

GitHub currently reports Issues #5–#8 as `CLOSED` with reason `COMPLETED`,
but the latest comments by Yasharth explicitly say **Keep OPEN** and list
remaining acceptance work. The issue state therefore overstates completion.
Reopen these issues and update their bodies after GitHub write authentication
is restored; do not close them based only on the owner approval supplied in
this closeout request.

| Issue | Technical work in the candidate | Still required before closure |
|---|---|---|
| [#5 Discovery](https://github.com/MayankAsutkar/kestrel-dast/issues/5) | Integrated V1 peer routes require a distinct service token; missing integrated configuration fails closed. Existing V1.1 work remains opt-in and synthetic. | Mayank/Ojayit: approved enrollment and deployment provenance. Independent safety reviewer: genuine observation-source independence and egress/containment acceptance. Ratify D01/D05/D07. |
| [#6 Verification](https://github.com/MayankAsutkar/kestrel-dast/issues/6) | Existing provenance, digest, revision, retest-order and unsupported-evidence checks retained; current tests pass. | Yasharth: owner confirmation of contract. Independent reviewer: acquisition and D01/D02/D03/D05 review. Independent evaluator: blind `evaluator_private` run on frozen SHA. No evaluator result is claimed. |
| [#7 Warden](https://github.com/MayankAsutkar/kestrel-dast/issues/7) | Existing scoped roles, immutable limits, receipts, reconciliation and halt restrictions retained; integrated execution remains blocked. | Mayank/Ojayit: key custody/rotation and combined-overlay Docker provenance. Independent safety reviewer: egress, effect, halt/recovery and D01–D05/D07 acceptance. |
| [#8 Product](https://github.com/MayankAsutkar/kestrel-dast/issues/8) | Controller token validation precedes bounded session allocation; sessions rotate, enforce idle and absolute expiration, and remain server-side. UI provides fresh Edge evidence and explicit synthetic/unavailable states. | Mayank/Yasharth: deployed HTTPS/Nginx browser test on the frozen combined SHA, including genuine `CandidateEvidence`, rejected sessions and mobile. Prem's stated D06 owner approval is recorded in chat but does not replace this deployment test. |

The referenced Mayank runtime JSON `cda37869…` remains absent from the checked
workspaces and has not been independently verified. Existing deny-all operator
evidence is historical and lacks the combined overlay hash and source provenance.
No blind evaluation or independent containment report exists in the available
evidence package.

## Local verification on the final candidate

- `integration/check.py`: **PASS_LOCAL_GATES**, six of six checks; Controller + integration suite **169 passed, 1 skipped, 7 subtests passed**; Ruff check/format, contract export, pip consistency and Compose configuration all passed. Evidence is in the ignored local directory `.audit-tmp/final-evidence/` and records candidate SHA `ddb1e04550bc7d2944da8ba3367b0fe6c9ad15ff`.
- Product backend: **138 passed**; Product Ruff check passed.
- Discovery: **13 passed**; Ruff check passed. A broader `ruff format --check discovery tests` reports seven pre-existing files would be reformatted; the service's required Ruff check passes, and no unrelated bulk formatting was applied.
- Verification: **156 passed**.
- Warden: local suite passed on Windows; Linux namespace-only cases are not independently exercised by this host run.
- Node UI: **22 passed**.
- Edge Playwright: **12 passed**, including public landing, synthetic demo, command palette, login boundary, console routes at desktop/tablet/mobile widths, and presentation/replay interactions. Browser errors and failed requests were empty in the lab-metrics record.
- Compose: both `docker compose -f compose.yaml -f compose.candidate.yaml config --quiet` and the integration gate passed. Docker runtime/build validation was **not run**: the local `com.docker.service` was stopped and could not be started, including after an authorized elevated attempt.

Edge lab results at 1440×900, standalone synthetic fixture: LCP 304 ms,
CLS 0.00656, JavaScript transfer 635,609 bytes, 3D bird bundle 609,768 bytes,
CPU task time 0.623 s over the sampled interval, and reported JS heap 5.47 MB.
The 108 ms click-to-assert result is a scripted test duration, **not INP**;
144 RAF callbacks/second is render-loop telemetry, **not measured display FPS**.
No real-user metrics are available. Fresh screenshots are under
`components/product/evidence/screenshots/`.

## Remaining sequence and owners

1. **Prem / repository operator:** reauthenticate GitHub CLI after the exposed
   GitHub CLI OAuth credential was revoked; then push this exact candidate and
   create/update a draft PR. The push is not yet complete.
2. **Independent code reviewer:** review the combined security/UI candidate and
   submit a genuine GitHub review. PR #22 and #23 had no reviews at the time of
   the remote-state check.
3. **Mayank / authorized deployment operator:** start Docker Desktop with
   appropriate host permissions, rebuild using both Compose files, record the
   exact source SHA, image digests and combined-overlay configuration hash, and
   execute only the deny-all deployment checks.
4. **Independent safety reviewer:** provide genuine D01–D07 / egress and
   containment review for the exact frozen deployment artifacts. Do not enable
   target dispatch as part of this closeout.
5. **Independent evaluator:** run the authorized blind evaluation against the
   frozen candidate without exposing evaluator labels to implementation work.
6. **Mayank/Yasharth/Prem owners:** reopen and correct Issues #5–#8, record the
   actual D01–D07 owner decisions, and close each issue only after its listed
   evidence is present.

Google OIDC remains design-only and configuration-required; no OAuth backend,
identity mapping or genuine Google login is implemented. Integrated active
DAST remains safety-blocked. No merge, release, or production-readiness claim
is made by this record.

## Publication reconciliation (2026-12-12)

### Verified GitHub state

| Item | Current state |
|---|---|
| Default branch | `feature/controller` at `698a74ae7b435ec2c2cd8a0f5b4c4f3c79b37105` |
| PR #22 | Open draft, head `3d7318a889b5bf6c6658cc83c84989773d8d00d2`; five checks passed on that SHA; no review submitted. Its security changes are included in the combined candidate. |
| PR #23 | Closed as superseded by PR #25. Its branch and history remain intact. |
| PR #24 | Merged; the redesign baseline is already on the default branch. |
| PR #25 | Open draft: https://github.com/MayankAsutkar/kestrel-dast/pull/25, base `feature/controller`; its current head SHA is the publication source of truth. Review requests sent to MayankAsutkar, Yasharthpoddar and ojayit2006. |
| Local rollback reference | `closeout/candidate-c6633-backup` points to `c6633b2b9204cae7d56397e5e2235d4d1a9ef695`. |

The combined candidate was pushed without force to `closeout/final-candidate`.
The old Git credential was logged out/revoked before this publication; the
restored GitHub session was validated as `Prem7105` without displaying its
credential. A publication scan found no private-key or token-shaped values in
the changed source/docs; only `.env.example` templates are tracked.
`git diff --check` passed. The original dirty workspace was not modified.

Yasharth's follow-up E01–E07 commits (`58817c5`, `8eb0206`, `b4da314`) and the
E08–E11 benchmark integrity commit (`9bce055`) are ancestors of both the current
default branch and this candidate. No newer Yasharth-owned remote branch head
was found, so these corrections are retained without duplicate cherry-picks.

### CI and runtime evidence

PR #25 has **no hosted checks**. Automatic checks did not appear, and a manual
workflow dispatch was rejected because GitHub Actions is disabled for the
authenticated user. The five successful PR #22 checks apply to `3d7318a`, not
the combined candidate SHA. No result is attributed to the combined candidate.
A repository
administrator must enable the workflow or run checks on the exact PR #25 head.

Local tests and browser evidence listed above remain available for this code.
The only change after the code/test evidence snapshot was a documentation-only
closeout update. The Docker daemon remains unavailable on this host; only
Compose configuration validation passed. Mayank must pin the current PR #25
head SHA at execution time and perform runtime acceptance on that exact SHA:

1. Build and run the combined `compose.yaml` plus `compose.candidate.yaml` stack
   in the approved isolated environment; capture exact source SHA, image
   digests, canonical combined Compose configuration hash and sanitized runtime
   health/rejection evidence.
2. Verify deny-all behavior, rejected sessions, HTTPS/Nginx paths and actual
   CandidateEvidence/unavailable projection on desktop and mobile.
3. Do not enroll a live target, enable integrated DAST, or bypass D01–D07,
   Warden, network containment or human-approval gates.
4. Attach runtime/provenance evidence to the review and record the owner
   decision. Configuration validation alone is not runtime acceptance.

### Issue register and remaining owners

Issues #5–#8 are now **OPEN** because their recorded owner comments said to
keep them open and acceptance evidence remains outstanding. Each has a
reconciliation comment mentioning its owner. Close issues only after evidence
is attached and accepted.

| Issue | Owner | Remaining closure evidence |
|---|---|---|
| [#5 Discovery](https://github.com/MayankAsutkar/kestrel-dast/issues/5) | Mayank | Approved target/observation enrollment, deployment provenance, D01/D05/D07 owner decisions, independent observation-source/containment acceptance, and authorized synthetic slice (F06/F07). |
| [#6 Verification](https://github.com/MayankAsutkar/kestrel-dast/issues/6) | Yasharth | Independent acquisition-contract review and D01/D02/D03/D05 ratification; genuine authorized lab acquisition (F07); blind `evaluator_private` run (F08). E01–E07 code corrections are integrated. |
| [#7 Warden](https://github.com/MayankAsutkar/kestrel-dast/issues/7) | Ojayit | Operational key custody/rotation, approved lab overlay, independent egress/containment evidence (F06), and combined Docker runtime/provenance. |
| [#8 Product](https://github.com/MayankAsutkar/kestrel-dast/issues/8) | Tanishka | D06 owner approval and actual combined Docker/Nginx HTTPS desktop/mobile checks for CandidateEvidence, unavailable states and rejected sessions (F05/F09); verify the referenced WSL runtime JSON if available. |

### Current disposition

The public landing page, synthetic demo and fixture console remain available at
`http://127.0.0.1:8306/landing.html`, `http://127.0.0.1:8306/demo.html` and
`http://127.0.0.1:8306/`; each returned HTTP 200. The demo is synthetic and
read-only. PR #25 is not merge-ready until independent review, exact-SHA hosted
CI, Docker runtime/provenance and required independent safety/evaluator
acceptance artifacts are recorded. Integrated DAST remains safety-blocked;
Google OAuth remains design-only.
