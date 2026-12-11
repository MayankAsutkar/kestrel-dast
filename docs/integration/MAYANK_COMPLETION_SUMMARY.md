# Kestrel completion summary

**Status: RELEASE_BLOCKED**

Work was completed locally on `integration/mayank-completion`. Dispatch and integrated approvals remain disabled. Commits have not been pushed.

## What is done

- Reviewed the 00–14 completion packet and current repository decision, owner review, release, runbook, audit, checkpoint, and component materials.
- Verified the starting checkout at `1d4acf8ff19d4b928610dd1865d066c5c5beebeb`, origin, Docker Engine 29.1.3, Compose 2.40.3, and the original Phase B artifact.
- Confirmed PR #17 and PR #18 are merged and their recorded GitHub checks succeeded. Preserved and extended Ojayit’s provenance implementation.
- Fixed candidate configuration persistence so invalid config cannot advance its durable generation. Added synthetic credential expiry and revocation checks.
- Extended Docker evidence with ingress mounts, public mounted-content hashes, and comparisons between the checkout bytes and files copied into all five images.
- Made acceptance timeouts produce evidence while allowing later gates to continue.
- Added a generic Product sign-in explanation for rejected or expired sessions.
- Saved a sanitized evidence manifest and completion report. Private configuration, keys, and volumes were preserved.

Five local commits are on the branch. Current HEAD is `25405b2b6f49cfc74ae1330eb0f520887071e772`. Exact file lists are in [the detailed completion report](MAYANK_COMPLETION.md).

## What passed

- Six pinned local acceptance gates passed.
- Clean local clone reproduction passed all six gates. Core suite: 164 passed, 0 failed, 1 browser prerequisite skipped, 7 subtests passed.
- Product Python suite: 127 passed. Product Node UI suite: 21 passed.
- Verification Python 3.12 suite: 153 passed, with one dependency warning.
- Discovery suite: 11 passed.
- Warden suite: 95 passed, 2 namespace prerequisite skips.
- Benchmark scorer tests: 4 passed. The 13-case benchmark ran successfully and remains explicitly nonblind synthetic data.
- Final Docker deny-all provenance passed at clean source commit `f1405dde6b66b989ba10044089a353855fd3e8bc`. All five services reported `ready=false` and settled unhealthy. Mounts, source file bytes, and localhost ingress were checked.
- Dashboard HTTP/TLS check passed with HTTP 200 and certificate verification result 0.
- Desktop and mobile Chromium checks passed at 1440×1000 and 390×844. The dashboard showed Controller not ready, protected requests were rejected, the session was cleared, and the UI displayed the generic sign-in explanation.

The final runtime report SHA-256 is `e9c089f4f1646c701a0c0e89eac6af1b58dc86073c749f99257bea6243cc9fad`. The evidence manifest SHA-256 is `e95f86e10c80c76d58498e2060d0b7a8476d09b67a0dd43ce6f1e8444b437490`.

## What failed or was skipped

- Initial Docker access was denied in the sandbox. Approved host access enabled the read-only checks.
- The first stack startup failed because container UIDs could not read generated private runtime files. Narrow ACLs were applied to the ignored files, then the deny-all stack and smoke passed.
- Early sandbox async test runs stalled. Host-access reruns passed.
- One initial acceptance run exceeded its 180-second limit. Timeout capture was improved and the clean-clone rerun passed.
- Temporary Chromium initially lacked a supported Node version and shared libraries. Temporary Node 22, Chromium, and libraries resolved this.
- The core acceptance command skipped one browser prerequisite. Warden skipped two namespace-only prerequisites.
- The benchmark uses synthetic, nonblind labels. It is not an independent evaluation.

## What remains pending

- Formal D01–D07 technical ratification and any required independent review.
- A reviewed signing-key rollover and reviewer-delegation contract.
- Genuine independently acquired and corroborated evidence with trusted source and revision provenance.
- Independent containment review with measured egress/effects, halt, and recovery evidence.
- Blind evaluation using evaluator-owned frozen labels.
- Active synthetic end-to-end acceptance, which remains blocked by the approvals above.
- Remote CI on the new commits. The commits remain local pending an explicit push request.
- Issue #5–#8 closure evidence and final human release approval.

Image contents were compared to source bytes, but the build process and dependency installation are not independently attested. The smoke field `target_operations: 0` is a script constant, not independent traffic measurement.

## Next steps

1. Obtain authentic technical decisions and independent containment review for the exact source, topology, and scope.
2. Obtain evaluator-owned frozen blind labels and run the approved evaluation.
3. After publication is explicitly authorized, push the local branch and verify CI on its published head.
4. Keep dispatch and integrated approvals disabled until all applicable gates have authentic evidence.
