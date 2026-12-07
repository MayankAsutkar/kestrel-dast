"""Docker readiness is semantic; HTTP 200 alone is insufficient."""

import json
import os
import sys
import urllib.request
from pathlib import Path

try:
    settings = json.loads(Path("/run/secrets/runtime").read_text())
    token = settings.get("KESTREL_SERVICE_TOKEN", "")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    req = urllib.request.Request(
        f"http://127.0.0.1:{os.environ['KESTREL_PORT']}/v1/health", headers=headers
    )
    with urllib.request.urlopen(req, timeout=3) as response:
        envelope = json.load(response)
    data = envelope["data"]
    key = "readiness" if os.environ["KESTREL_PORT"] == "8103" else "ready"
    ok = envelope["schema_version"] == "1.0" and data.get(key) is True
    ok = ok and data.get("mode") == "integrated"
    if ok and os.environ["KESTREL_PORT"] == "8105":
        # Baseline Product reports reachability, not upstream readiness. Keep
        # deployment health honest while its owner implements D06.
        with urllib.request.urlopen(
            os.environ["KESTREL_CONTROLLER_URL"] + "/v1/health", timeout=3
        ) as upstream:
            controller = json.load(upstream)
        ok = controller.get("data", {}).get("ready") is True
except Exception:  # noqa: BLE001 - readiness failures must remain unhealthy
    ok = False
sys.exit(0 if ok else 1)
