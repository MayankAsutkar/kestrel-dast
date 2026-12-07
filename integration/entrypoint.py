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
os.execvp(sys.argv[1], sys.argv[1:])
