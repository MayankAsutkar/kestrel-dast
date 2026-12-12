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

try:
    from integration.check import source_manifest
except ModuleNotFoundError:
    from check import source_manifest

ROOT = Path(__file__).resolve().parents[1]
SERVICES = {"controller", "discovery", "verification", "warden", "product"}


def require(condition, reason):
    if not condition:
        raise AssertionError(reason)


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


def mounted_content(container):
    """Hash only reviewed public code/config mounts, excluding private secrets."""
    allowed = {"/integration", "/candidate-shared/contracts", "/etc/nginx/nginx.conf"}
    result = {}
    for mount in container.get("Mounts", []):
        destination = mount["Destination"]
        if destination not in allowed:
            continue
        require(
            mount["Type"] == "bind" and mount["RW"] is False,
            "public source mount must be read-only and bind-mounted",
        )
        source = Path(mount["Source"])
        paths = sorted(source.rglob("*")) if source.is_dir() else [source]
        manifest = {}
        for path in paths:
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            relative = path.relative_to(source).as_posix() if source.is_dir() else "."
            mounted = destination + "/" + relative if source.is_dir() else destination
            expected = hashlib.sha256(path.read_bytes()).hexdigest()
            actual = command("docker", "exec", container["Id"], "sha256sum", mounted)
            require(
                actual.split()[0] == expected,
                "mounted content mismatch",
            )
            manifest[relative] = expected
        result[destination] = {
            "files": manifest,
            "sha256": hashlib.sha256(
                json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest(),
        }
    return result


def image_content(service, container):
    """Compare Dockerfile COPY inputs with files in the read-only application root."""
    copied = {
        "controller": ("controller/", "scripts/demo.py", "requirements.lock"),
        "discovery": ("discovery/", "fixtures/", "requirements.lock"),
        "verification": (
            "verification/",
            "policies/",
            "requirements.lock",
            "pyproject.toml",
        ),
        "warden": ("warden/", "lab/", "requirements.lock", "pyproject.toml"),
        "product": (
            "server/",
            "ui/",
            "fixtures/",
            "benchmarks/__init__.py",
            "benchmarks/scoring/",
            "benchmarks/runner/",
            "requirements.lock",
        ),
    }
    prefix = f"components/{service}/"
    manifest = {
        name.removeprefix(prefix): value
        for name, value in source_manifest().items()
        if name.startswith(prefix)
        and name.removeprefix(prefix).startswith(copied[service])
    }
    require(
        manifest,
        "missing image source inputs",
    )
    paths = ["/app/" + name for name in manifest]
    actual = command("docker", "exec", container["Id"], "sha256sum", *paths)
    observed = [line.split()[0] for line in actual.splitlines()]
    require(
        observed == list(manifest.values()),
        "image source content mismatch",
    )
    return {
        "files": manifest,
        "image_id": container["Image"],
        "method": "tracked COPY input bytes compared with read-only /app files; build process and dependency installation unattested",
    }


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
    require(
        set(config["services"]) == SERVICES | {"ingress"},
        "unexpected services in the effective Compose configuration",
    )
    report = {
        "observed_at": datetime.now(UTC).isoformat(),
        "mode": "actual_services_deny_all",
        "target_operations": 0,
        "independent_safety_review": "PENDING",
        "compose_files": {name: file_sha256(ROOT / name) for name in files},
        "compose_sha256": hashlib.sha256(raw_config.encode()).hexdigest(),
        "source": source_provenance(),
        "source_sha256": source_manifest(),
        "image_source_association": "UNVERIFIED: runtime image IDs and checkout hashes are observations, not build attestations",
        "services": {},
    }
    for service in sorted(SERVICES):
        spec = config["services"][service]
        require(
            spec["read_only"] and "ALL" in spec["cap_drop"],
            "service root filesystem or capability policy is unsafe",
        )
        require(
            not spec.get("privileged", False),
            "privileged container configured",
        )
        require(
            not any("docker.sock" in json.dumps(mount) for mount in spec["volumes"]),
            "Docker socket mount configured",
        )
        for port in spec.get("ports", []):
            require(
                port["host_ip"] == "127.0.0.1",
                "service port is not loopback-only",
            )
        container_id = command(*compose, "ps", "--all", "--quiet", service)
        container = wait_settled(container_id, args.settle_seconds)
        require(
            container["State"]["Running"],
            service,
        )
        require(
            health_settled(container["State"].get("Health", {}).get("Status")),
            "service health probe did not settle",
        )
        networks = sorted(container["NetworkSettings"]["Networks"])
        expected = {f"{config['name']}_{name}" for name in spec["networks"]}
        require(
            set(networks) == expected,
            "service networks differ from the effective configuration",
        )
        require(
            (f"{config['name']}_target_zone" in networks) == (service == "warden"),
            "unexpected membership of the target network",
        )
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
        require(
            result["uid"] != 0,
            "service is running as root",
        )
        require(
            result["schema_version"] == "1.0",
            "unexpected probe contract version",
        )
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
            "mounted_content": mounted_content(container),
            "image_content": image_content(service, container),
        }
    for name in config["networks"]:
        network = json.loads(
            command("docker", "network", "inspect", f"{config['name']}_{name}")
        )[0]
        require(
            network["Internal"] is (name != "ingress"),
            "unexpected network isolation mode",
        )
    ingress_id = command(*compose, "ps", "--quiet", "ingress")
    ingress = json.loads(command("docker", "inspect", ingress_id))[0]
    require(
        ingress["State"]["Running"],
        "ingress is not running",
    )
    require(
        ingress["Config"]["User"] == "101:101",
        "unexpected ingress user",
    )
    require(
        ingress["HostConfig"]["ReadonlyRootfs"],
        "ingress root filesystem is writable",
    )
    require(
        set(ingress["NetworkSettings"]["Networks"])
        == {
            f"{config['name']}_ingress",
            f"{config['name']}_product_api",
        },
        "unexpected ingress networks",
    )
    for bindings in ingress["HostConfig"]["PortBindings"].values():
        require(
            all(binding["HostIp"] == "127.0.0.1" for binding in bindings),
            "ingress port is not loopback-only",
        )
    report["ingress"] = {
        "image_id": ingress["Image"],
        "user": "101:101",
        "localhost_only": True,
        "mounts": mount_summary(ingress),
        "mounted_content": mounted_content(ingress),
    }
    report["result"] = "PASS_DENY_ALL_PREFLIGHT"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
