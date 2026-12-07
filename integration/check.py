"""Run local owned acceptance gates and preserve exact command results."""

import hashlib
import importlib.metadata
import json
import platform
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "components/controller/evidence"


def source_manifest():
    paths = []
    for name in (
        "components/controller/controller",
        "components/controller/tests",
        "contracts",
        "integration",
    ):
        paths.extend(
            p
            for p in (ROOT / name).rglob("*")
            if p.is_file()
            and "__pycache__" not in p.parts
            and p.suffix in {".py", ".json", ".conf"}
        )
    paths.append(ROOT / "compose.yaml")
    return {
        p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(paths)
    }


def main():
    checks = [
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "--tb=short",
            "components/controller/tests",
            "integration/tests",
        ],
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "components/controller/controller",
            "components/controller/tests",
            "integration",
            "contracts",
        ],
        [
            sys.executable,
            "-m",
            "ruff",
            "format",
            "--check",
            "components/controller/controller",
            "components/controller/tests",
            "integration",
            "contracts",
        ],
        [sys.executable, "contracts/export.py", "--check"],
        [sys.executable, "-m", "pip", "check"],
        ["docker", "compose", "config", "--quiet"],
    ]
    report = {
        "observed_at": datetime.now(UTC).isoformat(),
        "python": sys.version,
        "platform": platform.platform(),
        "provenance": "local controller + non-forwarding fixture peers; actual peer DTOs and unavailable ASGI health",
        "base_sha": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "checks": [],
        "source_sha256": source_manifest(),
    }
    failed = False
    for index, command in enumerate(checks):
        start = time.perf_counter()
        result = subprocess.run(
            command, cwd=ROOT, text=True, capture_output=True, timeout=180, check=False
        )
        log = EVIDENCE / f"v4-check-{index + 1}.txt"
        log.write_text(result.stdout + result.stderr, encoding="utf-8")
        record = {
            "command": command,
            "exit_code": result.returncode,
            "duration_seconds": round(time.perf_counter() - start, 3),
            "log": log.relative_to(ROOT).as_posix(),
        }
        report["checks"].append(record)
        print(f"check {index + 1}: exit={result.returncode}", flush=True)
        failed = failed or result.returncode != 0
    report["result"] = "FAIL" if failed else "PASS_LOCAL_GATES"
    (EVIDENCE / "v4-local-acceptance.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    dependencies = sorted(
        [
            {
                "name": dist.metadata["Name"],
                "version": dist.version,
                "license_expression": dist.metadata.get("License-Expression"),
                "license": dist.metadata.get("License"),
            }
            for dist in importlib.metadata.distributions()
        ],
        key=lambda item: item["name"].lower(),
    )
    (EVIDENCE / "v4-dependency-inventory.json").write_text(
        json.dumps(
            {
                "source": "installed distribution metadata; not independent license/security review",
                "packages": dependencies,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
