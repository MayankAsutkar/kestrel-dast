"""Minimal, schema-bound evidence. Raw response bodies are never stored: only reviewed structured
measurements (status, size, allow-listed top-level field names) plus a digest."""

from __future__ import annotations

import json
import re
import uuid
from datetime import timedelta
from typing import Any

from .capabilities import FIELD_NAME_RE, Capability, Oracle
from .contracts import canonical_json, iso, parse_ts, sha256_hex, utcnow
from .gateway import GatewayResult
from .storage import Storage

SCHEMA_ID = "http-observation.v1"
ALLOWED_CTYPES = ("application/json", "text/plain", "text/html")
SECRET_PATTERNS = [
    re.compile(r"bearer\s+[A-Za-z0-9._\-]{8,}", re.I),
    re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
]


def _top_level_fields(body: bytes) -> list[str]:
    try:
        data = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return []
    if isinstance(data, list):
        data = data[0] if data else {}
    return [k for k in data if isinstance(k, str)] if isinstance(data, dict) else []


def contains_secret(text: str, secrets: list[str]) -> bool:
    if any(s and s in text for s in secrets):
        return True
    return any(p.search(text) for p in SECRET_PATTERNS)


def measure(cap: Capability, res: GatewayResult) -> dict[str, Any]:
    present = _top_level_fields(res.body)
    allowed = [f for f in cap.evidence_fields if f in present and FIELD_NAME_RE.match(f)]
    ctype = res.content_type.split(";", 1)[0].strip().lower()
    return {
        "schema_ref": SCHEMA_ID,
        "status_code": res.status_code,
        "content_type": ctype if ctype in ALLOWED_CTYPES else "other",
        "body_bytes": len(res.body),
        "truncated": res.truncated,
        "redirect_blocked": res.redirect_blocked,
        "allowlisted_fields_present": sorted(allowed),
    }


def synthetic_identifiers(res: GatewayResult) -> dict[str, str]:
    """Extract only fixed fictional lab identifiers; never retain arbitrary response values."""
    approved = {
        "booking_id": {"bk-alice-001", "bk-bob-001", "bk-shared-001", "bk-held-001"},
        "owner_ref": {"user-alice", "user-bob"},
        "user_ref": {"user-alice", "user-bob"},
        "agency_ref": {"agency-sun", "agency-moon"},
        "sensitive_marker": {"LAB-CANARY-ALICE"},
        "restricted_marker": {"LAB-RESTRICTED-SUN"},
        "query_ref": {"flight", "flight_or_all"},
        "result_marker": {"LAB-FLIGHT-BOM", "LAB-SEARCH-ALL"},
        "resource_ref": {"public_logo", "internal_config"},
        "resource_marker": {"LAB-PUBLIC-LOGO", "LAB-INTERNAL-CONFIG"},
        "admin_marker": {"LAB-ADMIN-AGENCIES"},
    }
    try:
        data = json.loads(res.body)
    except (ValueError, UnicodeDecodeError):
        return {}
    if not isinstance(data, dict) or res.truncated or res.redirect_blocked:
        return {}
    return {
        key: data[key]
        for key, values in approved.items()
        if isinstance(data.get(key), str) and data[key] in values
    }


def synthetic_amounts(res: GatewayResult) -> dict[str, int]:
    """Retain only bounded fictional integer ledger values in the opt-in lab."""
    try:
        data = json.loads(res.body)
    except (ValueError, UnicodeDecodeError):
        return {}
    if not isinstance(data, dict) or res.truncated or res.redirect_blocked:
        return {}
    return {
        key: data[key]
        for key in ("fare_minor", "paid_minor", "refunded_minor")
        if type(data.get(key)) is int and 0 <= data[key] <= 100000
    }


def synthetic_path_field(res: GatewayResult, field: str) -> list[str]:
    """Extract bounded local paths from one reviewed lab entry-page field."""
    if res.truncated or res.redirect_blocked:
        return []
    try:
        data = json.loads(res.body)
    except (ValueError, UnicodeDecodeError):
        return []
    if not isinstance(data, dict) or not isinstance(data.get(field), list):
        return []
    links = data[field]
    if len(links) > 16:
        return []
    pattern = (
        r"/assets/[A-Za-z0-9_.-]{1,80}"
        if field == "scripts"
        else r"/(?:api|travel)/[A-Za-z0-9_/-]{1,80}"
    )
    return sorted(
        {
            path
            for path in links
            if isinstance(path, str) and re.fullmatch(pattern, path) and "//" not in path
        }
    )


