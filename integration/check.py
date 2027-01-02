"""Run local owned acceptance gates and preserve exact command results."""

import argparse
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
    # Hash tracked working files from every imported component and deployment
    # input. Generated evidence and private evaluator data are never manifested.
    tracked = (
        subprocess.check_output(
            [
                "git",
                "ls-files",
                "-z",
                "--",
                "components",
                "contracts",
                "integration",
                "benchmarks",
                ".github/workflows",
                "compose*.yaml",
                "Kestrel_UI_Check.cjs",
                "Kestrel_Merge_Check.cjs",
            ],
            cwd=ROOT,
        )
        .decode()
        .split("\0")
    )
    excluded = {"evidence", "evaluator_private", "results", "__pycache__"}
    suffixes = {
        ".py",
        ".json",
        ".conf",
        ".yaml",
        ".yml",
        ".js",
        ".mjs",
        ".cjs",
        ".csv",
        ".html",
        ".css",
        ".toml",
        ".lock",
        ".txt",
        ".sh",
        ".sql",
    }
    paths = [
        ROOT / name
        for name in tracked
        if name
        and not excluded.intersection(Path(name).parts)
        and (
            (ROOT / name).suffix in suffixes
            or Path(name).name.startswith("Dockerfile")
            or Path(name).name == ".dockerignore"
        )
        and (ROOT / name).is_file()
    ]
    return {
        p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(paths)
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=EVIDENCE)
    args = parser.parse_args()
    evidence = args.output_dir.resolve()
    evidence.mkdir(parents=True, exist_ok=True)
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
        [
            "docker",
            "compose",
            "-f",
            "compose.yaml",
            "-f",
            "compose.candidate.yaml",
            "config",
            "--quiet",
        ],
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
        "compose_files": ["compose.yaml", "compose.candidate.yaml"],
        "tool_versions": {},
    }
    for package in ("pytest", "ruff", "jsonschema"):
        try:
            report["tool_versions"][package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            report["tool_versions"][package] = None
    failed = False
    for index, command in enumerate(checks):
        start = time.perf_counter()
        try:
            result = subprocess.run(
                command,
                cwd=ROOT,
                text=True,
                capture_output=True,
                timeout=180,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            result = subprocess.CompletedProcess(
                command,
                124,
                (error.stdout or b"").decode(errors="replace"),
                (error.stderr or b"").decode(errors="replace")
                + "\nAcceptance command timed out after 180 seconds.\n",
            )
        log = evidence / f"v4-check-{index + 1}.txt"
        log.write_text(result.stdout + result.stderr, encoding="utf-8")
        record = {
            "command": command,
            "exit_code": result.returncode,
            "duration_seconds": round(time.perf_counter() - start, 3),
            "log": str(log),
        }
        report["checks"].append(record)
        print(f"check {index + 1}: exit={result.returncode}", flush=True)
        failed = failed or result.returncode != 0
    report["result"] = "FAIL" if failed else "PASS_LOCAL_GATES"
    (evidence / "v4-local-acceptance.json").write_text(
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
    (evidence / "v4-dependency-inventory.json").write_text(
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
