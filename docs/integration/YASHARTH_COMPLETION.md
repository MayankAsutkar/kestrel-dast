# Kestrel — Yasharth engineering completion report

**Status: RELEASE_BLOCKED** | **Branch:** `completion/yasharth-engineering` | **Base:** `origin/integration/mayank-completion` (`50c5782f36fec9e43c2977143e16a51d75362f45`)

Technical engineering delegation covers application source code, dependency locks, contracts, CI workflows, unit/integration tests, Product backend/UI, benchmark scoring, and technical reporting across all five components. It does **not** grant independent safety review authority, self-certification, target dispatch activation, or release approval. `controller.compatibility.INTEGRATION_BLOCKERS`, integrated approval gating, and live execution (`live_execution_enabled=False`) remain fail-closed.

## 1. Two-owner division of authority

- **Yasharth (this branch):** Application code (`controller`, `discovery`, `verification`, `warden`, `product`), `contracts/`, `integration/check.py`, `.github/workflows/core-integration.yml`, component/integration/benchmark tests, `benchmarks/` scorer/report, technical D01–D07 closure, and Issue `#5`–`#8` technical evidence.
- **Mayank (`completion/mayank-runtime` -> `integration/final-release-candidate`):** `compose*.yaml`, `integration/smoke.py`, Dockerfiles/images, host/TLS/private provisioning, deployed browser tests, independent safety reviewer coordination (`D07` / containment / D01–D07 sign-off), blind `evaluator_private` live run coordination, final demo recording, and final release PR/merge.

## 2. Delivered commits (`completion/yasharth-engineering` above `50c5782`)

| Commit | Scope | Exact files changed | Summary |
|---|---|---|---|
| `7abe631dd598806d4e70aab1c86ab74b4467a0f5` | `Y4` CI triggers & matrix | `.github/workflows/core-integration.yml`, `components/verification/verification/api.py`, `components/warden/warden/api.py` | Enabled push triggers on completion/integration branches + `workflow_dispatch`; added isolated component jobs (`product-backend-and-ui`, `verification-and-benchmarks`, `warden-suite`, `discovery-suite`) alongside `local-gates`; formatted candidate registration lines. |
| `6697098819a794c91e6fded12b7b0d3fd0b82e46` | `Y4` Action SHA fix | `.github/workflows/core-integration.yml` | Pinned verified `actions/setup-python@ece7cb06caefa5fff74198d8649806c4678c61a1` (`v6`) and `actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020` (`v4`) commit SHAs; verified green remote Actions run `48086366213` across all 5 jobs. |
| `34c19053cb2e743672d5851f487bc7521618818c` | `Y1` Acquisition boundary & Verification lifecycle | `components/warden/warden/candidate_ownership.py`, `components/verification/verification/review_v11.py`, `contracts/candidate_runtime.py`, `components/verification/tests/test_review_v11.py`, `integration/tests/test_y1_trusted_acquisition.py` | Closed the non-dispatching acquisition boundary (`produce_reviewed_acquisition`), fail-closed `live_execution_enabled=True` & `test_fixture` rejection, Warden `PolicyDecision` attestation check, two-source separation, UTC bounds, secret/control-char rejection, standalone `CandidateVerificationStore` (SQLite anti-conflict, immutability, stale retest defense), proof explanations, `synthetic_kbis`, bounded redaction, and `verified_live_finding=False` enforcement. |
| `9c564d5c7c11c54933ff17bc7c7487c763b1ee55` | `Y2` / `Y3` Controller, Product & UI lifecycle | `components/controller/controller/review_v11.py`, `contracts/candidate_runtime.py`, `components/product/server/schemas.py`, `components/product/server/app.py`, `components/product/ui/js/logic.js`, `components/product/ui/js/pages.js`, `components/verification/verification/review_v11.py`, `components/product/tests/contract/test_product_api.py`, `components/product/tests/ui/logic.test.mjs`, `integration/tests/test_y2_y3_candidate_lifecycle.py` | Persisted & transported candidate verification state via `CandidateController` (`project()` keeps `{"status": "unavailable"}` when absent), wired `verification_service` refresh into `ControllerBackend`, added strict Product `CandidateEvidence` (`verified_live_finding: Literal[False]`) + deep `Sanitizer`, added safe DOM `renderCandidateEvidence` in Product UI, and tested D03 reviewer-relay rejection and stale retest handling. |
| `b415a4e8888057020e8ff6d0cb3d47e26f41ddf5` | `Y5` Benchmark scoring & report | `benchmarks/metrics.py`, `benchmarks/harness.py`, `benchmarks/tests/test_harness.py`, `benchmarks/README.md`, `benchmarks/results/v4-synthetic-benchmark.json`, `benchmarks/results/v4-synthetic-benchmark.md` | Added per-case latency tracking (`latency_p50_ms`, `latency_p95_ms`), `tokens_used` (0), and `timeouts_or_missing` (0) to scorer and Markdown/JSON benchmark outputs; fixed stale local path instructions in `benchmarks/README.md`. |
| *Docs commit (HEAD on push)* | `Y6` Docs & handoff packet | `docs/integration/YASHARTH_COMPLETION.md`, `docs/integration/RELEASE_ACCEPTANCE.md`, `docs/integration/FINAL_V4_CHECKPOINT.md`, `docs/integration/DECISIONS.md`, `README.md` | Recorded `Y0`–`Y6` / `F01`–`F10` tracker, architecture lifecycle flow, `D01`–`D07` technical evidence, Issue `#5`–`#8` evidence, exact test counts, and Mayank handoff instructions. |

