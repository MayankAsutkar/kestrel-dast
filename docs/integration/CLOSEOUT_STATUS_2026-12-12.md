# KESTREL closeout status — 2026-12-12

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
