"""Product-only enrollment. No bearer credentials, Google profile or sessions on disk."""

import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from server.schemas import Strict

Subject = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,255}$")]
Label = Annotated[str, Field(pattern=r"^[A-Za-z0-9._:-]{1,128}$")]


class Grant(Strict):
    subject: Subject
    role: Literal["viewer", "exporter", "revoked"]
    generation: Annotated[int, Field(ge=0, le=2147483647)]


class Revision(Strict):
    workspace: Label
    revision: Label
    endpoints: Annotated[list[Label], Field(max_length=32)]
    source: Literal["synthetic_manifest"]


class History(Strict):
    run_id: Label
    workspace: Label
    revision: Label
    status: Label
    retest: bool


class Workspace(Strict):
    identity_ref: Label
    targets: Annotated[list[Label], Field(max_length=64)]
    revisions: Annotated[list[Revision], Field(max_length=100)]
    runs: Annotated[list[History], Field(max_length=100)]
    services: dict[str, Literal["blocked", "unavailable", "unexpected"]]


def identity_ref(subject):
    return "google-" + hashlib.sha256(subject.encode()).hexdigest()


class Accounts:
    def __init__(self, path: Path, admin: str, subjects: dict):
        self.path = path
        self.admin = admin
        self.subjects = frozenset(subjects)
        if admin not in self.subjects:
            raise ValueError("Initial administrator must have a dedicated mapping")
        with self.transaction() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                db.execute("""CREATE TABLE users(subject TEXT PRIMARY KEY, role TEXT NOT NULL
                    CHECK(role IN ('administrator','viewer','exporter','revoked')),
                    generation INTEGER NOT NULL CHECK(generation>0))""")
                db.execute("""CREATE TABLE changes(id INTEGER PRIMARY KEY, at TEXT DEFAULT CURRENT_TIMESTAMP,
                    actor TEXT NOT NULL, subject TEXT NOT NULL, role TEXT NOT NULL,
                    generation INTEGER NOT NULL)""")
                db.execute("""CREATE TABLE reports(owner TEXT NOT NULL, run TEXT NOT NULL,
                    digest TEXT NOT NULL, payload TEXT NOT NULL, at TEXT DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY(owner,run,digest))""")
                db.execute("INSERT INTO users VALUES(?, 'administrator',1)", (admin,))
                db.execute(
                    "INSERT INTO changes(actor,subject,role,generation) "
                    "VALUES('bootstrap',?,'administrator',1)",
                    (admin,),
                )
                db.execute("PRAGMA user_version=1")
            elif version != 1:
                raise ValueError("Unrecognized account schema")
            current = db.execute("SELECT subject FROM users WHERE role='administrator'").fetchall()
            if [r[0] for r in current] != [admin]:
                raise ValueError("Administrator mismatch. Review recovery offline.")

    @contextmanager
    def transaction(self, write=True):
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    def active(self, subject):
        if subject not in self.subjects:
            return None
        with self.transaction(False) as db:
            row = db.execute("SELECT * FROM users WHERE subject=? AND role!='revoked'", (subject,)).fetchone()
            return dict(row) if row else None

    def admin_view(self, actor):
        with self.transaction(False) as db:
            self._admin(db, actor)
            users = {r["subject"]: dict(r) for r in db.execute("SELECT * FROM users")}
            return {
                "users": [
                    users.get(sub, {"subject": sub, "role": "pending", "generation": 0})
                    for sub in sorted(self.subjects)
                ],
                "changes": [dict(r) for r in db.execute("SELECT * FROM changes ORDER BY id DESC LIMIT 50")],
            }

    @staticmethod
    def _admin(db, actor):
        row = db.execute("SELECT role FROM users WHERE subject=?", (actor,)).fetchone()
        if not row or row[0] != "administrator":
            raise PermissionError

    def change(self, actor, grant):
        with self.transaction() as db:
            self._admin(db, actor)
            if grant.subject == actor or grant.subject not in self.subjects:
                raise PermissionError
            prev = db.execute("SELECT generation FROM users WHERE subject=?", (grant.subject,)).fetchone()
            if (prev[0] if prev else 0) != grant.generation:
                raise ValueError("Stale edit")
            args = (grant.subject, grant.role, grant.generation + 1)
            db.execute(
                """INSERT INTO users VALUES(?,?,?) ON CONFLICT(subject)
                        DO UPDATE SET role=excluded.role,generation=excluded.generation""",
                args,
            )
            db.execute("INSERT INTO changes(actor,subject,role,generation) VALUES(?,?,?,?)", (actor, *args))

    def archive(self, subject, run, report):
        data = json.dumps(report, sort_keys=True, allow_nan=False)
        digest = hashlib.sha256(data.encode()).hexdigest()
        with self.transaction() as db:
            db.execute(
                "INSERT OR IGNORE INTO reports(owner,run,digest,payload) VALUES(?,?,?,?)",
                (subject, run, digest, data),
            )
            db.execute(
                """DELETE FROM reports WHERE owner=? AND run=? AND rowid NOT IN
                (SELECT rowid FROM reports WHERE owner=? AND run=? ORDER BY rowid DESC LIMIT 10)""",
                (subject, run, subject, run),
            )

    def recent(self, subject, run):
        with self.transaction(False) as db:
            row = db.execute(
                "SELECT digest,payload FROM reports WHERE owner=? AND run=? ORDER BY rowid DESC LIMIT 1",
                (subject, run),
            ).fetchone()
            if row and hashlib.sha256(row["payload"].encode()).hexdigest() == row["digest"]:
                return row["payload"]
            return None