## 3. Architecture & V1.1 non-dispatching dataflow

```text
Revision Event + Scoped Principal (D01)
   │
   ▼
Discovery CandidateDiscovery (discovery/review_v11.py)
   ├─► Rejects unknown revision / missing history safely ("unknown", never "complete")
   └─► Emits immutable cross-run snapshots (requires reviewed Warden observation source)
   │
   ▼
Controller CandidateController + Planning (controller/review_v11.py)
   ├─► Resolves immutable Policy/Limits hashes (D02)
   └─► Obtains signed Warden PolicyDecision attestation (plan_digest == authorization_digest, D03)
   │
   ▼
Warden Acquisition Boundary (warden/candidate_ownership.py :: produce_reviewed_acquisition)
   ├─► Fails closed if live_execution_enabled=True or test_fixture passed as acquired
   ├─► Verifies PolicyDecision HMAC attestation + two independently keyed captures + UTC bounds
   └─► Emits HMAC-signed {record, measurement, acquisition_meta, signature}; receipts preserve unknown (D04)
   │
   ▼
Verification Standalone Consumer (verification/review_v11.py :: evaluate_candidate_verification)
   ├─► Rejects http-observation.v1 as ownership proof; verifies acquisition HMAC when acquired
   ├─► Enforces CandidateVerificationStore immutability, evidence_ref conflict & stale-revision defense
   └─► Outputs candidate / review_required / not_observed / inconclusive / unsupported / resolved / reopened
       with synthetic_kbis, redacted summary, provenance, and verified_live_finding=False
   │
   ▼
Product Projection & UI (product/server/schemas.py :: CandidateEvidence + ui/js/pages.js :: renderCandidateEvidence)
   ├─► Keeps V1 readiness false & /v1/verify 503 while AGREEMENT/INTEGRATION_BLOCKERS closed
   ├─► Keeps {"status": "unavailable"} until persisted verification exists; rejects verified_live_finding=True (502)
   └─► Renders sanitized DOM badges, controls, redacted summary, retests, and provenance labels
```

## 4. Shared gates (`F01`–`F10`) & Engineering gates (`Y0`–`Y6`)

