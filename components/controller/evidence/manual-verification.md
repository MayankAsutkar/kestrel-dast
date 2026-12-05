# Final container verification

The previously missing Docker checks were executed in the controller component on 2026-12-05 and passed. The build, image digest, user and forbidden-file checks are recorded with exact commands and exit codes in `final-docker-verification.txt`. The tested image is `kestrel-controller:local`, index digest `sha256:386ece257269f2eb2fe0aa505d7a367ad6d3ed6b543060b5c27fd56601b1e36c`.

An isolated runtime harness created a random controller container with a random loopback host port and component-local `/state` bind mount. It passed ready health/capabilities, Docker health `healthy`, UID/GID 10001, in-container `pip check`, the synthetic standalone demo, authenticated target and run creation, graceful stop (exit 0), restart and authenticated retrieval of the same persisted run. The harness removed only its own container and temporary env file. No unrelated Docker resources were changed.

Two initial harness attempts failed for PowerShell env-file concatenation and a changed ephemeral host port after restart. Both were corrected without changing component code; the final run exited 0. The final test script and complete raw output remain under ignored component-local `.tmp` for local audit. `final-docker-verification.txt` contains the selected non-sensitive results.

The fresh Python 3.11 environment contains all 24 pinned packages. Its pip check and full suite previously passed; the current default environment passed 75 tests plus 7 subtests, Ruff lint/format, mypy, pip check and pip-audit. `test-report.md` contains the exact final results. This is synthetic standalone verification, not live peer integration or evidence of an actual vulnerability.
