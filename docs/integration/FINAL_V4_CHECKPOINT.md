# Final V4 audit checkpoint

## Yasharth engineering closeout checkpoint - 2026-12-10

- **Branch / Classification:** `completion/yasharth-engineering` — **RELEASE_BLOCKED** (`2b698e0` CI `48098243016` green, followed by `4b1be8f` D01–D07 register, `58817c5` P0 `E01`–`E03`, `8eb0206` P1 `E04`–`E07`).
- **Post-fix isolated local suites:** Verification `156 passed`, Core/Integration `167 passed, 1 skipped` (+ 7 subtests), Product `128 Python + 22 Node UI passed`, Warden `95 passed, 2 skipped` (`test_netns_topology.py`), Benchmarks `7 passed` (with updated 13-case non-blind synthetic report).
- **Closeout docs & pending gates:** [DECISIONS.md](DECISIONS.md), [YASHARTH_COMPLETION.md](YASHARTH_COMPLETION.md), [COMPETITION_PREP.md](COMPETITION_PREP.md). Prem signer/reviewer/evaluator confirmations and Mayank runtime/HTTPS/`CandidateEvidence`/Docker provenance refresh on the new SHA remain required before release decision.

## Yasharth engineering completion checkpoint - 2026-12-08

- **Branch / Base:** `completion/yasharth-engineering` above `50c5782f36fec9e43c2977143e16a51d75362f45` — **RELEASE_BLOCKED** (historical sections below remain intact).
- **Delivered:** `Y4` CI workflow triggers/pinned SHAs + multi-component isolated CI (`7abe631`, `6697098`, verified green run `48086366213`); `Y1` non-dispatching Warden acquisition boundary + standalone Verification SQLite lifecycle (`34c1905`); `Y2`/`Y3` Controller/Product `CandidateEvidence` & DOM rendering (`9c564d5`); `Y5` `p50`/`p95`/token/timeout benchmark accounting (`b415a4e`); `Y6` release/handoff documentation ([YASHARTH_COMPLETION.md](YASHARTH_COMPLETION.md)).
- **Post-code isolated local verification:** Core `167 passed, 1 skipped` (+ 7 subtests), Product `128 Python + 22 Node UI passed`, Verification `154 passed`, Benchmarks `4 passed`, Discovery `11 passed`, Warden `95 passed, 2 skipped` (`test_netns_topology.py`); local Windows host lacks Docker CLI for `integration/check.py` Check 6 (verified in remote Linux CI `local-gates`).

## CI acceptance correction after d427720

Failed Actions run `47841503535` and its `local-core-evidence` artifact were
retrieved with gh. Check 1 is Controller + integration pytest: its collection
error was missing `jsonschema`, omitted by the workflow's Controller-only
dependency install. Check 3 is Ruff formatting: the candidate registration
block in `controller/api.py` needed formatting. Remote check 2 already passed.
The later operator logs for local checks 2/3 instead say `No module named ruff`:
they used global Python 3.14, not the project environment. No global packages
were modified. Both project environments have pinned Ruff 0.17.6.

CI now installs the existing candidate schema test dependency and pinned
transitives along with the Controller lock. Push/PR coverage includes the final
integration branch, all components, benchmark code and Compose overlays. Check 6
explicitly validates root + candidate Compose. The source manifest covers
tracked working source/config across all five components and deployment inputs,
excluding generated evidence and evaluator-private data; a temporary-Git fixture
regression verifies selection and changed-working-file hashing. Reports record
pytest/Ruff/jsonschema versions and the selected Compose files.

Reproduced missing-module and formatting failures using an isolated venv with
only the workflow Controller lock and tracked d427720 source. Applied the reviewed
patch to a separate detached worktree with no local packages or Playwright tree.
Installed both pinned dependency files, generated fresh deny-all setup/TLS only
there, and ran checks independently and through the full acceptance script.
Full result: all six checks exit 0, PASS_LOCAL_GATES. Pytest: 152 passed,
7 subtests passed, 1 existing browser-prerequisite skip, 1 non-blocking Starlette
warning. Tools: pytest 9.2.0, Ruff 0.17.6, jsonschema 4.26.0. Manifest: 236 files;
all component sources, workflow, locks and both Compose files were verified.

Environment limitation: local Windows Python 3.11.9 matches the workflow's
requested 3.11 minor version; the failed runner selected Ubuntu Python 3.11.18.
A successful remote rerun has not yet been observed. No acceptance checks,
assertions, dispatch gates or owner approvals were removed. Operator-regenerated
root evidence logs/inventory remain untouched and are excluded from staging;
clean-checkout logs, setup keys, venv and private artifacts stay in .audit-tmp.

