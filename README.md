# Kestrel — agentic, change-aware DAST with a safety boundary

Kestrel is a five-component TBO VoyageHack prototype for discovering application changes, planning bounded security checks, enforcing scope and approvals, and presenting evidence with its provenance. The integrated V4 deployment is deliberately **deny-all and unready**: active dispatch and integrated approvals await owner decisions and independent safety acceptance. The complete operator walkthrough currently uses an explicitly labelled **standalone synthetic fixture**, not acquired vulnerability evidence.

## Integrated cloud staging

[Full-stack deployment and Google enrollment](docs/deployment/FULL_STACK_DEPLOYMENT.md) covers the separate paid Render Blueprint, persistent accounts, private service health, scoped read-only history and static Vercel packaging. The current synthetic demo stays separate. **RELEASE_BLOCKED** remains in force. No real-target enrollment, operational approvals or dispatch are enabled.

## Problem and solution

Applications change faster than a manual security review cycle. A useful DAST system must identify what changed, select relevant checks, constrain requests by approved scope and budget, and show exactly what supports a result. Kestrel separates those jobs. Unknown change impact or uncertain evidence causes abstention or denial rather than a confident finding.

```mermaid
flowchart LR
  CI[Authenticated deploy event] --> C[Controller]
  C <--> D[Discovery: inventory and revision impact]
  C <--> V[Verification: plans and evidence assessment]
  C <--> W[Warden: scope, approval, budget, audit]
  W -. approved, gated execution only .-> T[Authorized target]
  C --> P[Product BFF and dashboard]
  B[Operator browser] -->|local HTTPS| P
```

The intended workflow is **Detect → Discover → Understand → Plan → Authorize → Verify → Report → Retest**. The standalone fixture demonstrates its visible lifecycle, including a newer-revision retest; it does not exercise live target dispatch.

## Components and technology

| Component | Responsibility | Current boundary |
|---|---|---|
| Controller | Durable run coordination, revision events, peer contracts and budget ledger | Integrated V1 readiness remains false; no active dispatch |
| Discovery | Endpoint inventory, graph, snapshots and conservative change impact | Candidate synthetic observations are opt-in and unratified |
| Verification | Bounded plans, invariant checks and corroboration classification | Synthetic captures are not acquired live findings |
| Warden | Scoped principals, policy, approval, limits, receipts, halt and audit | Integrated approval and live execution remain disabled |
| Product | Session-protected dashboard, validated Controller proxy, report and ticket rendering | Fixture is labelled; integrated unavailability has no fixture fallback |

The implementation uses Python services and SQLite-backed local persistence, a vanilla JavaScript Product UI, Nginx for localhost HTTPS ingress, and Docker Compose for the five services plus ingress. Product uses HttpOnly SameSite cookies and CSRF protection; it never contacts Warden or a target directly. Root `app.py` and flat HTML files are a **historical prototype**, not the V4 deployment.

## Cloud demonstration on Vercel and Render

The [deployment guide](docs/deployment/VERCEL_RENDER.md) covers the public
read-only tour and the separate single-operator synthetic console. Build the
static site with `node deployment/static.mjs` from the repository root.
Leave `KESTREL_CONSOLE_ORIGIN` unset for a standalone public preview.
The dedicated Render image runs only Product and its loopback fixture.
Sessions and synthetic runs reset on restart. **RELEASE_BLOCKED** still
applies to the integrated system. Never publish the Compose stack as the demo.

## Integrated installation and startup (deny-all)

Prerequisites: Python, Docker Desktop/Compose, and a reviewed localhost certificate trusted by the local browser. Follow the [integration runbook](docs/integration/RUNBOOK.md). On a fresh workspace only, provision ignored local credentials and certificate:

```powershell
python integration/setup.py
python integration/tls.py
```

Both refuse to overwrite existing private files. `tls.py` does **not** modify the OS trust store; explicitly review and trust the generated certificate. Never disable certificate verification. Start the candidate overlay:

