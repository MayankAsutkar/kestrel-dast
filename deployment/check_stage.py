"""Offline staging manifest, file allowlist and basic exposed-secret checks."""

import re
from pathlib import Path

import yaml

services = yaml.safe_load(Path("render.full-stack.yaml").read_text())["services"]
roles = {"product", "controller", "discovery", "verification", "warden"}
assert len(services) == 5 and {s["name"] for s in services} == {
    "kestrel-stage-" + r for r in roles
}
assert len({s["region"] for s in services}) == 1
for s in services:
    role = s["name"].removeprefix("kestrel-stage-")
    assert s["type"] == ("web" if role == "product" else "pserv")
    assert s["runtime"] == "docker" and s["branch"] == "deployment/full-stack"
    assert s["autoDeployTrigger"] == "off" and s["numInstances"] == 1
    assert s["disk"] == {
        "name": f"stage-{role}-data",
        "mountPath": "/var/data",
        "sizeGB": 1,
    }
    assert (
        s["dockerContext"] == "."
        and s["dockerfilePath"] == f"./deployment/{role}.Dockerfile"
    )
    assert s.get("healthCheckPath") == ("/livez" if role == "product" else None)
    keys = {item["key"]: item for item in s["envVars"]}
    assert len(keys) == len(s["envVars"])
    for key, item in keys.items():
        if key == "WEB_CONCURRENCY":
            assert item["value"] == "1"
        elif key == "GOOGLE_OAUTH_ENABLED":
            assert role == "product" and item["value"] == "true"
        elif key.endswith("_HOST"):
            dest = key.split("_")[1].lower()
            assert item["fromService"] == {
                "type": "pserv",
                "name": "kestrel-stage-" + dest,
                "property": "host",
            }
        else:
            assert item == {"key": key, "sync": False}
    image = Path(s["dockerfilePath"]).read_text()
    assert re.match(r"FROM python:3\.\d+-slim@sha256:[a-f0-9]{64}\n", image)
    assert "USER 10001:10001" in image and image.endswith(
        f'ENTRYPOINT ["python", "staging.py", "{role}"]\n'
    )
    rules = Path(s["dockerfilePath"] + ".dockerignore").read_text().splitlines()
    assert rules[:2] == ["**", "!deployment/staging.py"]
    assert f"!components/{role}/requirements.lock" in rules
    for line in rules[2:]:
        assert line.startswith("!components/" + role + "/") and re.fullmatch(
            r"![\w./-]+", line
        )
        file = Path(line[1:])
        assert (
            file.resolve().is_relative_to(Path("components", role).resolve())
            and file.is_file()
        )
        assert (
            not file.is_symlink()
            and "fixtures" not in file.parts
            and "tests" not in file.parts
        )
        assert (
            file.suffix
            in {".py", ".js", ".html", ".css", ".woff2", ".svg", ".txt", ".lock"}
            or file.name == "catalogue.json"
        )
        if file.suffix != ".woff2":
            assert not re.search(
                rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|GOCSPX-[\w-]{12,}|gh[pousr]_[\w]{30,}|github_pat_[\w]{30,}",
                file.read_bytes(),
            ), file
print("Five staging service definitions and image allowlists passed")