## Final operator evidence review - 2026-12-07

Implementation checkout: `ecb4f4296d289658f5f9f0ee2da61fa6f450286a`;
local HEAD and the existing remote-tracking integration/final ref matched.
Operator associates the build/run with this checkout. The JSON does not record
source SHA, dirty status or source labels, so it is not image-source attestation.
Reviewed report: [operator-final-technical-deny-all.json](evidence/operator-final-technical-deny-all.json),
observed 2026-12-07 14:08:49 UTC, PASS_DENY_ALL_PREFLIGHT. All five services
report ready=false, non-root UIDs, expected network memberships and localhost
only ingress. All backend Docker healthchecks were `starting` at capture.
Operator confirms Engine 29.8.2 / Compose 5.6.0, combined root+candidate config
validation, five successful image builds and six containers started/remained
running. The focused network/browser/persistence rerun reports **3 passed,
1 non-blocking Starlette warning in 16.72 s**. No builds/tests were repeated for
this evidence update.

Smoke's default `docker compose config` call has no explicit -f list; absent
COMPOSE_FILE it hashes root only. Its recorded digest equals the historical
root-only digest. Combined-overlay validation/build is operator-confirmed;
the JSON does not attest the combined overlay hash or candidate mount state.
`target_operations: 0` is a smoke constant, not independent traffic evidence.
Raw SHA256: `7ffedb5ca96b17c8c1a64beb01c10361bc48472c37c3710dbd3c1cc7407bd561`.
Committed blob SHA256 (Git newline normalization):
`85da7edcca5061ae0ed174f93b2a190c464d6d1e40f6f8aac67ba20773151247`.

Historical Nginx read-only errors are not a current reported failure. Current
process/ingress checks pass; no fresh timestamped Nginx logs were supplied.
The Starlette warning is a deprecation warning, not a test failure.

**Completed:** local non-dispatching candidate, isolated configured services,
actual Controller-backed Product mobile TLS view, persistent attestations and
receipts, and operator-confirmed final Docker deny-all packaging checks.
**Pending:** combined-overlay/source provenance attestation, D01-D07 ratification,
genuine acquired corroboration, independent final containment and authorized
active end-to-end acceptance. Dispatch and integrated approvals stay disabled.
See [FINAL_OWNER_REVIEW_PACKET.md](FINAL_OWNER_REVIEW_PACKET.md) for exact
owners/decisions, independent checklist, evidence scope and issue #5-#8 updates.
Older sections below retain historical evidence and do not override this update.


As of 2026-12-07, working branch `feature/integration-v1`, starting HEAD
`492dfabb1425fb91eede864ff106c41ce5044f91`. Audit is **incomplete**; this is not
an approval or release recommendation. Dispatch remains blocked by
`controller.compatibility.INTEGRATION_BLOCKERS`.

GitHub API on this date listed no `integration/discovery` branch. Issues #5–#8
were open with zero comments. Git fetch could not update `.git/FETCH_HEAD`
(permission denied); Git's default HTTPS backend also reported
`SEC_E_NO_CREDENTIALS`. GitHub API branch listing succeeded. Docker Engine
connection to `dockerDesktopLinuxEngine` was denied; `docker compose config
--quiet` passed. Do not represent earlier recorded Docker or namespace evidence
as a current independent review of the final topology.

## Findings and next work

* #5: Discovery `api.py:77` requires standalone mode and loads fixtures only
  there. Integrated observation and deployment event paths remain missing;
  Mayank's delivery and D01/D05/D07 agreement are needed.
* #6: Warden `service.py` now emits singular `measurement`, but its
  `http-observation.v1` is not Verification's ownership proof. See Warden
  `docs/integration-decisions.md` D05 and Verification
  `evidence/interface-compatibility-report.md`; agree controls, provenance,
  digest, revision, capability and canonical plan binding before activation.
* #7: Warden has scoped principals, pinned limits, binding and receipts, plus
  lab and namespace evidence from its owner. Reviewer delegation, receipt
  protocol integration, end-to-end limits binding and final independent
  containment review remain pending. Warden documents post-send transport
  errors classified as errors rather than uncertain; this must be addressed
  before mutating capabilities. No automatic uncertain-operation replay.
* #8: Product `server/app.py` propagates Controller readiness; owner exercised
  actual Controller in standalone mode. Joint topology and all requested
  connected paths are not yet verified.
* D01–D05 and D07 require affected owner and independent safety review;
  D06 requires Prem, Tanishka and Yasharth agreement. No approvals inferred.

