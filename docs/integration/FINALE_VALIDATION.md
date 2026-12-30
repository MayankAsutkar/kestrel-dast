# Finale validation handoff

## Completed

- Findings show business severity, rationale, and explicitly synthetic owner teams.
- Shadow/zombie API reviews show recommendations and observed fields; unverified facts remain unknown.
- Lab sign-in admission distinguishes lab, integrated, and standalone modes.
- Added repeatable demo recording and a finale pitch/rehearsal card.
- Added the operator challenge runner and fixed rejection of fresh runs whose session-local revision numbers repeat historical numbers. Historical run IDs remain rejected.
- Rehearsed Version 1 through Version 3: seven findings opened and then resolved by fresh retesting.
- Ran the 28-case synthetic source evaluation: 13 true positives, 15 true negatives, zero false positives or false negatives.
- Completed two seeded 14-case challenges. The second had six true positives, eight true negatives, zero false positives, false negatives, or inconclusive results. Verified its scorecard through the Product API and browser.

## Test results

- Benchmark/integration after merging newer GitHub fixes: 230 passed, one skipped.
- Product Python after merging newer GitHub fixes: 288 passed.
- Controller: 80 passed, seven subtests passed.
- Discovery: 13 passed.
- Verification: 157 passed.
- Warden: suite succeeded, two skipped.
- UI Node after merging newer GitHub fixes: 31 passed.
- Browser E2E after merging newer GitHub fixes: all 17 passed, including the previously failing login navigation test.
- Scoped Ruff checks passed.

## Remaining

- Rehearse the team handoff and verify the backup video on the presentation laptop.
- Confirm the organisers' demo target yourselves. No organiser message was sent.
- External staging integration and live Google OAuth were not validated by this rehearsal.

The challenge selects from seven known synthetic flaw categories. These are developer-run laboratory results, not independent blind validation or evidence of general-purpose scanning. The lab uses deterministic verdicts, not model reasoning. The existing title remains unchanged.

Session credentials, private challenge artifacts, and the recorded video remain local and are not committed. See `benchmarks/README.md` for challenge setup and `docs/integration/LIVE_LAB_PITCH.md` for presentation notes.
