"""Load only this service's mounted lab secrets, then exec its process."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path


def main() -> None:
    values = json.loads(Path("/run/secrets/runtime").read_text())
    if not isinstance(values, dict) or not sys.argv[1:]:
        raise SystemExit("invalid runtime configuration")
    for key, value in values.items():
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", key) or not isinstance(value, str):
            raise SystemExit("invalid runtime configuration")
        os.environ[key] = value
    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == "__main__":
    main()
