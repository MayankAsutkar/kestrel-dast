# Yasharth: real evidence compatibility and D01/D05 review

Requested on baseline d8ee9d1; owner branch `integration/verification`.
Please return a reviewed owned-path SHA, examples and tests.

`verification/contracts.py` requires `test_plan` and `model_suggestion_refs`;
Controller previously used `plan` and `suggestion_refs`. Prem now adapts those fields
and validates actual DTO decoding. Verification uses `readiness/supported_capabilities`;
Warden uses `ready/executable_capability_refs` plus other fields, so strict WardenClient
health parsing does not match the actual Warden producer.

`verification/core.py:49` and `warden_client.py:74` expect a singular `measurement`
with a reviewed schema. Warden `service.py:663` returns plural `measurements` with
different contents. Renaming alone cannot establish deterministic proof.

- Agree the actual capability/measurement schema with Ojayit, including run/revision,
  controls, immutable binding and artifact digest; do not coerce prose into evidence.
- Review readiness DTO compatibility and provide scoped service identity config;
  the environment-only service token currently has unrestricted target/run scope.
- Document how immutable reviewed planning bindings are provisioned without caller
  authority. Keep integrated policy disabled until review.
- Supply actual compatible evidence examples, secure/legitimate/inconclusive tests,
  fresh retest results and unsupported-schema rejection. Exclude hidden evaluator labels.

Prem's Controller active path remains gated. See DECISIONS.md D01/D02/D03/D05.