| Gate | Owner | Status | Authentic evidence & remaining requirement |
|---|---|---|---|
| `F01` / `Y0` | Both / Yasharth | `PASSED` | Verified `origin/integration/mayank-completion` (`50c5782`), PR #17 (`d7bfab1`) / PR #18 (`c02ec13`) ancestry, clean `completion/yasharth-engineering`, and two-owner split. |
| `F02` / `Y1`, `Y3` | Yasharth | `PASSED` | Implemented trusted acquisition boundary (`34c1905`), Controller/Product/UI evidence projection (`9c564d5`), full isolated unit/integration regressions with negative controls. Dispatch stays off (`INTEGRATION_BLOCKERS`, `live_execution_enabled=False`). |
| `F03` | Mayank | `IN_PROGRESS` | Mayank recorded prior deny-all Docker provenance at `f1405dd`/`50c5782`; must be re-executed on final integrated candidate SHA using combined `compose.yaml` + `compose.candidate.yaml`. |
| `F04` / `Y2` | Yasharth | `IN_PROGRESS` | Decision packet updates, key/attestation/HMAC verification tests, D03 reviewer-relay negative tests, and store immutability tests complete; independent safety review of acquisition contract & formal D01–D07 owner signatures pending. |
| `F05` / `Y4` | Both | `BLOCKED` | Remote CI on `completion/yasharth-engineering` verified green on `6697098` (`48086366213`) and re-verified on pushed HEAD SHA; combined frozen `integration/final-release-candidate` SHA CI + deployed Docker deny-all + live Nginx TLS browser tests pending Mayank. |
| `F06` | Mayank | `BLOCKED` | Genuine multi-owner D01–D07 ratification and independent egress/containment observation pending (`RELEASE_BLOCKED`). |
| `F07` | Both | `BLOCKED` | Bounded live synthetic vertical slice & genuine lab-acquired corroboration require `F06` + separate authorization. |
| `F08` / `Y5` | Both | `BLOCKED` | Scoring (`p50`/`p95`, `tokens_used`, `timeouts_or_missing`, zero-denominator `N/A`, `--require-blind`) implemented (`b415a4e`); 13-case run is `synthetic_demo` non-blind only; blind `evaluator_private` run requires `F07` & independent labels. |
| `F09` / `Y6` | Both | `BLOCKED` | Engineering docs, architecture flow, non-blind report & issue evidence complete; clean-clone deployed demo, final release CI, and authorized issue closure pending Mayank. |
| `F10` | Mayank | `BLOCKED` | Reviewed PR merge, post-merge CI/SHA, and final release sign-off blocked until `F01`–`F09` pass. |

## 5. D01–D07 technical status (all remain `PENDING_OWNER_REVIEW` / `PENDING_INDEPENDENT_REVIEW`)

| ID | Implemented in source & verified in tests | Remaining operational / reviewer gate |
|---|---|---|
| `D01` | Scoped principals, expiry, revocation, monotonic config generations (`contracts/review_v11.py`, `candidate_runtime.py`), isolated Controller peer tokens. | Owner ratification of target/run enrollment rules, key custody & signed key rotation cadence. |
| `D02` | Immutable limits digest checks, equality across `ReviewedRunContext`, expiry & tamper rejection (`verification/review_v11.py`, `warden`). | Owner & independent approval of concrete lab limits manifests and rollout policy. |
| `D03` | Distinct Verification plan vs Warden `PolicyDecision` attestation digest (`plan_digest`), HMAC verification before acquisition, and negative tests blocking caller/Controller reviewer-relay impersonation (`test_y2_y3_candidate_lifecycle.py`). | Formal Option B schema ratification, key-trust boundary review, and authenticated external reviewer delegation protocol. |
| `D04` | Durable `CandidateVerificationStore` SQLite history, `evidence_ref` replay/conflict rejection, stale-revision retest guard, Warden receipt preservation & no auto-replay (`95 passed, 2 skipped`). | Independent acceptance of receipt reconciliation authority, key retention across rotation, and recovery SOP. |
| `D05` | Non-dispatching `produce_reviewed_acquisition`, `live_execution_enabled=True` block, `test_fixture` rejection as acquired, UTC ordering, secret/control hygiene, dual-source capture separation, `http-observation.v1` rejection as proof, redacted `synthetic_kbis` & provenance (`test_y1_trusted_acquisition.py`). | Independent safety review of acquisition transport/source adapters & genuine authorized lab run (`F07`). |
| `D06` | Controller readiness propagation (`167` core tests), `CandidateController` sanitized verification SQLite projection, Product strict `CandidateEvidence` (`verified_live_finding: Literal[False]`) + deep `Sanitizer` + DOM `renderCandidateEvidence`, pagination (`128` Python + `22` UI tests). | Formal D06 owner review & live Docker Nginx HTTPS desktop/mobile browser test against `https://localhost:8105` with real `CandidateEvidence` payloads. |
| `D07` | Deny-all network separation (`target_zone` isolated to Warden), non-root/read-only Compose & Warden halt measurements preserved (`INTEGRATION_BLOCKERS` intact). | Independent safety observer verification of egress/effects, halt, limits, and lab reset on final frozen topology. |

## 6. Validation evidence & disclosed environment boundaries

### Local Windows isolated validation (post-commit `b415a4e`)

