# Current blockers and pending items

| Item | Why pending | Owner / next step |
|---|---|---|
| T-T12 joint five-service run | Real Controller verified in its standalone mode only (`evidence/real-controller/`); the Compose topology with TLS ingress is not yet run | Prem: run in integrated mode, then `scripts/real_controller_check.py` and `scripts/real_controller_browser.mjs` |
| Approval decision vs the real Controller | Standalone Controller completed runs without creating an approval | Prem: provide a run that reaches `awaiting_approval` |
| Docker image rebuild on the V4 tree | Docker engine not running | Start Docker, then `docker build -t kestrel-product .` |
| Real benchmark results (G8, K15, M03) | Needs evaluator-held labels and live runs on an approved lab | Independent evaluator + team |
| Reviewer sign-off on claims | No reviewer assigned yet | Requested in `evidence/handoff.md` and `evidence/handoff-v4.md` |
| Demo rehearsal with timings | Needs integrated stack (or a labelled fixture rehearsal) | Team, using `docs/demo-runbook.md` |
