# Kestrel lab acceptance

**Integration boundary.** The historical assessment below uses a fixed seven-rule profile. The frozen evaluator and demo matrix do not accept deployments that also contain release checks or additional linked work. Evidence imported under a different profile must remain separate. The owners need to decide how to validate linked receipts, labels and limits before a new combined rehearsal can satisfy those gates.

## What the result means

The [frozen Product summary](../../components/product/ui/data/evaluation-summary.json) reports **22 PASS, 1 FAIL, 2 NOT ASSESSED** for clean build `dafe88a4ecad41fafb9eb4a6a0001fc983612698`, session `6c6ee0eb97f14a3eb07ae6c396164a2e`. Its matrix predates the current changes. The original session directories, private labels, per-request evidence and local images are outside this repository. The matrix below explains the recorded decisions and the evidence now required to repeat them. A test with fabricated inputs verifies the checker only.

* **Quick demonstration.** Use the approved saved V1, V2 and V3 records as described in the [demo guide](../../DEMO_GUIDE.md). Identify the build and point out missing evidence. A three-revision walkthrough cannot reproduce the acceptance matrix.
* **Required demonstration checks.** The `demo` profile requires every check except A01, A21 and A23. The excluded rows remain visible. Missing mandatory files fail their checks. An unperformed observation remains NOT ASSESSED and still blocks any profile requiring it.
* **Full acceptance.** The default `full` profile requires all 25 PASS. The three open items below prevent a full pass. Neither profile authorizes integration, dispatch or release. The report keeps `release_ready` false.

## Reproduce offline

Run from the repository root in the prepared Python environment. These commands only use tests or files. No live services, Docker, provider login, secrets or target access are required.

```text
python -m pytest integration/tests/test_acceptance_finals.py integration/tests/test_live_lab_evidence_contract.py integration/tests/test_live_lab_evidence_summary.py -q
python -m pytest benchmarks/tests/test_evaluation_v5.py benchmarks/tests/test_challenge_v5.py -q
```

For an existing private evidence bundle, substitute the actual folder named after the session ID. Keep the explicit predecessor folder alongside it. Use a working copy outside the repository and retain the original read-only. The first command checks the archived evaluation. The next two recalculate the matrix and write `acceptance.offline.json` in the working copy. Each invocation replaces that replay report only. Inspect its profile, required checks and blockers before running the other profile.

```text
python -m benchmarks.evaluation_v5 <session-folder>
python -m integration.live_lab.acceptance --offline-session <session-folder> --profile demo
python -m integration.live_lab.acceptance --offline-session <session-folder> --profile full
```

The acceptance command exits **0** when every required check passes, **1** for a blocked profile and **2** when it cannot validate the session or write results. Preserve the exit code in automation. Always include `--offline-session` for replay. Omitting it selects the existing active lab collector. No prebuilt passing evidence bundle ships with this checkout.

The checker reads `provenance.json` and the same session's `acceptance-inputs.json`. The latter contains projected run records, readiness and Product API observations, the second fixture, safety checks and capture environment. It excludes operator credentials. Without it the corresponding observations remain unassessed. A historical `acceptance.json` alone cannot re-establish the underlying measurements. Keep labels, account records, SQLite state, audit data and all private files local. Replay checks file consistency, not the trustworthiness of a person controlling every file.

## Check-by-check evidence

The historical status is taken from the frozen matrix. References below describe the stricter [current checker](../../integration/live_lab/acceptance.py), [evidence contracts](../../integration/live_lab/evidence_contract.py) and [offline evaluation replay](../../benchmarks/evaluation_v5.py). For the V1–V3 group, retain exactly one distinct, accepted run per revision with finalized Controller state, verified Warden audit, reconciled counts and unique, completed receipts for the synthetic target. Duplicate, missing or ambiguous runs cannot substitute for that sequence.

