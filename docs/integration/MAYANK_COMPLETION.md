# Mayank completion checkpoint

Status **RELEASE_BLOCKED**. Technical owner Mayank Asutkar. Local branch
integration/mayank-completion. Dispatch and integrated approvals remain disabled.
Commits remain local pending an explicit push request.

## Reviewed checkpoint

The checkout began clean and detached at
1d4acf8ff19d4b928610dd1865d066c5c5beebeb with origin
https://github.com/MayankAsutkar/kestrel-dast.git.
Engine 29.1.3 and temporary Compose 2.40.3 were verified.
The completion packet files 00–14 were extracted outside Git under
/tmp/kestrel-mayank-completion. Current source supersedes historical TODOs.

GitHub confirmed PR #17 merged at cf17c837e3315dd399fcc7272e3178c136a3fa39,
and PR #18 merged at the reviewed baseline. Their recorded checks succeeded.
Historical CI records are [PR #17 CI](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/47843688159)
and [PR #18 CI](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/47983214483).
Ojayit's explicit Compose selection, settled health and provenance were reused.

The preserved .integration-local/phase-b-1d4acf8.json still has SHA-256
501c70851a54904451528b3e16d9decdd9b3605c90a83e24a6ed0025da9f827f.
Its missing ingress mount list remains a historical limitation.

Git initially had no author configuration. Local configuration uses Mayank
Asutkar and 174371673+MayankAsutkar@users.noreply.github.com, derived from the
authenticated GitHub account's actual ID and login. This was an implementation
choice made while awaiting an author preference.

## Implemented milestones

| Local commit | Exact changed files | Behavior |
|---|---|---|
| 9981b54ff1f8b7030c220e591406ff19394a7964 | contracts/candidate_runtime.py, contracts/review_v11.py, integration/tests/test_candidate_blockers.py | Invalid configuration cannot advance the durable generation before validation. Candidate principals support optional expiry and explicit revocation. Synthetic tests cover expiry, credential replacement, revocation, scope denial, restart, upgrade and rollback. |
| 12a58903a003eb2d50a284372fddf3907f19d585 | integration/check.py, integration/smoke.py, integration/tests/test_smoke_provenance.py | Separate acceptance output directory, ingress mount list and host/container byte comparison for allowlisted public mounts. Secret mount contents are excluded. |
| ab69c7bb87502d1c3152f8e29bcdd826743a79e0 | Same three tooling files | Timeouts produce exit 124 evidence and allow subsequent gates to run. Dockerfile COPY source bytes are compared with read-only application files and associated with observed image IDs. |
| f1405dde6b66b989ba10044089a353855fd3e8bc | components/product/ui/js/app.js | Rejected or expired sessions display a generic explanation on sign-in. Successful sign-in clears the explanation. |

Rotation and scope replacement take effect through signed configuration and
service restart. Existing generation anti-rollback and immutable run bindings
are preserved. Expiry is checked on authentication requests. Legacy principals
without expiry retain their supported prior semantics. Historical receipts
retain their existing immutable attestation bindings.

## Actual validation

Counts overlap across suites. Pinned environments are isolated under /tmp.

| Command | Environment / cwd | Exit | Passed / failed / skipped |
|---|---|---:|---|
| python integration/check.py --output-dir .integration-local/mayank-completion/gates | Pinned Python 3.11, root, temporary Compose selected by DOCKER_CONFIG | 0 | Six gates passed. Initial core 162 / 0 / 1 browser prerequisite skip, 7 subtests passed. |
| python integration/check.py --output-dir .integration-local/reproduction-final-gates | Clean local clone at f1405dd, same pinned Python 3.11 | 0 | Six gates passed. Core 164 / 0 / 1 browser prerequisite skip, 7 subtests passed, one dependency warning. |
| python -m pytest -q -p no:cacheprovider integration/tests/test_smoke_provenance.py integration/tests/test_check_manifest.py | Python 3.11, root | 0 | 11 / 0 / 0 |
| python -m pytest -q -p no:cacheprovider integration/tests/test_candidate_blockers.py | Python 3.11, root | 0 | 8 / 0 / 0 |
| python -m pytest -q -p no:cacheprovider | Product pins, Python 3.11, component cwd | 0 | 127 / 0 / 0 |
| Same pytest command | Verification pins, Python 3.12, component cwd | 0 | 153 / 0 / 0, one dependency warning |
| python -m unittest discover -s tests -v | Discovery pins, Python 3.12, component cwd | 0 | 11 / 0 / 0 |
| python -m pytest -q -p no:cacheprovider | Warden pins, Python 3.12, component cwd | 0 | 95 / 0 / 2 namespace prerequisites |
| node --test tests/ui/logic.test.mjs tests/ui/dom_safety.test.mjs | Node 22, Product cwd | 0 | 21 / 0 / 0 |
| PYTHONPATH=components/verification python -m pytest -q -p no:cacheprovider benchmarks/tests | Verification environment, root | 0 | 4 / 0 / 0 |

The clean clone is /tmp/kestrel-completion-reproduction. Fresh synthetic setup
and TLS files were generated only there. It used the pinned dependencies already
provisioned in /tmp. A second independent dependency download was unnecessary.
The Warden test-generated measurement was copied to ignored evidence and the
tracked historical measurement restored.

Early sandbox async runs stalled. Their host-access reruns passed. One initial
core command timed out after 180 seconds, motivating timeout evidence handling.
The temporary browser initially needed Node 20+ and missing shared libraries.
Node 22, Chromium and libraries in /tmp resolved these prerequisites. Node's
request client additionally needed the reviewed local certificate in its CA set.
An initial browser assertion expected login itself to validate a bearer token.
Product validates it on protected Controller requests. The final check exercises
that rejection, server-side session destruction and the UI message.

## Docker, HTTP/TLS and actual browser

The final smoke invocation was
DOCKER_CONFIG=/tmp/kestrel-phase-b-compose/config python integration/smoke.py
--output .integration-local/mayank-completion/runtime-final.json.
It exited 0 with PASS_DENY_ALL_PREFLIGHT at f1405dd, clean source, both Compose
files, all five ready=false and settled unhealthy, read-only public mounts and
localhost ingress. It also compared copied application bytes with the checkout,
and includes ingress mounts and public mounted-content digests. Build execution
and dependency installation remain unattested.

Product was rebuilt after its UI change using both Compose files and the
existing project, private files and volumes. Other component application source
was unchanged. Shared candidate changes are mounted read-only.

The separate curl HTTP/TLS check returned dashboard HTTP 200 with certificate
verification result 0. The actual browser check exited 0 using Chromium
159.0.8154.6 and TLS 1.3, a local certificate key pin and Node's additional CA
set. Desktop 1440×1000 and mobile 390×844 checks verified no horizontal overflow,
Controller-unready status, no JavaScript page errors, HTTP 200 dashboard/meta,
protected-request rejection, session destruction and the generic message.
Screenshots contain only the deny-all dashboard. OS trust was preserved.

Evidence lives under .integration-local/mayank-completion. Its manifest records
SHA-256 values for reports, test logs, screenshots, build output and the original
Phase B artifact. Raw private runtime configuration and keys are excluded.

## D01–D07 and exact remaining interfaces

The user's technical-owner instruction authorizes implementation and testing.
No additional authentic record ratifies prior multi-owner decisions or independent
safety acceptance. Formal acceptance remains pending for every row.

| Decision | Technical disposition | Missing acceptance or interface |
|---|---|---|
| D01 | Scoped principals, expiry, revocation, restart-based replacement tested. | Ratify custody and enrollment. Signing-key rollover requires key IDs, validity/revocation times, protected monotonic trust generation and historical verification policy. Existing runtime APIs grant no rollover authority. |
| D02 | Immutable limits, independent policy binding and expiry tests retained. | Ratify canonical bytes, cap equality and rollout for exact private manifests. |
| D03 | Separate planning/authorization digests and pinned HMAC attestations retained. | Ratify signing trust and clock rules. Reviewer delegation requires distinct authenticated reviewer identity, scope, consent and expiry. Integrated approval remains disabled. |
| D04 | Durable receipt association, historical validation, restart and uncertainty tests retained. | Independent acceptance of reconciliation actor/evidence and historical signing-key retention across rollover. No replay is enabled. |
| D05 | Synthetic observations retain freshness, integrity, target/run/revision binding, separation and explicit eligibility. | Genuine acquisition needs authenticated source identity, independently trusted revision, policy-resolved capability, capture/control/readback provenance, completeness, freshness, redaction and artifact integrity. Synthetic sources and target revision headers cannot supply this trust. |
| D06 | Product contract/unit/UI and deployed deny-all desktop/mobile TLS tested. | Formal technical acceptance and authentic finding/report evidence after safety prerequisites. |
| D07 | Deny-all topology and runtime provenance passed. | Independent reviewer, exact owned synthetic scope, independent egress/effect measurements, halt/recovery observations and authentic decision. |

Active synthetic end-to-end acceptance remains blocked. No acquired finding,
blind evaluator result, containment approval or human release approval was
invented. Remote CI on the new commits is pending explicit publication authority.

## Benchmark, demo and publication

The existing scorer ran the 13-case nonblind synthetic suite successfully.
Its cases contain one violation, five secure cases, six inconclusive cases and
one unsupported case. Reports remain labelled synthetic_demo with zero LLM calls,
denominators and constructed-baseline limitations. Independent frozen labels were
unavailable. The ignored benchmark report contains the actual scores and timings.

Reuse docs/integration/COMPETITION_PREP.md for the non-dispatching storyboard,
claim register and evaluator freeze protocol. Show deployed unready Product,
synthetic revision-bound inventory and durable receipt tests in their actual
evidence classes. Active findings, fresh active retest and independently measured
safety segments require authentic evidence.

Engineering deliverables are ready for review as local commits. Publication
requires an explicit push request and CI on the actual published head. Mandatory
external gates remain unresolved, so classification is RELEASE_BLOCKED.
The next actionable external step is authentic technical ratification,
independent containment review and evaluator-owned frozen labels. Issues #5–#8
require their own acceptance evidence before closure.

The browser-check.cjs execution artifact is preserved beside the screenshots.
It requires the pinned Playwright 1.65.2 package, Node 22 and Chromium headless
shell 159.0.8154.6. Run from the repository root with PLAYWRIGHT_BROWSERS_PATH
selecting that installation and NODE_EXTRA_CA_CERTS selecting the reviewed
localhost certificate. The certificate public-key pin is computed by the script.
The local LD_LIBRARY_PATH was needed only for libraries extracted into /tmp.

The smoke field target_operations=0 is a constant. Independent packet/effect
measurement remains pending. Application byte matches associate observed
read-only runtime files with image IDs. They do not attest the build process,
dependency installation or independent containment.
