"""Regression tests for the strict live-lab evidence contract (A13, A14, A23, A24)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from integration.live_lab.evidence_contract import (
    PNG_MAGIC,
    PROBE_KIND,
    REQUIRED_SCREENSHOTS,
    REQUIRED_UI_CHECKS,
    a23_review_entry,
    evaluate_a13,
    evaluate_a14,
    evaluate_a24,
    load_session_provenance,
    write_session_provenance,
)

SESSION = "sess-valid-1234"
PRED_SESSION = "sess-prev-5678"
REVISION = "lab-rev-3"
VERIFIED_AT = "2026-12-23T14:15:01+00:00"
RECORDED_AT = "2026-12-23T14:18:19+00:00"
IMPL_SHA = "3bec912" + "0" * 33
IMAGE_DIGEST = "sha256:" + "a" * 64
DIFF_SHA256 = "b" * 64
MINIMAL_PNG = PNG_MAGIC + b"\x00\x00\x00\rIHDR\x00\x00\x00\x01"


def _impl(
    *,
    sha: str = IMPL_SHA,
    digest: str = IMAGE_DIGEST,
    dirty: bool = False,
    diff_sha256: str | None = None,
) -> dict:
    return {
        "implementation_sha": sha,
        "image_digest": digest,
        "implementation_dirty": dirty,
        "diff_sha256": diff_sha256,
    }


def _write_valid_a14(
    folder: Path,
    *,
    session: str = SESSION,
    revision: str = REVISION,
    recorded_at: str = RECORDED_AT,
    impl: dict | None = None,
    overrides: dict | None = None,
    write_pngs: bool = True,
) -> Path:
    names = {
        "command_center": f"ui-command-center-{revision}.png",
        "inventory": f"ui-inventory-{revision}.png",
        "challenge": f"ui-challenge-{revision}.png",
        "mobile_command_center": f"ui-mobile-{revision}.png",
        "mobile_challenge": f"ui-challenge-mobile-{revision}.png",
    }
    digests = {}
    for key, filename in names.items():
        content = MINIMAL_PNG + key.encode()
        if write_pngs:
            (folder / filename).write_bytes(content)
        digests[key] = hashlib.sha256(content).hexdigest()
    report: dict = {
        "kind": PROBE_KIND,
        "session": session,
        "recorded_at": recorded_at,
        "revision": revision,
        "implementation": _impl() if impl is None else impl,
        "checks": {key: True for key in sorted(REQUIRED_UI_CHECKS)},
        "browser_errors": [],
        "screenshots": names,
        "screenshot_sha256": digests,
    }
    if overrides:
        report.update(overrides)
    out = folder / f"ui-probe-{revision}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return out


def _call_a14(folder: Path, **extra):
    params = {
        "expected_session": SESSION,
        "expected_revision": REVISION,
        "expected_implementation_sha": IMPL_SHA,
        "expected_image_digest": IMAGE_DIGEST,
        "expected_dirty": False,
        "expected_diff_sha256": None,
        "min_recorded_at": VERIFIED_AT,
    }
    params.update(extra)
    return evaluate_a14(folder, **params)


def test_required_check_and_screenshot_counts():
    assert len(REQUIRED_UI_CHECKS) == 62
    assert {"route_plan", "origin_plan"} <= REQUIRED_UI_CHECKS
    assert len(REQUIRED_SCREENSHOTS) == 5


def test_valid_clean_probe_passes(tmp_path):
    _write_valid_a14(tmp_path)
    status, _data, reasons = _call_a14(tmp_path)
    assert status == "PASS"
    assert reasons == []


def test_valid_dirty_probe_passes_with_matching_diff_sha256(tmp_path):
    _write_valid_a14(tmp_path, impl=_impl(dirty=True, diff_sha256=DIFF_SHA256))
    status, _data, reasons = _call_a14(
        tmp_path, expected_dirty=True, expected_diff_sha256=DIFF_SHA256
    )
    assert status == "PASS"
    assert reasons == []


def test_dirty_probe_mismatch_diff_sha256_fails(tmp_path):
    _write_valid_a14(tmp_path, impl=_impl(dirty=True, diff_sha256="c" * 64))
    status, _data, reasons = _call_a14(
        tmp_path, expected_dirty=True, expected_diff_sha256=DIFF_SHA256
    )
    assert status == "FAIL"
    assert "diff_sha256_mismatch" in reasons


def test_missing_probe_is_not_assessed(tmp_path):
    status, _data, reasons = _call_a14(tmp_path)
    assert status == "NOT ASSESSED"
    assert "not checked" in reasons[0]


def test_wrong_revision_file_fails(tmp_path):
    _write_valid_a14(tmp_path, revision="lab-rev-2")
    status, _data, reasons = _call_a14(tmp_path, expected_revision="lab-rev-3")
    assert status == "FAIL"
    assert any("missing_probe_for_revision:lab-rev-3" in r for r in reasons)


def test_legacy_ui_probe_json_fails(tmp_path):
    (tmp_path / "ui-probe.json").write_text(
        json.dumps({"kind": "developer_performed_rendered_ui", "checks": {}}),
        encoding="utf-8",
    )
    status, _data, reasons = _call_a14(tmp_path)
    assert status == "FAIL"
    assert any("legacy_ui_probe_format_not_accepted" in r for r in reasons)


@pytest.mark.parametrize(
    ("override", "expected_reason"),
    [
        ({"kind": "developer_performed_rendered_ui"}, "invalid_kind"),
        ({"session": "other-session"}, "session_mismatch_or_missing"),
        ({"revision": "lab-rev-2"}, "revision_mismatch_or_missing"),
        ({"implementation": None}, "implementation_binding_missing"),
        (
            {"implementation": _impl(sha="f" * 40)},
            "implementation_sha_mismatch",
        ),
        (
            {"implementation": _impl(digest="sha256:" + "f" * 64)},
            "image_digest_mismatch",
        ),
        (
            {"implementation": _impl(dirty=True, diff_sha256=DIFF_SHA256)},
            "implementation_dirty_mismatch",
        ),
        ({"recorded_at": "2026-12-23T14:18:19"}, "recorded_at_missing_or_naive"),
        (
            {"recorded_at": "2026-12-23T14:10:00+00:00"},
            "recorded_at_before_run_verification",
        ),
        ({"browser_errors": ["TypeError: boom"]}, "browser_errors_present:1"),
        ({"browser_errors": None}, "browser_errors_missing_or_not_list"),
        ({"screenshots": None}, "screenshots_manifest_missing_or_not_object"),
        ({"screenshot_sha256": None}, "screenshot_sha256_missing_or_not_object"),
        ({"checks": {}}, "missing_required_checks"),
    ],
)
def test_a14_contract_violations_fail(tmp_path, override, expected_reason):
    _write_valid_a14(tmp_path, overrides=override)
    status, _data, reasons = _call_a14(tmp_path)
    assert status == "FAIL"
    assert any(expected_reason in r for r in reasons), reasons


def test_21261_like_60_of_60_without_bindings_fails(tmp_path):
    """A 60/60 probe without session, implementation, or screenshot manifest/hashes MUST fail."""
    path = _write_valid_a14(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    for key in ("session", "implementation", "screenshots", "screenshot_sha256"):
        del data[key]
    path.write_text(json.dumps(data), encoding="utf-8")
    status, _data, reasons = _call_a14(tmp_path)
    assert status == "FAIL"
    assert "session_mismatch_or_missing" in reasons
    assert "implementation_binding_missing" in reasons
    assert "screenshots_manifest_missing_or_not_object" in reasons
    assert "screenshot_sha256_missing_or_not_object" in reasons


def test_tampered_screenshot_digest_fails(tmp_path):
    _write_valid_a14(tmp_path)
    png = tmp_path / f"ui-inventory-{REVISION}.png"
    png.write_bytes(png.read_bytes() + b"tampered")
    status, _data, reasons = _call_a14(tmp_path)
    assert status == "FAIL"
    assert "screenshot_sha256_mismatch:inventory" in reasons


def test_missing_single_screenshot_digest_fails(tmp_path):
    path = _write_valid_a14(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["screenshot_sha256"]["mobile_challenge"]
    path.write_text(json.dumps(data), encoding="utf-8")
    status, _data, reasons = _call_a14(tmp_path)
    assert status == "FAIL"
    assert "screenshot_sha256_invalid:mobile_challenge" in reasons


def test_missing_single_required_check_fails(tmp_path):
    checks = {key: True for key in sorted(REQUIRED_UI_CHECKS)}
    del checks["logout_auth_gate"]
    _write_valid_a14(tmp_path, overrides={"checks": checks})
    status, _data, reasons = _call_a14(tmp_path)
    assert status == "FAIL"
    assert any("missing_required_checks:logout_auth_gate" in r for r in reasons)


def test_truthy_non_boolean_and_extra_false_check_fail(tmp_path):
    checks = {key: True for key in sorted(REQUIRED_UI_CHECKS)}
    checks["route_overview"] = 1
    checks["extra_check"] = False
    _write_valid_a14(tmp_path, overrides={"checks": checks})
    status, _data, reasons = _call_a14(tmp_path)
    assert status == "FAIL"
    assert any("extra_check" in r and "route_overview" in r for r in reasons)


def test_inconsistent_no_browser_errors_fails(tmp_path):
    checks = {key: True for key in sorted(REQUIRED_UI_CHECKS)}
    checks["no_browser_errors"] = False
    _write_valid_a14(tmp_path, overrides={"checks": checks, "browser_errors": []})
    status, _data, reasons = _call_a14(tmp_path)
    assert status == "FAIL"
    assert "no_browser_errors_check_failed" in reasons


def test_missing_screenshots_and_invalid_png_fail(tmp_path):
    _write_valid_a14(tmp_path, write_pngs=False)
    status, _data, reasons = _call_a14(tmp_path)
    assert status == "FAIL"
    assert sum(r.startswith("screenshot_missing:") for r in reasons) == 5

    _write_valid_a14(tmp_path, write_pngs=True)
    (tmp_path / f"ui-command-center-{REVISION}.png").write_bytes(b"not a png")
    status, _data, reasons = _call_a14(tmp_path)
    assert status == "FAIL"
    assert "screenshot_invalid_png:command_center" in reasons


def test_screenshot_path_traversal_and_unsafe_revision_fail(tmp_path):
    outside = tmp_path.parent / "outside.png"
    outside.write_bytes(MINIMAL_PNG)
    path = _write_valid_a14(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["screenshots"]["command_center"] = "../outside.png"
    path.write_text(json.dumps(data), encoding="utf-8")
    status, _data, reasons = _call_a14(tmp_path)
    assert status == "FAIL"
    assert "screenshot_invalid_name:command_center" in reasons

    status, _data, reasons = _call_a14(tmp_path, expected_revision="../escape")
    assert status == "FAIL"
    assert reasons == ["invalid_or_missing_expected_revision"]


def test_a13_ignores_other_session_failure_json(tmp_path):
    other = tmp_path / "other-session"
    current = tmp_path / SESSION
    other.mkdir()
    current.mkdir()
    (other / "failure.json").write_text(
        json.dumps(
            {
                "session": "other-session",
                "implementation": _impl(),
                "state": "incomplete",
                "error": "boom",
                "health_restored": True,
                "tests_dispatched": 0,
            }
        ),
        encoding="utf-8",
    )
    status, reasons = evaluate_a13(
        current,
        expected_session=SESSION,
        expected_implementation_sha=IMPL_SHA,
        expected_image_digest=IMAGE_DIGEST,
    )
    assert status == "FAIL"
    assert "missing_mandatory_evidence:failure_probe_not_run_in_this_session" in reasons


def test_a13_valid_and_wrong_session_in_same_folder(tmp_path):
    failure_file = tmp_path / "failure.json"
    failure_file.write_text(
        json.dumps(
            {
                "session": "wrong-session",
                "implementation": _impl(),
                "state": "incomplete",
                "error": "discovery_unavailable",
                "health_restored": True,
                "tests_dispatched": 0,
            }
        ),
        encoding="utf-8",
    )
    status, reasons = evaluate_a13(
        tmp_path,
        expected_session=SESSION,
        expected_implementation_sha=IMPL_SHA,
        expected_image_digest=IMAGE_DIGEST,
    )
    assert status == "FAIL"
    assert "session_mismatch_or_missing" in reasons

    data = json.loads(failure_file.read_text(encoding="utf-8"))
    data["session"] = SESSION
    failure_file.write_text(json.dumps(data), encoding="utf-8")
    status, reasons = evaluate_a13(
        tmp_path,
        expected_session=SESSION,
        expected_implementation_sha=IMPL_SHA,
        expected_image_digest=IMAGE_DIGEST,
    )
    assert status == "PASS"
    assert reasons == []


def test_a24_requires_explicit_predecessor_session(tmp_path):
    unrelated = tmp_path / "unrelated"
    (unrelated / "controller").mkdir(parents=True)
    (unrelated / "controller" / "controller.sqlite3").write_bytes(b"sqlite")
    (unrelated / "shutdown.json").write_text(
        json.dumps(
            {
                "session": "unrelated",
                "recorded_at": RECORDED_AT,
                "implementation": _impl(),
                "containers_remaining": 0,
                "controller_state_retained": True,
            }
        ),
        encoding="utf-8",
    )
    status, reasons = evaluate_a24(
        tmp_path,
        current_session=SESSION,
        predecessor_session=None,
    )
    assert status == "FAIL"
    assert "missing_mandatory_evidence:predecessor_session_not_specified" in reasons


def test_a24_validates_explicit_predecessor_and_rejects_bad_bindings(tmp_path):
    pred = tmp_path / PRED_SESSION
    (pred / "controller").mkdir(parents=True)
    (pred / "controller" / "controller.sqlite3").write_bytes(b"sqlite")
    shutdown = pred / "shutdown.json"
    shutdown.write_text(
        json.dumps(
            {
                "session": PRED_SESSION,
                "recorded_at": RECORDED_AT,
                "implementation": _impl(),
                "containers_remaining": 0,
                "controller_state_retained": True,
            }
        ),
        encoding="utf-8",
    )
    status, reasons = evaluate_a24(
        tmp_path,
        current_session=SESSION,
        predecessor_session=PRED_SESSION,
        expected_implementation_sha=IMPL_SHA,
        expected_image_digest=IMAGE_DIGEST,
    )
    assert status == "PASS"
    assert reasons == []

    status, reasons = evaluate_a24(
        tmp_path, current_session=PRED_SESSION, predecessor_session=PRED_SESSION
    )
    assert status == "FAIL"
    assert "predecessor_session_equals_current" in reasons

    (pred / "controller" / "controller.sqlite3").unlink()
    status, reasons = evaluate_a24(
        tmp_path, current_session=SESSION, predecessor_session=PRED_SESSION
    )
    assert status == "FAIL"
    assert "predecessor_controller_db_missing" in reasons


def test_a23_is_flagged_not_auto_passed():
    entry = a23_review_entry()
    assert entry["status"] == "NOT ASSESSED"
    assert "no qualifying runtime assertion or approved evidence" in entry["reason"]


def test_session_provenance_round_trip(tmp_path):
    write_session_provenance(
        tmp_path, SESSION, _impl(), predecessor_session=PRED_SESSION
    )
    loaded = load_session_provenance(tmp_path, expected_session=SESSION)
    assert loaded["session"] == SESSION
    assert loaded["predecessor_session"] == PRED_SESSION
    assert loaded["implementation"] == _impl()
    with pytest.raises(ValueError, match="mismatched"):
        load_session_provenance(tmp_path, expected_session="other")
