"""Run inside the target container to deploy an approved local revision."""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path


def main() -> None:
    args = sys.argv[1:]
    body = b""
    if len(args) == 1 and args[0] in {"v2", "v3"}:
        path = f"patch/{args[0]}"
    elif len(args) in (2, 3) and args[0] == "release":
        path = "release"
        faults = args[2].split(",") if len(args) == 3 else []
        body = json.dumps({"view": args[1], "faults": faults}).encode()
    else:
        raise SystemExit("approved revision required")
    config = json.loads(Path("/run/secrets/runtime").read_text())
    request = urllib.request.Request(
        f"http://127.0.0.1:8199/__lab/{path}",
        data=body,
        method="POST",
        headers={"X-Observer-Token": config["LAB_OBSERVER_TOKEN"]},
    )
    with urllib.request.urlopen(request, timeout=3) as response:
        print(json.load(response)["revision"])


if __name__ == "__main__":
    main()