```powershell
docker compose -f compose.yaml -f compose.candidate.yaml config --quiet
docker compose -f compose.yaml -f compose.candidate.yaml build
docker compose -f compose.yaml -f compose.candidate.yaml up -d
docker compose -f compose.yaml -f compose.candidate.yaml ps -a
```

Controller: <https://localhost:8101>. Product: <https://localhost:8105>. Only those localhost ingress ports are published. Expect an unready Controller and unavailable Product data until the gates are accepted. A trusted HTTPS page does not authorize scanning. Preserve `.integration-local/`, SQLite files, receipts and volumes. Reuse an existing deployment and build only changed services.

## Supported synthetic demonstration

The [Product instructions](components/product/README.md) describe the loopback fixture Controller and Product BFF. Provision operator/deployer tokens privately; there are no defaults. Sign in and keep the **STANDALONE FIXTURE — NOT LIVE** banner visible. Walk through overview → run events → application graph → API inventory → fixture finding and evidence-unavailable detail → approval/audit → cost/budget → report → authenticated deploy revision → retest → candidate unavailable state. The Product demo script (`components/product/scripts/demo_flow.py`) supports an initial fixture run. Retest requires a strictly newer revision. Run IDs are retained per browser session or entered manually because V1 has no list-runs endpoint.

The local final-submission package contains exact demo routes and screenshots. The candidate page intentionally returns **501 unsupported_feature** in standalone fixture mode; the merged Product correction renders this as unavailable instead of a gateway failure.

## Evidence, benchmark and limitations

The [Verification benchmark](benchmarks/results/v4-synthetic-benchmark.md) is a **constructed, nonblind 13-case synthetic fixture**: one labelled violation, five secure, six inconclusive, one unsupported. Its 1 TP / 0 FP / 0 FN and 100% precision/recall apply only to those constructed labels. Comparison heuristics are local reference baselines, not commercial tools; the run used zero LLM calls. The separate [Product scorer fixture](components/product/benchmarks/results/fixture-evaluation.md) has different labels/results and is not live accuracy. Five [local Controller fixture trials](docs/integration/COST_REPORT.md) had medians of 106.727 ms (full) and 101.157 ms (changed event); impact was unknown and work was not pruned, so **no speedup is established**. Paid provider spend and cost per verified live finding are unmeasured.

V1 lacks persistent run listing, evidence-body retrieval through Product and a dedicated RetestResult record. Synthetic reports and remediation are fixture-backed. A displayed fixture finding is never a verified acquired vulnerability. Integrated autonomous execution, genuine corroboration, reviewer-approved scope and independent containment remain blocked. Closed issues and passing CI are engineering evidence, not activation authority. Read the [decision register](docs/integration/DECISIONS.md), [acceptance record](docs/integration/RELEASE_ACCEPTANCE.md) and [owner packet](docs/integration/FINAL_OWNER_REVIEW_PACKET.md) for D01–D07 and their exact evidence requirements. The owner packet contains historical issue dispositions; check current GitHub issue state separately.

## Team and repository

Implementation workstreams: **Prem** — Controller/integration; **Mayank** — Discovery/deployment; **Yasharth** — Verification/evidence engineering; **Ojayit** — Warden; **Tanishka** — Product. These roles are not release sign-offs.

See [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidance and
[SECURITY.md](SECURITY.md) for vulnerability reporting.

| Path | Purpose |
|---|---|
| `components/{controller,discovery,verification,warden,product}/` | Five services, tests and owner documentation |
| `contracts/` | V1 and candidate contract models/manifests |
| `integration/` | Setup, TLS provisioning, smoke checks and shared runtime |
| `docs/integration/` | Runbook, decisions, acceptance and owner review |
| `benchmarks/` | Synthetic scoring and independent-evaluation protocol |
| `compose.yaml`, `compose.candidate.yaml` | Local deny-all deployment |

**Release status:** merged engineering candidate; local synthetic demo available; integrated active release **blocked** pending owner and independent acceptance.
