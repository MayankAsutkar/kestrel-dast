# V4 local fixture measurement

Five paired, sequential fixture trials on Windows 10 build 26300, Python 3.11.9, existing workstation. Each used actual Controller state and SQLite with non-forwarding fixture peers. The median full fixture run was **106.727 ms** (five peer calls); the median changed-event fixture run was **101.157 ms** (six peer calls). Duplicate event handling made zero additional peer calls. The complete trial values and CPU times are in `components/controller/evidence/v4-measurements.json`.

The fixture impact response was unknown, so change work was **not** pruned. The small wall-time difference is not a supported targeted-retest speedup; no matched live workload, p95, finding precision or independent benchmark was measured. No real provider was dispatched, so paid model charges were not incurred. Workstation compute was not priced because no allocation or electricity rate was measured. Cost per verified finding is undefined because no live verified finding exists.

The rule-only path is the default. Optional model input remains bounded, redacted, untrusted and without authority over actions, policy or verdicts. Enabling a provider would require separate authorization, real price records and a new measured evaluation.
