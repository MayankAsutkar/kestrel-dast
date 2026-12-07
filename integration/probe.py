"""Read-only service and network observations, run inside a service container."""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

settings = json.loads(Path("/run/secrets/runtime").read_text())
service = sys.argv[1]
port = {
    "controller": 8101,
    "discovery": 8102,
    "verification": 8103,
    "warden": 8104,
    "product": 8105,
}[service]
token = settings.get("KESTREL_SERVICE_TOKEN", "")
headers = {"Authorization": f"Bearer {token}"} if token else {}
request = urllib.request.Request(f"http://127.0.0.1:{port}/v1/health", headers=headers)
try:
    response = urllib.request.urlopen(request, timeout=5)
except urllib.error.HTTPError as error:
    response = error
with response:
    envelope = json.load(response)
data = envelope.get("data", {})
if response.status < 400:
    ready = data.get("ready", data.get("readiness"))
    if type(ready) is not bool:
        raise ValueError("health response is missing a boolean readiness value")
    if (
        "ready" in data
        and "readiness" in data
        and (type(data["readiness"]) is not bool or data["ready"] != data["readiness"])
    ):
        raise ValueError("conflicting readiness values")
else:
    error_code = envelope.get("error", {}).get("code")
    if not isinstance(error_code, str) or not error_code:
        raise ValueError("health error response is missing an error code")
    ready = False
print(
    json.dumps(
        {
            "service": service,
            "http_status": response.status,
            "schema_version": envelope.get("schema_version"),
            "mode": data.get("mode"),
            "ready": ready,
            "error_code": envelope.get("error", {}).get("code"),
            "uid": os.getuid(),
        }
    )
)
