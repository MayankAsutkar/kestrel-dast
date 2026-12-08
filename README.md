# Kestrel V4 integration

The five component sources are merged, but real integrated scanning is **blocked**
pending owner compatibility decisions and independent safety review. The root Compose
deployment starts the actual services in deny-all mode. No lab target or paid provider
is configured, and unavailable services never fall back to fixtures.

See [the integration runbook](docs/integration/RUNBOOK.md),
[decision register](docs/integration/DECISIONS.md),
[Yasharth's engineering completion report](docs/integration/YASHARTH_COMPLETION.md),
[Mayank's completion summary](docs/integration/MAYANK_COMPLETION_SUMMARY.md), and
[Prem's handoff](docs/integration/HANDOFF.md) for current evidence, CI workflows, and remaining release blockers (`RELEASE_BLOCKED`).
The controller has independently tested durable orchestration, bounded peer transport,
authenticated control APIs, a conservative budget ledger and a fixture-only model gateway.

From the repository root, after installing Python and Docker Desktop:

```powershell
python integration/setup.py
python integration/tls.py
docker compose build
docker compose up -d
python integration/smoke.py --output components/controller/evidence/v4-runtime.json
```

TLS ingress binds only `https://localhost:8101` (Controller) and
`https://localhost:8105` (Product). Provision/trust a local certificate before browser
use; setup does not modify OS trust. Service readiness remains false until integration
blockers are resolved. Product's baseline API currently overstates readiness; the root
health check also checks Controller readiness and this is tracked for its owner.
Stop only this project with `docker compose stop`. Preserve volumes for recovery.

## Historical prototype documentation

The following describes the earlier root prototype and its historical claims.
Those claims were not reverified by the V4 workstream. The prototype is not started by
V4 Compose and is not the approved integrated execution path.

# Kestrel — Mission Control (prototype)

A professional, multi-page security dashboard for the Kestrel agentic-DAST
concept (MASTER_PLAN.md), running as a real website against a real
vulnerable target. Light theme, self-contained SVG charts (no external
libraries — safe on conference wifi). Verified end-to-end before delivery.

## Pages

| Page | What it shows |
|---|---|
| **Landing** (`landing.html`, served at `/`) | Hero with a **three.js** 3D node-network animation, headline, key stats, feature cards, and CTAs into the app |
| **Overview** (`index.html`) | KPIs, severity donut, findings-by-class bars, request-volume sparkline, inventory donut, highest-impact finding |
| **Live Scan** (`scan.html`) | The full 10-agent loop animating stage-by-stage, live agent feed, run counters, audit-chain gauge — **click "Run scan on deploy"** |
| **Attack Playground** (`play.html`) | **Hands-on** — log in as either agency and run the exploits yourself against the live API; one-click IDOR and fare-tamper that fire a "CONFIRMED" banner with the real response |
| **Findings** (`findings.html`) | Severity mix, KBIS bars, finding cards — **click any card** to open a detail drawer with the real attack request, real server response, replay command, fix, CVSS |
| **Knowledge Graph** (`graph.html`) | Interactive provenance graph — agency → user → booking → traveller, with the animated **IDOR violation edge**; plus the mined dataflow |
| **API Inventory** (`inventory.html`) | Classification donut, auth-exposure bars, endpoint table (active/zombie/shadow + 6-field recommendation) |
| **Warden Audit** (`audit.html`) | Request KPIs, requests-by-case bars, hash-chained audit table |

## Run

All files go in **one folder** (the app auto-detects a flat layout). Then:

```bash
pip install flask requests
python app.py
```

Open **http://127.0.0.1:5000**. Navigate with the left sidebar. On the
**Live Scan** page, click **Run scan on deploy** to drive the pipeline live.

Open **http://127.0.0.1:5000** — you land on the hero page; click **Launch
live scan** or **Open Mission Control** to enter the dashboard.

Files needed (12, all in one folder): `app.py`, `landing.html`, `index.html`,
`scan.html`, `findings.html`, `graph.html`, `inventory.html`, `audit.html`,
`style.css`, `charts.js`, `common.js`, `hero.js`.

**Note on the landing hero:** it loads three.js from a CDN
(`cdnjs.cloudflare.com`) for the 3D node network. With internet it shows the
3D animation; **offline it automatically falls back** to a self-contained 2D
particle network, so the hero never goes blank. The dashboard itself uses no
external libraries and is fully offline.

## What's real vs. illustrative

- **Real:** the S1 (cross-agency IDOR) and S4 (fare tampering) findings —
  actual HTTP traffic through a Warden-lite egress gateway (scope allowlist
  + rate limit + hash-chained audit) against a live vulnerable API. Canary
  provenance, owner/negative controls, 2× reproduction, KBIS scoring, and
  the audit hash chain are all genuine and recomputed each run.
- **Illustrative scaffolding:** discovery/inventory rows (zombie/shadow),
  per-agent narration and timings — they dress the two real findings in the
  full master-plan loop. Say this to judges; it's in the footer too.

## On stage

1. Start on **Overview** — "here's our posture after a deploy."
2. Go to **Live Scan**, click Run — pipeline lights up, findings confirm live.
3. **Findings** — confidence ladder, KBIS, owner, fix.
4. **Safety**: on Live Scan the out-of-scope request is blocked; on **Warden
   Audit** show the hash chain. "Every request is auditable and replayable."
5. **API Inventory** — "we build the map without a spec and flag zombie/shadow."

2 of 11 planned scenarios. Not the full production architecture.
