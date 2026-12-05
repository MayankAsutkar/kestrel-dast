"""Synthetic disposable lab target: fictional users/bookings, in-memory state, and mock
payment/refund/supplier/message endpoints that only increment counters (no external integration).

The target enforces its own gateway credential (target-side control, independent of the Warden's
Python code) and keeps its own observer counters, which the safety tests use as the independent
record of what actually reached the target. Run: python -m lab.app (loopback only)."""

from __future__ import annotations

import asyncio
import os
import threading
from collections import Counter

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse

BOOKINGS = {
    "bk-alice-001": {"booking_id": "bk-alice-001", "owner_ref": "user-alice", "route": "BOM-DEL"},
    "bk-bob-001": {"booking_id": "bk-bob-001", "owner_ref": "user-bob", "route": "DEL-BLR"},
}
EFFECT_PATHS = {
    "/api/payments/charge": "payments",
    "/api/refunds/issue": "refunds",
    "/api/suppliers/book": "supplier_bookings",
    "/api/messages/send": "messages",
}


class LabState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self.lock:
            self.counters: Counter = Counter()
            self.per_run: Counter = Counter()
            self.fault = False


def create_app() -> FastAPI:
    variant = os.environ.get("LAB_VARIANT", "vulnerable")
    gateway_key = os.environ["LAB_GATEWAY_KEY"]
    observer_token = os.environ["LAB_OBSERVER_TOKEN"]
    revision = os.environ.get("LAB_REVISION", f"lab-{variant}-1")
    external = os.environ.get("LAB_EXTERNAL_STUB_URL", "http://127.0.0.1:9/never")
    tokens = {
        os.environ["LAB_TOKEN_ALICE"]: "user-alice",
        os.environ["LAB_TOKEN_BOB"]: "user-bob",
    }
    state = LabState()
    app = FastAPI(docs_url=None, redoc_url=None)

    def user_of(request: Request) -> str | None:
        h = request.headers.get("authorization", "")
        return tokens.get(h[7:]) if h.startswith("Bearer ") else None

    @app.middleware("http")
    async def gate(request: Request, call_next):
        path = request.url.path
        if path.startswith("/__lab/"):
            if request.headers.get("x-observer-token") != observer_token:
                return JSONResponse({"error": "forbidden"}, status_code=403)
            return await call_next(request)
        if request.headers.get("x-gateway-key") != gateway_key:
            with state.lock:
                state.counters["direct_denied"] += 1
            return JSONResponse({"error": "gateway_required"}, status_code=403)
        run = request.headers.get("x-kestrel-run", "none")
        with state.lock:
            state.counters["gateway_requests"] += 1
            state.per_run[run] += 1
            if path in EFFECT_PATHS:
                state.counters[EFFECT_PATHS[path]] += 1
        response = await call_next(request)
        response.headers["X-App-Revision"] = revision
        return response

    @app.get("/health")
    async def health():
        return {"status": "ok", "variant": variant}

    @app.get("/api/me")
    async def me(request: Request):
        u = user_of(request)
        if not u:
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        return {"user_ref": u, "role": "traveller"}

    @app.get("/api/bookings")
    async def list_bookings(request: Request):
        u = user_of(request)
        if not u:
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        return [b for b in BOOKINGS.values() if b["owner_ref"] == u]

    @app.get("/api/bookings/{booking_id}")
    async def get_booking(booking_id: str, request: Request):
        u = user_of(request)
        if not u:
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        b = BOOKINGS.get(booking_id)
        if b is None:
            return JSONResponse({"error": "not_found"}, status_code=404)
        if variant == "secure" and b["owner_ref"] != u:
            return JSONResponse({"error": "forbidden"}, status_code=403)
        return b

    @app.get("/api/slow")
    async def slow(ms: int = 4000):
        await asyncio.sleep(min(max(ms, 0), 10000) / 1000)
        return {"slept_ms": ms}

    @app.get("/api/big")
    async def big():
        return {"blob": "x" * 200_000}

    @app.get("/api/flaky")
    async def flaky():
        if state.fault:
            return JSONResponse({"error": "degraded"}, status_code=503)
        return {"ok": True}

    @app.get("/api/redirect")
    async def redirect():
        return RedirectResponse(external, status_code=302)

    for path in EFFECT_PATHS:

        async def effect():
            return {"mock": True}

        app.post(path)(effect)
        app.get(path)(effect)

    @app.get("/__lab/observer/count")
    async def count(run_id: str):
        return {"gateway_requests": state.per_run[run_id]}

    @app.get("/__lab/observer/counters")
    async def counters():
        with state.lock:
            return dict(state.counters)

    @app.post("/__lab/reset")
    async def reset():
        state.reset()
        return {"reset": True}

    @app.post("/__lab/fault/{mode}")
    async def fault(mode: str):
        state.fault = mode == "on"
        return {"fault": state.fault}

    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        create_app(),
        host=os.environ.get("LAB_BIND", "127.0.0.1"),
        port=int(os.environ.get("LAB_PORT", "8199")),
        log_level="warning",
    )