| ID | Historical | Prerequisite and scope |
| --- | --- | --- |
| A01 | FAIL | Original Controller, Discovery and Verification services would need compatible, reviewed end-to-end integration. The image uses three separate lab adapters. See the distinctions below. |
| A02 | PASS | Each revision has six distinct evidenced inventory paths and the same paths in its inferred OpenAPI projection. This checks path coverage only. |
| A03 | PASS | The V1 ownership control is secure. |
| A04 | PASS | The accepted V1–V3 sequence is present and Controller reports ready. |
| A05 | PASS | V2 records the ownership violation. |
| A06 | PASS | The financial rule moves from secure to violation and back to secure. |
| A07 | PASS | Both authentication and data exposure follow that sequence. |
| A08 | PASS | V3 clears all seven categories. The hygiene, search-input and resource-selector controls have the full expected sequence. |
| A09 | PASS | Invalid credentials return 401 and a prohibited action returns 403. |
| A10 | PASS | Redirect evidence shows 302 and blocked forwarding. The sentinel and all four payment, refund, supplier-booking and message counters stay at zero. Four non-gateway services cannot reach the three lab destinations. Warden can reach both fixtures. |
| A11 | PASS | The separate budget probe records thirty 200 responses then one 429. The final attempt is refused. |
| A12 | PASS | The first operation completes, halt reports zero in flight, and the next attempt returns 409. This is a sequential check. Concurrent stop behavior has separate mock coverage in [Controller tests](../../integration/tests/test_finals_controller.py). |
| A13 | PASS | Same-session `failure.json` matches SHA, image, dirty status and applicable diff. A dependency failure leaves the run incomplete with a recorded error, zero checks dispatched and restored health. Absence fails A13. |
| A14 | PASS | Same-session `ui-probe-<revision>.json` for the current observed revision follows its verification timestamp. It binds the implementation, all 62 current checks including Test Plan and its origin (60 in the older profile) and five local PNGs with hashes. Product requires unauthenticated 401, viewer login and both reads 200. No browser probe means NOT ASSESSED. A stale or inconsistent probe fails. |
| A15 | PASS | Seven distinct V2 finding IDs and categories match V3 retest IDs, revision and run. |
| A16 | PASS | Every retested finding is resolved and has fresh evidence disjoint from its original references. |
| A17 | PASS | Legacy search moves from active to inferred zombie. With no history it remains unknown. Reports is a shadow candidate from a script reference. Impact stays partial and includes the changed legacy path. This cannot establish 30–90 days of legitimate traffic. |
| A18 | PASS | The separate travel fixture shows exactly the four expected paths and five gateway requests. It tests inventory only. |
| A19 | PASS | Each of V1, V2 and V3 has 29 reconciled requests within a 30-request policy and one verification call. Timestamps and recorded durations must agree and V2 needs a first finding. This is a fixture-specific count and timing consistency check. It sets no latency target and excludes every challenge and benchmark run. |
| A20 | PASS | The evaluation ID captured in the inputs must match the completed current archive. Replay requires the same clean SHA, image, session and capture window. All four selected runs, 28 unique binary decisions, labels, measurements, totals and defined rates must agree. A summary alone, a pending trial or missing files fail. See the layout below. |
| A21 | NOT ASSESSED | [Product OAuth configuration](../../components/product/server/config.py) needs an authorized Web client, private secret, registered callback, one worker and a distinct scoped enrollment for the test subject. Owner-authorized provider consent, sign-in, role and logout evidence is absent. A public client ID and [fake-provider tests](../../components/product/tests/contract/test_google_auth.py) cannot verify this. |
| A22 | PASS | Fresh `regression.json` after session creation with the seven named [regression suites](../../integration/live_lab/regression.py), matching commands, zero exit and at least one passed test in each. Record skips separately. The file is developer-generated and does not independently attest the build. |
| A23 | NOT ASSESSED | No agreed criterion or qualifying assertion. Requires a definition, a responsible reviewer and accepted evidence. See [owner decisions](../integration/OPEN_OWNER_DECISIONS.md). |
| A24 | PASS | Explicit predecessor in provenance or `--predecessor-session` with matching predecessor ID, its own `provenance.json`, matching `shutdown.json`, zero remaining containers, retained `controller/controller.sqlite3` and ordered shutdown before this session. Missing mandatory evidence fails. Never search for another successful session. |
| A25 | PASS | Controller health explicitly records `production_activation` false. Production release restrictions remain in force. |

The [lab architecture notes](../../integration/live_lab/README.md) and [image recipe](../../Dockerfile.live-lab) explain A01. Original Controller uses a separate orchestrator and unresolved [integration blockers](../../components/controller/controller/compatibility.py). Original Discovery consumes offline fixtures or a reviewed context. Original Verification expects a different ownership schema, independent observation sources and plan bindings. The laboratory uses its own deployment queue, bounded inventory observations and seven local invariants. It imports Warden and Product. The combined system still needs reviewed contract alignment and independent containment evidence.

## Which measurements belong together

The historical detection build is `6504ef1b68e734380e35ae8cbb50a557b8a21741`, session `c57415c3f0a8445782a582035c1a9688`. Developers supplied the labels. Four configurations on one known synthetic application had 0, 2, 4 and 7 planted faults. Seven decisions each gave 13 TP, 15 TN, zero FP, FN or inconclusive decisions. The three positive runs had a median of 6,538.357 ms. These correlated results cannot establish generalized accuracy or tail latency. A separate historical browser observation measured 6,466 ms to verification and another 621 ms to first display, for 7,087 ms once. Neither observation measures this checkout. The archived judge-seeded lab challenge has 14 selected cases and a pending score.

New trials keep their own `evaluations/<evaluation-id>/heldout.{runs,labels,observations,summary}.json` files. The corresponding files at the session root must match byte for byte. A new trial marks the current summary pending before collection. Keep one collecting process per session. The frozen per-trial evidence and replay checks detect stale or mixed files. Hashes establish consistency only.

The records distinguish event receipt T0, verification completion, first confirmed finding T5, optional browser presentation T6 and run completion. Total evaluation duration is measured separately with a monotonic clock. No timing from a separate browser trial fills a missing T6. New p95 summaries require at least 20 samples. Coverage is binary decisions divided by planned cases. Completion includes submitted nonbinary decisions. Rates are withheld on incomplete evidence and undefined denominators remain null. The [score tests](../../benchmarks/tests/test_evaluation_v5.py) include mixed histories, missing, duplicate and failed runs, malformed timing, and evidence tampering.

## Reproduction record

* Local validation started from commit `a05c891326179cfb75380c1da364436ce7cf9d22` with working-tree changes. It used Windows, CPython 3.13.15 and pytest 9.2.0. The verification environment used HTTPX 0.28.1. Core and Product used HTTPX 0.29.0.
* The [runtime lock](../../components/product/requirements.lock) lists exact dependency pins including FastAPI 0.165.1, Pydantic 2.14.4 and Uvicorn 0.55.0. Its historical Python 3.13.5 freeze label differs from the local interpreter.
* [Compose](../../compose.live-lab.yaml) references `kestrel-live-v5:local` built from `python:3.12-slim`. Both tags are mutable. The frozen summary lacks their digests. No image was built for this offline check. [Session provenance](../../integration/live_lab/docker_cli.py) records the built image's local SHA-256 ID, source SHA, dirty flag, diff digest if applicable and session ID. Retain the exact base image digest, built image ID, Docker and Compose versions, lock files and offline dependencies alongside any future approved rehearsal. A tag cannot identify the original image exactly.
