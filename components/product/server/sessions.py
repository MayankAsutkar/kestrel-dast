"""Server-side operator sessions.

The operator's Controller bearer token is held only in this process's memory.
The browser receives an opaque ``HttpOnly; SameSite=Strict`` session cookie
and a per-session CSRF token that it keeps in JavaScript memory (never in
``localStorage``/``sessionStorage``). The Controller remains the authority for
roles and target scope: this product does not decide who may start, halt or
approve anything.
"""

from __future__ import annotations

import hmac
import secrets
import threading
import time
from dataclasses import dataclass, field

TOKEN_MAX_LEN = 4096
MAX_TRACKED_RUNS = 50


class SessionCapacityError(Exception):
    """No session slot is available until an existing session expires or logs out."""


@dataclass
class Session:
    session_id: str
    csrf: str
    token: str
    created: float
    expires: float
    idle_expires: float
    run_ids: list[str] = field(default_factory=list)
    auth_method: str = "scoped_token"
    identity: dict[str, str] = field(default_factory=dict)
    subject: str | None = None
    generation: int = 0

    def remember_run(self, run_id: str) -> None:
        if run_id in self.run_ids:
            self.run_ids.remove(run_id)
        self.run_ids.insert(0, run_id)
        del self.run_ids[MAX_TRACKED_RUNS:]


class SessionStore:
    def __init__(
        self,
        ttl_seconds: int,
        max_sessions: int,
        clock=time.monotonic,
        idle_ttl_seconds: int | None = None,
    ):
        self._ttl = ttl_seconds
        self._idle_ttl = min(idle_ttl_seconds or ttl_seconds, ttl_seconds)
        self._max = max_sessions
        self._clock = clock
        self._sessions: dict[str, Session] = {}
        self._lock = threading.Lock()

    def _purge(self) -> None:
        now = self._clock()
        for key in [k for k, s in self._sessions.items() if min(s.expires, s.idle_expires) <= now]:
            del self._sessions[key]

    @staticmethod
    def validate_token(token: str) -> None:
        if (
            not token
            or len(token) > TOKEN_MAX_LEN
            or not token.isascii()
            or not token.isprintable()
            or any(ch.isspace() for ch in token)
        ):
            raise ValueError("invalid token")

    def create(
        self, token: str, *, auth_method: str = "scoped_token", identity: dict[str, str] | None = None
    ) -> Session:
        self.validate_token(token)

        with self._lock:
            self._purge()
            if len(self._sessions) >= self._max:
                raise SessionCapacityError
            now = self._clock()
            session = Session(
                session_id=secrets.token_urlsafe(32),
                csrf=secrets.token_urlsafe(32),
                token=token,
                created=now,
                expires=now + self._ttl,
                idle_expires=now + self._idle_ttl,
                auth_method=auth_method,
                identity=dict(identity or {}),
            )
            self._sessions[session.session_id] = session
            return session

    def rotate(
        self,
        session_id: str | None,
        token: str,
        *,
        auth_method: str = "scoped_token",
        identity: dict[str, str] | None = None,
    ) -> Session:
        """Rotate a valid browser session after successful upstream reauth.

        A reauthentication replaces its own session atomically and receives a
        fresh CSRF value; it does not inherit the prior session's run context.
        If the supplied session is absent/expired this behaves like creation.
        """
        self.validate_token(token)
        with self._lock:
            self._purge()
            previous = self._sessions.get(session_id) if session_id else None
            if previous is None and len(self._sessions) >= self._max:
                raise SessionCapacityError
            now = self._clock()
            session = Session(
                session_id=secrets.token_urlsafe(32),
                csrf=secrets.token_urlsafe(32),
                token=token,
                created=now,
                expires=now + self._ttl,
                idle_expires=now + self._idle_ttl,
                auth_method=auth_method,
                identity=dict(identity or {}),
            )
            if previous is not None:
                del self._sessions[previous.session_id]
            self._sessions[session.session_id] = session
            return session

    def get(self, session_id: str | None) -> Session | None:
        if not session_id or len(session_id) > 128:
            return None
        with self._lock:
            self._purge()
            session = self._sessions.get(session_id)
            if session is not None:
                session.idle_expires = min(session.expires, self._clock() + self._idle_ttl)
            return session

    def destroy(self, session_id: str | None) -> None:
        if not session_id:
            return
        with self._lock:
            self._sessions.pop(session_id, None)

    def revoke(self, subject: str) -> None:
        with self._lock:
            for key in [key for key, value in self._sessions.items() if value.subject == subject]:
                del self._sessions[key]

    @staticmethod
    def csrf_ok(session: Session, presented: str | None) -> bool:
        if presented is None or len(presented) != len(session.csrf) or not presented.isascii():
            return False
        return hmac.compare_digest(session.csrf, presented)

    def __len__(self) -> int:
        with self._lock:
            self._purge()
            return len(self._sessions)