def synthetic_navigation_links(res: GatewayResult) -> list[str]:
    return synthetic_path_field(res, "links")


def synthetic_script_routes(res: GatewayResult) -> list[str]:
    """Read only literal local fetch paths in the approved small synthetic JS asset."""
    if res.truncated or res.redirect_blocked or len(res.body) > 65536:
        return []
    try:
        source = res.body.decode("utf-8")
    except UnicodeDecodeError:
        return []
    return sorted(
        set(re.findall(r"""fetch\(["'](/(?:api|travel)/[A-Za-z0-9_/-]{1,80})["']\)""", source))
    )[:16]


MAX_DISCOVERED_VIEWS = 4
BOOKING_VIEW_RE = re.compile(
    r"""fetch\(`/api/bookings/\$\{[A-Za-z]{1,20}\}/([a-z][a-z0-9-]{1,30})`\)"""
)


def synthetic_booking_views(res: GatewayResult) -> list[str]:
    """Names of per-booking pages referenced by the lab script. Only one lowercase path segment
    below /api/bookings/{id}/ is representable: no host, extra path, query or encoding."""
    if res.truncated or res.redirect_blocked or res.status_code != 200 or len(res.body) > 65536:
        return []
    try:
        source = res.body.decode("utf-8")
    except UnicodeDecodeError:
        return []
    return sorted(set(BOOKING_VIEW_RE.findall(source)))[:MAX_DISCOVERED_VIEWS]


def judge(oracle: Oracle, status_code: int) -> str:
    """Reviewed, declarative oracle: never derived from prose or model output."""
    if status_code in oracle.insecure_status:
        return "fail"
    if status_code in oracle.secure_status:
        return "pass"
    return "unknown"


class EvidenceStore:
    def __init__(self, store: Storage):
        self.store = store

    def save(
        self,
        run_id: str,
        plan_id: str,
        target_ref: str,
        revision: str,
        oracle_ref: str,
        outcome: str,
        measurements: dict[str, Any],
        provenance_refs: list[str],
        audit_refs: list[str],
        source: str,
        secrets: list[str],
    ) -> str:
        summary = (
            f"status={measurements['status_code']} bytes={measurements['body_bytes']} "
            f"fields={','.join(measurements['allowlisted_fields_present']) or '-'} outcome={outcome}"
        )[:200]
        blob = canonical_json(measurements).decode()
        if contains_secret(summary + blob, secrets):
            raise ValueError("secret material detected in evidence; refusing to store")
        ref = f"ev-{uuid.uuid4().hex}"
        record = {
            "evidence_ref": ref,
            "run_id": run_id,
            "target_ref": target_ref,
            "revision": revision,
            "plan_id": plan_id,
            "oracle_ref": oracle_ref,
            "observed_at": iso(utcnow()),
            "control_outcome": outcome,
            "result_summary": summary,
            "provenance_refs": provenance_refs,
            "audit_refs": audit_refs,
            "artifact_digest": sha256_hex(blob.encode()),
            "source": source,
        }
        with self.store.tx() as c:
            c.execute(
                "INSERT INTO evidence(evidence_ref,run_id,target_ref,created_at,record_json,"
                "measurements_json) VALUES(?,?,?,?,?,?)",
                (ref, run_id, target_ref, record["observed_at"], json.dumps(record), blob),
            )
        return ref

    def get(self, ref: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        row = self.store.one("SELECT * FROM evidence WHERE evidence_ref=?", (ref,))
        if row is None:
            return None
        return json.loads(row["record_json"]), json.loads(row["measurements_json"])

    def discovered_views(self, run_id: str, target_ref: str) -> list[str]:
        """Page names Warden itself observed in this run; never taken from another run."""
        rows = self.store.query(
            "SELECT measurements_json FROM evidence WHERE run_id=? AND target_ref=? "
            "ORDER BY created_at DESC, rowid DESC",
            (run_id, target_ref),
        )
        for row in rows:
            measurement = json.loads(row["measurements_json"])
            if "lab_booking_views" in measurement:
                return list(measurement["lab_booking_views"])
        return []

    def purge_older_than(self, days: int) -> int:
        cutoff = iso(utcnow() - timedelta(days=days))
        with self.store.tx() as c:
            return c.execute("DELETE FROM evidence WHERE created_at<?", (cutoff,)).rowcount


__all__ = ["EvidenceStore", "measure", "judge", "contains_secret", "parse_ts"]