Controller's Warden readiness adapter was updated to accept the merged
Warden's `readiness` field with strict boolean/conflicting-alias rejection.
The targeted regression passed. It does not remove the activation gate.

## Current execution evidence

* Product API contract tests: 42 passed; Product Node UI tests: 20 passed.
* Targeted Controller readiness regression: 1 passed.
* Full suites could not be validated: Python temporary directories encounter
  Windows access denied; Verification also lacks `hypothesis` in the default
  interpreter. Initial Product full run: 123 passed, 3 setup errors; initial
  integration run: 8 passed, 6 setup errors. Discovery and Controller runs also
  failed with temporary filesystem access errors. These are not clean passes.
* Review PRs #9, #11, #12, #13 further against actual code and tests. Complete
  the requirement-by-requirement matrix and exact issue-comment drafts; verify
  actual producer/consumer DTOs, Warden security, Product, and Discovery
  without target operations. Run suites under a functioning writable temp
  environment and dependencies; then build/run the final deny-all deployment
  when Docker access is available. Obtain independent safety evidence and explicit
  owner approvals; do not close issues prematurely.

No issue comments have been posted and no issue has been closed.

## Resume results, 2026-12-07

The workspace-local `.audit-tmp` directory resolved temp-file failures. A local
`.audit-venv` was populated from `components/verification/requirements.lock`.
Controller: 75 passed and 7 subtests passed; Discovery: 11 passed;
Verification: 134 passed; Product: 126 passed; integration: 14 passed; Product
Node UI: 20 passed (previous session). Warden: 86 passed, 1 failed, 2 skipped;
the lab revision transition reaches its configured rate limit on the sixth
read (reproduced separately). Linux namespace tests skipped on Windows. The
benchmark suite produced 2 passed, 1 failed because the test expects temporary
private labels outside the repository while this sandbox's writable temp path
is inside it. A rerun using the explicitly permitted gitignored
`benchmarks/evaluator_private/` location passed all 3 tests. No assertion was
weakened. Ruff passed for the two changed
Python files; format check passed. Verification used CPython 3.14, not 3.12.

Fetch still fails on `.git/FETCH_HEAD`; Docker daemon pipe is denied, and
`docker compose build` failed opening the Docker buildx lock. No images or
combined runtime were validated in this session. API branch listing still has
no `integration/discovery`; issues #5–#8 remain open and have no comments.
Read `FINAL_V4_AUDIT.md` for the working requirement/decision matrix and
unposted issue comment drafts. It is incomplete as a full independent review.
The Warden test writes a tracked measurements file; the test-generated change
was restored to its clean starting contents.

## Remaining-blocker work, 2026-12-07

The Warden revision test now paces its sixth read beyond the rolling one-second
window; no limits or assertions changed. Full Warden suite: 87 passed, 2 skipped
(Linux namespaces unavailable). Controller transport now permits Warden's
read-only receipt listing, but no public receipt integration, reconciliation,
automatic replay, or activation was added. See `FINAL_V4_AUDIT.md` for the
producer/consumer comparison, separate D01–D07 owner requests and remaining
risks. Controller suite: 76 passed and 7 subtests passed; integration suite:
14 passed. Ruff and formatting checks passed for changed Python files. Git fetch
again failed to write `.git/FETCH_HEAD`; the GitHub API lists
no `integration/discovery`. Docker daemon access remains denied; no new build,
deployment or independent containment verification was possible.

## Joint candidate after teammate merges

HEAD `e4bccaebeb4fe8048dfcf23a19bcb5ce4be70f80` contains Warden
`b66e3431515ef8b8897e3ab9c4da2539cd298962` via merge `e535924` and
Verification `e4e5ed74d62bd26c9b27d8bee77c006ff4994541` via merge `e4bccae`.
The prior Warden timing fix and read-only receipt route are retained. The
merges were performed externally after an attempted local merge failed to lock
`ORIG_HEAD`. API branch listing still has no `integration/discovery`.

On the merged code: Controller 76 passed plus 7 subtests; Warden 94 passed,
2 Linux namespace skips; Verification 149 passed; Discovery 11 passed; Product
126 passed; integration 18 passed including four candidate tests; benchmark
4 passed. Component suites are separate local tests, not combined deployment
acceptance. Verification ran with the documented lock in a local Python 3.14
environment. Docker daemon named-pipe access remains denied inside this session;
Compose configuration validated but build failed on the Docker buildx lock.
No new runtime, Product connectivity or containment checks were possible.

