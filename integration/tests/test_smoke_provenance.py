"""Regression tests for smoke.py provenance helpers (no Docker required)."""

import hashlib
import json

from integration import smoke


def test_compose_selection_is_explicit_and_ordered():
    args = smoke.compose_args(["compose.yaml", "compose.candidate.yaml"])
    assert args == [
        "docker",
        "compose",
        "-f",
        "compose.yaml",
        "-f",
        "compose.candidate.yaml",
    ]


def test_default_files_include_candidate_overlay():
    assert smoke.DEFAULT_COMPOSE_FILES == ("compose.yaml", "compose.candidate.yaml")


def test_file_hash_is_line_ending_stable(tmp_path):
    lf, crlf = tmp_path / "a", tmp_path / "b"
    lf.write_bytes(b"x: 1\ny: 2\n")
    crlf.write_bytes(b"x: 1\r\ny: 2\r\n")
    assert smoke.file_sha256(lf) == smoke.file_sha256(crlf)
    assert smoke.file_sha256(lf) == hashlib.sha256(b"x: 1\ny: 2\n").hexdigest()


def test_source_provenance_flags_dirty_tree():
    calls = {
        "git rev-parse HEAD": "a" * 40,
        "git status --porcelain --untracked-files=normal": " M f.py",
    }
    result = smoke.source_provenance(lambda *a: calls[" ".join(a)])
    assert result["git_sha"] == "a" * 40 and result["dirty"] is True
    clean = smoke.source_provenance(lambda *a: "b" * 40 if a[1] == "rev-parse" else "")
    assert clean["dirty"] is False


def test_mount_summary_records_read_only_state():
    container = {
        "Mounts": [
            {"Destination": "/integration", "Type": "bind", "RW": False},
            {"Destination": "/data", "Type": "volume", "RW": True},
        ]
    }
    assert smoke.mount_summary(container) == [
        ("/data", "volume", True),
        ("/integration", "bind", False),
    ]
    json.dumps(smoke.mount_summary(container))


def test_health_settled_rejects_starting():
    assert not smoke.health_settled("starting")
    assert all(smoke.health_settled(s) for s in (None, "healthy", "unhealthy"))


def test_wait_settled_polls_until_not_starting(monkeypatch):
    states = iter(["starting", "starting", "healthy"])
    monkeypatch.setattr(
        smoke,
        "command",
        lambda *a: json.dumps([{"State": {"Health": {"Status": next(states)}}}]),
    )
    out = smoke.wait_settled(
        "cid", 60, sleep=lambda s: None, now=iter(range(100)).__next__
    )
    assert out["State"]["Health"]["Status"] == "healthy"


def test_wait_settled_times_out_without_hanging(monkeypatch):
    monkeypatch.setattr(
        smoke,
        "command",
        lambda *a: json.dumps([{"State": {"Health": {"Status": "starting"}}}]),
    )
    out = smoke.wait_settled(
        "cid", 5, sleep=lambda s: None, now=iter(range(0, 100, 3)).__next__
    )
    assert out["State"]["Health"]["Status"] == "starting"


def test_mounted_content_excludes_secrets_and_detects_runtime_changes(
    tmp_path, monkeypatch
):
    import pytest

    public = tmp_path / "nginx.conf"
    public.write_bytes(b"public configuration\n")
    secret = tmp_path / "private"
    secret.write_bytes(b"never include")
    container = {
        "Id": "container",
        "Mounts": [
            {
                "Destination": "/etc/nginx/nginx.conf",
                "Source": str(public),
                "Type": "bind",
                "RW": False,
            },
            {
                "Destination": "/run/secrets/runtime",
                "Source": str(secret),
                "Type": "bind",
                "RW": False,
            },
        ],
    }
    calls = []

    def read(*args):
        calls.append(args)
        return hashlib.sha256(public.read_bytes()).hexdigest() + "  file"

    monkeypatch.setattr(smoke, "command", read)
    report = smoke.mounted_content(container)
    assert set(report) == {"/etc/nginx/nginx.conf"}
    assert len(calls) == 1
    assert "never include" not in json.dumps(report)
    monkeypatch.setattr(smoke, "command", lambda *args: "0" * 64 + "  file")
    with pytest.raises(AssertionError, match="mounted content mismatch"):
        smoke.mounted_content(container)


def test_image_content_binds_copy_inputs_and_rejects_mismatch(monkeypatch):
    import pytest

    manifest = {
        "components/controller/controller/api.py": "a" * 64,
        "components/controller/requirements.lock": "b" * 64,
        "components/controller/tests/private-test.py": "c" * 64,
    }
    monkeypatch.setattr(smoke, "source_manifest", lambda: manifest)
    monkeypatch.setattr(
        smoke,
        "command",
        lambda *args: (
            "a" * 64
            + "  /app/controller/api.py\n"
            + "b" * 64
            + "  /app/requirements.lock"
        ),
    )
    container = {"Id": "cid", "Image": "sha256:fixture"}
    result = smoke.image_content("controller", container)
    assert set(result["files"]) == {"controller/api.py", "requirements.lock"}
    assert result["image_id"] == container["Image"]
    monkeypatch.setattr(smoke, "command", lambda *args: "d" * 64 + "  changed")
    with pytest.raises(AssertionError, match="image source content mismatch"):
        smoke.image_content("controller", container)
