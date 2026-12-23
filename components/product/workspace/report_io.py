"""Project only inventory and findings from uploaded JSON. Never fetch references."""

from __future__ import annotations

import re
from typing import get_args

from pydantic import ValidationError

from server import reports
from server.schemas import Finding, FindingStatus, GraphSnapshot, Run, Severity

MAX_ENDPOINTS = 200
MAX_FINDINGS = 150
METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE"}
CLASSES = {"active", "zombie", "shadow", "unknown"}
STATUSES = {*get_args(FindingStatus), "open", "in_review"}
SOURCES = {
    "standalone": "Synthetic fixture",
    "lab": "Laboratory report",
    "integrated": "Imported Kestrel report",
}
OPENAPI = "OpenAPI document"
WORKSPACE = "Workspace export"
ORIGINS = {*SOURCES.values(), "Manual entry", OPENAPI, WORKSPACE}


class _Invalid(ValueError):
    """Validation messages must never contain data from the uploaded file."""


def _text(value: str, limit: int, *, required=False) -> str:
    if not isinstance(value, str) or len(value) > 4096:
        raise _Invalid("A text field is invalid or too long.")
    # Avoid storing binary control characters or isolated Unicode surrogates in Postgres.
    clean = reports.Sanitizer().text(value.encode("utf-8", "replace").decode()).strip()
    if required and not clean:
        raise _Invalid("A required text field is empty.")
    return clean if len(clean) <= limit else clean[: limit - 1] + "…"


def _endpoint(method, path, classification, origin):
    if method not in METHODS or classification not in CLASSES or origin not in ORIGINS:
        raise _Invalid("Check the endpoint method, classification and source.")
    # Keep route templates only. A URL, fragment or query can contain credentials.
    if (
        not isinstance(path, str)
        or not path.startswith("/")
        or path.startswith("//")
        or len(path) > 512
        or re.search(r"[?#\\\s]", path)
        or path != _text(path, 512)
    ):
        raise _Invalid("Use route paths up to 512 characters without hosts, secrets, queries or fragments.")
    return {"method": method, "path": path, "classification": classification, "origin": origin}


def _finding(title, severity, status, detail, remediation, origin):
    if severity not in get_args(Severity) or status not in STATUSES or origin not in ORIGINS:
        raise _Invalid("Check the finding severity, status and source.")
    return {
        "title": _text(title, 512, required=True),
        "severity": severity,
        "status": status,
        "detail": _text(detail, 2000),
        "remediation": _text(remediation, 2000),
        "origin": origin,
    }


def _rows(items, maximum):
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise _Invalid("Expected a list of records.")
    if len(items) > maximum:
        raise _Invalid("Import at most 200 endpoints and 150 findings at once.")
    return items


def _section(section):
    if section["status"] == "available" and isinstance(section["data"], dict):
        return section["data"]
    if section["status"] in {"unsupported", "unavailable"}:
        return None
    raise _Invalid("Invalid Kestrel report section.")


def _product(data):
    run = Run.model_validate(data["run"]["data"])
    if data["run"]["status"] != "available":
        raise _Invalid("Choose a report with an available run.")
    product = data["product"]
    origin = SOURCES[product["mode"]]
    if "fixture" in product["data_origin"].lower() or run.run_id.startswith("fx-run-"):
        origin = SOURCES["standalone"]
    endpoints, findings = [], []
    inventory = _section(data["inventory"])
    if inventory is not None:
        snapshot = inventory["snapshot"]
        _rows(snapshot["endpoints"], MAX_ENDPOINTS)
        graph = GraphSnapshot.model_validate(snapshot)
        if graph.target_ref != run.target_ref or graph.revision != run.revision:
            raise _Invalid("The inventory belongs to a different target or revision.")
        endpoints = [_endpoint(e.method, e.route_template, e.classification, origin) for e in graph.endpoints]
    section = _section(data["findings"])
    if section is not None:
        groups = section["groups"]
        if not isinstance(groups, dict) or set(groups) != set(get_args(FindingStatus)):
            raise _Invalid("Invalid finding groups in this Kestrel report.")
        for status, _ in reports.FINDING_GROUPS:
            for record in _rows(groups[status], MAX_FINDINGS - len(findings)):
                f = Finding.model_validate(record)
                if (f.status, f.target_ref, f.revision) != (status, run.target_ref, run.revision):
                    raise _Invalid("A finding does not match its group, target or revision.")
                findings.append(
                    _finding(f.title, f.severity, f.status, f.business_impact, f.suggested_fix, origin)
                )
    return run.run_id, run.revision, origin, endpoints, findings


