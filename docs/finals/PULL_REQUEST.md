# Reconcile finals readiness and harden evidence

## Summary

- Integrates the finals correctness work with main up to `4e844f4`. It keeps deployment and Test Plan history, combines all returned results into one verdict, uses a single approval path and separates sample traffic from observations.
- Withholds acceptance when a run and its evidence disagree on the run ID, revision or state. Recorded violations stay visible in the dashboard and in every export.
- Corrects the overall result. Main at `4e844f4` can still say secure when a check is inconclusive, missing or duplicated, and passes 5 of 8 and 10 of 16 of the supplied browser checks. This branch passes all of them.
- Fixes the emergency stop button, which could miss a press during a run. In tests with synthetic data, main at `4e844f4` lost 15 of 120 short presses and this branch lost none.
- Fixes eighteen issues in total, found in a review of all five components and while testing main's latest commits. They include a dashboard refresh that took 1.4 seconds and now takes 0.1, and a public page whose console button no longer reached the sign-in form.

No change to Warden, execution limits, target scope, provider settings or the disabled production state.

## Validation

All five remote jobs passed on `992b180`. They do not build or start a Docker image, and they skip the two network isolation tests, which passed in WSL. The results below come from one Windows machine.

- 1,182 Python, 70 Node and 19 standalone browser tests passed. The two Python tests skipped on Windows passed in WSL.
- Chrome and pinned Chromium each passed both supplied scripts (8 of 8 and 16 of 16), 198 layout checks, and the desktop and mobile approval and export tests.
- The 62-check dashboard probe passed with sign-in and in direct demo mode, against local services without Docker.
- Lint, format, dependency, contract and Compose configuration checks passed.
- Not verified: Docker images, a Docker rehearsal, staging, live AI and live Google sign-in.

## Before merge

- [ ] All five remote jobs pass on the exact commit that is merged
- [ ] An administrator confirms the rules on `main`, where GitHub requires no passing checks today and shows no review requirement
- [ ] Someone other than the author approves
- [ ] The component owners decide which runs with additional checks can count towards A12, A13, A19 and A20
- [ ] The team agrees to reopen main, which the presentation runbook treats as frozen at `4e844f4`, then rebuilds and rehearses the lab

A01 remains a failed acceptance check. A21 and A23 are not assessed.

Details are in the [final release report](https://github.com/MayankAsutkar/kestrel-dast/blob/integration/finals-release/FINAL_RELEASE_REPORT.md), the [release review and rollback plan](https://github.com/MayankAsutkar/kestrel-dast/blob/integration/finals-release/docs/finals/RELEASE_REVIEW.md), the [integration report](https://github.com/MayankAsutkar/kestrel-dast/blob/integration/finals-release/INTEGRATION_REPORT.md) and the [three-way comparison](https://github.com/MayankAsutkar/kestrel-dast/blob/integration/finals-release/MERGE_AUDIT.md).
