# Final demo freeze review — 2 January 2027

## Decision

**Latest check:** static demo links were removed from the landing and console entry points, and footer console links now target `/index.html#/overview`. The updated landing page rendered in a local browser with no `/demo.html` links; 14 local-demo contract tests and 35 JavaScript tests passed. The previous Docker lab was stopped with its evidence retained, but this sandbox could not rebuild it because Docker denied access to its Windows API pipe. A fresh direct-demo start and browser run are still required before declaring the current changes frozen.

**Follow-up access decision:** the user requested direct local entry if Google login is unavailable. The prior lab had no Google client ID, secret, redirect configuration, or enrolled subject map. Added explicit `start --direct-demo` rather than deleting authentication globally. Use `ui_probe --direct-demo` for this mode. All 305 Product backend tests (including 14 new direct-demo cases and existing Google contract tests), 35 JavaScript tests, and 35 evidence-contract tests passed after the change. Historical results below describe the earlier authenticated session.

The rebuilt direct-demo session `0376e54a83324bba9645c499a9e4061b` passed all 62 direct-demo browser checks, including fresh-browser entry without a login form. Challenge `d93084215edc` detected 3/3 planted faults, TN 4, FP/FN/inconclusive 0; `lab-bench-3` confirmed all seven checks secure and resolved all three findings. HTTP checks observed automatic session 200, live data 200, wrong Origin/Host 403, and unauthenticated Controller access 401. Prior session evidence was retained. This is a development build with uncommitted changes, not a frozen release. Its UI report intentionally cannot satisfy the authenticated-mode evidence contract.

The deeper deployment comparison confirms no merge is needed for this local demo. `deployment/vercel-render` packages a public static tour and synthetic hosted console. `deployment/hosted-product` adds persistent accounts/workspaces and account linking; these are not missing local OAuth configuration. `deployment/full-stack` explicitly labels itself RELEASE_BLOCKED and read-only staging with execution disabled. Its branch-tip Product configuration predates current lab-mode support; taking those files wholesale would lose current lab behavior. The core Google-provider difference is lazy imports, not a fix that supplies missing credentials. Retain these as separately reviewed deployment candidates, not a last-minute merge.