`contracts/v1_1_option_b.candidate.schema.json` and `v1_1_option_b.REVIEW.md`
are offline review fragments, not a complete or ratified V1.1 protocol. Tests
exercise schema shapes and the actual V1 consumer's rejection of the additional
member. Runtime gates and existing contracts remain unchanged. D01–D07 owner
decisions and independent containment acceptance remain outstanding.

## Master integration work

Fresh deny-all setup now generates scoped Verification credentials and Warden
controller/verifier roles with empty targets; existing files are untouched.
Warden treats ambiguous HTTP transport errors as unknown and prevents replay
after restart. Full Warden suite: 95 passed, two Linux namespace skips.
Integration suite: 24 passed. Candidate schema/manifest remain inactive and
unratified. Product 126 Python + 20 Node tests and 4 fixture-browser tests
passed; actual local Controller/Product processes correctly showed unready and
dependency unavailability, without target traffic. Docker engine and buildx
access remain denied in this sandbox; see RUNBOOK for operator commands. Full
end-to-end, Product combined browser and independent containment remain blocked.
The actual Controller standalone synthetic-peer Product API and browser scripts
passed 20/20 and 18/18, respectively, over loopback HTTP; this is not the
integrated TLS deployment. Product test-generated screenshots were restored.

## Operator Docker preflight and health-probe correction

The operator reports that at source checkpoint `360f9d0` all five images built,
Compose configuration validated, and all six containers started in normal
PowerShell. Observed health HTTP statuses: Controller 200, Discovery 503,
Verification 200, Warden 503, Product 200. The smoke test did **not** pass:
the Warden probe rejected its 503 data envelope as a missing error envelope.

Warden's actual health endpoint returns a V1 data envelope with
`readiness=false` and HTTP 503 when unready; Discovery instead returns a 503
`dependency_unavailable` error envelope. The probe now explicitly validates
both shapes, rejects other errors and contradictory or malformed readiness,
and smoke rejects unexpectedly ready services. Focused tests use the actual
Warden and Discovery ASGI health producers. The Docker daemon is inaccessible
inside this sandbox, so the corrected real-container smoke has not been rerun.
The operator-reported container start does not establish independent isolation.
Focused verification: 17 probe/smoke tests passed, two Warden health-contract
tests passed, and one integrated Discovery health test passed; Ruff and format
checks passed. These are not a replacement for the operator's container rerun.

An earlier Nginx read-only filesystem error was not provided in current logs
and could not be inspected here. Current `integration/nginx.conf` directs PID
and temporary paths to `/tmp`, and Compose supplies `/tmp` tmpfs; the reported
current failure is the Warden probe exception. Check timestamped operator-side
ingress logs if a current Nginx failure appears; do not infer its absence from
historical logs or from this source inspection.

## Operator Product health response

The operator reports that all six containers remain running and Nginx ingress
is healthy. The smoke test progressed to Product and failed because Product's
successful V1 envelope includes `meta` alongside `data`. The actual Product
producer emits precisely `mode` and `data_origin` in this metadata. The probe
now accepts that shape only for Product, requires the integrated mode and its
matching origin label, and continues to reject extra or malformed envelopes,
duplicates, conflicting readiness and unauthenticated Verification responses.
Verification retains its existing scoped credential in the probe request.

Focused regression: 31 tests passed, including health responses produced by
all five actual service apps, a scoped Verification authentication check and
negative metadata/envelope/readiness checks. Ruff and formatting passed.
These in-process tests are not a successful Docker smoke: the operator must rerun
the bind-mounted probe and smoke script before the runtime result can be claimed.

## Operator runtime preflight passed

The operator subsequently supplied `.audit-tmp/operator-deny-all-runtime.json`,
recorded at 2026-12-07 08:07:36 UTC and reporting `PASS_DENY_ALL_PREFLIGHT`.
A reviewed copy is `docs/integration/evidence/operator-deny-all-runtime.json`.
Original file SHA-256: `13493330f929f31f41d794321b4320ee1cf120d0704a1cb482a0edb1c8b87be8`;
committed blob SHA-256 after Git line-ending normalization:
`8c51f7e77e368b64b38a3ba7a991e7beac1a12cb17526e1ee0bbe3d24862a2fa`.
The current rendered Compose configuration digest and recorded service/network
sets match; each of the five services reports V1 unready and a non-root UID.
Ingress reports localhost-only bindings. The report lists the service image IDs
but does not attest their source commit. `target_operations: 0` is a smoke-script
field, not an independent traffic observation. This preflight does not prove
egress/effect containment, persistence, restart or independent safety review.
D01–D07 approvals and activation blockers remain unchanged.

## Discovery delivery

