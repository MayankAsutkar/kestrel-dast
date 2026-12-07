"""Load only this service's secret configuration, then run its real entrypoint."""

import json
import os
import sys
from pathlib import Path

settings = json.loads(Path("/run/secrets/runtime").read_text())
if not isinstance(settings, dict) or any(
    not isinstance(key, str) or not isinstance(value, str)
    for key, value in settings.items()
):
    raise SystemExit("Invalid service configuration")
os.environ.update(settings)
if os.environ.get("KESTREL_CANDIDATE_REGISTRATION") == "synthetic":
    # Shared candidate package is an explicitly mounted, read-only source.
    shared = "/candidate-shared"
    if not Path(shared, "contracts", "candidate_runtime.py").is_file():
        raise SystemExit("Candidate shared package is unavailable")
    os.environ["PYTHONPATH"] = shared + os.pathsep + os.environ.get("PYTHONPATH", "")
os.execvp(sys.argv[1], sys.argv[1:])
