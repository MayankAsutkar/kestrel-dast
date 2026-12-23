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

[Overview](#project-overview) · [Architecture](#system-architecture) · [Demonstration](#controlled-laboratory-demonstration) · [Evaluation](#evaluation-and-benchmarks) · [Quick start](#quick-start) · [Team](#team)

</div>

> **Submission status:** Working, controlled synthetic-laboratory prototype with a separate, deny-all integrated engineering candidate. Production dispatch is not approved. Independent containment and blind evaluation remain pending.

![KESTREL product landing page](components/product/evidence/screenshots/final/landing-1440x900.png)

## Project overview

KESTREL is a change-aware Dynamic Application Security Testing (DAST) prototype focused on business integrity and application security in B2B travel platforms.

It brings together deployment intelligence, application discovery, reviewed business-rule verification, independent safety governance, evidence assessment and fresh retesting after remediation. Its long-term vision is governed agentic security verification; the current demonstration uses fixed, reviewed plans.

### The problem

B2B travel platforms coordinate bookings, agencies, suppliers, prices, payments and refunds. Application changes can introduce business-rule violations, broken access boundaries and security regressions. Conventional testing alone may not verify a platform's application-specific business requirements.

### Our approach

| Innovation | Why it matters |
| --- | --- |
| Deployment-aware intelligence | Provides context across application revisions and observed API changes. |
| Travel-specific business verification | Addresses booking ownership, fare consistency, payment integrity and refund limits. |
| Independent Warden governance | Separates authorization and safety decisions from verification logic. |
| Evidence-driven lifecycle | Records supporting evidence and requires a fresh secure outcome before resolution. |

## Product experience

The Command Center presents runs, revision intelligence, API inventory, findings, historical retests, evidence and resource accounting in one interface.

![Command Center](components/product/evidence/screenshots/final/console-overview-1440x900.png)

| API inventory | Knowledge graph |
| --- | --- |
| ![Inventory](components/product/evidence/screenshots/final/console-inventory-1440x900.png) | ![Graph](components/product/evidence/screenshots/final/console-graph-1440x900.png) |
| **Findings** | **Warden governance** |
| ![Findings](components/product/evidence/screenshots/final/console-findings-1440x900.png) | ![Warden](components/product/evidence/screenshots/final/console-warden-1440x900.png) |
| **Retest history** | **Reports** |
| ![Retest](components/product/evidence/screenshots/final/console-retest-1440x900.png) | ![Reports](components/product/evidence/screenshots/final/console-reports-1440x900.png) |

*These repository screenshots were captured against the labelled standalone synthetic fixture. They illustrate the product interface, not a production or live assessment. See the [capture documentation](components/product/evidence/screenshots/final/README.md).*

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

The isolated live laboratory uses dedicated Controller, Discovery and Verification implementations alongside the original Warden and Product packages. These laboratory adapters are separate implementations, not fully integrated original services. The original integrated candidate retains its deny-all release gates.

### Verification lifecycle

```mermaid
flowchart LR
    A[Detect] --> B[Discover] --> C[Understand] --> D[Plan]
    D --> E[Authorize] --> F[Verify] --> G[Report] --> H[Retest]
```

KESTREL distinguishes verified, inconclusive, unsupported and unavailable states. It does not turn uncertain evidence or a completed run into a confirmed finding or a proof of remediation.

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

This example illustrates the relationship between application security and travel business rules; the amounts are illustrative synthetic values, not production financial records.

## Warden safety and governance

Warden represents an independent boundary for authorization, scope, resource budgets, audit records and emergency suspension. The laboratory is restricted to approved synthetic applications; it contains no real customer, supplier, payment or messaging service.

The integrated candidate remains non-dispatching. Formal owner decisions and independent containment acceptance are required before any production activation. See [Security policy](SECURITY.md) and [Release acceptance](docs/integration/RELEASE_ACCEPTANCE.md).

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
| External model calls | 0 |
| External model API cost | 0 |

These results belong to the historical developer-controlled synthetic evaluation at frozen implementation `6504ef1` (four configurations, developer-owned ground-truth labels). They do not establish production accuracy, independent certification or a reliable tail-latency estimate.

A separate documented laboratory trial observed six main fixture API routes, four of four secondary fixture routes and zero out-of-scope sentinel hits. These are bounded laboratory observations, not a claim of general coverage or formally accepted containment.

The earlier 13-case synthetic benchmark is a separate experiment; its results must not be combined with the 28-case evaluation. An independent blind score remains pending.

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
| Integrated candidate | Non-dispatching engineering build; active release remains blocked. |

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
│   └── v1-prototype/           # Historical prototype, not the current app
├── compose.yaml
├── compose.candidate.yaml
├── compose.live-lab.yaml
├── Dockerfile.live-lab
├── CONTRIBUTING.md
├── SECURITY.md
└── README.md
```

The [legacy directory](legacy/README.md) preserves earlier prototype assets in their original relative layout. They are historical artifacts, not the approved current application or production security evidence.

## Testing and validation

The repository includes backend unit tests, contract and integration tests, frontend tests, browser validation and synthetic benchmark evaluation.

[PR #27](https://github.com/MayankAsutkar/kestrel-dast/pull/27) was merged into the default branch. Its merge commit passed the [recorded core integration workflow](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/51338460249). Current CI status is tracked by the badge above and the [Actions page](https://github.com/MayankAsutkar/kestrel-dast/actions).

Passing engineering checks does not establish independent safety acceptance or production readiness.

## Business impact and roadmap

KESTREL aims to reduce financial exposure from business-rule violations, provide earlier visibility into deployment regressions and improve traceability between findings and remediation. These are intended benefits, not measured production savings.

| Established in the prototype | Further work |
| --- | --- |
| Reviewed, fixed verification plans | Independently reviewed autonomous planning |
| Synthetic application and revision lifecycle | Broader travel-domain coverage and original-component integration |
| Evidence-backed laboratory findings and secure retests | Independent blind evaluation and containment acceptance |
| Scoped laboratory governance | Formal production readiness and operating-cost assessment |
| Optional Google OIDC implementation | Genuine authorized OAuth acceptance in the laboratory |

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
| [Laboratory documentation](integration/live_lab/README.md) | Synthetic laboratory results and limits |
| [Benchmark methodology](benchmarks/README.md) | Evaluation protocol |
| [Integration decisions](docs/integration/DECISIONS.md) | Outstanding owner decisions |
| [Release acceptance](docs/integration/RELEASE_ACCEPTANCE.md) | Acceptance requirements and release limits |

---

<div align="center">

**KESTREL · Change-aware. Evidence-driven. Safety-governed.**

Developed for TBO VoyageHack 4.0 by Team Null Syndicate.

</div>
