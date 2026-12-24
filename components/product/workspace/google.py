"""One-time Google Identity Services challenges shared by all workspace workers."""

import os
import re
import secrets
import threading
from functools import partial
from typing import Literal
from uuid import uuid4

import requests
from cachecontrol import CacheControl
from fastapi import APIRouter, HTTPException, Request, Response
from google.auth import exceptions
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from pydantic import BaseModel, ConfigDict, Field

from workspace import auth
from workspace.db import connect

router = APIRouter(prefix="/api/auth/google")
BINDING = "__Host-kestrel-google"
LIFETIME = 300
_local = threading.local()


def _configured():
    client = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    if re.fullmatch(r"[0-9]{5,24}-[a-z0-9_-]{12,128}\.apps\.googleusercontent\.com", client):
        return client
    return None


def _client():
    value = _configured()
    if not value:
        raise HTTPException(503, "Google sign-in is unavailable.")
    return value


def verify_credential(credential: str, client_id: str, nonce: str) -> str:
    # Only the Google public certificate request leaves this process.
    if not hasattr(_local, "transport"):
        session = requests.Session()
        session.trust_env = False
        _local.transport = partial(
            GoogleRequest(session=CacheControl(session)), timeout=6, allow_redirects=False
        )
    claims = id_token.verify_oauth2_token(credential, _local.transport, audience=client_id)
    subject = claims.get("sub")
    if (
        not isinstance(subject, str)
        or not subject.isascii()
        or not 1 <= len(subject) <= 255
        or claims.get("email_verified") is not True
        or claims.get("aud") != client_id
        or claims.get("azp", client_id) != client_id
        or not isinstance(claims.get("nonce"), str)
        or not secrets.compare_digest(claims["nonce"].encode(), nonce.encode())
    ):
        raise ValueError("Google identity rejected")
    return subject


