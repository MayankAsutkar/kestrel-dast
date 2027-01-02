"""Sanitized, versioned report export (JSON + Markdown).

Rules this module enforces:

* Every string is sanitized (control characters stripped, secret-shaped
  substrings redacted, length bounded) before it enters a report.
* Missing data is never zero: each section is ``available``, ``unavailable``
  (the upstream could not supply it right now, with a reason) or
  ``unsupported`` (Contract V1 has no route for it).
* Confirmed findings are reported separately from candidate, inconclusive and
  review-required ones. ``resolved`` means fixed-for-the-tested-revision only.
* Markdown output escapes untrusted text so a hostile title cannot inject
  links, HTML or table structure.
* No replay commands, credentials or raw evidence bodies are emitted.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, datetime

REPORT_SCHEMA = "kestrel.product.report"
REPORT_VERSION = "1.0"
MAX_STRING = 2048

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
_BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{4,}")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}")
_KV_SECRET = re.compile(
    r"(?i)\b(password|passwd|secret|api[_-]?key|access[_-]?token|token|authorization|cookie)"
    r"(\s*[=:]\s*)(?!\[REDACTED|(?i:bearer)\s+\[REDACTED)(\"[^\"]*\"|'[^']*'|[^\s,;&]+)"
)
_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")

UNSUPPORTED = {
    "inferred_openapi": (
        "Controller Contract V1 exposes no inferred-spec route; Discovery's "
        "/v1/snapshots/{ref}/openapi is not reachable through the operator API."
    ),
    "retest_results": (
        "Contract V1 has no finding-level retest result. Completion alone cannot establish a fix. "
        "The standalone fixture adds scripted outcomes to its reports."
    ),
    "evidence_content": (
        "Controller Contract V1 returns evidence references only; sanitized "
        "evidence bodies are owned by Warden and not exposed to the product."
    ),
}


def _luhn(digits: str) -> bool:
    total, parity = 0, len(digits) % 2
    for i, ch in enumerate(digits):
        d = int(ch)
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


class Sanitizer:
    def __init__(self) -> None:
        self.redactions = 0

    def text(self, value: str) -> str:
        cleaned = _CONTROL.sub("", value)
        cleaned, n1 = _BEARER.subn("Bearer [REDACTED]", cleaned)
        cleaned, n2 = _JWT.subn("[REDACTED_JWT]", cleaned)
        cleaned, n3 = _KV_SECRET.subn(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", cleaned)

        def card(match: re.Match) -> str:
            digits = re.sub(r"\D", "", match.group(0))
            if 13 <= len(digits) <= 19 and _luhn(digits):
                self.redactions += 1
                return "[REDACTED_NUMBER]"
            return match.group(0)

        cleaned = _CARD.sub(card, cleaned)
        self.redactions += n1 + n2 + n3
        if len(cleaned) > MAX_STRING:
            cleaned = cleaned[: MAX_STRING - 1] + "…"
        return cleaned

    def deep(self, value):
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return {self.text(str(k)): self.deep(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.deep(v) for v in value]
        return value


def available(data) -> dict:
    return {"status": "available", "data": data}


def unavailable(code: str, message: str) -> dict:
    return {"status": "unavailable", "reason_code": code, "message": message}


def unsupported(name: str) -> dict:
    return {"status": "unsupported", "reason": UNSUPPORTED[name]}


FINDING_GROUPS = (
    ("confirmed", "Confirmed (deterministic verified evidence)"),
    ("review_required", "Review required before escalation"),
    ("reopened", "Reopened"),
    ("candidate", "Candidate — NOT confirmed"),
    ("inconclusive", "Inconclusive — NOT confirmed, NOT proof of security"),
    ("resolved", "Resolved — fixed for the tested revision only"),
)


def _inventory_summary(snapshot: dict) -> dict:
    endpoints = snapshot.get("endpoints", [])
    classes = Counter(e["classification"] for e in endpoints)
    auth = Counter(e["auth_exposure"] for e in endpoints)
    return {
        "endpoint_count": len(endpoints),
        "classification": {k: classes.get(k, 0) for k in ("active", "zombie", "shadow", "unknown")},
        "auth_exposure": {k: auth.get(k, 0) for k in ("required", "not_required", "unknown")},
        "owner_unknown": sum(1 for e in endpoints if e.get("owner_ref") is None),
        "last_seen_unknown": sum(1 for e in endpoints if e.get("last_seen") is None),
        "reachability_not_assessed": sum(1 for e in endpoints if e.get("reachable") is None),
        "node_count": len(snapshot.get("nodes", [])),
        "edge_count": len(snapshot.get("edges", [])),
        "unknown_confidence_edges": sum(1 for e in snapshot.get("edges", []) if e.get("confidence") is None),
    }


def build_report(
    *,
    settings_mode: str,
    data_origin: str,
    product_revision: str,
    controller: dict,
    run: dict,
    events: dict,
    findings: dict,
    inventory: dict,
    usage: dict,
    audit: dict,
    retest_results: dict | None = None,
    generated_at: str | None = None,
) -> dict:
    """Assemble a report from already-validated section results."""
    sanitizer = Sanitizer()
    finding_section = findings
    if findings.get("status") == "available":
        grouped: dict[str, list] = {key: [] for key, _ in FINDING_GROUPS}
        for item in findings["data"]:
            grouped[item["status"]].append(item)
        finding_section = available(
            {
                "groups": grouped,
                "counts": {k: len(v) for k, v in grouped.items()},
                "confirmed_count": len(grouped["confirmed"]),
                "note": (
                    "Only 'confirmed' entries are verified findings. Severity "
                    "'unknown' means not assessed, not low."
                ),
            }
        )
    inventory_section = inventory
    if inventory.get("status") == "available":
        inventory_section = available(
            {"summary": _inventory_summary(inventory["data"]), "snapshot": inventory["data"]}
        )
    limitations = [
        "Product displays Controller data; it does not decide verdicts, cost, approvals or halt.",
        "A halt stops future dispatch; it cannot reverse effects already completed.",
        "'resolved'/'fixed' is fixed-for-this-test at the stated revision, not a global guarantee.",
        "Costs are shown with their measurement_source; fixture or estimate values are not billed spend.",
    ]
    if settings_mode == "standalone":
        limitations.insert(
            0,
            "STANDALONE FIXTURE — NOT LIVE: every value in this report is synthetic "
            "test data and is not evidence of a live security assessment.",
        )
    report = {
        "report_schema": REPORT_SCHEMA,
        "report_version": REPORT_VERSION,
        "generated_at": generated_at or datetime.now(UTC).isoformat(timespec="seconds"),
        "product": {
            "revision": product_revision,
            "mode": settings_mode,
            "data_origin": data_origin,
        },
        "controller": controller,
        "run": run,
        "events": events,
        "findings": finding_section,
        "inventory": inventory_section,
        "usage": usage,
        "audit": audit,
        "inferred_openapi": unsupported("inferred_openapi"),
        "retest_results": retest_results if retest_results is not None else unsupported("retest_results"),
        "evidence_content": unsupported("evidence_content"),
        "limitations": limitations,
    }
    clean = sanitizer.deep(report)
    clean["redactions_applied"] = sanitizer.redactions
    return clean


# ---------------------------------------------------------------- Markdown

_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+!|~>])")


def md(value) -> str:
    """Escape untrusted text for inline Markdown (also neutralises HTML)."""
    if value is None:
        return "unknown"
    text = str(value).replace("\r", " ").replace("\n", " ")
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = _MD_SPECIAL.sub(r"\\\1", text)
    if text[:1] in {"-", "=", ".", ":"}:
        text = "\\" + text
    return text


def _ref_list(refs: list) -> str:
    return ", ".join(md(r) for r in refs) if refs else "none"


def _section_status_line(section: dict) -> str | None:
    if section.get("status") == "unavailable":
        return f"_Unavailable_ — {md(section.get('reason_code'))}: {md(section.get('message'))}"
    if section.get("status") == "unsupported":
        return f"_Unsupported by Contract V1_ — {md(section.get('reason'))}"
    return None


def finding_markdown(finding: dict, *, data_origin: str, heading: str = "###") -> list[str]:
    confidence = finding.get("confidence")
    lines = [
        f"{heading} {md(finding['title'])}",
        "",
        f"- **Finding ID:** {md(finding['finding_id'])} (fingerprint {md(finding['fingerprint'])})",
        f"- **Status:** {md(finding['status'])}",
        f"- **Severity:** {md(finding['severity'])} — as reported by Verification; "
        "'unknown' means not assessed",
        f"- **Confidence:** {md(confidence) if confidence is not None else 'unknown'}",
        f"- **Invariant:** {md(finding['invariant_ref'])}",
        f"- **Target / revision:** {md(finding['target_ref'])} @ {md(finding['revision'])}",
        f"- **Owner:** {md(finding['owner_ref']) if finding.get('owner_ref') else 'unknown (not inferred)'}",
        f"- **Evidence refs:** {_ref_list(finding['evidence_refs'])}",
        f"- **Business impact (bounded statement):** {md(finding['business_impact'])}",
        f"- **Suggested fix (for human review, never auto-applied):** {md(finding['suggested_fix'])}",
        f"- **Updated:** {md(finding['updated_at'])}",
        f"- **Data origin:** {md(data_origin)}",
        "- **Retest:** request a fresh, policy-checked retest from Mission Control "
        "against a new revision; 'fixed' means fixed-for-this-test only.",
        "",
    ]
    if finding["status"] != "confirmed":
        lines.insert(2, "> This entry is **not** a confirmed vulnerability.")
        lines.insert(3, "")
    return lines


def report_markdown(report: dict) -> str:
    origin = report["product"]["data_origin"]
    out = [
        f"# Kestrel run report — {md(origin)}",
        "",
        f"- Report schema: {md(report['report_schema'])} v{md(report['report_version'])}",
        f"- Generated: {md(report['generated_at'])}",
        f"- Product revision: {md(report['product']['revision'])} (mode {md(report['product']['mode'])})",
        f"- Redactions applied: {report['redactions_applied']}",
        "",
    ]
    ctrl = report["controller"]
    out.append("## Controller")
    line = _section_status_line(ctrl)
    if line:
        out.append(line)
    else:
        c = ctrl["data"]
        out.append(
            f"- Mode {md(c['mode'])}, revision {md(c['revision'])}, contract "
            f"{md(c['contract_version'])}, ready {md(c['ready'])}"
        )
    out.append("")

    out.append("## Run")
    run = report["run"]
    line = _section_status_line(run)
    if line:
        out.append(line)
    else:
        r = run["data"]
        out += [
            f"- Run: {md(r['run_id'])} — target {md(r['target_ref'])} @ {md(r['revision'])}",
            f"- Status: {md(r['status'])} (stage {md(r['stage'])})",
            f"- Started: {md(r['started_at'])}; ended: {md(r['ended_at'])}",
        ]
    out.append("")

    retests = report["retest_results"]
    if retests["status"] == "unavailable":
        out += ["## Retest outcome", _section_status_line(retests), ""]
    elif retests["status"] == "available":
        for item in retests["data"]["items"]:
            outcome = item["outcome"].replace("_", " ")
            out += [
                "## Synthetic retest outcome",
                "",
                f"- Original finding: {md(item['finding_id'])} ({md(item['invariant_ref'])})",
                f"- Target: {md(item['target_ref'])}",
                f"- Revision: {md(item['previous_revision'])} → {md(item['revision'])}",
                f"- Outcome: **{md(outcome)}**",
                f"- Synthetic evidence refs: {_ref_list(item['evidence_refs'])}",
                "",
                "This scripted result applies only to this fixture revision. "
                "An inconclusive or unavailable result provides no proof of a fix.",
                "",
            ]

    out.append("## Findings")
    findings = report["findings"]
    line = _section_status_line(findings)
    if line:
        out.append(line)
    elif retests.get("data", {}).get("items") and not any(findings["data"]["counts"].values()):
        out.append("No new findings were recorded. The original finding's retest outcome appears above.")
    else:
        f = findings["data"]
        out.append(md(f["note"]))
        out.append("")
        out.append("| Group | Count |")
        out.append("|---|---:|")
        for key, label in FINDING_GROUPS:
            out.append(f"| {md(label)} | {f['counts'][key]} |")
        out.append("")
        for key, label in FINDING_GROUPS:
            items = f["groups"][key]
            if not items:
                continue
            out.append(f"### {md(label)}")
            out.append("")
            for item in items:
                out += finding_markdown(item, data_origin=origin, heading="####")
    out.append("")

    out.append("## API inventory")
    inv = report["inventory"]
    line = _section_status_line(inv)
    if line:
        out.append(line)
    else:
        s = inv["data"]["summary"]
        out += [
            f"- Endpoints: {s['endpoint_count']} — active {s['classification']['active']}, "
            f"zombie {s['classification']['zombie']}, shadow {s['classification']['shadow']}, "
            f"unknown {s['classification']['unknown']}",
            f"- Auth exposure: required {s['auth_exposure']['required']}, not required "
            f"{s['auth_exposure']['not_required']}, unknown {s['auth_exposure']['unknown']}",
            f"- Owner unknown: {s['owner_unknown']}; last traffic unknown: "
            f"{s['last_seen_unknown']}; reachability not assessed: "
            f"{s['reachability_not_assessed']}",
            "",
            "| Method | Route | Class | Last traffic | Unauth reachable | Data | Version risk | Owner "
            "| Recommendation |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for e in inv["data"]["snapshot"]["endpoints"]:
            reach = (
                "not assessed"
                if e["reachable"] is None
                else ("yes" if e["reachable"] and e["auth_exposure"] == "not_required" else "no")
            )
            out.append(
                "| "
                + " | ".join(
                    [
                        md(e["method"]),
                        md(e["route_template"]),
                        md(e["classification"]),
                        md(e["last_seen"]),
                        md(reach),
                        md(", ".join(e["data_categories"]) or "unknown"),
                        md(e["version_risk"]),
                        md(e["owner_ref"]),
                        md(e["recommendation"]),
                    ]
                )
                + " |"
            )
    out.append("")

    out.append("## Cost and usage")
    usage = report["usage"]
    line = _section_status_line(usage)
    if line:
        out.append(line)
    else:
        u = usage["data"]
        out += [
            f"- Measurement source: **{md(u['measurement_source'])}** (mode {md(u['mode'])})",
            f"- Actual: {u['actual_minor']} minor units {md(u['currency'])}; reserved: "
            f"{u['reserved_minor']}; uncertain: {u['uncertain_minor']}",
            f"- Model calls {u['model_calls']}; tokens in/out/cached {u['input_tokens']}/"
            f"{u['output_tokens']}/{u['cached_tokens']}; pricing ref {md(u['pricing_ref'])}",
            "- Values are ledger projections from the Controller, not a provider invoice.",
        ]
    out.append("")

    out.append("## Warden audit")
    audit = report["audit"]
    line = _section_status_line(audit)
    if line:
        out.append(line)
    else:
        v = audit["data"]["verification"]
        out += [
            f"- Integrity: **{md(v['integrity'])}** (checked {md(v['checked_at'])}, "
            f"{v['record_count']} records); completeness: **{md(v['completeness'])}**",
            f"- Records included: {len(audit['data']['items'])}"
            + (" (TRUNCATED at the page limit)" if audit["data"].get("truncated") else ""),
        ]
    out.append("")

    out.append("## Not available through Contract V1")
    for key in ("inferred_openapi", "retest_results", "evidence_content"):
        if report[key]["status"] == "unsupported":
            out.append(f"- {md(key)}: {md(report[key]['reason'])}")
    out.append("")
    out.append("## Limitations")
    for item in report["limitations"]:
        out.append(f"- {md(item)}")
    out.append("")
    return "\n".join(out)


def ticket_markdown(finding: dict, *, data_origin: str, revision: str) -> str:
    sanitizer = Sanitizer()
    clean = sanitizer.deep(finding)
    lines = [
        f"# Finding ticket — {md(data_origin)}",
        "",
        f"_Generated by Kestrel product {md(revision)}; redactions applied: {sanitizer.redactions}_",
        "",
    ]
    lines += finding_markdown(clean, data_origin=data_origin, heading="##")
    lines.append(f"_Evidence content: {md(UNSUPPORTED['evidence_content'])}_")
    lines.append("")
    return "\n".join(lines)


def lab_ticket_markdown(finding: dict, *, revision: str) -> str:
    """One current lab ticket. Never export raw records or model prompts."""
    sanitizer = Sanitizer()

    def text(value) -> str:
        if not isinstance(value, str) or not value.strip():
            return "unknown"
        clean = sanitizer.text(value)
        clean = re.sub(r"(?i)\bhttps?://\S+", "[REDACTED_URL]", clean)
        clean = re.sub(r"[^\s@]+@[^\s@]+", "[REDACTED_EMAIL]", clean)
        clean = re.sub(
            r"""(?i)\b(?:session(?:_id)?|refresh_token|client_secret)\s*[:=]\s*(?:"[^"]*"|'[^']*'|\S+)""",
            "[REDACTED]",
            clean,
        )
        return md(clean)

    def refs(values) -> list[str]:
        if not isinstance(values, list):
            return []
        return [text(ref) for ref in values if isinstance(ref, str)]

    review = finding.get("review") or {}
    history = review.get("history") or []
    source = finding.get("suggested_by")
    found_by = {
        "ai": "Extra test suggested by the AI planner. The verdict comes from recorded evidence.",
        "kestrel": "Login test that Kestrel always runs on added booking pages",
        "retest": "Repeat of an earlier extra test",
    }.get(source if isinstance(source, str) else None, "Standard check")
    lines = [
        f"# [{text(finding['severity']).upper()}] {text(finding.get('title'))}",
        "",
        f"- **Finding:** {text(finding.get('finding_id'))}",
        f"- **Team:** {text(finding.get('owner_team'))} (illustrative laboratory assignment)",
        f"- **Status:** {text(finding.get('status'))}",
        f"- **Found in version:** {text(finding.get('revision'))}",
        f"- **Confirmed at:** {text(finding.get('confirmed_at'))}",
    ]
    if finding.get("ticket_id"):
        lines.append(f"- **Ticket:** {text(finding['ticket_id'])}")
    if finding.get("affected_page"):
        lines.append(f"- **Page:** {text(finding['affected_page'])}")
    if review.get("status") == "confirmed" and history:
        decision = history[-1]
        lines.append(f"- **Approved by a person at:** {text(decision.get('at'))}")
        if decision.get("note"):
            lines.append(f"- **Reviewer note:** {text(decision['note'])}")
    observed = finding.get("observed_reason")
    for heading, value in (
        ("Rule that was broken", finding.get("business_rule")),
        ("What should happen", finding.get("expected")),
        ("What happened", observed if isinstance(observed, str) else "not recorded"),
        ("Possible business impact", finding.get("potential_impact")),
        ("Why this severity", finding.get("severity_reason")),
        ("Suggested fix", finding.get("remediation")),
        ("How it was found", found_by),
    ):
        lines += ["", f"## {heading}", "", text(value)]
    lines += [
        "",
        "## Proof",
        "",
        f"- Observation: {text(finding.get('run_id'))}",
        f"- Run: {text(finding.get('evidence_run_id') or finding.get('run_id'))}",
    ]
    lines += [f"- Evidence record: {ref}" for ref in refs(finding.get("evidence_refs"))]
    lines.append("- Consult the matching revision report for its receipt records.")
    if finding.get("first_run_id") and finding.get("first_run_id") != finding.get("run_id"):
        lines.append(f"- Original observation: {text(finding['first_run_id'])}")
        lines += [f"- Opening evidence: {ref}" for ref in refs(finding.get("original_evidence_refs"))]
    facts = finding.get("financial")
    if isinstance(facts, dict):
        lines += ["", "## Amounts in synthetic minor units", ""]
        for label, values in (("Observation", facts), ("Control", facts.get("control"))):
            fields = ("fare_minor", "paid_minor", "refunded_minor")
            if isinstance(values, dict) and all(
                type(values.get(key)) is int and 0 <= values[key] < 2**53 for key in fields
            ):
                fare, paid, refunded = (values[key] for key in fields)
                lines.append(f"- {label}: expected {fare}, paid {paid}, refunded {refunded}")
            else:
                lines.append(f"- {label}: insufficient evidence")
    occurrences = finding.get("occurrences")
    if isinstance(occurrences, list) and occurrences:
        lines += ["", "## Latest observations", "", "Up to 10 observations for this finding.", ""]
        for event in occurrences[:10]:
            if isinstance(event, dict):
                lines.append(
                    f"- {text(event.get('run_id'))} / {text(event.get('lifecycle'))} / "
                    f"{text(event.get('outcome'))} / {text(event.get('observed_at'))}"
                )
    if history:
        lines += ["", "## Recent reviewer decisions", "", "Up to 30 decisions by lab operator role.", ""]
        for entry in history[-30:]:
            if isinstance(entry, dict) and entry.get("decision") in ("confirm", "dismiss"):
                lines.append(f"- {entry['decision']} / {text(entry.get('run_id'))} / {text(entry.get('at'))}")
    if finding.get("status") == "resolved":
        lines += ["", "## Fix checked", "", f"- Fixed in version: {text(finding.get('retest_revision'))}"]
        lines += [f"- Retest evidence: {ref}" for ref in refs(finding.get("retest_evidence_refs"))]
    lines += [
        "",
        "## Acceptance criteria",
        "",
        "Only a later version passing the same checks with new accepted evidence closes this finding.",
        "",
        f"_Synthetic laboratory data, no real customers. Kestrel {text(revision)}._",
        "",
    ]
    return "\n".join(lines)
