"""Strict evidence-contract helpers for the isolated live laboratory.

Binds probe, failure, and predecessor-shutdown evidence to the exact session,
revision, and tested implementation provenance. Rejects stale, legacy, and
unrelated cross-session evidence.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
FULL_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
IMAGE_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
PROBE_KIND = "developer_performed_product_route_probe"

ROUTES = (
    "overview",
    "onboarding",
    "inventory",
    "graph",
    "deployments",
    "plan",
    "scan",
    "replay",
    "findings",
    "warden",
    "cost",
    "reports",
    "retest",
    "evaluation",
    "lab",
    "challenge",
)

REQUIRED_UI_CHECKS: frozenset[str] = frozenset(
    {
        "signed_out_root_redirects_to_landing",
        "default_command_center",
        "full_navigation",
        "desktop_sidebar_fits",
        "sidebar_routes",
        "presentation_link_removed",
        "presentation_search_removed",
        "live_origin",
        *(f"route_{route}" for route in ROUTES),
        *(f"origin_{route}" for route in ROUTES),
        "current_revision_matches_acquired",
        "inventory_matches_acquired",
        "graph_evidence_matches_acquired",
        "deployment_revisions_match_acquired",
        "findings_match_acquired",
        "finding_row_count",
        "warden_receipts_match_acquired",
        "request_count_matches_acquired",
        "retests_match_acquired",
        "selected_checks_match_acquired",
        "challenge_expected_hidden",
        "finding_detail",
        "sidebar_link_navigation",
        "selected_run_persists",
        "mobile_command_center",
        "mobile_challenge",
        "mobile_challenge_no_page_overflow",
        "static_landing.html",
        "static_demo.html",
        "presentation_route_removed",
        "logout_auth_gate",
        "no_browser_errors",
    }
)

REQUIRED_SCREENSHOTS: tuple[str, ...] = (
    "command_center",
    "inventory",
    "challenge",
    "mobile_command_center",
    "mobile_challenge",
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _is_safe_filename(name: Any) -> bool:
    if not isinstance(name, str) or not name:
        return False
    p = Path(name)
    if p.is_absolute() or p.parts != (name,) or name in (".", ".."):
        return False
    return "/" not in name and "\\" not in name


def _parse_iso_tz(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else None


def capture_implementation_provenance(
    repo_root: Path, image_digest: str
) -> dict[str, Any]:
    """Record HEAD SHA, dirty state, deterministic diff digest, and image ID."""
    if not IMAGE_DIGEST_RE.fullmatch(image_digest):
        raise ValueError(f"invalid image digest: {image_digest!r}")
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if not FULL_SHA_RE.fullmatch(head):
        raise ValueError(f"invalid git HEAD SHA: {head!r}")
    status_out = subprocess.run(
        ["git", "status", "--porcelain", "-z", "-uall"],
        cwd=repo_root,
        capture_output=True,
        check=True,
    ).stdout
    dirty = bool(status_out)
    diff_sha256: str | None = None
    if dirty:
        hasher = hashlib.sha256()
        tracked_diff = subprocess.run(
            ["git", "diff", "HEAD", "--binary"],
            cwd=repo_root,
            capture_output=True,
            check=True,
        ).stdout
        hasher.update(b"TRACKED\0")
        hasher.update(tracked_diff)
        untracked: list[str] = []
        entries = status_out.split(b"\0")
        idx = 0
        while idx < len(entries):
            entry = entries[idx]
            idx += 1
            if not entry:
                continue
            code = entry[:2]
            rel = entry[3:].decode("utf-8", "surrogateescape")
            if code[:1] in (b"R", b"C") and idx < len(entries):
                idx += 1
            if code == b"??":
                untracked.append(rel)
        for rel in sorted(untracked):
            file_path = repo_root / rel
            if file_path.is_file():
                hasher.update(b"\0UNTRACKED\0")
                hasher.update(rel.encode("utf-8", "surrogateescape"))
                hasher.update(b"\0")
                hasher.update(file_path.read_bytes())
        diff_sha256 = hasher.hexdigest()
    return {
        "implementation_sha": head,
        "image_digest": image_digest,
        "implementation_dirty": dirty,
        "diff_sha256": diff_sha256,
    }


def write_session_provenance(
    folder: Path,
    session: str,
    implementation: dict[str, Any],
    *,
    predecessor_session: str | None = None,
) -> Path:
    if not SAFE_ID_RE.fullmatch(session):
        raise ValueError(f"invalid session id: {session!r}")
    if predecessor_session is not None and (
        not SAFE_ID_RE.fullmatch(predecessor_session) or predecessor_session == session
    ):
        raise ValueError(f"invalid predecessor session id: {predecessor_session!r}")
    record: dict[str, Any] = {
        "session": session,
        "recorded_at": datetime.now(UTC).isoformat(),
        "implementation": implementation,
    }
    if predecessor_session is not None:
        record["predecessor_session"] = predecessor_session
    out = folder / "provenance.json"
    out.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return out


def load_session_provenance(folder: Path, *, expected_session: str) -> dict[str, Any]:
    path = folder / "provenance.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("session") != expected_session:
        raise ValueError("session provenance missing or mismatched")
    impl = data.get("implementation")
    if not isinstance(impl, dict):
        raise TypeError("session implementation provenance missing")
    return data


def _validate_implementation_binding(
    record: dict[str, Any],
    *,
    expected_implementation_sha: str,
    expected_image_digest: str,
    expected_dirty: bool,
    expected_diff_sha256: str | None = None,
) -> list[str]:
    reasons: list[str] = []
    if not FULL_SHA_RE.fullmatch(expected_implementation_sha):
        reasons.append("expected_implementation_sha_invalid")
    if not IMAGE_DIGEST_RE.fullmatch(expected_image_digest):
        reasons.append("expected_image_digest_invalid")
    if expected_dirty and (
        not isinstance(expected_diff_sha256, str)
        or not SHA256_RE.fullmatch(expected_diff_sha256)
    ):
        reasons.append("expected_diff_sha256_required_when_dirty")

    impl = record.get("implementation")
    if not isinstance(impl, dict):
        reasons.append("implementation_binding_missing")
        return reasons

    if impl.get("implementation_sha") != expected_implementation_sha:
        reasons.append("implementation_sha_mismatch")
    if impl.get("image_digest") != expected_image_digest:
        reasons.append("image_digest_mismatch")
    actual_dirty = impl.get("implementation_dirty")
    if not isinstance(actual_dirty, bool) or actual_dirty != expected_dirty:
        reasons.append("implementation_dirty_mismatch")
    if expected_dirty:
        if impl.get("diff_sha256") != expected_diff_sha256:
            reasons.append("diff_sha256_mismatch")
    elif impl.get("diff_sha256") is not None:
        reasons.append("unexpected_diff_sha256_for_clean_tree")
    return reasons


def evaluate_a14(
    folder: Path,
    *,
    expected_session: str,
    expected_revision: str | None,
    expected_implementation_sha: str,
    expected_image_digest: str,
    expected_dirty: bool = False,
    expected_diff_sha256: str | None = None,
    min_recorded_at: str | None = None,
) -> tuple[str, dict[str, Any], list[str]]:
    """Validate A14 browser-probe evidence for exact session, revision & implementation."""
    if not expected_session or not SAFE_ID_RE.fullmatch(expected_session):
        return ("FAIL", {}, ["invalid_or_missing_expected_session"])
    if not expected_revision or not SAFE_ID_RE.fullmatch(expected_revision):
        return ("FAIL", {}, ["invalid_or_missing_expected_revision"])

    ui_file = folder / f"ui-probe-{expected_revision}.json"
    if not ui_file.is_file():
        other_probes = sorted(
            p.name for p in folder.glob("ui-probe-*.json") if p != ui_file
        )
        legacy = folder / "ui-probe.json"
        if other_probes:
            return (
                "FAIL",
                {},
                [
                    f"missing_probe_for_revision:{expected_revision}",
                    f"unexpected_other_probes:{','.join(other_probes)}",
                ],
            )
        if legacy.is_file():
            return (
                "FAIL",
                {},
                [f"legacy_ui_probe_format_not_accepted:{legacy.name}"],
            )
        return (
            "NOT ASSESSED",
            {},
            ["rendered browser view not checked in this session"],
        )

    try:
        rendered_ui = json.loads(ui_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return ("FAIL", {}, [f"invalid_json:{type(exc).__name__}"])

    if not isinstance(rendered_ui, dict):
        return ("FAIL", {}, ["report_not_object"])

    reasons: list[str] = []

    if rendered_ui.get("kind") != PROBE_KIND:
        reasons.append(f"invalid_kind:{rendered_ui.get('kind')!r}")

    if rendered_ui.get("session") != expected_session:
        reasons.append("session_mismatch_or_missing")

    if rendered_ui.get("revision") != expected_revision:
        reasons.append("revision_mismatch_or_missing")

    reasons.extend(
        _validate_implementation_binding(
            rendered_ui,
            expected_implementation_sha=expected_implementation_sha,
            expected_image_digest=expected_image_digest,
            expected_dirty=expected_dirty,
            expected_diff_sha256=expected_diff_sha256,
        )
    )

    recorded_dt = _parse_iso_tz(rendered_ui.get("recorded_at"))
    if recorded_dt is None:
        reasons.append("recorded_at_missing_or_naive")
    elif min_recorded_at is not None:
        verified_dt = _parse_iso_tz(min_recorded_at)
        if verified_dt is None:
            reasons.append("min_recorded_at_invalid")
        elif recorded_dt < verified_dt:
            reasons.append("recorded_at_before_run_verification")

    checks = rendered_ui.get("checks")
    if not isinstance(checks, dict):
        reasons.append("checks_not_object")
    else:
        missing = sorted(REQUIRED_UI_CHECKS - set(checks))
        if missing:
            reasons.append(f"missing_required_checks:{','.join(missing)}")
        non_true = sorted(k for k, v in checks.items() if v is not True)
        if non_true:
            reasons.append(f"checks_not_true:{','.join(non_true)}")
        if checks.get("no_browser_errors") is not True:
            reasons.append("no_browser_errors_check_failed")

    browser_errors = rendered_ui.get("browser_errors")
    if not isinstance(browser_errors, list):
        reasons.append("browser_errors_missing_or_not_list")
    elif browser_errors:
        reasons.append(f"browser_errors_present:{len(browser_errors)}")

    screenshots = rendered_ui.get("screenshots")
    digests = rendered_ui.get("screenshot_sha256")
    folder_resolved = folder.resolve()
    if not isinstance(screenshots, dict):
        reasons.append("screenshots_manifest_missing_or_not_object")
    if not isinstance(digests, dict):
        reasons.append("screenshot_sha256_missing_or_not_object")

    if isinstance(screenshots, dict):
        for key in REQUIRED_SCREENSHOTS:
            filename = screenshots.get(key)
            if not _is_safe_filename(filename):
                reasons.append(f"screenshot_invalid_name:{key}")
                continue
            target = (folder / filename).resolve()
            try:
                target.relative_to(folder_resolved)
            except ValueError:
                reasons.append(f"screenshot_path_escape:{key}")
                continue
            if not target.is_file():
                reasons.append(f"screenshot_missing:{key}")
                continue
            try:
                raw = target.read_bytes()
            except OSError:
                reasons.append(f"screenshot_unreadable:{key}")
                continue
            if len(raw) <= len(PNG_MAGIC) or not raw.startswith(PNG_MAGIC):
                reasons.append(f"screenshot_invalid_png:{key}")
                continue
            if isinstance(digests, dict):
                expected_hash = digests.get(key)
                if not isinstance(expected_hash, str) or not SHA256_RE.fullmatch(
                    expected_hash
                ):
                    reasons.append(f"screenshot_sha256_invalid:{key}")
                elif hashlib.sha256(raw).hexdigest() != expected_hash:
                    reasons.append(f"screenshot_sha256_mismatch:{key}")

    status = "PASS" if not reasons else "FAIL"
    return (status, rendered_ui, reasons)


def evaluate_a13(
    folder: Path,
    *,
    expected_session: str,
    expected_implementation_sha: str,
    expected_image_digest: str,
    expected_dirty: bool = False,
    expected_diff_sha256: str | None = None,
) -> tuple[str, list[str]]:
    """Validate A13 dependency-failure evidence strictly within the active session.

    Does NOT glob across other sessions. Missing mandatory evidence returns FAIL.
    """
    failure_file = folder / "failure.json"
    if not failure_file.is_file():
        return (
            "FAIL",
            ["missing_mandatory_evidence:failure_probe_not_run_in_this_session"],
        )
    try:
        item = json.loads(failure_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return ("FAIL", [f"invalid_json:{type(exc).__name__}"])
    if not isinstance(item, dict):
        return ("FAIL", ["failure_report_not_object"])

    reasons: list[str] = []
    if item.get("session") != expected_session:
        reasons.append("session_mismatch_or_missing")
    reasons.extend(
        _validate_implementation_binding(
            item,
            expected_implementation_sha=expected_implementation_sha,
            expected_image_digest=expected_image_digest,
            expected_dirty=expected_dirty,
            expected_diff_sha256=expected_diff_sha256,
        )
    )
    if item.get("state") != "incomplete":
        reasons.append("failure_state_not_incomplete")
    if not item.get("error"):
        reasons.append("failure_error_missing")
    if item.get("health_restored") is not True:
        reasons.append("health_not_restored")
    if item.get("tests_dispatched") != 0:
        reasons.append("tests_dispatched_nonzero")
    return ("PASS" if not reasons else "FAIL", reasons)


def evaluate_a24(
    session_root: Path,
    *,
    current_session: str,
    predecessor_session: str | None,
    expected_implementation_sha: str | None = None,
    expected_image_digest: str | None = None,
) -> tuple[str, list[str]]:
    """Validate A24 clean shutdown against an explicitly identified predecessor session.

    Does NOT glob across unrelated sessions. Missing mandatory evidence returns FAIL.
    """
    if not predecessor_session:
        return (
            "FAIL",
            ["missing_mandatory_evidence:predecessor_session_not_specified"],
        )
    if not SAFE_ID_RE.fullmatch(predecessor_session):
        return ("FAIL", ["invalid_predecessor_session_id"])
    if predecessor_session == current_session:
        return ("FAIL", ["predecessor_session_equals_current"])

    pred_folder = (session_root / predecessor_session).resolve()
    try:
        pred_folder.relative_to(session_root.resolve())
    except ValueError:
        return ("FAIL", ["predecessor_session_path_escape"])

    shutdown_file = pred_folder / "shutdown.json"
    if not shutdown_file.is_file():
        return ("FAIL", [f"predecessor_shutdown_missing:{predecessor_session}"])

    try:
        item = json.loads(shutdown_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return ("FAIL", [f"invalid_json:{type(exc).__name__}"])
    if not isinstance(item, dict):
        return ("FAIL", ["shutdown_report_not_object"])

    reasons: list[str] = []
    if item.get("session") != predecessor_session:
        reasons.append("predecessor_session_binding_mismatch_or_missing")
    if item.get("containers_remaining") != 0:
        reasons.append("containers_remaining_nonzero")
    if item.get("controller_state_retained") is not True:
        reasons.append("controller_state_not_retained")
    if not (pred_folder / "controller" / "controller.sqlite3").is_file():
        reasons.append("predecessor_controller_db_missing")
    if _parse_iso_tz(item.get("recorded_at")) is None:
        reasons.append("recorded_at_missing_or_naive")
    if expected_implementation_sha is not None or expected_image_digest is not None:
        impl = item.get("implementation")
        if not isinstance(impl, dict):
            reasons.append("predecessor_implementation_binding_missing")
        else:
            if (
                expected_implementation_sha is not None
                and impl.get("implementation_sha") != expected_implementation_sha
            ):
                reasons.append("predecessor_implementation_sha_mismatch")
            if (
                expected_image_digest is not None
                and impl.get("image_digest") != expected_image_digest
            ):
                reasons.append("predecessor_image_digest_mismatch")
    return ("PASS" if not reasons else "FAIL", reasons)


def a23_review_entry() -> dict[str, str]:
    """Keep A23 unassessed until the owner reviews qualifying evidence."""
    return {
        "status": "NOT ASSESSED",
        "reason": "owner_review_required: A23 has no qualifying runtime assertion or approved evidence",
    }
