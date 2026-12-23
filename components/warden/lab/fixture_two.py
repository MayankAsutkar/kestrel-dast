"""Second separately running, fictional travel fixture with a different API shape."""

from __future__ import annotations

import os
from collections import Counter

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


def create_app() -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    key = os.environ["LAB_GATEWAY_KEY"]
    observer = os.environ["LAB_OBSERVER_TOKEN"]
    alice = os.environ["LAB_TOKEN_ALICE"]
    counts: Counter = Counter()
    revision = "fixture-two-rev-1"

    @app.middleware("http")
    async def gate(request: Request, call_next):
        if request.url.path.startswith("/__lab/"):
            if request.headers.get("x-observer-token") != observer:
                return JSONResponse({"error": "forbidden"}, status_code=403)
            return await call_next(request)
        if request.headers.get("x-gateway-key") != key:
            return JSONResponse({"error": "gateway_required"}, status_code=403)
        counts[request.headers.get("x-kestrel-run", "none")] += 1
        response = await call_next(request)
        response.headers["X-App-Revision"] = revision
        return response

    def authorized(request: Request) -> bool:
        return request.headers.get("authorization") == f"Bearer {alice}"

    @app.get("/")
    async def entry():
        return {
            "links": ["/travel/session", "/travel/offers", "/travel/itineraries", "/travel/trips"]
        }

    @app.get("/health")
    async def health():
        return {"status": "ok", "fixture": "second_travel"}

    @app.get("/travel/session")
    async def session(request: Request):
        if not authorized(request):
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        return {"traveller_ref": "fictional-alice", "office_ref": "office-west"}

    @app.get("/travel/offers")
    async def offers(request: Request):
        if not authorized(request):
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        return [{"offer_ref": "offer-west-1", "route": "BOM-COK"}]

    @app.get("/travel/itineraries")
    async def itineraries(request: Request):
        if not authorized(request):
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        return [{"itinerary_ref": "itin-west-1", "offer_ref": "offer-west-1"}]

    @app.get("/travel/trips")
    async def trips(request: Request):
        if not authorized(request):
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        return [{"trip_ref": "trip-west-1", "itinerary_ref": "itin-west-1"}]

    @app.get("/__lab/observer/count")
    async def count(run_id: str):
        return {"gateway_requests": counts[run_id]}

    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        create_app(),
        host=os.environ.get("LAB_BIND", "127.0.0.1"),
        port=int(os.environ.get("LAB_PORT", "8200")),
        log_level="warning",
    )
