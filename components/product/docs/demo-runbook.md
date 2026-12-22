# Demo runbook — six minutes, flexible

Use **B, the standalone fixture**, for the competition. See the
[Windows rehearsal guide](synthetic-demo.md) for PowerShell setup and an
optional scripted retest. Integrated execution remains disabled. Variant C
uses synthetic peers and has no fixture retest result extension.

Rules for the presenter:
- Say what you see. Read numbers off the screen; do not quote numbers from
  this document. Record actual times in the log at the end.
- The banner at the top tells the truth about data origin. Point at it.
- Never demonstrate anything against a non-approved target. No real
  customer, payment or booking actions.

## Setup (before the slot)

Variant B, standalone fixture (two terminals, from `components/product/`):

```sh
# terminal 1: labelled fixture controller (synthetic data only)
export KESTREL_FIXTURE_TOKENS='{"<your-demo-token>":{"identity_ref":"fx-operator-1","roles":["operator","viewer","reviewer"]}}'
export KESTREL_FIXTURE_STEP_SECONDS=2
python -m fixtures.controller.fixture_controller
# terminal 2: product
KESTREL_MODE=standalone python -m server.app
```

Variant A, integrated:

```sh
KESTREL_MODE=integrated KESTREL_CONTROLLER_URL=https://<controller-host> \
KESTREL_COOKIE_SECURE=1 python -m server.app   # serve behind HTTPS
```

Variant C, real Controller code on synthetic peers (rehearsal only, not live):
start the Controller per `components/controller/README.md` on 127.0.0.1:8101
with test-only tokens, then
`KESTREL_MODE=standalone KESTREL_CONTROLLER_URL=http://127.0.0.1:8101 python -m server.app`.
Before presenting, run `scripts/real_controller_check.py`. The banner still says
STANDALONE: say so.

If the banner says `CONTROLLER UNAVAILABLE`, `CONTROLLER NOT READY` or `MODE MISMATCH`, stop. The
product deliberately shows no data, and fixture data must not be substituted.

## Timeline

| Time | Page | What to show (from actual screen) | Talking point |
|---|---|---|---|
| 0:00–0:30 | Banner + Overview | Data-origin banner; each panel loads independently; unknown ≠ 0 | "Everything here comes from the Controller API. If a peer is down you see 'unavailable', not a fake number." |
| 0:30–1:15 | Targets & runs | Register a new target or choose Use existing target, then Start run | "Reusing a registration keeps its policy, identities and expiry unchanged." |
| 1:15–2:00 | Live scan | Ordered events with source badges. Wait for awaiting_approval. | "The run pauses for review. Findings appear after approval." |
| 2:00–2:45 | Warden console | Pending approval with the exact plan digest and expiry; approve; audit integrity and completeness | "A human approves this exact digest. Integrity is Warden's check; completeness 'unknown' is shown, not hidden." Optionally show halt: requested vs confirmed vs uncertain. |
| 2:45–3:45 | Findings → detail | Confirmed vs candidate / inconclusive / review_required; the synthetic `<img onerror>` title shows as plain text | "Only confirmed is a vulnerability. Hostile text from the target can't run in our UI." |
| 3:45–4:30 | API inventory + graph | Active / zombie / shadow / unknown; six PS fields; inferred edges labelled | "Unknown last-traffic stays unknown. Inferred OpenAPI is marked unsupported because Contract V1 doesn't expose it." |
| 4:30–5:15 | Cost console | Actual / reserved / uncertain, measurement source badge | "Fixture or estimate values are never presented as billed spend." |
| 5:15–6:00 | Reports | Download JSON + Markdown; open the Markdown preview; show `redactions_applied` | "Versioned report schema; secrets redacted; unavailable vs unsupported sections stated." |

For the optional fixture retest, have the separate deployer advance the
revision. Request a retest from the original booking finding. Show the
synthetic outcome in the timeline and both exports. A run completing on
its own provides no evidence of a fix. The scorer rejects fixture reports
when `--require-live` is set.

## Backup if network or peers fail

1. Switch to variant B and say "standalone fixture" out loud. The banner
   says it too.
2. Or show the recorded fixture artifacts: `evidence/screenshots/*.png` and
   `benchmarks/results/fixture-evaluation.md`, labelled as recorded fixture
   output with their timestamps.

## Rehearsal log (fill with actual values)

| Date/time (UTC) | Variant | Presenter | Duration | Issues |
|---|---|---|---|---|
| | | | | |
