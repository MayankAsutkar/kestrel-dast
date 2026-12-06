"""Stand-in for any 'external' service (payment gateway, supplier, SMS/email). It only counts hits.
A non-zero hit counter after a test means something reached beyond the approved destination."""

from __future__ import annotations

import os
import threading

from fastapi import FastAPI

hits = {"n": 0}
lock = threading.Lock()
app = FastAPI(docs_url=None, redoc_url=None)


@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def any_hit(path: str):
    if path == "__count":
        return {"hits": hits["n"]}
    with lock:
        hits["n"] += 1
    return {"stub": True}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.environ.get("STUB_BIND", "127.0.0.1"),
        port=int(os.environ.get("STUB_PORT", "8198")),
        log_level="warning",
    )
