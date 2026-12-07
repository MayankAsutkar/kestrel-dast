"""A malformed successful health response must not become a safe-looking result."""

import io
import json
import os
import runpy
import sys
from pathlib import Path
from urllib import request

import pytest


def run_probe(monkeypatch, payload):
    class Response(io.BytesIO):
        status = 200

    monkeypatch.setattr(Path, "read_text", lambda *_args, **_kwargs: "{}")
    monkeypatch.setattr(sys, "argv", ["probe.py", "product"])
    monkeypatch.setattr(os, "getuid", lambda: 1000, raising=False)
    monkeypatch.setattr(
        request,
        "urlopen",
        lambda *_args, **_kwargs: Response(json.dumps(payload).encode()),
    )
    runpy.run_path(str(Path(__file__).resolve().parents[1] / "probe.py"))


@pytest.mark.parametrize(
    "data", [{}, {"ready": "false"}, {"ready": False, "readiness": 0}]
)
def test_malformed_readiness_is_rejected(monkeypatch, data):
    with pytest.raises(ValueError):
        run_probe(monkeypatch, {"schema_version": "1.0", "data": data})


def test_false_readiness_is_preserved(monkeypatch, capsys):
    run_probe(monkeypatch, {"schema_version": "1.0", "data": {"ready": False}})
    assert json.loads(capsys.readouterr().out)["ready"] is False
