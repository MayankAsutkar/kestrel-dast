"""Measurement evidence written by tests must never modify tracked files unless requested."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from tests.integration import test_limits_halt as halt


def test_ordinary_runs_write_outside_the_repository(monkeypatch):
    monkeypatch.delenv("KESTREL_WARDEN_WRITE_EVIDENCE", raising=False)
    tracked = halt.TRACKED_EVIDENCE / "halt-measurements.json"
    before = tracked.read_bytes() if tracked.exists() else None
    path = halt.write_evidence("halt-measurements.json", {"probe": 1})
    assert halt.TRACKED_EVIDENCE not in path.parents
    assert path.name.startswith("halt-measurements")
    assert (tracked.read_bytes() if tracked.exists() else None) == before


def test_concurrent_writes_use_distinct_temporary_folders(monkeypatch):
    monkeypatch.delenv("KESTREL_WARDEN_WRITE_EVIDENCE", raising=False)
    with ThreadPoolExecutor(max_workers=8) as pool:
        paths = list(pool.map(lambda n: halt.write_evidence("m.json", {"n": n}), range(8)))
    assert len({p.parent for p in paths}) == 8
    assert sorted(p.read_text() for p in paths) == sorted(f'{{\n  "n": {n}\n}}\n' for n in range(8))


def test_tracked_evidence_is_written_only_on_explicit_request(monkeypatch, tmp_path):
    monkeypatch.setattr(halt, "TRACKED_EVIDENCE", tmp_path / "evidence")
    monkeypatch.setenv("KESTREL_WARDEN_WRITE_EVIDENCE", "1")
    path = halt.write_evidence("halt-measurements.json", {"probe": 2})
    assert path == tmp_path / "evidence" / "halt-measurements.json"
    monkeypatch.setenv("KESTREL_WARDEN_WRITE_EVIDENCE", "0")
    assert halt.write_evidence("x.json", {}).parent != tmp_path / "evidence"
