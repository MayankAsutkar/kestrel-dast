"""Database connections for authenticated Kestrel workspaces."""

import os
from contextlib import contextmanager
from threading import BoundedSemaphore
from urllib.parse import urlsplit

import certifi
import psycopg
from psycopg.rows import dict_row

_slots = BoundedSemaphore(8)


@contextmanager
def connect():
    url = os.environ["DATABASE_URL"]
    hostname = urlsplit(url).hostname
    if not hostname:
        raise RuntimeError("Database hostname missing")
    options = {}
    if hostname not in {"127.0.0.1", "localhost", "::1"}:
        options = {"sslmode": "verify-full", "sslrootcert": certifi.where()}
    if not _slots.acquire(timeout=5):
        raise psycopg.OperationalError("Database connection limit")
    try:
        with psycopg.connect(
            url, row_factory=dict_row, connect_timeout=8, prepare_threshold=None, **options
        ) as conn:
            yield conn
    finally:
        _slots.release()
