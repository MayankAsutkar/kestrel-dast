"""Observe real deny-all service topology. Does not issue any target operations.

This is a local preflight, not independent containment or integrated acceptance.
"""

import argparse
import hashlib
import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICES = {"controller", "discovery", "verification", "warden", "product"}


def require_unready(service, result):
    if result.get("ready") is not False:
        raise ValueError(f"{service}: unreviewed service unexpectedly ready or invalid")


DEFAULT_COMPOSE_FILES = ("compose.yaml", "compose.candidate.yaml")


def command(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True, timeout=45).strip()


def compose_args(files):
    """Explicit Compose selection so every call sees the same effective config."""
    args = ["docker", "compose"]
    for name in files:
        args += ["-f", str(name)]
    return args


def file_sha256(path):
    """SHA256 of file bytes after CRLF normalisation (stable across checkouts)."""
    data = Path(path).read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def source_provenance(run=command):
    """Record the exact source the build/run is associated with."""
    sha = run("git", "rev-parse", "HEAD")
    status = run("git", "status", "--porcelain", "--untracked-files=normal")
    return {
        "git_sha": sha,
        "dirty": bool(status),
        "status_sha256": hashlib.sha256(status.encode()).hexdigest(),
    }


def mount_summary(container):
    return sorted(
        (m.get("Destination"), m.get("Type"), bool(m.get("RW")))
        for m in container.get("Mounts", [])
    )


def health_settled(status):
    return status in (None, "healthy", "unhealthy")


def wait_settled(container_id, timeout, sleep=time.sleep, now=time.monotonic):
    """Poll until Docker health leaves `starting`; return the final inspect."""
    deadline = now() + timeout
    while True:
        container = json.loads(command("docker", "inspect", container_id))[0]
        status = container["State"].get("Health", {}).get("Status")
        if health_settled(status) or now() >= deadline:
            return container
        sleep(3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--compose-file",
        action="append",
        dest="compose_files",
        help="repeatable; default: compose.yaml + compose.candidate.yaml",
    )
    parser.add_argument("--settle-seconds", type=int, default=90)
    args = parser.parse_args()
    files = args.compose_files or list(DEFAULT_COMPOSE_FILES)
    compose = compose_args(files)
    raw_config = command(*compose, "config", "--format", "json")
    config = json.loads(raw_config)
    assert set(config["services"]) == SERVICES | {"ingress"}
    report = {
        "observed_at": datetime.now(UTC).isoformat(),
        "mode": "actual_services_deny_all",
        "target_operations": 0,
        "independent_safety_review": "PENDING",
        "compose_files": {name: file_sha256(ROOT / name) for name in files},
        "compose_sha256": hashlib.sha256(raw_config.encode()).hexdigest(),
        "source": source_provenance(),
        "services": {},
    }
    for service in sorted(SERVICES):
        spec = config["services"][service]
        assert spec["read_only"] and "ALL" in spec["cap_drop"]
        assert not spec.get("privileged", False)
        assert not any("docker.sock" in json.dumps(mount) for mount in spec["volumes"])
        for port in spec.get("ports", []):
            assert port["host_ip"] == "127.0.0.1"
        container_id = command(*compose, "ps", "--all", "--quiet", service)
        container = wait_settled(container_id, args.settle_seconds)
        assert container["State"]["Running"], service
        networks = sorted(container["NetworkSettings"]["Networks"])
        expected = {f"{config['name']}_{name}" for name in spec["networks"]}
        assert set(networks) == expected
        assert (f"{config['name']}_target_zone" in networks) == (service == "warden")
        result = json.loads(
            command(
                *compose,
                "exec",
                "-T",
                service,
                "python",
                "/integration/probe.py",
                service,
            )
        )
        assert result["uid"] != 0
        assert result["schema_version"] == "1.0"
        require_unready(service, result)
        report["services"][service] = {
            **result,
            "networks": networks,
            "image_id": container["Image"],
            "health": container["State"].get("Health", {}).get("Status"),
            "health_settled": health_settled(
                container["State"].get("Health", {}).get("Status")
            ),
            "mounts": mount_summary(container),
        }
    for name in config["networks"]:
        network = json.loads(
            command("docker", "network", "inspect", f"{config['name']}_{name}")
        )[0]
        assert network["Internal"] is (name != "ingress")
    ingress_id = command(*compose, "ps", "--quiet", "ingress")
    ingress = json.loads(command("docker", "inspect", ingress_id))[0]
    assert ingress["State"]["Running"]
    assert ingress["Config"]["User"] == "101:101"
    assert ingress["HostConfig"]["ReadonlyRootfs"]
    assert set(ingress["NetworkSettings"]["Networks"]) == {
        f"{config['name']}_ingress",
        f"{config['name']}_product_api",
    }
    for bindings in ingress["HostConfig"]["PortBindings"].values():
        assert all(binding["HostIp"] == "127.0.0.1" for binding in bindings)
    report["ingress"] = {
        "image_id": ingress["Image"],
        "user": "101:101",
        "localhost_only": True,
    }
    report["result"] = "PASS_DENY_ALL_PREFLIGHT"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
