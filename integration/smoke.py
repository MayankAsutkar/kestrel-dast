"""Observe real deny-all service topology. Does not issue any target operations.

This is a local preflight, not independent containment or integrated acceptance.
"""

import argparse
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICES = {"controller", "discovery", "verification", "warden", "product"}


def command(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True, timeout=45).strip()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raw_config = command("docker", "compose", "config", "--format", "json")
    config = json.loads(raw_config)
    assert set(config["services"]) == SERVICES | {"ingress"}
    report = {
        "observed_at": datetime.now(UTC).isoformat(),
        "mode": "actual_services_deny_all",
        "target_operations": 0,
        "independent_safety_review": "PENDING",
        "compose_sha256": hashlib.sha256(raw_config.encode()).hexdigest(),
        "services": {},
    }
    for service in sorted(SERVICES):
        spec = config["services"][service]
        assert spec["read_only"] and "ALL" in spec["cap_drop"]
        assert not spec.get("privileged", False)
        assert not any("docker.sock" in json.dumps(mount) for mount in spec["volumes"])
        for port in spec.get("ports", []):
            assert port["host_ip"] == "127.0.0.1"
        container_id = command("docker", "compose", "ps", "--all", "--quiet", service)
        container = json.loads(command("docker", "inspect", container_id))[0]
        assert container["State"]["Running"], service
        networks = sorted(container["NetworkSettings"]["Networks"])
        expected = {f"{config['name']}_{name}" for name in spec["networks"]}
        assert set(networks) == expected
        assert (f"{config['name']}_target_zone" in networks) == (service == "warden")
        result = json.loads(
            command(
                "docker",
                "compose",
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
        if service != "product":
            assert result["ready"] is False, "Unreviewed service unexpectedly ready"
        elif result["ready"] is True:
            result["known_mismatch"] = (
                "D06: Product readiness ignores Controller ready=false"
            )
        report["services"][service] = {
            **result,
            "networks": networks,
            "image_id": container["Image"],
            "health": container["State"].get("Health", {}).get("Status"),
        }
    for name in config["networks"]:
        network = json.loads(
            command("docker", "network", "inspect", f"{config['name']}_{name}")
        )[0]
        assert network["Internal"] is (name != "ingress")
    ingress_id = command("docker", "compose", "ps", "--quiet", "ingress")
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
