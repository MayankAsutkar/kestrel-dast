"""Fresh preflight credentials use scoped roles and enroll no target."""

import hashlib
import json

import pytest
from verification.api import load_service_principals
from warden.auth import Authenticator

from integration import setup


def test_generated_principals_are_scoped_and_usable_in_integrated_mode(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(setup, "ROOT", tmp_path)
    setup.main()
    directory = tmp_path / ".integration-local"
    principals = json.loads((directory / "principals.json").read_text())
    assert [
        (entry["principal_id"], entry["roles"], entry["targets"])
        for entry in principals["principals"]
    ] == [
        ("controller", ["controller"], []),
        ("verification", ["verifier"], []),
    ]
    assert Authenticator(directory / "principals.json", allow_legacy=False).ready
    verifier = json.loads((directory / "verification.json").read_text())
    entries = load_service_principals(json.loads(verifier["KESTREL_SERVICE_TOKENS"]))
    assert len(entries) == 1
    digest, caller = entries[0]
    assert digest == hashlib.sha256(verifier["KESTREL_SERVICE_TOKEN"].encode()).digest()
    assert (
        caller.scoped and caller.targets == frozenset() and caller.runs == frozenset()
    )
    before = (directory / "principals.json").read_bytes()
    with pytest.raises(SystemExit, match="No files overwritten"):
        setup.main()
    assert (directory / "principals.json").read_bytes() == before
