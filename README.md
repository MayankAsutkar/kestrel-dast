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

## Finals review

This branch is for controlled, synthetic evidence review. The hosted console is outside this change. Integrated execution and production activation remain blocked. The Docker lab uses dedicated Controller, Discovery and Verification adapters alongside the original Warden and Product packages. The command-line standalone lab has a smaller request allowance and cannot complete the full three-revision suite.

Start with the [final release report](FINAL_RELEASE_REPORT.md), [integration report](INTEGRATION_REPORT.md), [merge audit](MERGE_AUDIT.md), [release review and rollback plan](docs/finals/RELEASE_REVIEW.md), [engineering report](FINALS_READINESS.md), [issue checklist](FINALS_CHECKLIST.md), [problem statement map](PS_COMPLIANCE.md), [five-minute presentation](DEMO_GUIDE.md), [judge questions](JUDGE_QA.md), [acceptance prerequisites](docs/finals/ACCEPTANCE.md) and [change log](CHANGELOG_FINALS.md).

### Reviewing the evidence

* The dashboard evaluates all seven required rules and any returned release, additional and follow-up records. A violation remains visible even if the audit fails. Partial runs retain their execution state. Missing or contradictory decisions prevent an all-clear.
* New accepted records require reconciled Warden receipts, a valid audit, complete evidence and a committed transaction. An operator can request a halt from the dashboard. A viewer can inspect the recorded outcome.
* Findings keep stable identities, occurrence history and resolution evidence. A repeated observation updates one local draft. High and critical tickets require an operator decision tied to the latest verified observation. A historical decision alone cannot release a new ticket. Redacted PDF, Markdown and JSON reports are unsigned.
* Inventory labels are inferences. The 90-day traffic log and sample owners are synthetic. Routes seen only in that log are excluded from the observed API download. Open **API Inventory → Compare synthetic registry records** to see the same recorded fixture under two reviewed registry assumptions. The separate JSON file reader stays in the browser. Downloaded inferred OpenAPI is limited to observed, referenced operations.

## Archived results at a glance

| | Recorded laboratory results |
| --- | --- |
| End-to-end lifecycle | Secure baseline → faulty revision → corrected revision |
| Findings | 7 identified and 7 resolved after fresh retesting |
| Historical synthetic evaluation | 28 decisions on four configurations with developer-owned labels. See the sample limits below. |
| Historical median time to first confirmed finding | 6.54 seconds across three positive runs |

[Watch the demonstration video](https://drive.google.com/file/d/1v7kHzB4fEasKV-8g8KQ9OdSs6wzlZtkc/view?usp=drive_link) · [Explore the product screenshots](#product-experience) · [Review the evaluation methodology](#evaluation-and-benchmarks)

## Project overview

KESTREL is a change-aware Dynamic Application Security Testing (DAST) prototype designed for business integrity and application security in B2B travel platforms. The final hackathon submission demonstrates its end-to-end verification lifecycle in a controlled synthetic laboratory.

KESTREL combines deployment history, discovery, reviewed business rules, safety controls, evidence and retesting. The synthetic lab retains the fixed plan. The optional planner introduced in PR #31 can only select additional checks from its approved list. It cannot suppress the fixed plan, select an address or decide a verdict. The offline integration tests used a local stand-in. No external model was contacted.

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

The Command Center brings together run status, application intelligence, findings and historical verification records. Screenshots below depict an earlier build.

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

The archived demonstration used three revisions of a synthetic travel application.

| Revision | Scenario | Open findings | Resolved findings |
| --- | --- | ---: | ---: |
| V1 | Secure baseline | 0 | 0 |
| V2 | Controlled faulty revision | 7 | 0 |
| V3 | Corrected revision, followed by fresh retest | 0 | 7 |

The table describes a recorded synthetic scenario. Resolution requires new, accepted evidence for the affected rule. A closed case can reopen.

### Refund integrity example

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

### Historical developer-controlled laboratory evaluation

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

These measurements came from the developer-controlled synthetic evaluation at frozen implementation `6504ef1`, across four configurations using developer-owned ground-truth labels. The reported median uses three positive runs. Performance and accuracy figures apply to these evaluated laboratory scenarios.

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

The latest reviewed [main workflow at 8eb594f](https://github.com/MayankAsutkar/kestrel-dast/actions/runs/53187960267) passed. The [final release report](FINAL_RELEASE_REPORT.md) gives the results and remote status of this branch, and the [local validation record](FINALS_READINESS.md) lists the commands. The badge above tracks main.

For a quick offline UI regression, install the locked Product development dependencies once and use a local Chrome installation. The three browser checks intercept requests and require no user account or running services.

```text
npm ci --prefix components/product --ignore-scripts --no-audit --no-fund
npm test --prefix components/product
node Kestrel_UI_Check.cjs
node components/product/tests/finals_browser.cjs
node components/product/tests/ui/handoff_browser.cjs
```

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
