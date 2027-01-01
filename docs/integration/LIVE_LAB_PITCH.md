# Live-lab finale rehearsal card

## One breath

KESTREL watches a synthetic travel API across deployments. When Version 2 introduces seven known flaws, its bounded, read-only checks go through Warden and produce evidence-backed findings with business impact, severity rationale, and sample owner teams. Version 3 is retested with new evidence before those findings close. This is a change-aware laboratory demonstration, not independent blind validation or a general-purpose scanner.

## Five-minute route

1. Show the eight Docker containers and Version 1's completed secure run.
2. Open API Inventory and explain observed, shadow, and zombie routes. Unknown ownership or exposure stays unknown.
3. Deploy Version 2, wait for completion, and open Findings. Explain the Critical refund invariant and Medium search-filter case; show the synthetic owner labels and Warden evidence references.
4. Deploy Version 3, wait for the new secure run, and show all seven findings resolved by retest.
5. State the limits: the seven categories are known synthetic flaws, fixed rules decide verdicts, the optional AI planner only adds tests from an approved list, and original Controller/Discovery/Verification services are not yet integrated with this lab.

## Hard questions

**Where is the AI?** The AI planner looks at what changed and chooses extra tests from an approved list, with a reason for each. Kestrel runs them, the AI sees the results, and it chooses what to test next or stops. Example: an expired login works on the new page, so it tries expired logins on payment records. The login tests on added pages always run and do not need the AI, so do not say the AI found those. The fixed checks always run, Warden authorizes every request, and recorded evidence decides every result. Claim this only for runs where the Test Plan page shows an AI model name. The recorded benchmark numbers were made without AI.

**Did you plant the bugs?** Yes. The app and labels are developer-controlled. The demonstration proves this workflow on the synthetic fixture, not blind generalization.

**Can a judge choose the challenge?** Yes, a word or number can seed a new selection of known synthetic fault combinations. We tested a full seeded run, but this is still not independent blind evaluation.

**Why is the refund Critical and search Medium?** The refund rule verifies an over-refund relative to paid value, a direct financial-loss condition. The crafted search expression widens results, but does not demonstrate database injection or payment loss. These are reviewed lab severity judgments, not measured real-world losses.

**Who owns each finding?** Displayed teams are examples for the fake website, not identified owners of an external system.

**How is testing contained?** Warden limits requests, identities, allowed routes, time, and network access. The target and sentinel are synthetic and isolated; the run uses read-only checks.

**Can you scan the organisers' site?** Not with this lab as-is. External staging would require explicit scope, authorization, target connectivity, policy, identity, and new validation before a claim.

**What should each teammate practise?** Each person says the one-breath paragraph, then explains their own component's input, decision, output, evidence, and limitation. Run a timed handoff twice and keep the recorded WebM as backup.
