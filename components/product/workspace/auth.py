"""PostgreSQL-backed workspace accounts. Only the HTTPS browser holds session secrets."""

import hashlib
import json
import os
import re
import secrets
from contextlib import contextmanager
from threading import BoundedSemaphore
from typing import Annotated
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from argon2.low_level import Type
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from .db import connect

router = APIRouter(prefix="/api/auth")
COOKIE = "__Host-kestrel-workspace"
SESSION_SECONDS = 12 * 60 * 60
MAX_SESSIONS = 8
MAX_USERS = 100
_HASH = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=1, type=Type.ID)
_SLOTS = BoundedSemaphore(2)
_USERNAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{2,31}")
_SECRET = re.compile(r"[A-Za-z0-9_-]{43}")


def init_auth(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ws_users (
            id TEXT PRIMARY KEY,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            recovery_hash TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ws_sessions (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES ws_users(id) ON DELETE CASCADE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            expires_at TIMESTAMPTZ NOT NULL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS ws_sessions_owner ON ws_sessions(user_id, created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS ws_sessions_expiry ON ws_sessions(expires_at)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ws_auth_limits (
            bucket TEXT PRIMARY KEY,
            attempts INT NOT NULL,
            expires_at TIMESTAMPTZ NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ws_google_links (
            subject_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL UNIQUE REFERENCES ws_users(id) ON DELETE CASCADE,
            google_only BOOLEAN NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ws_google_challenges (
            binding_hash TEXT PRIMARY KEY,
            nonce TEXT NOT NULL,
            client_id TEXT NOT NULL,
            action TEXT NOT NULL CHECK (action IN ('login','link','delete')),
            session_hash TEXT REFERENCES ws_sessions(token_hash) ON DELETE CASCADE,
            expires_at TIMESTAMPTZ NOT NULL
        )
    """)


def _digest(purpose, value):
    # Session and recovery tokens have 256 random bits. Human passwords always use Argon2id.
    return hashlib.sha256(f"{purpose}:{value}".encode()).hexdigest()


def _limit(action, username, source=None):
    # Commit before verifying a credential so an unsuccessful request still counts.
    # Never treat a caller-supplied forwarding header as an authenticated IP address.
    buckets = [
        ("all", 120, 60),
        (action, 24 if action == "signup" else 90, 60),
        (_digest(action, username), 8, 300),
    ]
    if source:
        buckets.append((_digest("registration-source", source), 6, 900))
    with connect() as conn:
        conn.execute("DELETE FROM ws_auth_limits WHERE expires_at <= now()")
        for key, maximum, seconds in buckets:
            row = conn.execute(
                """
                INSERT INTO ws_auth_limits(bucket, attempts, expires_at)
                VALUES (%s, 1, now() + make_interval(secs => %s))
                ON CONFLICT (bucket) DO UPDATE SET attempts = ws_auth_limits.attempts + 1
                RETURNING attempts
                """,
                (key, seconds),
            ).fetchone()
            if row["attempts"] > maximum:
                break
        else:
            return
    raise HTTPException(429, "Too many attempts. Please wait a few minutes before trying again.")


@contextmanager
def _credential_work(action, username, source=None):
    _limit(action, username, source)
    # Sync handlers run in FastAPI's worker pool. Never queue unbounded Argon2 allocations.
    if not _SLOTS.acquire(blocking=False):
        raise HTTPException(503, "Sign-in is busy. Please try again shortly.")
    try:
        with connect() as conn:
            yield conn
    finally:
        _SLOTS.release()


def _body(*fields):
    def unique(pairs):
        parsed = dict(pairs)
        if len(parsed) != len(pairs):
            raise ValueError("Duplicate JSON key")
        return parsed

    async def parse(request: Request):
        if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
            raise HTTPException(415, "Send a JSON object.")
        try:
            data = json.loads(await request.body(), object_pairs_hook=unique)
        except (ValueError, RecursionError):
            raise HTTPException(400, "Invalid JSON.") from None
        # FastAPI's default validation response may include the original input.
        if (
            not isinstance(data, dict)
            or set(data) != set(fields)
            or not all(isinstance(value, str) for value in data.values())
        ):
            raise HTTPException(400, "Check the supplied fields.")
        for field, value in data.items():
            if field == "username":
                if not _USERNAME.fullmatch(value):
                    raise HTTPException(
                        400, "Use 3–32 letters, digits, dots, _ or -. Start with a letter or digit."
                    )
                data[field] = value.lower()
            elif field.endswith("password"):
                if not 15 <= len(value) <= 128 or re.search(r"[\ud800-\udfff]", value):
                    raise HTTPException(400, "Use a password with 15–128 characters.")
        return data

    return Depends(parse)


Credentials = Annotated[dict, _body("username", "password")]
Change = Annotated[dict, _body("current_password", "new_password")]
Recovery = Annotated[dict, _body("username", "recovery_code", "new_password")]
Deletion = Annotated[dict, _body("password")]


def _token(request):
    token = request.cookies.get(COOKIE, "")
    return token if _SECRET.fullmatch(token) else None


def _session(request):
    token = _token(request)
    if not token:
        return None
    with connect() as conn:
        user = conn.execute(
            """
            SELECT u.id, u.username, g.google_only FROM ws_sessions s JOIN ws_users u ON s.user_id = u.id
            LEFT JOIN ws_google_links g ON g.user_id = u.id
            WHERE s.token_hash = %s AND s.expires_at > now()
            """,
            (_digest("session", token),),
        ).fetchone()
    return {**user, "csrf": _digest("csrf", token)} if user else None


def require_user(request: Request):
    user = _session(request)
    if not user:
        raise HTTPException(401, "Sign in to continue.")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        supplied = request.headers.getlist("X-Kestrel-CSRF")
        if len(supplied) != 1 or not secrets.compare_digest(supplied[0].encode(), user["csrf"].encode()):
            raise HTTPException(403, "Session check failed. Refresh the page and try again.")
    return user


User = Annotated[dict, Depends(require_user)]


def _public_session(user, csrf):
    result = {"authenticated": True, "username": user["username"], "csrf": csrf}
    if user.get("google_only") is not None:
        result.update(google_linked=True, google_only=user["google_only"])
    return result


def _issue(conn, request, response, user, recovery_code=None):
    # Caller holds this account's row lock until the new session commits.
    old = _token(request)
    conn.execute("DELETE FROM ws_sessions WHERE expires_at <= now()")
    if old:
        conn.execute("DELETE FROM ws_sessions WHERE token_hash = %s", (_digest("session", old),))
    conn.execute(
        """
        DELETE FROM ws_sessions WHERE token_hash IN (
            SELECT token_hash FROM ws_sessions WHERE user_id = %s
            ORDER BY created_at DESC, token_hash OFFSET %s
        )
        """,
        (user["id"], MAX_SESSIONS - 1),
    )
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO ws_sessions (token_hash, user_id, expires_at) "
        "VALUES (%s, %s, now() + make_interval(secs => %s))",
        (_digest("session", token), user["id"], SESSION_SECONDS),
    )
    response.set_cookie(
        COOKIE, token, max_age=SESSION_SECONDS, path="/", secure=True, httponly=True, samesite="strict"
    )
    link = conn.execute("SELECT google_only FROM ws_google_links WHERE user_id=%s", (user["id"],)).fetchone()
    result = _public_session({"username": user["username"], **(link or {})}, _digest("csrf", token))
    if recovery_code:
        result["recovery_code"] = recovery_code
    return result


def _verify(conn, username, password):
    user = conn.execute(
        "SELECT id, username, password_hash FROM ws_users WHERE username = %s FOR UPDATE", (username,)
    ).fetchone()
    if not user or not user["password_hash"]:
        _HASH.hash(password)  # Unknown usernames should incur the same expensive password operation.
    else:
        try:
            if _HASH.verify(user["password_hash"], password):
                return user
        except VerifyMismatchError:
            pass
    raise HTTPException(401, "Invalid username or password.")


@router.post("/signup")
def signup(request: Request, response: Response, body: Credentials):
    code = secrets.token_urlsafe(32)
    source = request.headers.get("x-vercel-forwarded-for") if os.getenv("VERCEL") == "1" else None
    with _credential_work("signup", body["username"], source) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(594763202)")
        if conn.execute("SELECT count(*) AS n FROM ws_users").fetchone()["n"] >= MAX_USERS:
            raise HTTPException(503, "Registration is at capacity. Existing accounts can still sign in.")
        user = conn.execute(
            """
            INSERT INTO ws_users (id, username, password_hash, recovery_hash) VALUES (%s,%s,%s,%s)
            ON CONFLICT (username) DO NOTHING RETURNING id, username
            """,
            (uuid4().hex, body["username"], _HASH.hash(body["password"]), _digest("recovery", code)),
        ).fetchone()
        if not user:
            raise HTTPException(409, "This username is unavailable.")
        return _issue(conn, request, response, user, code)


@router.post("/login")
def login(request: Request, response: Response, body: Credentials):
    with _credential_work("login", body["username"]) as conn:
        user = _verify(conn, body["username"], body["password"])
        if _HASH.check_needs_rehash(user["password_hash"]):
            conn.execute(
                "UPDATE ws_users SET password_hash = %s WHERE id = %s",
                (_HASH.hash(body["password"]), user["id"]),
            )
        return _issue(conn, request, response, user)


@router.get("/session")
def session(request: Request):
    user = _session(request)
    if not user:
        return {"authenticated": False}
    return _public_session(user, user["csrf"])


def _signed_out(response):
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return {"authenticated": False}


@router.post("/logout")
def logout(request: Request, response: Response, user: User):
    with connect() as conn:
        conn.execute(
            "DELETE FROM ws_sessions WHERE user_id = %s AND token_hash = %s",
            (user["id"], _digest("session", _token(request))),
        )
    return _signed_out(response)


def _reauthenticate(conn, request, user, password):
    # Recheck under lock in case another request revoked this session after require_user.
    current = _verify(conn, user["username"], password)
    valid = conn.execute(
        "SELECT 1 FROM ws_sessions WHERE user_id = %s AND token_hash = %s "
        "AND expires_at > clock_timestamp() FOR UPDATE",
        (user["id"], _digest("session", _token(request))),
    ).fetchone()
    if not valid or user["id"] != current["id"]:
        raise HTTPException(401, "Sign in to continue.")


@router.post("/delete")
def delete_account(request: Request, response: Response, user: User, body: Deletion):
    with _credential_work("delete", user["username"]) as conn:
        _reauthenticate(conn, request, user, body["password"])
        conn.execute("DELETE FROM ws_users WHERE id = %s", (user["id"],))
    return _signed_out(response)


@router.post("/password")
def change_password(request: Request, response: Response, user: User, body: Change):
    with _credential_work("password", user["username"]) as conn:
        _reauthenticate(conn, request, user, body["current_password"])
        conn.execute(
            "UPDATE ws_users SET password_hash = %s WHERE id = %s",
            (_HASH.hash(body["new_password"]), user["id"]),
        )
        conn.execute("DELETE FROM ws_sessions WHERE user_id = %s", (user["id"],))
        return _issue(conn, request, response, user)


@router.post("/recover")
def recover(request: Request, response: Response, body: Recovery):
    code = secrets.token_urlsafe(32)
    with _credential_work("recover", body["username"]) as conn:
        if not _SECRET.fullmatch(body["recovery_code"]):
            raise HTTPException(401, "Invalid username or recovery code.")
        # Conditional UPDATE consumes the old code and rotates it atomically, even on concurrent requests.
        user = conn.execute(
            """
            UPDATE ws_users SET password_hash = %s, recovery_hash = %s
            WHERE username = %s AND recovery_hash = %s RETURNING id, username
            """,
            (
                _HASH.hash(body["new_password"]),
                _digest("recovery", code),
                body["username"],
                _digest("recovery", body["recovery_code"]),
            ),
        ).fetchone()
        if not user:
            raise HTTPException(401, "Invalid username or recovery code.")
        conn.execute("DELETE FROM ws_sessions WHERE user_id = %s", (user["id"],))
        return _issue(conn, request, response, user, code)
