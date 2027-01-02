"""Acceptance provenance covers tracked code/config, excluding private outputs."""

import subprocess

from integration import check


def test_source_manifest_covers_components_and_combined_deployment(
    tmp_path, monkeypatch
):
    paths = [
        "components/controller/controller/api.py",
        "components/discovery/discovery/api.py",
        "components/verification/verification/api.py",
        "components/warden/warden/api.py",
        "components/product/server/app.py",
        "components/product/ui/js/pages.js",
        "components/product/package-lock.json",
        "components/warden/Dockerfile",
        "contracts/review_v11.py",
        "integration/requirements-candidate-test.txt",
        ".github/workflows/core-integration.yml",
        "compose.yaml",
        "compose.candidate.yaml",
        "Kestrel_UI_Check.cjs",
        "Kestrel_Merge_Check.cjs",
        "integration/live_lab/sample_traffic.csv",
        "components/product/tests/finals_browser.cjs",
        "components/controller/evidence/generated.json",
        "benchmarks/evaluator_private/fixture-only.json",
    ]
    subprocess.run(
        ["git", "-c", "init.defaultBranch=fixture", "init", str(tmp_path)],
        check=True,
        capture_output=True,
    )
    for name in paths:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("synthetic manifest fixture\n")
    subprocess.run(
        ["git", "add", "--", *paths], cwd=tmp_path, check=True, capture_output=True
    )
    untracked = tmp_path / "components/controller/controller/untracked.py"
    untracked.write_text("not part of tracked acceptance input")
    monkeypatch.setattr(check, "ROOT", tmp_path)
    manifest = check.source_manifest()
    assert set(manifest) == set(paths[:-2])
    original = manifest[paths[0]]
    (tmp_path / paths[0]).write_text("changed working source\n")
    assert check.source_manifest()[paths[0]] != original
