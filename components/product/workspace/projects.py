"""Account-owned projects, inventory, remediation tracking and report snapshots."""

import json
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, field_validator

from server.reports import Sanitizer
from workspace.auth import require_user
from workspace.db import connect
from workspace.report_io import export_markdown, parse_report

router = APIRouter(prefix="/api/projects")
User = Annotated[dict, Depends(require_user)]
MAX_PROJECTS = 24
MAX_BYTES = 750_000
ACCOUNT_BYTES = 2_500_000


def init_projects(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ws_projects (
            id UUID PRIMARY KEY, owner TEXT NOT NULL REFERENCES ws_users(id) ON DELETE CASCADE,
            version INTEGER NOT NULL DEFAULT 1, updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            data JSONB NOT NULL)
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS ws_projects_owner ON ws_projects(owner, updated_at)")


def timestamp():
    return datetime.now(UTC).isoformat(timespec="seconds")


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    @field_validator("*", mode="before")
    @classmethod
    def validate_text(cls, value):
        if isinstance(value, str):
            if "\x00" in value or len(value) > 2048:
                raise ValueError("Invalid field")
            return Sanitizer().text(value)
        return value


class Project(Model):
    name: str = Field(min_length=1, max_length=96)
    description: str = Field(max_length=800, default="")
    revision: str = Field(min_length=1, max_length=256)


class Change(Model):
    version: int = Field(ge=1)


class Edit(Project, Change):
    pass


class Route(Change):
    method: Literal["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS", "TRACE"]
    path: str = Field(min_length=1, max_length=512, pattern=r"^/(?:[^/\s?#\\][^\s?#\\]*)?$")
    classification: Literal["active", "zombie", "shadow", "unknown"]


class Finding(Change):
    title: str = Field(min_length=1, max_length=512)
    severity: Literal["critical", "high", "medium", "low", "unknown"]
    detail: str = Field(max_length=2000, default="")
    remediation: str = Field(max_length=2000, default="")


class Review(Change):
    status: Literal["open", "in_review", "resolved", "reopened"]
    note: str = Field(min_length=1, max_length=800)


class ImportFile(Change):
    document: dict


class Delete(Change):
    confirm: str = Field(min_length=1, max_length=96)


def history(data, action, detail):
    data["history"].insert(0, {"action": action, "detail": detail, "created_at": timestamp()})
    del data["history"][250:]


def view(row):
    return {
        **row["data"],
        "id": str(row["id"]),
        "version": row["version"],
        "updated_at": row["updated_at"].isoformat(),
    }


def read(conn, owner, project_id, version=None):
    query = "SELECT id, data, version, updated_at FROM ws_projects WHERE id=%s AND owner=%s"
    if version is not None:
        # Serialize writes per account, including concurrent edits to different projects.
        conn.execute("SELECT id FROM ws_users WHERE id=%s FOR UPDATE", (owner,))
        query += " FOR UPDATE"
    row = conn.execute(query, (project_id, owner)).fetchone()
    if not row:
        raise HTTPException(404, "Project not found.")
    if version is not None and version != row["version"]:
        raise HTTPException(409, "This project changed in another tab. Reload before saving.")
    return row


def check_capacity(conn, owner):
    used = conn.execute(
        "SELECT sum(octet_length(data::text)) AS n FROM ws_projects WHERE owner=%s", (owner,)
    ).fetchone()["n"]
    if used > ACCOUNT_BYTES:
        raise HTTPException(422, "Account storage is full. Export and remove unused projects to free space.")


def save(conn, row):
    data = row["data"]
    if len(data["endpoints"]) > 200 or len(data["findings"]) > 150:
        raise HTTPException(422, "A project holds up to 200 endpoints and 150 findings.")
    try:
        payload = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(422, "Unsupported content in record.") from exc
    if b"\\u0000" in payload or len(payload) > MAX_BYTES:
        raise HTTPException(422, "Invalid text or project exceeds the 750 KB limit.")
    saved = conn.execute(
        """UPDATE ws_projects SET data=%s,version=version+1,updated_at=now()
           WHERE id=%s RETURNING id, owner, data, version, updated_at""",
        (Jsonb(data), row["id"]),
    ).fetchone()
    check_capacity(conn, saved["owner"])
    return view(saved)


@router.get("")
def projects(user: User):
    with connect() as conn:
        return conn.execute(
            """
            SELECT id, version, updated_at, data->>'name' AS name, data->>'revision' AS revision,
            data->>'description' AS description,
            jsonb_array_length(data->'endpoints') AS endpoints,
            jsonb_array_length(data->'findings') AS findings,
            (SELECT count(*) FROM jsonb_array_elements(data->'findings') AS f
             WHERE f->>'status' <> 'resolved') AS unresolved
            FROM ws_projects WHERE owner=%s ORDER BY updated_at DESC
        """,
            (user["id"],),
        ).fetchall()


@router.post("", status_code=201)
def create(body: Project, user: User):
    with connect() as conn:
        conn.execute("SELECT id FROM ws_users WHERE id=%s FOR UPDATE", (user["id"],))
        count = conn.execute("SELECT count(*) AS n FROM ws_projects WHERE owner=%s", (user["id"],)).fetchone()
        if count["n"] >= MAX_PROJECTS:
            raise HTTPException(409, "Each account can keep up to 24 projects.")
        data = dict(body.model_dump(), endpoints=[], findings=[], history=[])
        history(data, "Project created", body.revision)
        saved = conn.execute(
            "INSERT INTO ws_projects(id,owner,data) VALUES(%s,%s,%s) RETURNING id,data,version,updated_at",
            (uuid.uuid4(), user["id"], Jsonb(data)),
        ).fetchone()
        check_capacity(conn, user["id"])
        return view(saved)


@router.get("/{project_id}")
def get_project(project_id: uuid.UUID, user: User):
    with connect() as conn:
        return view(read(conn, user["id"], project_id))


@router.post("/{project_id}/edit")
def edit(project_id: uuid.UUID, body: Edit, user: User):
    with connect() as conn:
        row = read(conn, user["id"], project_id, body.version)
        data = row["data"]
        history(data, "Project updated", f"{data['revision']} → {body.revision}")
        data.update(body.model_dump(exclude={"version"}))
        return save(conn, row)


@router.post("/{project_id}/delete")
def delete_project(project_id: uuid.UUID, body: Delete, user: User):
    with connect() as conn:
        row = read(conn, user["id"], project_id, body.version)
        if body.confirm != row["data"]["name"]:
            raise HTTPException(422, "Enter the exact project name to delete it.")
        conn.execute("DELETE FROM ws_projects WHERE id=%s AND owner=%s", (project_id, user["id"]))
        return {"deleted": True}


@router.post("/{project_id}/endpoints")
def add_endpoint(project_id: uuid.UUID, body: Route, user: User):
    with connect() as conn:
        row = read(conn, user["id"], project_id, body.version)
        data = row["data"]
        if any(e["method"] == body.method and e["path"] == body.path for e in data["endpoints"]):
            raise HTTPException(409, "This method and path already exist.")
        item = dict(body.model_dump(exclude={"version"}), id=str(uuid.uuid4()), origin="Manual entry")
        data["endpoints"].append(item)
        history(data, "Endpoint recorded", f"{body.method} {body.path}")
        return save(conn, row)


@router.post("/{project_id}/findings")
def add_finding(project_id: uuid.UUID, body: Finding, user: User):
    with connect() as conn:
        row = read(conn, user["id"], project_id, body.version)
        data = row["data"]
        data["findings"].append(
            dict(
                body.model_dump(exclude={"version"}),
                id=str(uuid.uuid4()),
                status="open",
                origin="Manual entry",
            )
        )
        history(data, "Finding recorded", body.title)
        return save(conn, row)


@router.post("/{project_id}/findings/{finding_id}")
def review(project_id: uuid.UUID, finding_id: uuid.UUID, body: Review, user: User):
    with connect() as conn:
        row = read(conn, user["id"], project_id, body.version)
        data = row["data"]
        finding = next((f for f in data["findings"] if f["id"] == str(finding_id)), None)
        if finding is None:
            raise HTTPException(404, "Finding not found.")
        if finding["status"] == "resolved" and body.status != "reopened":
            raise HTTPException(422, "Reopen a resolved finding before editing it.")
        if finding["status"] != "resolved" and body.status == "reopened":
            raise HTTPException(422, "Only resolved findings can be reopened.")
        history(
            data, "Manual review", f"{finding['title']} · {finding['status']} → {body.status} · {body.note}"
        )
        finding["status"] = body.status
        return save(conn, row)


@router.post("/{project_id}/import")
def import_document(project_id: uuid.UUID, body: ImportFile, user: User):
    try:
        parsed = parse_report(body.document)
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError) as exc:
        raise HTTPException(422, "Use a valid Kestrel JSON report or OpenAPI 3 JSON document.") from exc
    with connect() as conn:
        row = read(conn, user["id"], project_id, body.version)
        data = row["data"]
        added = []
        for key, fields in (("endpoints", ("method", "path")), ("findings", ("title", "origin", "detail"))):
            existing = {tuple(item[k] for k in fields) for item in data[key]}
            count = 0
            for item in parsed[key]:
                item.setdefault("origin", parsed["origin"])
                identity = tuple(item[k] for k in fields)
                if identity not in existing:
                    data[key].append(dict(item, id=str(uuid.uuid4())))
                    existing.add(identity)
                    count += 1
            added.append(f"{count} {key}")
        label = f"{parsed['origin']} · {parsed['revision']} · {parsed['run_id']}"
        history(data, "Document imported", label + " · " + ", ".join(added))
        return save(conn, row)


@router.get("/{project_id}/report.{extension}")
def download(project_id: uuid.UUID, extension: Literal["json", "md"], user: User):
    with connect() as conn:
        data = read(conn, user["id"], project_id)["data"]
    snapshot = {
        "report_schema": "kestrel.workspace.report",
        "report_version": "1.0",
        "generated_at": timestamp(),
        **data,
    }
    markdown = extension == "md"
    return Response(
        export_markdown(snapshot) if markdown else json.dumps(snapshot, ensure_ascii=False, indent=2),
        media_type="text/markdown" if markdown else "application/json",
        headers={"Content-Disposition": f'attachment; filename="kestrel-{project_id}.{extension}"'},
    )
