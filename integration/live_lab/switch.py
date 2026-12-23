"""Run inside the target container to deploy an approved local revision."""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in {"v2", "v3"}:
        raise SystemExit("approved revision required")
    config = json.loads(Path("/run/secrets/runtime").read_text())
    request = urllib.request.Request(
        f"http://127.0.0.1:8199/__lab/patch/{sys.argv[1]}",
        data=b"",
        method="POST",
        headers={"X-Observer-Token": config["LAB_OBSERVER_TOKEN"]},
    )
    with urllib.request.urlopen(request, timeout=3) as response:
        print(json.load(response)["revision"])


if __name__ == "__main__":
    main()
