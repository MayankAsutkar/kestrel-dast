# Reconcile finals readiness and harden evidence

## Summary

- Integrates the finals correctness work on top of PR #31. It keeps deployment and Test Plan history, combines all returned results into one verdict, uses a single approval path and separates sample traffic from observations.
- Withholds acceptance when a run and its evidence disagree on the run ID, revision or state. Recorded violations stay visible in the dashboard and in every export.
- Fixes sixteen issues, fifteen of them found in a review of all five components. They include a stop button that could miss a press, and a dashboard refresh that took 1.4 seconds and now takes 0.1.

No change to Warden, execution limits, target scope, provider settings or the disabled production state.

## Validation

All of these ran on one Windows machine, with two Linux-only tests in WSL.

- 1,154 Python, 70 Node and 18 standalone browser tests passed. The two Python tests skipped on Windows passed in WSL.
- Chrome and pinned Chromium each passed both supplied scripts (8 of 8 and 16 of 16), 198 layout checks, and the desktop and mobile approval and export tests.
- Lint, format, dependency, contract and Compose configuration checks passed.
- Not verified: Docker images, a Docker rehearsal, staging, live AI and live Google sign-in.

## Before merge

- [ ] All five remote jobs pass on the exact commit
- [ ] An administrator confirms the checks and reviews that `main` requires
- [ ] Someone other than the author approves
- [ ] The component owners decide which runs with additional checks can count towards A12, A13, A19 and A20

A01 remains a failed acceptance check. A21 and A23 are not assessed.

Details are in the [final release report](https://github.com/MayankAsutkar/kestrel-dast/blob/integration/finals-release/FINAL_RELEASE_REPORT.md), the [release review and rollback plan](https://github.com/MayankAsutkar/kestrel-dast/blob/integration/finals-release/docs/finals/RELEASE_REVIEW.md), the [integration report](https://github.com/MayankAsutkar/kestrel-dast/blob/integration/finals-release/INTEGRATION_REPORT.md) and the [three-way comparison](https://github.com/MayankAsutkar/kestrel-dast/blob/integration/finals-release/MERGE_AUDIT.md).