Mayank published `integration/discovery` at
`275222de8f352c5a341bf7a67df61f3696432365` (PR #15 merged to
`feature/controller`). It was reviewed and merged locally into the integration
branch at `c67e9b4dab855ed5224a4c860c5de9211684b879`. This is offline synthetic
inventory work, not the missing integrated Warden-mediated Discovery service;
issue #5 remains open. Discovery's existing 11 tests, the integration suite and
candidate-schema drift check passed on the merged tree. The prior successful
Docker preflight predates this code merge; it must not be presented as testing
the new image. Two additional offline inventory/Product compatibility tests
passed. Dispatch remains disabled.

## Discovery issue #5 focused review

Re-read GitHub issue #5 and reviewed merged `275222d`. The reviewed fixture
inventory path is locally functional; integrated service authentication,
Warden observations and authenticated deployment events are missing. Added
actual-ASGI regression coverage for Controller alias adaptation, fixture
evidence refs, persisted snapshot/revision binding, conservative subset
classification and rejection of wrong revisions; integrated mode is verified
not to load fixture corpora and remains unready. See the ten-row matrix in
`FINAL_V4_AUDIT.md`. No owner approvals or dispatch-gate changes were made.
Discovery: 11 passed. Integration: 55 passed before a final Verification DTO
assertion; the four focused Discovery tests passed afterward. Contract export
drift, lint and formatting checks passed. The fixture graph has no reviewed
capability references, so DTO decoding is not an integrated plan approval.

## Final integration branch checkpoint

Started from clean tracked tree at `71f788d57f659f9bf75efa128f556019f25ffc7f`
on `integration/final`; fetched remote references without changing team branches.
All five owner deliveries remain in HEAD. GitHub issues #5–#8 were re-read and
remain open. The complete original VoyageHack/V3/V4 source text is unavailable
in this checkout; existing hash and requirement register remain the reference.

New reviewed corrections: Controller refuses shared or malformed peer tokens;
Discovery rejects duplicate/non-finite/malformed V1 JSON; Product refuses
partial findings pagination in reports and UI. Verification gained offline-only
strict Option B review DTOs, not a runtime evidence validator. A current Warden
observation cannot attest a reviewed application revision: the evidence record
uses an untrusted target header and `/v1/observe` has no trusted run revision.
Do not use its observation as a verified finding or enable integrated Discovery.

Local tests after these changes: Controller 77 passed plus 7 subtests;
Verification 152 passed; Product 127 Python, 21 Node UI, four fixture Edge
browser; Warden 95 passed with two Linux namespace skips; integration plus
Discovery 70 passed; benchmark 4 passed when its
required private temp directory was used. A first combined Warden/benchmark
attempt failed only because benchmark temp was inside `.audit-tmp` rather than
`benchmarks/evaluator_private`; the test and data-isolation rule were not
weakened. Warden's separate suite exited 0; 97 tests were collected.
Ruff lint passed; the merged Discovery API already fails whole-file Ruff
format due existing formatting, so that file was not wholesale reformatted.

The Docker named pipe is inaccessible from this process. No post-Discovery,
post-correction five-service preflight or combined TLS browser run is claimed.
The earlier operator `PASS_DENY_ALL_PREFLIGHT` predates these changes and is
not independent containment. Leave dispatch and integrated approvals disabled.
Never stage `.audit-tmp/` or `benchmarks/evaluator_private/`.

## Inactive functional candidate continuation

See [CANDIDATE_IMPLEMENTATION_CHECKPOINT.md](CANDIDATE_IMPLEMENTATION_CHECKPOINT.md) for implemented interfaces, evidence and exact unfinished work. Local commits 28699b0 and e3a78c5 preserve the candidate handoffs and Verification validator. Combined integration/Discovery/Verification: 227 passed. Warden: 95 passed, two Linux skips. Final focused handoff rerun: four passed. Operator deny-all preflight passed at a54116f; candidate code remains inactive and has no deployment acceptance.


## Final local non-dispatching technical acceptance

Implementation commits a16c75a, 39fb3bb and 65e7639 complete the configured
four-service loopback handoff, Controller attestation/receipt persistence,
Product candidate HTTP/UI projections, and signed-config lifecycle checks.
See RELEASE_ACCEPTANCE.md for the current evidence and operator commands.
Affected integration/Discovery/Verification: 239 passed; Product Python 127
passed; UI 21 passed. Final focused tests: three passed, including mobile Edge
with actual Product over local TLS. No target execute/gateway calls occurred.
Final Docker images remain unverified; operator preflight at a54116f is historical.
D01-D07, genuine corroboration acquisition and independent containment remain
pending. Dispatch and integrated approvals remain disabled. No keys, private
configuration or temporary evaluator files were committed.
