"""Read-only staging projections. The catalog is never a TargetProfile or scope grant."""

import asyncio
import json
import re
import sqlite3
from contextlib import closing
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from controller.peers import PeerError

Label = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,96}$")]


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    workspace: Label
    revision: Label
    endpoints: Annotated[list[Label], Field(max_length=32)]


def initialize(path, identities, records):
    if not isinstance(identities, dict) or not 1 <= len(identities) <= 256:
        raise ValueError("Invalid staging identity count")
    seen = set()
    for token, p in identities.items():
        if (
            not re.fullmatch("[A-Za-z0-9_-]{43,128}", token)
            or not isinstance(p, dict)
            or set(p) != {"identity_ref", "roles", "targets"}
            or p["roles"] != ["viewer"]
            or not isinstance(p["identity_ref"], str)
            or not re.fullmatch("google-[0-9a-f]{64}", p["identity_ref"])
            or p["identity_ref"] in seen
        ):
            raise ValueError("Expected a unique viewer credential per identity")
        TypeAdapter(Annotated[list[Label], Field(max_length=64)]).validate_python(
            p["targets"], strict=True
        )
        seen.add(p["identity_ref"])
    entries = TypeAdapter(
        Annotated[list[Revision], Field(max_length=100)]
    ).validate_python(records, strict=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS staging_revisions_v1(
            workspace TEXT NOT NULL, revision TEXT NOT NULL, endpoints TEXT NOT NULL,
            PRIMARY KEY(workspace,revision))""")
        for entry in entries:
            key = (entry.workspace, entry.revision)
            data = json.dumps(entry.endpoints)
            db.execute(
                "INSERT OR IGNORE INTO staging_revisions_v1 VALUES (?,?,?)",
                (*key, data),
            )
            if db.execute(
                "SELECT endpoints FROM staging_revisions_v1 WHERE workspace=? AND revision=?",
                key,
            ).fetchone() != (data,):
                raise ValueError("Existing synthetic revision cannot be changed")


async def workspace_data(path, principal, peers):
    async def status(name):
        try:
            value = await asyncio.wait_for(peers.call(name, "GET", "/v1/health"), 2)
            if (
                value.get("mode") == "integrated"
                and value.get("contract_version") == "1.0"
                and value.get("readiness", value.get("ready")) is False
            ):
                return "blocked"
            return "unexpected"
        except (PeerError, TimeoutError):
            return "unavailable"

    services = ("discovery", "verification", "warden")
    states = await asyncio.gather(*(status(name) for name in services))
    scopes = principal["targets"]
    revisions, runs = [], []
    if scopes:
        params = ",".join("?" for _ in scopes)
        with closing(sqlite3.connect(path)) as db:
            db.execute("BEGIN")
            revisions = [
                {
                    "workspace": w,
                    "revision": r,
                    "endpoints": json.loads(e),
                    "source": "synthetic_manifest",
                }
                for w, r, e in db.execute(
                    f"SELECT workspace, revision, endpoints FROM staging_revisions_v1 WHERE workspace IN ({params}) ORDER BY rowid DESC LIMIT 100",
                    scopes,
                )
            ]
            runs = [
                {
                    "run_id": i,
                    "workspace": w,
                    "revision": r,
                    "status": s,
                    "retest": bool(t),
                }
                for i, w, r, s, t in db.execute(
                    f"""SELECT run_id,target_ref,revision,status,finding_json IS NOT NULL AND finding_json!='null'
                      FROM controller_runs WHERE target_ref IN ({params}) ORDER BY rowid DESC LIMIT 100""",
                    scopes,
                )
            ]
    return {
        "identity_ref": principal["identity_ref"],
        "targets": scopes,
        "revisions": revisions,
        "runs": runs,
        "services": dict(zip(services, states, strict=True)),
    }
