# Phase B operator commands (run on the Docker host)

Status: prepared, NOT executed. No evidence in this file. Dispatch and all
activation gates stay closed; these commands issue zero target operations.

1. Check out the exact commit under review; `git status --porcelain` must be
   empty (the report records `source.dirty`).
2. Validate and start the deny-all stack with explicit combined selection:
   `docker compose -f compose.yaml -f compose.candidate.yaml config --quiet`
   `docker compose -f compose.yaml -f compose.candidate.yaml up -d --build`
3. Run the preflight (waits up to 90 s for Docker health to settle):
   `python integration/smoke.py --output docs/integration/evidence/<name>.json`
4. Review the JSON: `compose_files` hashes, `compose_sha256` (combined, differs
   from the historical root-only `fac0aa13...`), `source.git_sha`/`dirty`,
   per-service `mounts` (shared-package mounts read-only), `image_id`,
   `health_settled`. If any service is not settled, do not claim settled health.
5. Record the file's SHA256 and the reviewer's name. `target_operations: 0` is a
   constant, not an independent packet/effect measurement.