def _openapi(data):
    if not re.fullmatch(r"3\.\d+\.\d+", data["openapi"]) or not isinstance(data["paths"], dict):
        raise _Invalid("Choose an OpenAPI 3.x JSON document with a paths object.")
    endpoints = []
    for path, operations in data["paths"].items():
        if path.startswith("x-"):
            continue
        if not isinstance(operations, dict) or not path.startswith("/"):
            raise _Invalid("Invalid OpenAPI path item.")
        for key, operation in operations.items():
            if key.upper() not in METHODS or key != key.lower():
                continue  # Skip extensions, parameters, descriptions, servers and references.
            if not isinstance(operation, dict):
                raise _Invalid("Invalid OpenAPI operation.")
            if len(endpoints) >= MAX_ENDPOINTS:
                raise _Invalid("Import at most 200 endpoints at once.")
            endpoints.append(_endpoint(key.upper(), path, "unknown", OPENAPI))
    return "openapi", data.get("info", {}).get("version", "unspecified"), OPENAPI, endpoints, []


def _workspace(data):
    endpoints = [
        _endpoint(row["method"], row["path"], row["classification"], row["origin"])
        for row in _rows(data["endpoints"], MAX_ENDPOINTS)
    ]
    findings = [
        _finding(
            row["title"], row["severity"], row["status"], row["detail"], row["remediation"], row["origin"]
        )
        for row in _rows(data["findings"], MAX_FINDINGS)
    ]
    # Uploaded account IDs, record IDs, history, timestamps and permissions are never restored.
    return "workspace", data["revision"], WORKSPACE, endpoints, findings


def parse_report(data: dict) -> dict:
    """Return a bounded, sanitized projection. Source labels are claims in an imported file."""
    try:
        if not isinstance(data, dict):
            raise _Invalid("Choose a JSON object.")
        if "openapi" in data and "report_schema" not in data:
            parsed = _openapi(data)
        elif data.get("report_version") != reports.REPORT_VERSION:
            raise _Invalid("Choose a Kestrel 1.0 report or OpenAPI 3.x JSON document.")
        elif data.get("report_schema") == reports.REPORT_SCHEMA:
            parsed = _product(data)
        elif data.get("report_schema") == "kestrel.workspace.report":
            parsed = _workspace(data)
        else:
            raise _Invalid("Unknown report format.")
        run_id, revision, origin, endpoints, findings = parsed
        if not endpoints and not findings:
            raise _Invalid("This document contains no importable endpoints or findings.")
        return {
            "run_id": _text(run_id, 256, required=True),
            "revision": _text(revision, 256, required=True),
            "origin": origin,
            "endpoints": endpoints,
            "findings": findings,
        }
    except (KeyError, TypeError, AttributeError, ValidationError):
        raise _Invalid("The document contains missing or invalid fields.") from None


def _inline(value):
    text = reports.md(" ".join(_text(str(value), 2048).split()))
    # Avoid linkification of a plain URL or email address by Markdown viewers.
    return text.replace("://", "&#58;//").replace("@", "&#64;")


def export_markdown(data: dict) -> str:
    """Render a workspace snapshot without raw evidence, private IDs or links to targets."""
    lines = [
        f"# {_inline(data['name'])}",
        "",
        f"Revision **{_inline(data['revision'])}** · Exported {_inline(data['generated_at'])}",
        "",
        _inline(data["description"]),
        "",
        "Sources and statuses reflect workspace records. Synthetic fixtures provide no live evidence.",
        "",
        f"## Findings ({len(data['findings'])})",
        "",
    ]
    for finding in data["findings"]:
        lines.extend(
            [
                f"### {_inline(finding['title'])}",
                "",
                f"- Severity **{_inline(finding['severity'])}**",
                f"- Status **{_inline(finding['status'])}**",
                f"- Source **{_inline(finding['origin'])}**",
                "",
                _inline(finding["detail"]),
                "",
                f"**Remediation**  {_inline(finding['remediation']) or 'Unspecified'}",
                "",
            ]
        )
    lines.extend(
        [
            f"## API inventory ({len(data['endpoints'])})",
            "",
            "| Method | Path | Classification | Source |",
            "| --- | --- | --- | --- |",
        ]
    )
    for row in data["endpoints"]:
        fields = ("method", "path", "classification", "origin")
        lines.append("| " + " | ".join(_inline(row[k]) for k in fields) + " |")
    lines.extend(["", "## Activity", ""])
    for entry in data["history"]:
        lines.append(
            f"- {_inline(entry['created_at'])} · **{_inline(entry['action'])}** · {_inline(entry['detail'])}"
        )
    return "\n".join(lines).strip() + "\n"
