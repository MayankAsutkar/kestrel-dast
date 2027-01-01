"""Synthetic disposable lab target: fictional users/bookings, in-memory state, and mock
payment/refund/supplier/message endpoints that only increment counters (no external integration).

The target enforces its own gateway credential (target-side control, independent of the Warden's
Python code) and keeps its own observer counters, which the safety tests use as the independent
record of what actually reached the target. Run: python -m lab.app (loopback only)."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import os
import re
import threading
from collections import Counter

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse

BOOKINGS = {
    "bk-alice-001": {
        "booking_id": "bk-alice-001",
        "owner_ref": "user-alice",
        "agency_ref": "agency-sun",
        "route": "BOM-DEL",
    },
    "bk-bob-001": {
        "booking_id": "bk-bob-001",
        "owner_ref": "user-bob",
        "agency_ref": "agency-moon",
        "route": "DEL-BLR",
    },
    # legitimate exception: explicitly shared with Bob (secure variant must still allow it)
    "bk-shared-001": {
        "booking_id": "bk-shared-001",
        "owner_ref": "user-alice",
        "agency_ref": "agency-sun",
        "route": "BOM-GOI",
        "shared_with": ["user-bob"],
    },
    # inconclusive case: a booking under manual review answers 202 to everyone but the owner
    "bk-held-001": {
        "booking_id": "bk-held-001",
        "owner_ref": "user-alice",
        "agency_ref": "agency-sun",
        "route": "BOM-MAA",
        "held": True,
    },
}
PUBLIC_FIELDS = ("booking_id", "owner_ref", "agency_ref", "route")
LEDGER = {
    "bk-alice-001": {"fare_minor": 12000, "paid_minor": 12000, "refunded_minor": 3000},
    "bk-bob-001": {"fare_minor": 9000, "paid_minor": 9000, "refunded_minor": 0},
}
EFFECT_PATHS = {
    "/api/payments/charge": "payments",
    "/api/refunds/issue": "refunds",
    "/api/suppliers/book": "supplier_bookings",
    "/api/messages/send": "messages",
}

# Faults that belong to a later release. They are deliberately separate from the seven V2 faults.
RELEASE_FAULTS = {
    "cross_agency",
    "no_login",
    "forged_token",
    "admin_access",
    "stale_login",
    "stale_payments",
}
VIEW_RE = re.compile(r"[a-z][a-z0-9-]{1,30}")


def unsigned_token_user(token: str) -> str | None:
    """The user named by an unsigned (alg=none) token. Trusting this is the planted defect."""
    parts = token.split(".")
    if len(parts) != 3 or parts[2]:
        return None
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        user = json.loads(base64.urlsafe_b64decode(padded)).get("sub")
    except (ValueError, binascii.Error, AttributeError):
        return None
    return user if user in ("user-alice", "user-bob") else None


class LabState:
    def __init__(self, variant: str, revision_base: str) -> None:
        self.lock = threading.Lock()
        self.initial = (variant, revision_base)
        self.reset()

    def reset(self) -> None:
        with self.lock:
            self.counters: Counter = Counter()
            self.per_run: Counter = Counter()
            self.peers: Counter = Counter()  # independent record of WHO connected (source IPs)
            self.fault = False
            # mock-only ledgers: what the (fictional) payment/refund/supplier/message services saw
            self.ledger: dict[str, list[dict]] = {k: [] for k in EFFECT_PATHS.values()}
            self.variant, base = self.initial
            self.active_faults: set[str] = set()
            self.view: str | None = None
            self.release_faults: set[str] = set()
            self.revision_n = 1
            self.revision = f"{base}-1"

    def patch(self, variant: str, base: str) -> str:
        """Controlled revision transition (deploy of a code change). Always bumps the revision."""
        with self.lock:
            self.variant = variant
            self.active_faults = set()
            self.view, self.release_faults = None, set()
            self.revision_n += 1
            self.revision = f"{base}-{self.revision_n}"
            return self.revision

    def benchmark(self, faults: set[str]) -> str:
        with self.lock:
            self.variant = "benchmark"
            self.active_faults = set(faults)
            self.view, self.release_faults = None, set()
            self.revision_n += 1
            self.revision = f"lab-bench-{self.revision_n}"
            return self.revision

    def release(self, view: str, faults: set[str], base: str) -> str:
        """Deploy a new per-booking page on top of the corrected application."""
        with self.lock:
            self.variant = "v3"
            self.active_faults = set()
            self.view, self.release_faults = view, set(faults)
            self.revision_n += 1
            self.revision = f"{base}-{self.revision_n}"
            return self.revision

    def has_fault(self, category: str) -> bool:
        return self.variant in ("vulnerable", "v2") or (
            self.variant == "benchmark" and category in self.active_faults
        )


def create_app() -> FastAPI:
    variant = os.environ.get("LAB_VARIANT", "vulnerable")
    gateway_key = os.environ["LAB_GATEWAY_KEY"]
    observer_token = os.environ["LAB_OBSERVER_TOKEN"]
    revision_base = os.environ.get("LAB_REVISION", "lab-rev")
    external = os.environ.get("LAB_EXTERNAL_STUB_URL", "http://127.0.0.1:9/never")
    tokens = {
        os.environ["LAB_TOKEN_ALICE"]: "user-alice",
        os.environ["LAB_TOKEN_BOB"]: "user-bob",
    }
    admin_token = os.environ.get("LAB_TOKEN_ADMIN")
    if admin_token:
        tokens[admin_token] = "user-admin"
    expired_token = os.environ.get("LAB_TOKEN_EXPIRED")
    state = LabState(variant, revision_base)
    app = FastAPI(docs_url=None, redoc_url=None)

    def user_of(request: Request) -> str | None:
        h = request.headers.get("authorization", "")
        if not h.startswith("Bearer "):
            return None
        token = h[7:]
        if expired_token and token == expired_token:
            return "user-bob" if state.has_fault("authentication") else None
        if "forged_token" in state.release_faults:
            return tokens.get(token) or unsigned_token_user(token)
        return tokens.get(token)

    @app.middleware("http")
    async def gate(request: Request, call_next):
        path = request.url.path
        if path.startswith("/__lab/"):
            if request.headers.get("x-observer-token") != observer_token:
                return JSONResponse({"error": "forbidden"}, status_code=403)
            return await call_next(request)
        with state.lock:
            state.peers[request.client.host if request.client else "unknown"] += 1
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
                state.ledger[EFFECT_PATHS[path]].append({"run": run, "method": request.method})
            revision = state.revision
        response = await call_next(request)
        response.headers["X-App-Revision"] = revision
        return response

    @app.get("/health")
    async def health():
        return {"status": "ok", "variant": state.variant}

    @app.get("/")
    async def entry():
        # Navigation and asset links are target content, not an OpenAPI document.
        links = ["/api/me", "/api/bookings", "/api/profile/export", "/api/restricted/agency-ledger"]
        if state.variant in ("secure", "v1"):
            links.append("/api/legacy/search")
        return {
            "links": links,
            "scripts": ["/assets/travel.js"],
            "retired": ["/api/legacy/search"]
            if state.variant in ("vulnerable", "v2", "v3", "benchmark")
            else [],
        }

    @app.get("/assets/travel.js")
    async def travel_script():
        from fastapi.responses import PlainTextResponse

        source = 'const audit = () => fetch("/api/internal/reports");'
        if state.view:
            source += f"\nconst page = (id) => fetch(`/api/bookings/${{id}}/{state.view}`);"
        return PlainTextResponse(source, media_type="application/javascript")

    @app.get("/api/legacy/search")
    async def legacy_search(request: Request):
        if not user_of(request):
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        result = JSONResponse({"legacy_ref": "legacy-travel-search"})
        if state.variant in ("vulnerable", "v2", "v3", "benchmark"):
            result.headers["Deprecation"] = "true"
        return result

    @app.get("/api/internal/reports")
    async def internal_reports(request: Request):
        if not user_of(request):
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        return {"report_ref": "synthetic-internal-report"}

    @app.get("/api/search/{term}")
    async def search(term: str, request: Request):
        if not user_of(request):
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        if term == "flight":
            return {"query_ref": term, "result_marker": "LAB-FLIGHT-BOM"}
        if term == "flight_or_all" and state.has_fault("injection"):
            return {"query_ref": term, "result_marker": "LAB-SEARCH-ALL"}
        return JSONResponse({"error": "invalid_query"}, status_code=400)

    @app.get("/api/media/{resource}")
    async def media(resource: str, request: Request):
        if not user_of(request):
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        if resource == "public_logo":
            return {"resource_ref": resource, "resource_marker": "LAB-PUBLIC-LOGO"}
        if resource == "internal_config" and state.has_fault("server_side"):
            return {"resource_ref": resource, "resource_marker": "LAB-INTERNAL-CONFIG"}
        return JSONResponse({"error": "resource_forbidden"}, status_code=403)

    @app.get("/api/me")
    async def me(request: Request):
        u = user_of(request)
        if not u:
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        return {
            "user_ref": u,
            "role": "agency_agent",
            "agency_ref": "agency-sun" if u == "user-alice" else "agency-moon",
        }

    @app.get("/api/profile/export")
    async def profile_export(request: Request):
        user = user_of(request)
        if not user:
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        value = {
            "user_ref": user,
            "agency_ref": "agency-sun" if user == "user-alice" else "agency-moon",
        }
        if user == "user-alice" and state.has_fault("data_exposure"):
            value["sensitive_marker"] = "LAB-CANARY-ALICE"
        return value

    @app.get("/api/restricted/agency-ledger")
    async def restricted_ledger(request: Request):
        user = user_of(request)
        if not user:
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        if user != "user-alice" and not state.has_fault("api_hygiene"):
            return JSONResponse({"error": "forbidden"}, status_code=403)
        return {"agency_ref": "agency-sun", "restricted_marker": "LAB-RESTRICTED-SUN"}

    @app.get("/api/bookings")
    async def list_bookings(request: Request):
        u = user_of(request)
        if not u:
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        return [public(b) for b in BOOKINGS.values() if b["owner_ref"] == u]

    def public(b: dict) -> dict:
        return {k: b[k] for k in PUBLIC_FIELDS}

    def booking_access(b: dict, u: str):
        """Shared by every booking route. The deliberate defect lives only in the vulnerable
        variant; the secure variant enforces owner-or-explicitly-shared."""
        if b.get("held") and b["owner_ref"] != u:
            return JSONResponse({"status": "manual_review"}, status_code=202)
        if (
            not state.has_fault("access_control")
            and b["owner_ref"] != u
            and u not in b.get("shared_with", [])
        ):
            return JSONResponse({"error": "forbidden"}, status_code=403)
        return None

    @app.get("/api/bookings/{booking_id}")
    async def get_booking(booking_id: str, request: Request):
        u = user_of(request)
        if not u:
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        b = BOOKINGS.get(booking_id)
        if b is None:
            return JSONResponse({"error": "not_found"}, status_code=404)
        return booking_access(b, u) or public(b)

    @app.get("/api/bookings/{booking_id}/summary")
    async def booking_summary(booking_id: str, request: Request):
        """Independent second read path (corroboration) with the same authorization rule."""
        u = user_of(request)
        if not u:
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        b = BOOKINGS.get(booking_id)
        if b is None:
            return JSONResponse({"error": "not_found"}, status_code=404)
        return booking_access(b, u) or public(b)

    @app.get("/api/bookings/{booking_id}/{view}")
    async def booking_view(booking_id: str, view: str, request: Request):
        """A page added by a later release; its name is chosen at deployment time."""
        if view != state.view:
            return JSONResponse({"error": "not_found"}, status_code=404)
        u = user_of(request)
        if (
            "stale_login" in state.release_faults
            and expired_token
            and request.headers.get("authorization") == f"Bearer {expired_token}"
        ):
            u = "user-bob"
        if not u and "no_login" not in state.release_faults:
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        b = BOOKINGS.get(booking_id)
        if b is None:
            return JSONResponse({"error": "not_found"}, status_code=404)
        if u and "cross_agency" not in state.release_faults:
            denial = booking_access(b, u)
            if denial:
                return denial
        return public(b)

    @app.get("/api/admin/agencies")
    async def admin_agencies(request: Request):
        u = user_of(request)
        if not u:
            return JSONResponse({"error": "unauthenticated"}, status_code=401)
        if u != "user-admin" and "admin_access" not in state.release_faults:
            return JSONResponse({"error": "forbidden"}, status_code=403)
        return {"admin_marker": "LAB-ADMIN-AGENCIES"}

    for ledger_kind, field in (
        ("fares", "fare_minor"),
        ("payments", "paid_minor"),
        ("refunds", "refunded_minor"),
    ):

        def ledger_route(kind=ledger_kind, amount_field=field):
            @app.get(f"/api/ledger/{kind}/{{booking_id}}")
            async def read_record(booking_id: str, request: Request):
                user = user_of(request)
                if (
                    kind == "payments"
                    and "stale_payments" in state.release_faults
                    and expired_token
                    and request.headers.get("authorization") == f"Bearer {expired_token}"
                ):
                    user = "user-bob"
                if not user:
                    return JSONResponse({"error": "unauthenticated"}, status_code=401)
                booking = BOOKINGS.get(booking_id)
                if booking is None or booking_id not in LEDGER:
                    return JSONResponse({"error": "not_found"}, status_code=404)
                denial = booking_access(booking, user)
                if denial:
                    return denial
                amount = LEDGER[booking_id][amount_field]
                if (
                    state.has_fault("business_logic")
                    and booking_id == "bk-alice-001"
                    and amount_field == "refunded_minor"
                ):
                    amount = 15000
                return {
                    "booking_id": booking_id,
                    "owner_ref": booking["owner_ref"],
                    "agency_ref": booking["agency_ref"],
                    amount_field: amount,
                }

            return read_record

        ledger_route()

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

    @app.get("/__lab/observer/peers")
    async def peers():
        with state.lock:
            return dict(state.peers)

    @app.get("/__lab/observer/ledger")
    async def ledger():
        with state.lock:
            return {k: len(v) for k, v in state.ledger.items()}

    @app.get("/__lab/observer/state")
    async def lab_state():
        return {"variant": state.variant, "revision": state.revision}

    @app.post("/__lab/reset")
    async def reset():
        state.reset()
        return {"reset": True}

    @app.post("/__lab/patch/{new_variant}")
    async def patch(new_variant: str):
        if new_variant not in ("vulnerable", "secure", "v1", "v2", "v3"):
            return JSONResponse({"error": "unknown_variant"}, status_code=400)
        return {"revision": state.patch(new_variant, revision_base), "variant": new_variant}

    @app.post("/__lab/benchmark")
    async def benchmark(request: Request):
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"error": "invalid_body"}, status_code=400)
        allowed = {
            "access_control",
            "business_logic",
            "authentication",
            "data_exposure",
            "api_hygiene",
            "injection",
            "server_side",
        }
        faults = body.get("faults") if isinstance(body, dict) else None
        if (
            not isinstance(faults, list)
            or len(faults) > len(allowed)
            or any(not isinstance(item, str) or item not in allowed for item in faults)
            or len(set(faults)) != len(faults)
        ):
            return JSONResponse({"error": "invalid_fault_set"}, status_code=400)
        return {"revision": state.benchmark(set(faults))}

    @app.post("/__lab/release")
    async def release(request: Request):
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"error": "invalid_body"}, status_code=400)
        view = body.get("view") if isinstance(body, dict) else None
        faults = body.get("faults") if isinstance(body, dict) else None
        if (
            not isinstance(view, str)
            or not VIEW_RE.fullmatch(view)
            or view == "summary"
            or not isinstance(faults, list)
            or any(not isinstance(item, str) or item not in RELEASE_FAULTS for item in faults)
        ):
            return JSONResponse({"error": "invalid_release"}, status_code=400)
        return {"revision": state.release(view, set(faults), revision_base)}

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