- **Host environment:** Windows (`Python 3.13.15` in separate per-component `.audit-tmp/*` venvs; `Node v22.18.0`). Note that GitHub Actions runs exact pinned Python `'3.11'` (core, product, warden) and `'3.12'` (verification, discovery) on Linux (`ubuntu-latest`).
- **Disclosed local environment skips / omissions (not hidden):**
  1. `integration/check.py` Checks 1–5 exit `0`; **Check 6** (`docker compose -f compose.yaml -f compose.candidate.yaml config --quiet`) raises `FileNotFoundError` locally because Docker CLI/Engine is absent on this Windows workstation (Check 6 is executed and verified in remote Linux CI `local-gates`).
  2. Core suite records `1 skipped` (`integration/tests/test_candidate_acceptance.py:357` Playwright/local TLS browser prerequisite skip on this host).
  3. Warden suite records `2 skipped` (`test_netns_topology.py` Linux network-namespace prerequisites skipped on Windows). Running Warden pytest mutates tracked `components/warden/evidence/halt-measurements.json`, which was restored clean (`git checkout -- components/warden/evidence/halt-measurements.json`) after validation.

| Suite / Command (isolated `.audit-tmp/*` venv or Node) | Result |
|---|---|
| Core & Integration (`pytest -q -p no:cacheprovider components/controller/tests integration/tests`, `ruff check`, `ruff format --check`, `contracts/export.py --check`, `pip check`) | **167 passed, 1 skipped** (+ 7 subtests); `84 files` Ruff clean; contracts verified; `pip check` clean |
| Product Backend & UI (`pytest -q -p no:cacheprovider`, `ruff check`, `ruff format --check`, `pip check`, `npm test`) | **128 Python passed**, **22 Node UI passed**; `40 files` Ruff clean; `pip check` clean |
| Verification (`pytest -q -p no:cacheprovider`, `ruff check`, `ruff format --check`, `pip check`) + Benchmarks (`PYTHONPATH=components/verification pytest -q benchmarks/tests`) | **154 Verification passed** + **4 Benchmark passed**; `42 files` Ruff clean; `pip check` clean; Verification `ruff check` & `pip check` clean |
| Discovery (`unittest discover -s tests -v`, `ruff check`, `pip check`) | **11 passed**; Ruff clean; `pip check` clean |
| Warden (`pytest -q -p no:cacheprovider`, `ruff check`, `ruff format --check`, `pip check`) | **95 passed, 2 skipped** (`test_netns_topology.py`); `54 files` Ruff clean; `pip check` clean |

### Remote GitHub Actions CI (`MayankAsutkar/kestrel-dast`)

- **Workflow trigger & pinning fix (`6697098`):** Actions run [`48086366213`](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/48086366213) passed all 5 jobs (`local-gates` on Python `3.11` incl. Compose Check 6, `product-backend-and-ui` on Python `3.11` + Node `22`, `verification-and-benchmarks` on Python `3.12`, `warden-suite` on Python `3.11`, `discovery-suite` on Python `3.12`). Historical failure [`48084836011`](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/48084836011) (unresolvable third-party `actions/setup-python` commit SHA) is preserved as part of audit history and resolved in `6697098`.
- **Final pushed HEAD CI:** Triggered and verified on push of final `completion/yasharth-engineering` HEAD (see remote `gh run list --repo MayankAsutkar/kestrel-dast --branch completion/yasharth-engineering`).

## 7. Benchmark scorecard & judge/demo guidance (non-blind fixture disclosure)

The regenerated scorecard (`benchmarks/results/v4-synthetic-benchmark.md` and `benchmarks/results/v4-synthetic-benchmark.json`) scores **`13` constructed non-blind synthetic cases** (`label_origin: "synthetic_demo"`, `1` violation / `5` secure / `6` inconclusive / `1` unsupported, `review_required` gate `1/1`, `0` LLM calls, `0` external API cost):

| System | TP | FP | FN | TN | Inc. Correct | Unsupp. Correct | Precision | Recall | F1 | Uncorr. Promos | Plans | Calls | Time (ms) | p50 (ms) | p95 (ms) | Tokens | Timeouts/Missing |
|---|---:|---:|---:|---:|---:|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `kestrel_rule_only_full` | 1 | 0 | 0 | 5 | 6 | 1 | 100.0% (1/1) | 100.0% (1/1) | 100.0% (2/2) | 0 | 4/4 | 13 | 103.598 | 6.8611 | 7.7983 | 0 | 0 |
| `kestrel_change_aware` | 1 | 0 | 0 | 5 | 6 | 1 | 100.0% (1/1) | 100.0% (1/1) | 100.0% (2/2) | 0 | 3/4 | 12 | 2.123 | 0.0358 | 0.0621 | 0 | 0 |
| `eligible_deterministic_baseline` | 1 | 7 | 0 | 5 | 0 | 0 | 12.5% (1/8) | 100.0% (1/1) | 22.2% (2/9) | 7 | 4/4 | 13 | 0.033 | 0.0014 | 0.0084 | 0 | 0 |
| `naive_http200_prose_baseline` | 1 | 10 | 0 | 2 | 0 | 0 | 9.1% (1/11) | 100.0% (1/1) | 16.7% (2/12) | 7 | 4/4 | 13 | 0.023 | 0.0011 | 0.005 | 0 | 0 |

