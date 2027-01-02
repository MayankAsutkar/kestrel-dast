# Reconcile finals readiness

## Summary

Integrate the finals correctness work on top of PR #31. Keep deployment and Test Plan history, evaluate all returned results, unify the two approval paths and bind ticket downloads to the current observation. Separate sample traffic from observations and exclude mixed sessions from the historical fixed-suite score.

## Validation

- 1,135 Windows Python tests passed. Both Windows skips passed under Linux. All 64 Node and 17 standalone browser tests passed.
- Chrome and pinned Chromium each passed both supplied scripts (8/8 and 16/16), 198 layout checks, and the desktop and mobile handoff tests.
- Local lint, format, dependency, contract and Compose configuration checks passed. No Docker runtime or remote CI result is claimed.

## Review before merge

Review [evidence boundaries and rollback](RELEASE_REVIEW.md), particularly the additional run accounting and historical review migration. Keep release permissions unchanged. No change to Warden, target scope or provider settings. This is a local draft. No branch has been published.

See the [integration report](../../INTEGRATION_REPORT.md) and [three-way comparison](../../MERGE_AUDIT.md).
