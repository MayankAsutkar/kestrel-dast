"""Read-only service and network observations, run inside a service container."""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate health response field")
        result[key] = value
    return result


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
    envelope = json.load(response, object_pairs_hook=unique_fields)
allowed_envelopes = [
    {"schema_version", "request_id", "data"},
    {"schema_version", "request_id", "error"},
]
if service == "product":
    allowed_envelopes = [{"schema_version", "request_id", "data", "meta"}]
if (
    not isinstance(envelope, dict)
    or envelope.get("schema_version") != "1.0"
    or not isinstance(envelope.get("request_id"), str)
    or not envelope["request_id"]
    or ("data" in envelope) == ("error" in envelope)
    or set(envelope) not in allowed_envelopes
):
    raise ValueError("invalid health envelope")
data = envelope.get("data", {})
if service == "product":
    meta = envelope["meta"]
    if (
        not isinstance(meta, dict)
        or set(meta) != {"mode", "data_origin"}
        or meta["mode"] != "integrated"
        or meta["data_origin"] != "INTEGRATED — LIVE CONTROLLER"
        or not isinstance(data, dict)
        or set(data) != {"mode", "revision", "contract_version", "ready"}
        or data.get("mode") != meta["mode"]
        or not isinstance(data.get("revision"), str)
        or not data["revision"]
        or data.get("contract_version") != "1.0"
    ):
        raise ValueError("invalid Product health metadata")
if response.status == 200 or (
    service == "warden" and response.status == 503 and "data" in envelope
):
    if not isinstance(data, dict):
        raise ValueError("invalid health data")
    ready = data.get("ready", data.get("readiness"))
    if type(ready) is not bool:
        raise ValueError("health response is missing a boolean readiness value")
    if (
        "ready" in data
        and "readiness" in data
        and (type(data["readiness"]) is not bool or data["ready"] != data["readiness"])
    ):
        raise ValueError("conflicting readiness values")
    if response.status == 503 and (
        set(data)
        != {
            "mode",
            "revision",
            "contract_version",
            "readiness",
            "supported_capabilities",
        }
        or data["mode"] != "integrated"
        or not isinstance(data["revision"], str)
        or not data["revision"]
        or data["contract_version"] != "1.0"
        or ready is not False
        or data["supported_capabilities"] != []
    ):
        raise ValueError("invalid Warden unready health data")
else:
    error = envelope.get("error")
    if (
        service != "discovery"
        or response.status != 503
        or not isinstance(error, dict)
        or set(error) != {"code", "message", "retryable"}
        or error["code"] != "dependency_unavailable"
        or not isinstance(error["message"], str)
        or not error["message"]
        or type(error["retryable"]) is not bool
    ):
        raise ValueError("invalid health error response")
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
