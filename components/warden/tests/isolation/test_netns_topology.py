"""W04 / O-T01 on a REAL Linux kernel (network namespaces, no Docker, no root).

Skipped on hosts without unprivileged user+network namespaces (e.g. plain Windows): run it from
WSL2 or Linux. `scripts/netns/setup_deps.sh` installs Linux dependencies once. A skip is NOT a pass:
see evidence/linux-netns-isolation.json for the recorded run. The negative control deliberately
breaks the topology and must FAIL, which shows the checks can detect a leak."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "netns" / "run_isolation.sh"
DEPS = Path(os.environ.get("KESTREL_WSL_DEPS", Path.home() / "kestrel-warden-deps")) / "site"


def _can_unshare() -> bool:
    if not sys.platform.startswith("linux") or not shutil.which("unshare"):
        return False
    return subprocess.run(["unshare", "-Urn", "true"], capture_output=True).returncode == 0


pytestmark = pytest.mark.skipif(
    not (_can_unshare() and DEPS.is_dir()),
    reason="needs Linux with unprivileged user+network namespaces and scripts/netns/setup_deps.sh",
)


def _run(tmp_path, negative: bool):
    out = tmp_path / "netns.json"
    env = {**os.environ, "KESTREL_NETNS_NEGATIVE_CONTROL": "1" if negative else ""}
    r = subprocess.run(
        ["bash", str(SCRIPT), str(out)], capture_output=True, text=True, env=env, timeout=180
    )
    written = out.with_name(out.stem + "-NEGATIVE-CONTROL.json") if negative else out
    return r, json.loads(written.read_text())


def test_agent_zone_has_no_direct_path_to_target_or_internet(tmp_path):
    r, doc = _run(tmp_path, negative=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert doc["all_passed"] and doc["kind"] == "ACTUAL_LINUX_NAMESPACES_NOT_DOCKER"


def test_negative_control_detects_a_deliberately_broken_topology(tmp_path):
    r, doc = _run(tmp_path, negative=True)
    assert r.returncode == 1 and doc["all_passed"] is False
    failed = [k for k, v in doc["checks"].items() if not v]
    assert any(k.startswith("O-T01") for k in failed)