class Challenge(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["login", "link", "delete"]
    password: str | None = Field(default=None, min_length=15, max_length=128)


class Proof(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    credential: str = Field(min_length=1, max_length=16000)


@router.get("/config")
def configuration():
    return {"enabled": bool(_configured())}


def _source(request):
    if os.getenv("VERCEL") == "1":
        return request.headers.get("x-vercel-forwarded-for")
    return None


@router.post("/challenge")
def challenge(body: Challenge, request: Request, response: Response):
    client_id = _client()
    action = body.action
    session_hash = None
    if action == "login":
        if auth._session(request):
            raise HTTPException(409, "Sign out before signing into another account.")
    else:
        user = auth.require_user(request)
        session_hash = auth._digest("session", auth._token(request))
        if action == "link":
            if user["google_only"] is not None:
                raise HTTPException(409, "This account already has a Google identity.")
            if not body.password:
                raise HTTPException(401, "Enter your current password.")
            with auth._credential_work("link", user["username"]) as conn:
                auth._reauthenticate(conn, request, user, body.password)
        elif user["google_only"] is not True:
            raise HTTPException(403, "Use your password to delete this account.")
    auth._limit("google", _source(request) or "local")
    binding = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    with connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(594763203)")
        conn.execute("DELETE FROM ws_google_challenges WHERE expires_at <= now()")
        if conn.execute("SELECT count(*) AS n FROM ws_google_challenges").fetchone()["n"] >= 512:
            raise HTTPException(429, "Google sign-in is busy. Try again in a few minutes.")
        conn.execute(
            """
            INSERT INTO ws_google_challenges(binding_hash, nonce, client_id, action, session_hash, expires_at)
            VALUES (%s,%s,%s,%s,%s,now() + make_interval(secs => %s))
            """,
            (auth._digest("binding", binding), nonce, client_id, action, session_hash, LIFETIME),
        )
    response.set_cookie(BINDING, binding, max_age=LIFETIME, secure=True, httponly=True, samesite="strict")
    return {"nonce": nonce, "client_id": client_id, "action": action}


def _consume(request, client_id):
    binding = request.cookies.get(BINDING, "")
    if not auth._SECRET.fullmatch(binding):
        raise HTTPException(401, "Start Google sign-in again.")
    # Commit consumption before verifying the proof to reject replays across replicas.
    with connect() as conn:
        pending = conn.execute(
            """
            DELETE FROM ws_google_challenges
                WHERE binding_hash=%s AND client_id=%s AND expires_at > now()
                RETURNING nonce, action, session_hash
            """,
            (auth._digest("binding", binding), client_id),
        ).fetchone()
    if not pending:
        raise HTTPException(401, "Google sign-in expired. Start again.")
    if pending["action"] == "login":
        if auth._session(request):
            raise HTTPException(409, "Your session changed. Refresh the workspace.")
        return pending, None
    user = auth.require_user(request)
    if pending["session_hash"] != auth._digest("session", auth._token(request)):
        raise HTTPException(403, "Your session changed. Refresh the workspace.")
    return pending, user


def _login(request, response, subject_hash):
    with connect() as conn:
        user = conn.execute(
            """
            SELECT u.id, u.username FROM ws_users u JOIN ws_google_links g ON g.user_id=u.id
            WHERE g.subject_hash=%s FOR UPDATE OF u, g
            """,
            (subject_hash,),
        ).fetchone()
        if user:
            return auth._issue(conn, request, response, user)
    auth._limit("signup", subject_hash, _source(request))
    with connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(594763202)")
        if conn.execute("SELECT count(*) AS n FROM ws_users").fetchone()["n"] >= auth.MAX_USERS:
            raise HTTPException(503, "Registration is at capacity. Existing accounts can still sign in.")
        # Empty hashes are disabled credentials. Google-only accounts have no local fallback.
        user = conn.execute(
            """
            INSERT INTO ws_users(id, username, password_hash, recovery_hash) VALUES (%s,%s,'','')
            RETURNING id, username
            """,
            (uuid4().hex, "kestrel-" + secrets.token_hex(6)),
        ).fetchone()
        _attach(conn, user, subject_hash, google_only=True)
        return auth._issue(conn, request, response, user)


def _attach(conn, user, subject_hash, *, google_only):
    attached = conn.execute(
        "INSERT INTO ws_google_links(subject_hash,user_id,google_only) VALUES (%s,%s,%s) "
        "ON CONFLICT DO NOTHING RETURNING user_id",
        (subject_hash, user["id"], google_only),
    ).fetchone()
    if not attached:
        raise HTTPException(409, "This identity is already connected. Sign in to its existing workspace.")


@router.post("")
def finish(body: Proof, request: Request, response: Response):
    client_id = _client()
    pending, user = _consume(request, client_id)
    try:
        subject = verify_credential(body.credential, client_id, pending["nonce"])
    except (requests.RequestException, exceptions.TransportError):
        raise HTTPException(503, "Google verification is unavailable. Please retry shortly.") from None
    except (exceptions.GoogleAuthError, ValueError, TypeError, KeyError):
        raise HTTPException(401, "Google verification failed. Please start again.") from None
    subject_hash = auth._digest("google-sub", subject)
    response.delete_cookie(BINDING, secure=True, httponly=True, samesite="strict")
    if pending["action"] == "login":
        return _login(request, response, subject_hash)
    with connect() as conn:
        account = conn.execute(
            """
            SELECT u.id FROM ws_users u JOIN ws_sessions s ON s.user_id=u.id
            WHERE u.id=%s AND s.token_hash=%s AND s.expires_at>clock_timestamp() FOR UPDATE OF u,s
            """,
            (user["id"], pending["session_hash"]),
        ).fetchone()
        if not account:
            raise HTTPException(401, "Sign in again.")
        if pending["action"] == "link":
            _attach(conn, user, subject_hash, google_only=False)
            return auth._issue(conn, request, response, user)
        match = conn.execute(
            "SELECT 1 FROM ws_google_links WHERE user_id=%s AND subject_hash=%s AND google_only FOR UPDATE",
            (user["id"], subject_hash),
        ).fetchone()
        if not match:
            raise HTTPException(403, "Use the Google account connected to this workspace.")
        conn.execute("DELETE FROM ws_users WHERE id=%s", (user["id"],))
    return auth._signed_out(response)


@router.post("/unlink")
def unlink(request: Request, response: Response, user: auth.User, body: auth.Deletion):
    with auth._credential_work("unlink", user["username"]) as conn:
        auth._reauthenticate(conn, request, user, body["password"])
        removed = conn.execute(
            "DELETE FROM ws_google_links WHERE user_id=%s AND NOT google_only RETURNING user_id",
            (user["id"],),
        ).fetchone()
        if not removed:
            raise HTTPException(409, "There is no removable Google sign-in.")
        conn.execute("DELETE FROM ws_sessions WHERE user_id=%s", (user["id"],))
        return auth._issue(conn, request, response, user)
