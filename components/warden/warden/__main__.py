"""python -m warden  -> serve on loopback (standalone) at KESTREL_PORT."""

import os

import uvicorn

from .api import create_app

if __name__ == "__main__":
    host = os.environ.get("KESTREL_BIND", "127.0.0.1")
    uvicorn.run(create_app(), host=host, port=int(os.environ.get("KESTREL_PORT", "8104")))
