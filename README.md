<div align="center">

# KESTREL

### Change-aware security verification for B2B travel platforms

**Hovers over every deploy. Strikes only on proof.**

**TBO VoyageHack 4.0 · Round 2 · PS 3 — Fraud Prevention & Security**

**Team Null Syndicate · Sardar Patel Institute of Technology, Mumbai**

![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?style=flat-square&logo=javascript&logoColor=black)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white)
[![Core integration CI](https://github.com/MayankAsutkar/kestrel-dast/actions/workflows/core-integration.yml/badge.svg?branch=main)](https://github.com/MayankAsutkar/kestrel-dast/actions)

**[Watch the Project Demo Video](https://drive.google.com/file/d/1v7kHzB4fEasKV-8g8KQ9OdSs6wzlZtkc/view?usp=drive_link)**

[Overview](#project-overview) · [Architecture](#system-architecture) · [Demonstration](#controlled-laboratory-demonstration) · [Evaluation](#evaluation-and-benchmarks) · [Quick start](#quick-start) · [Team](#team)

</div>

## Submission at a glance

| | Recorded laboratory results |
| --- | --- |
| End-to-end lifecycle | Secure baseline → faulty revision → corrected revision |
| Findings | 7 identified and 7 resolved after fresh retesting |
| Synthetic evaluation | 28 cases; 100% precision, recall and F1 |
| Median verification time | 6.54 seconds across three positive runs |

[Watch the demonstration video](https://drive.google.com/file/d/1v7kHzB4fEasKV-8g8KQ9OdSs6wzlZtkc/view?usp=drive_link) · [Explore the product screenshots](#product-experience) · [Review the evaluation methodology](#evaluation-and-benchmarks)

## Project overview

KESTREL is a change-aware Dynamic Application Security Testing (DAST) prototype designed for business integrity and application security in B2B travel platforms. The final hackathon submission demonstrates its end-to-end verification lifecycle in a controlled synthetic laboratory.

KESTREL brings together deployment intelligence, application discovery, reviewed business-rule verification, independent safety governance, evidence assessment and fresh retesting after remediation. The full set of fixed, reviewed checks runs for every version. An optional AI planner can add tests from an approved list; it cannot remove a check, choose an address or decide a result.

### The problem

B2B travel platforms coordinate bookings, agencies, suppliers, prices, payments and refunds. Application changes can introduce business-rule violations, broken access boundaries and security regressions. Travel-specific business requirements benefit from dedicated verification alongside conventional security testing.

### Our approach

| Innovation | Why it matters |
| --- | --- |
| Deployment-aware intelligence | Provides context across application revisions and observed API changes. |
| Travel-specific business verification | Addresses booking ownership, fare consistency, payment integrity and refund limits. |
| Independent Warden governance | Separates authorization and safety decisions from verification logic. |
| Evidence-driven lifecycle | Records supporting evidence and requires a fresh secure outcome before resolution. |

## Product experience

The Command Center brings together run status, application intelligence, findings and historical verification records.

![Command Center](components/product/evidence/screenshots/final/console-overview-1440x900.png)

| Findings dashboard | Warden governance |
| --- | --- |
| ![Findings](components/product/evidence/screenshots/final/console-findings-1440x900.png) | ![Warden](components/product/evidence/screenshots/final/console-warden-1440x900.png) |

*Product screenshots captured using the labelled standalone demonstration fixture. See [capture documentation](components/product/evidence/screenshots/final/README.md).*

## System architecture

```mermaid
flowchart LR
    Event[Deployment event] --> Controller
    Controller <--> Discovery
    Controller <--> Verification
    Controller <--> Warden
    Warden --- Lab[Approved synthetic laboratory]
    Controller --> Records[Evidence and run records]
    Records --> Product[Product dashboard]
    Product --> Reports[Reports and retest history]
```

| Component | Responsibility |
| --- | --- |
| Controller | Coordinates deployment events and run lifecycle. |
| Discovery | Maintains API inventory, observations and revision intelligence. |
| Verification | Assesses reviewed requirements and evidence. |
| Warden | Governs approved scope, authorization, limits and audit records. |
| Product | Presents dashboards, findings, reports and retest history. |

The isolated laboratory demonstrates the five-role architecture using dedicated Controller, Discovery and Verification implementations alongside the original Warden and Product packages. The separate integrated engineering profile retains deny-all release controls.

### Verification lifecycle

```mermaid
flowchart LR
    A[Detect] --> B[Discover] --> C[Understand] --> D[Plan]
    D --> E[Authorize] --> F[Verify] --> G[Report] --> H[Retest]
```

KESTREL classifies outcomes according to evidence strength and availability. Confirmation and remediation each require appropriately supported verification results.

## Controlled laboratory demonstration

The isolated laboratory demonstrates a three-revision lifecycle on synthetic travel applications:

| Revision | Scenario | Open findings | Resolved findings |
| --- | --- | ---: | ---: |
| V1 | Secure baseline | 0 | 0 |
| V2 | Controlled faulty revision | 7 | 0 |
| V3 | Corrected revision, followed by fresh retest | 0 | 7 |

Historical findings are retained; the corrected revision must provide new secure evidence before resolution.

### Business use case: refund integrity

A refund larger than the amount originally paid can indicate a business-integrity violation even when an application request succeeds.

| Illustrative metric (synthetic minor units) | Faulty revision | Corrected revision |
| --- | ---: | ---: |
| Booking amount paid | 12,000 | 12,000 |
| Total refund | 15,000 | 3,000 |
| Excess refund | 3,000 | 0 |
| Outcome | Violation | Resolved |

This example illustrates the relationship between application security and travel business rules using synthetic financial values.

## Warden safety and governance

Warden provides an independent boundary for authorization, scope, resource budgets, audit records and emergency suspension. The laboratory uses approved synthetic travel applications and synthetic data exclusively.

The integrated engineering profile enforces deny-all execution controls. Production activation follows the formal owner-approval and independent containment acceptance process described in the [security policy](SECURITY.md) and [release acceptance documentation](docs/integration/RELEASE_ACCEPTANCE.md).

## Evaluation and benchmarks

### Developer-controlled laboratory evaluation

| Metric | Recorded result |
| --- | ---: |
| Evaluation cases | 28 |
| True positives | 13 |
| True negatives | 15 |
| False positives | 0 |
| False negatives | 0 |
| Precision | 100% |
| Recall | 100% |
| F1 score | 100% |
| Median time to verified finding | 6.54 s (3 positive runs) |
| External model calls (recorded before the optional AI planner was added) | 0 |
| External model API cost | 0 |

**Evaluation scope:** Measured results from the developer-controlled synthetic evaluation at frozen implementation `6504ef1`, across four configurations using developer-owned ground-truth labels. The reported median uses three positive runs. Performance and accuracy figures apply to these evaluated laboratory scenarios.

A separate documented laboratory trial observed six main fixture API routes, complete coverage of the four secondary fixture routes and zero out-of-scope sentinel hits within the approved experimental scope.

The 13-case and 28-case synthetic benchmarks are reported as separate experiments. Independent blind benchmarking and production containment certification have their own acceptance tracks outside the scope of the submitted laboratory evidence.

**Sources:** [Laboratory evaluation](integration/live_lab/README.md) · [Benchmark methodology](benchmarks/README.md) · [Historical 13-case evaluation](benchmarks/results/v4-synthetic-benchmark.md)

## Technology stack

| Layer | Technologies |
| --- | --- |
| Backend | Python, FastAPI |
| Frontend | HTML, CSS, JavaScript |
| Visualization | Three.js, WebGL, SVG |
| Persistence | SQLite |
| Interfaces | OpenAPI, JSON contracts |
| Deployment | Docker, Docker Compose, Nginx |
| Authentication | Scoped sessions, optional Google OIDC (disabled by default) |
| Testing and quality | pytest, Playwright, Ruff |
| CI and version control | GitHub Actions, Git |

## Quick start

For authorized local reviewers, the repository offers three clearly separated demonstration contexts:

| Mode | Description |
| --- | --- |
| Standalone fixture | Labelled product demonstration using synthetic records. |
| Isolated laboratory | Controlled synthetic application verification and retest evidence. |
| Integrated engineering profile | Deny-all configuration for governed integration and release review. |

The documented development prerequisites include Git, Python 3.11 or a compatible later version, Docker Desktop with Compose, and Node.js 20 or later for frontend development and testing.

Review the [product documentation](components/product/README.md), [standalone demo guide](components/product/docs/synthetic-demo.md), [isolated laboratory documentation](integration/live_lab/README.md) and [integration runbook](docs/integration/RUNBOOK.md) for the supported, authorized contexts and their boundaries. Keep private credentials, local certificates, runtime databases and evaluator labels outside Git.

## Repository structure

```text
kestrel-dast/
├── .github/
│   └── workflows/              # Continuous integration
├── benchmarks/                 # Evaluation methodology and results
├── components/
│   ├── controller/
│   ├── discovery/
│   ├── verification/
│   ├── warden/
│   └── product/                # Dashboard and screenshots
├── contracts/                  # Shared interface contracts
├── demo-automation/            # Demonstration-related tooling
├── docs/
│   ├── integration/
│   └── security/
├── integration/
│   └── live_lab/               # Isolated synthetic laboratory
├── legacy/
│   └── v1-prototype/           # Historical prototype archive
├── compose.yaml
├── compose.candidate.yaml
├── compose.live-lab.yaml
├── Dockerfile.live-lab
├── CONTRIBUTING.md
├── SECURITY.md
└── README.md
```

The [legacy directory](legacy/README.md) preserves earlier prototype assets in their original relative layout as a historical archive, separate from the current five-component submission.

## Testing and validation

The repository includes backend unit tests, contract and integration tests, frontend tests, browser validation and synthetic benchmark evaluation.

[PR #27](https://github.com/MayankAsutkar/kestrel-dast/pull/27) was merged into the default branch. Its merge commit passed the [recorded core integration workflow](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/51338460249), and the subsequent [README screenshot update workflow](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/51345482553) also passed. [PR #28](https://github.com/MayankAsutkar/kestrel-dast/pull/28) (live-lab admission and evidence-contract fixes) was then merged; its merge commit passed the [core integration workflow](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/51402512224). Current CI status is tracked by the badge above and the [Actions page](https://github.com/MayankAsutkar/kestrel-dast/actions).

## Business impact and expansion opportunities

KESTREL is designed to reduce exposure to business-rule violations, increase visibility into deployment regressions and improve traceability from findings through remediation. These are intended outcomes of the project design.

The laboratory submission connects deployment intelligence, reviewed verification, evidence-backed findings and fresh retesting in one governed workflow. Future expansion opportunities include broader travel-domain coverage and a wider approved test list for the AI planner; independent evaluation and production readiness remain separate acceptance tracks.

## Team

**Team Null Syndicate — Sardar Patel Institute of Technology, Mumbai**

| Member | Contribution |
| --- | --- |
| [Prem Yadav](https://github.com/Prem7105) | Controller, orchestration and integration |
| [Mayank Asutkar](https://github.com/MayankAsutkar) | Discovery and deployment intelligence |
| [Yasharth Poddar](https://github.com/Yasharthpoddar) | Verification and evidence engineering |
| [Ojayit Telang](https://github.com/ojayit2006) | Warden and execution governance |
| [Tanishka Gharwade](https://github.com/TanishkaaGharwade) | Product dashboard and user experience |

## Documentation

| Document | Purpose |
| --- | --- |
| [Security policy](SECURITY.md) | Responsible vulnerability reporting |
| [Contributing guide](CONTRIBUTING.md) | Contribution and validation requirements |
| [Laboratory documentation](integration/live_lab/README.md) | Synthetic laboratory evaluation and scope |
| [Benchmark methodology](benchmarks/README.md) | Evaluation protocol |
| [Integration decisions](docs/integration/DECISIONS.md) | Integration governance and owner decisions |
| [Release acceptance](docs/integration/RELEASE_ACCEPTANCE.md) | Release governance and acceptance criteria |
| [Open owner decisions](docs/integration/OPEN_OWNER_DECISIONS.md) | Unresolved acceptance items, issue dispositions and repository settings awaiting owners |

---

<div align="center">

**KESTREL · Change-aware. Evidence-driven. Safety-governed.**

Developed for TBO VoyageHack 4.0 by Team Null Syndicate.

</div>
