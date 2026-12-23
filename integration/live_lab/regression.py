"""Run applicable repository regressions and retain exit codes in the active lab session."""

from __future__ import annotations

import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from .cli import ROOT
from .docker_cli import SESSION_ROOT, active_session

SUITES = {
    "controller": (
        ROOT / "components/controller",
        ["python", "-m", "pytest", "tests", "-q"],
    ),
    "discovery": (
        ROOT / "components/discovery",
        ["python", "-m", "pytest", "tests", "-q"],
    ),
    "verification": (
        ROOT / "components/verification",
        ["python", "-m", "pytest", "tests", "-q"],
    ),
    "warden": (
        ROOT / "components/warden",
        ["python", "-m", "pytest", "tests", "-o", "addopts=", "-q"],
    ),
    "product": (ROOT / "components/product", ["python", "-m", "pytest", "tests", "-q"]),
    "integration_benchmarks": (
        ROOT,
        ["python", "-m", "pytest", "integration/tests", "benchmarks/tests", "-q"],
    ),
    "product_ui": (
        ROOT / "components/product",
        ["npm.cmd" if os.name == "nt" else "npm", "test", "--silent"],
    ),
}


def execute(item: tuple[str, tuple]) -> tuple[str, dict]:
    name, (folder, command) = item
    try:
        result = subprocess.run(
            command,
            cwd=folder,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return name, {
            "command": command,
            "exit_code": -1,
            "passed": 0,
            "skipped": 0,
            "output_tail": f"{type(exc).__name__}: {exc}",
        }
    output = result.stdout + result.stderr
    pytest_match = re.search(r"(\d+) passed(?:, (\d+) skipped)?", output)
    node_match = re.search(r"\bpass (\d+)", output)
    passed = (
        int(pytest_match.group(1))
        if pytest_match
        else (int(node_match.group(1)) if node_match else 0)
    )
    skipped = (
        int(pytest_match.group(2)) if pytest_match and pytest_match.group(2) else 0
    )
    return name, {
        "command": command,
        "exit_code": result.returncode,
        "passed": passed,
        "skipped": skipped,
        "output_tail": output[-1500:],
    }


def main() -> None:
    with ThreadPoolExecutor(max_workers=len(SUITES)) as pool:
        results = dict(pool.map(execute, SUITES.items()))
    report = {
        "kind": "developer_performed_regression",
        "recorded_at": datetime.now(UTC).isoformat(),
        "suites": results,
    }
    path = SESSION_ROOT / active_session() / "regression.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for name, item in results.items():
        print(
            f"{name}: exit {item['exit_code']}, {item['passed']} passed, {item['skipped']} skipped"
        )
    print(path)
    if not all(
        item["exit_code"] == 0 and item["passed"] > 0 for item in results.values()
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
