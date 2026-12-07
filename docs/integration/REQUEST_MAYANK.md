# Mayank: integrated Discovery and D01/D05 review

Requested on baseline d8ee9d1; owner branch `integration/discovery`.
Please change only your owned component and reply with SHA, example envelopes and tests.

Observed in `components/discovery/discovery/api.py:77`: readiness is restricted to
standalone mode. `/v1/discover` consumes preloaded fixture corpora and refuses live
change events (`api.py:175`). There is no service auth. Its DTO aliases are
`TargetProfile`, `Limits`, `ChangeEvent` in `discovery/contracts.py`.

Prem's candidate HTTP adapter now maps controller snake-case domain fields to those
actual aliases without dropping fields. Please review that mapping. Requested work:

- Implement authenticated, target/run-scoped integrated observations via Ojayit's
  reviewed Warden capability; no arbitrary destination or fixture fallback.
- Supply the observation/evidence reference contract, capability IDs and provenance
  semantics, including real immutable snapshot/revision binding.
- Accept authenticated deployment events, compute conservative complete/partial/unknown
  impact, and retain unknowns when prior context is unavailable.
- Supply positive/negative actual producer examples and readiness evidence. Root Compose
  overrides the loopback-only entrypoint with uvicorn `0.0.0.0:8102` on a private network.

Current behavior remains fail-closed. Prem does not modify Discovery or claim it works
in integrated mode. See DECISIONS.md D01/D05/D07 and candidate schemas under contracts/.