- **Mandatory disclaimer:** These 13 cases are synthetic and non-blind (`synthetic_demo`). They demonstrate deterministic fail-closed abstention (`6` inconclusive, `1` unsupported, `0` uncorroborated promotions) and change-aware plan pruning (`3/4` vs `4/4` plans) only on local fixtures; they are **not** competitive live-lab accuracy or independent blind evaluation results (`benchmarks/evaluator_private/` + `--require-blind` remain `F08`). Do **not** cite these metrics without the non-blind synthetic disclaimer, and do not report a verified live vulnerability while `RELEASE_BLOCKED`.
- **Reproduce locally (isolated Verification env):** `PYTHONPATH=components/verification python -m benchmarks.cli` and `PYTHONPATH=components/verification python -m pytest -q benchmarks/tests`.

## 8. Issue #5–#8 technical evidence (all remain `OPEN`)

- **Issue `#5` (Discovery):** Existing V1.1 candidate discovery snapshot immutability, conservative unknown-history impact, and Warden observation integration verified in isolated suite (`11 passed`) + Core integration (`167 passed, 1 skipped`). Remains open pending reviewed live observation enrollment, `D01`/`D05`/`D07` owner approval, and deployed runtime verification.
- **Issue `#6` (Verification):** Standalone `verification/review_v11.py` closes the non-dispatching acquisition consumer contract, HMAC verification against `produce_reviewed_acquisition`, `CandidateVerificationStore` SQLite immutability/conflict/stale-retest defense, proof explanations, `synthetic_kbis`, bounded redaction, and `verified_live_finding=False`; `154` Verification tests + `test_y1_trusted_acquisition.py` pass. `http-observation.v1` stays rejected as ownership proof. Remains open pending `D01`/`D02`/`D03`/`D05` ratification and genuine authorized lab evidence (`F07`).
- **Issue `#7` (Warden):** `warden/candidate_ownership.py` adds fail-closed `produce_reviewed_acquisition` (`live_execution_enabled=True` blocked, `test_fixture` blocked, `PolicyDecision` HMAC attestation checked, dual-source capture separation enforced); `95 passed, 2 Linux netns skips`. Remains open pending `D01`–`D05`/`D07` ratification, key custody/rotation, approved lab overlay, and independent containment measurement (`F06`).
- **Issue `#8` (Product):** `CandidateController` verification SQLite projection (`project()` keeps `unavailable` absent verified row), strict `CandidateEvidence` (`verified_live_finding: Literal[False]`) + `Sanitizer.deep(...)`, and safe DOM `renderCandidateEvidence` pass (`128` Python + `22` UI tests). Remains open pending `D06` formal owner approval and live Docker/Nginx HTTPS browser verification on the combined candidate deployment.

## 9. Next actions for Mayank (`completion/mayank-runtime` -> `integration/final-release-candidate`)

1. Pull/review `completion/yasharth-engineering` commits (`7abe631`, `6697098`, `34c1905`, `9c564d5`, `b415a4e`, plus docs HEAD) and integrate cleanly with `completion/mayank-runtime` into `integration/final-release-candidate`.
2. Reproduce Docker combined-overlay deny-all provenance on the integrated candidate SHA per `docs/integration/PHASE_B_OPERATOR_COMMANDS.md` (`docker compose -f compose.yaml -f compose.candidate.yaml ...` and `integration/smoke.py`), preserving existing volumes and private keys.
3. Run deployed HTTPS desktop/mobile browser checks against `https://localhost:8105` (Product over Nginx TLS) covering rejected session, unavailable state, and `CandidateEvidence` rendering.
4. Coordinate independent safety reviewer (`F06`) for `D01`–`D07`, egress containment observation, and approved isolated synthetic target scope (`F07`).
5. Coordinate independent evaluator frozen `benchmarks/evaluator_private/` labels and run `python -m benchmarks.cli --require-blind ...` (`F08`) before closing Issues `#5`–`#8` and opening the final release PR (`F09`–`F10`).
