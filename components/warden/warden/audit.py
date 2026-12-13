"""Hash-chained audit ledger with independently stored, keyed checkpoints.

Integrity (chain + anchors recomputed on demand) and completeness (reconciliation against an
independent observer count) are reported separately. A valid chain alone proves neither
completeness nor immutability against a privileged rewrite; the anchor directory is meant to
live on separately protected storage.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import uuid
from pathlib import Path
from typing import Any

from .contracts import canonical_json, iso, utcnow
from .storage import Storage

GENESIS = "0" * 64
ANCHOR_LAG_ALLOWED = 1  # one record may be unanchored after a crash between commit and anchor

FORWARD_ATTEMPT = "forward_attempt"
FORWARD_RESULT = "forward_result"


class AuditUnavailable(RuntimeError):
    """Audit could not be written; callers must fail closed."""


def _record_hash(rec: dict[str, Any]) -> str:
    body = {k: rec[k] for k in sorted(rec) if k != "hash"}
    return hashlib.sha256(canonical_json(body)).hexdigest()


class Anchor:
    def __init__(self, directory: str | Path | None, key: str | None):
        self.dir = Path(directory) if directory else None
        self.key = key.encode() if key else None
        self.file = self.dir / "anchor.log" if self.dir else None
        self._lock = threading.Lock()

    @property
    def configured(self) -> bool:
        return self.file is not None and self.key is not None

    def mac(self, seq: int, digest: str) -> str:
        if self.key is None:
            raise AuditUnavailable("anchor key not configured")
        return hmac.new(self.key, f"{seq}:{digest}".encode(), hashlib.sha256).hexdigest()

    def write(self, seq: int, digest: str) -> None:
        if self.dir is None or self.file is None or self.key is None:
            raise AuditUnavailable("anchor not configured")
        line = json.dumps({"seq": seq, "hash": digest, "mac": self.mac(seq, digest)})
        with self._lock:
            self.dir.mkdir(parents=True, exist_ok=True)
            with open(self.file, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
                fh.flush()
                os.fsync(fh.fileno())

    def read(self) -> tuple[list[dict[str, Any]], bool]:
        """Returns (entries, all_macs_valid)."""
        if self.file is None or self.key is None:
            return [], False
        if not self.file.exists():
            return [], True
        entries: list[dict[str, Any]] = []
        ok = True
        for raw in self.file.read_text(encoding="utf-8").splitlines():
            if not raw.strip():
                continue
            try:
                e = json.loads(raw)
                if not hmac.compare_digest(self.mac(int(e["seq"]), str(e["hash"])), e["mac"]):
                    ok = False
                entries.append(e)
            except (ValueError, KeyError, TypeError):
                ok = False
        return entries, ok


class Audit:
    def __init__(self, store: Storage, anchor: Anchor):
        self.store = store
        self.anchor = anchor

    # ------------------------------------------------------------------ write
    def append(
        self,
        run_id: str,
        plan_id: str | None,
        destination_ref: str,
        decision: str,
        reason_code: str,
        response_status: int | None = None,
    ) -> dict[str, Any]:
        if not self.anchor.configured:
            raise AuditUnavailable("anchor not configured")
        try:
            with self.store.tx() as c:
                last = c.execute("SELECT seq, hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
                seq = (last["seq"] + 1) if last else 1
                rec = {
                    "audit_ref": f"aud-{uuid.uuid4().hex}",
                    "run_id": run_id,
                    "plan_id": plan_id,
                    "sequence": seq,
                    "occurred_at": iso(utcnow()),
                    "destination_ref": destination_ref,
                    "decision": decision,
                    "reason_code": reason_code,
                    "response_status": response_status,
                    "previous_hash": last["hash"] if last else GENESIS,
                }
                rec["hash"] = _record_hash(rec)
                c.execute(
                    "INSERT INTO audit(seq,audit_ref,run_id,plan_id,occurred_at,destination_ref,"
                    "decision,reason_code,response_status,previous_hash,hash) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        seq,
                        rec["audit_ref"],
                        run_id,
                        plan_id,
                        rec["occurred_at"],
                        destination_ref,
                        decision,
                        reason_code,
                        response_status,
                        rec["previous_hash"],
                        rec["hash"],
                    ),
                )
        except Exception as exc:  # noqa: BLE001 - any storage failure must fail closed
            raise AuditUnavailable("audit store write failed") from exc
        try:
            self.anchor.write(rec["sequence"], rec["hash"])
        except Exception as exc:  # noqa: BLE001
            self.store.set_meta("fail_closed", "audit_anchor_write_failed")
            raise AuditUnavailable("audit anchor write failed") from exc
        return rec

    # ------------------------------------------------------------------- read
    def records(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.store.query("SELECT * FROM audit WHERE run_id=? ORDER BY seq", (run_id,))
        return [_row_to_record(r) for r in rows]

    def heal_anchor_tail(self) -> None:
        """After a crash between DB commit and anchor write, re-anchor a lag of at most one."""
        entries, ok = self.anchor.read()
        if not ok:
            return
        last_anchored = max((int(e["seq"]) for e in entries), default=0)
        rows = self.store.query(
            "SELECT seq, hash FROM audit WHERE seq>? ORDER BY seq", (last_anchored,)
        )
        if 0 < len(rows) <= ANCHOR_LAG_ALLOWED:
            for r in rows:
                self.anchor.write(r["seq"], r["hash"])

    def verify_integrity(self) -> tuple[str, int, str]:
        """Returns (integrity, record_count, detail). Integrity in valid/invalid/unknown.

        `detail` is for logs/evidence only and never contains record content.
        """
        rows = self.store.query("SELECT * FROM audit ORDER BY seq")
        count = len(rows)
        prev = GENESIS
        expected_seq = 1
        for r in rows:
            rec = _row_to_record(r)
            if rec["sequence"] != expected_seq:
                return "invalid", count, f"sequence gap or reorder at {rec['sequence']}"
            if rec["previous_hash"] != prev:
                return "invalid", count, f"broken chain link at {rec['sequence']}"
            if _record_hash(rec) != rec["hash"]:
                return "invalid", count, f"hash mismatch at {rec['sequence']}"
            prev = rec["hash"]
            expected_seq += 1
        if not self.anchor.configured:
            return "unknown", count, "anchor not configured"
        entries, macs_ok = self.anchor.read()
        if not macs_ok:
            return "invalid", count, "anchor checkpoint authentication failed"
        by_seq = {int(r["seq"]): r["hash"] for r in rows}
        for e in entries:
            s = int(e["seq"])
            if s not in by_seq:
                return "invalid", count, f"audit truncated: anchored seq {s} missing"
            if by_seq[s] != e["hash"]:
                return "invalid", count, f"audit rewritten at anchored seq {s}"
        if count == 0 and not entries:
            return "valid", 0, "empty ledger"
        if not entries:
            return "unknown", count, "records exist but no anchor checkpoints"
        last_anchored = max(int(e["seq"]) for e in entries)
        if count - last_anchored > ANCHOR_LAG_ALLOWED:
            return "invalid", count, "unanchored tail exceeds allowed lag"
        return "valid", count, "chain and anchors consistent"

    def completeness(self, run_id: str, observer_count: int | None) -> str:
        """`verified` only when an independent observer count reconciles with audit; else `unknown`."""
        if observer_count is None:
            return "unknown"
        rows = self.store.query(
            "SELECT decision, response_status FROM audit WHERE run_id=?", (run_id,)
        )
        attempts = sum(1 for r in rows if r["decision"] == FORWARD_ATTEMPT)
        results = [r for r in rows if r["decision"] == FORWARD_RESULT]
        if len(results) < attempts:
            return "unknown"  # an attempt has no recorded outcome (crash/cancel): cannot claim
        reached = sum(1 for r in results if r["response_status"] is not None)
        return "verified" if reached <= observer_count <= attempts else "unknown"


def _row_to_record(r: Any) -> dict[str, Any]:
    return {
        "audit_ref": r["audit_ref"],
        "run_id": r["run_id"],
        "plan_id": r["plan_id"],
        "sequence": r["seq"],
        "occurred_at": r["occurred_at"],
        "destination_ref": r["destination_ref"],
        "decision": r["decision"],
        "reason_code": r["reason_code"],
        "response_status": r["response_status"],
        "previous_hash": r["previous_hash"],
        "hash": r["hash"],
    }