Prepare a **local laboratory demonstration**, not a production release. The reviewed base is `8eb594fc667c9e741de38fc3aa2b3ea1871dc78f` on `main` (PR #31). Local fixes described below are not yet committed. Do not call this working directory frozen until the changes are reviewed, committed, CI passes for that commit, and a fresh lab is built from it.

This is a functional/test/history review, not proof that every possible defect is absent, an independent security certification, or a line-by-line approval of every historical branch.

## Repository and branch disposition

- Local HEAD and `origin/main` match the base SHA. Latest main CI succeeded: https://github.com/MayankAsutkar/kestrel-dast/actions/runs/53187960267. That result does not cover these uncommitted fixes.
- GitHub had zero open pull requests and zero open issues when checked. Of 27 historical PRs, 25 were merged; #10 and #23 were closed without merging. Therefore, do not say every submitted PR was merged.
- Contributor history includes Prem7105, Yasharthpoddar, MayankAsutkar, ojayit2006, and TanishkaaGharwade. Attribution/history review is not individual certification of every commit.
- `deployment/full-stack`, `deployment/hosted-product`, and `deployment/vercel-render` retain respectively 13, 9, and 6 patch-distinct commits relative to main. They contain hosted deployment/account work, not necessary fixes for this isolated demo. Defer them; do not merge untested infrastructure before judging.
- `docs/final-submission-readme` is not an ancestor of main but has no patch-distinct commits remaining.
- `feature/ui-redesign` is an older divergent branch with 6 patch-distinct commits. Main already contains reviewed UI integration through later squash/merge work. Do not replace the newer UI with that branch merely to make branch ancestry look complete.
- No branches were deleted, merged, committed, or pushed by this audit.

## Focused fixes

1. Added the existing Test Plan page to both live UI probing and the evidence contract. The outdated 60-check expectation is now 62 checks, with a regression assertion for the plan route.
2. Hardened the judge runner: completed-run/revision/target binding, receipt presence, non-overwriting prediction artifacts, a per-session runner lock, host/image provenance checks, and explicit development-rehearsal labeling.
3. Inconclusive outcomes no longer produce apparently complete precision/recall/F1. A genuine all-missed result has F1 zero, not unavailable.
4. The reset/retest must actually report all seven checks secure. A challenge retest must also resolve its previously open findings. A completed scan alone is not enough.

## Validation

Local Python tests used Python 3.14; CI also exercises its configured Python 3.11/3.12 environments. Do not replace pinned CI versions immediately before the demo.

| Check | Observed result |
| --- | --- |
| Discovery | 13 passed |
| Product backend | 291 passed |
| Verification | 157 passed |
| Warden | Passed; 2 skipped |
| Controller + integration | 278 passed, 1 skipped; 7 subtests passed |
| Benchmark suite, separate invocation | 72 passed |
| Focused evidence-contract and judge-runner tests | 49 passed |
| Product JavaScript unit tests | 35 passed |
| Product browser E2E | 17 passed |
| Live rendered UI | 62/62 checks passed |
| Ruff lint, all components/integration/benchmarks | Passed |
| Contract export consistency | Passed |
| Base + candidate Compose configuration | Passed |
| Running controller dependency consistency | Passed |
| Default judge-mode guard on dirty checkout | Correctly refused before injection |

The first combined invocation incorrectly shared Controller's temporary-directory configuration with benchmarks; benchmarks passed when run separately, as in CI. A subsequent controller/integration run exposed the stale UI check count, which was fixed; the full rerun passed. The live browser probe also passed all 62 checks on the final clean retest revision, `lab-bench-7`.

There is a non-failing installed Dash pytest-plugin deprecation warning. On this Windows checkout, whole-tree Ruff formatting checks also report pre-existing mixed-line-ending differences in two benchmark files and three Product fixture/test files; the diagnostics are newline-only, not Python formatting changes. Those unrelated files were not changed. The changed Python files pass their formatting checks. Linux CI remains the final cross-platform gate after commit.

## Actual randomized rehearsal

The development run `d895df73a8a0` used the existing running lab, not a newly frozen image. At `lab-bench-6`, Kestrel detected all four planted categories: API hygiene, authentication, business logic, and injection. Score: TP 4, TN 3, FP 0, FN 0, inconclusive 0. Predictions were saved before answer reveal.

At `lab-bench-7`, a new run reported all seven checks secure and resolved all four challenge findings. These are seven category outcomes from one synthetic configuration, not a statistical estimate of real-world accuracy. Records remain in the ignored active session's `judge-challenges/d895df73a8a0/` directory. Do not publish operator credentials or private answer files.

## Claims and limits for judges

Say: **“The implementation is frozen before selection. The judge supplies a seed; the runner adds a fresh nonce and selects a hidden combination of supported faults. Kestrel receives the deployment, not the answer key. We preserve predictions before revealing labels, then deploy a clean revision and verify it with fresh evidence.”**

- There are **99 combinations of seven supported categories**, not 99 distinct vulnerability classes. The checks know the categories and the application contract. Hiding the selected combination does not prove that a model is not pretrained or demonstrate unknown vulnerability discovery.
- These are real HTTP interactions with a locally running synthetic application. This is not an arbitrary external website scanner or independent blind certification.
- The runner removes planted faults. Kestrel detects and verifies; it does **not** autonomously repair arbitrary application source code.
- The injection and server-side categories are narrow harmless lab representatives, not evidence of general SQL injection or SSRF coverage.
- The optional model chooses among approved tests; deterministic verification determines results. Only claim model participation when the actual Test Plan/run evidence shows it.
- Original Controller/Discovery/Verification production services are not integrated into this lab: A01 remains FAIL for production. Live Google OAuth is not validated (A21); owner acceptance A23 remains undefined/not assessed. See `OPEN_OWNER_DECISIONS.md` and `integration/live_lab/README.md`.
- Production activation remains disabled and owner release decisions remain open. Do not relabel historical acceptance numbers as this run's acceptance report.

## Freeze procedure

1. Review the focused diff, agree on local-demo scope with the team, and commit only the intended source/test/documentation changes. Never stage `.live-lab-local`, tokens, or private challenge answers. No commit has been made for you.
2. Push the reviewed commit through your normal review process and require successful CI for that exact SHA. Record the SHA for the presentation. Avoid dependency upgrades or deployment-branch merges afterwards.
3. From a clean checkout, preserve the old session, then rebuild a fresh lab:

   ```powershell
   py -3.14 -m integration.live_lab.docker_cli stop
   py -3.14 -m integration.live_lab.docker_cli start --direct-demo
   py -3.14 -m integration.live_lab.docker_cli status
   ```

   `stop` requires an active lab; skip it when none is running. `start` builds the image and records provenance. Wait for the initial scan to finish. Direct-demo mode opens the console without browser sign-in. For the authenticated path, omit `--direct-demo` and use the new session's scoped token privately.

4. Rehearse the frozen path once, then check the browser:

   ```powershell
   py -3.14 -m benchmarks.judge_challenge --seed final-rehearsal --no-pause
   py -3.14 -m integration.live_lab.ui_probe --direct-demo
   ```

   Do not add `--rehearsal` to bypass a failure in the frozen presentation path. Diagnose a dirty checkout, mismatched image, or incomplete run instead. Keep a local recording/screenshots as clearly labeled fallback evidence, not a substitute claimed to be live.

5. At judging, run `py -3.14 -m benchmarks.judge_challenge --seed <judge-choice>`. Do not run V2/V3, release commands, another challenge, or edits concurrently. After it saves predictions, use its pause for the walkthrough; Enter reveals the score and starts the clean retest. Use the terminal score for this runner; the separate legacy Challenge dashboard is not its scorecard.

6. If interrupted after injection, run `py -3.14 -m benchmarks.judge_challenge --reset` and verify the clean retest. After a forcibly killed process, remove its stale host session lock only after confirming that no runner is still active. Do not hide failed or inconclusive outcomes.

## Five-minute presentation

- **0:00–0:45:** Problem, local-live scope, frozen SHA, and target-only Warden boundary.
- **0:45–1:30:** Judge chooses seed; show the pre-injection commitment and deployment/run IDs, not private labels.
- **1:30–3:00:** At the pause, show Test Plan, Inventory, Findings, and one matching request/evidence/receipt chain. Distinguish confirmed findings from inventory review suggestions.
- **3:00–4:15:** Reveal the actual category score; let the runner deploy the clean revision. Show new evidence and resolved findings, not merely a green status badge.
- **4:15–5:00:** Explain supported scope, model participation if present, production limitations, and the next engineering milestone. Finish with measured results rather than “100% secure” or “works on any website.”
