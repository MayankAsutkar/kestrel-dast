# Contract 1.1 Option B — unratified review candidate

Status: **OWNER_DECISION_REQUIRED**. The accompanying JSON Schema contains the
proposed complete `VerifyInput` data shape, its extension member, and the
ownership measurement fragment; it is neither a complete wire protocol nor a proof validator. Nothing in the
runtime imports or advertises it. Its format and offline tests do not establish
authentication, provenance, authorization, reviewer approval or truth.

The unchanged V1 `TestPlan.plan_id` and exact plan fields are shared identity.
Verification independently maintains its existing `ResolvedScope` planning
digest and validated review, graph, resource, snapshot and limits bindings.
Warden independently recomputes its separate authorization digest from the
run, identity, plan and resolved policy, limits and capability digests. These
digests are not interchangeable. Option B proposes an optional
`authorization_digest` member in `VerifyInput`; any future approved live path
must require it and compare it to authenticated Warden evidence and a trusted
authorization decision. An assertion supplied by a caller alone grants no
authority. No new shared digest algorithm is specified.

The reviewed policy store, not an observation or client, supplies expected
access, relationship, scope, reviewed revision, identity and immutable limits.
Any future live evidence must prove matching plan/run/target/revision/snapshot,
identity, policy and unexpired limits and authorization; recompute the artifact
digest over agreed canonical bytes; verify trusted source and unique audit and
provenance references; check two distinct sources, ordered fresh timestamps,
controls, authentication validity and agreeing observations. Invalid or missing
data must abstain. JSON Schema alone does not enforce these relationships,
freshness, digest semantics or independent source trust. A shape-valid example
is synthetic test data, not evidence. `http-observation.v1` remains unsupported
as ownership proof.

Migration: keep V1 strict validators, fixture-only behavior and current dispatch
and approval gates unchanged until Prem, Yasharth, Ojayit, Mayank and the
independent safety reviewer approve exact interfaces, digest canonicalization,
authority and test evidence. Explicit version negotiation and producer/consumer
compatibility tests must precede any implementation; old strict V1 parsers will
reject an added field. Retest input, canonicalization, durable decision handoff,
receipt integration and deployment provisioning need joint specification. A
rollback must disable advertisement and integrated policy while preserving
uncertain records, not silently fall back to fixtures or replay operations.

Run offline schema tests with `python -m pip install -r
integration/requirements-candidate-test.txt` in a project environment, then
`python -m pytest integration/tests/test_v11_candidate.py`. These tests cover
shape compatibility only, not the required joint acceptance or owner review.
The candidate copies the actual Verification V1 reference constraints (200
characters, alphanumeric initial character and `[A-Za-z0-9_.:-]` thereafter),
preserving its strict parser. The `expires_at` member has V1's exported schema
shape only: V1's actual UTC validation still runs in its model and is not
represented by the exported string type. Passing JSON Schema is insufficient.

## Offline candidate DTO implementation

`components/verification/verification/review_v11.py` now provides strict
offline-only DTOs for this proposed VerifyInput extension and corroborated
ownership shape. The active V1 API, Warden client, readiness and verdict logic
do not import them. Tests require explicit V1 rejection of the added field and
reject fixture-labelled or `http-observation.v1` evidence from the proposed
live shape. Shape decoding alone does not authenticate provenance, verify an
artifact digest, establish two independent sources or grant authority.

Warden's current `/v1/observe` does not provide a trusted reviewed application
revision. Its evidence record revision comes from a target response header;
Discovery must not use it as the run revision. D05 needs a negotiated Warden
producer version with a policy-resolved capability and independently reviewed
run context, plus a matching Discovery consumer and positive/negative actual
producer tests. Until ratification, no V1.1 advertisement or fallback is allowed.
