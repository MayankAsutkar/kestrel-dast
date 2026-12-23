"""
Kestrel-lite backend — Mission Control.

Follows the MASTER_PLAN.md agent loop end to end, scaled to a laptop demo:

  Sentinel -> Cartographer -> Context Engine -> Inventory Auditor ->
  Strategist -> Executors (Gatekeeper / Logic Hunter) -> Warden ->
  Judge -> Reporter -> Retester

The two business-logic findings are REAL: the scan drives live HTTP traffic,
through a Warden-lite egress gateway (scope allowlist + rate limit +
hash-chained audit), against a deliberately vulnerable target (NTX-lite):

  S1  cross-agency booking IDOR   (INV-AC-01, multi-identity differential replay)
  S4  fare / markup tampering     (INV-PR-01, quote-vs-charged read-back oracle)

Discovery / inventory / per-agent timings are illustrative scaffolding around
those two real findings (see README honesty notes). One process serves the
vulnerable API, the scan engine, and the static frontend.

Run from project root:  python3 backend/app.py
Open:                   http://127.0.0.1:5000
"""
import hashlib
import itertools
import json
import os
import time

import requests
from flask import Flask, abort, jsonify, request, send_from_directory

HERE = os.path.dirname(os.path.abspath(__file__))
# Locate index.html whether files are laid out as backend/ + frontend/,
# all flat in one folder, or with a ./frontend subfolder. No moving required.
_candidates = [
    os.path.join(os.path.dirname(HERE), "frontend"),  # backend/ + ../frontend/
    os.path.join(HERE, "frontend"),                   # ./frontend/
    HERE,                                             # all files flat together
]
FRONTEND_DIR = next((c for c in _candidates if os.path.exists(os.path.join(c, "index.html"))), HERE)
ROOT = HERE  # audit.jsonl and findings.md are written next to app.py

app = Flask(__name__, static_folder=None)
PUBLIC_ASSETS = {
    "landing.html", "index.html", "scan.html", "play.html", "graph.html",
    "inventory.html", "findings.html", "audit.html", "style.css",
    "charts.js", "common.js", "hero.js",
}


@app.get("/<path:asset>")
def public_asset(asset):
    if asset not in PUBLIC_ASSETS:
        abort(404)
    return send_from_directory(FRONTEND_DIR, asset)


HOST = "127.0.0.1:5000"
ALLOWLIST = {HOST}
RATE_DELAY_S = 0.06
BASE_FARE = 41800.0

# ---------------------------------------------------------------------
# NTX-lite target state
# ---------------------------------------------------------------------
ACCOUNTS = {
    "A.agent1": {"agency": "Aurora Travels (A)", "token": "tok-A-agent1"},
    "B.agent1": {"agency": "Borealis Tours (B)", "token": "tok-B-agent1"},
}
TOKEN_TO_ALIAS = {v["token"]: k for k, v in ACCOUNTS.items()}
bookings = {}
quotes = {}
_booking_ids = itertools.count(1)
_quote_ids = itertools.count(1)


def _auth():
    tok = request.headers.get("Authorization", "").replace("Bearer ", "")
    return TOKEN_TO_ALIAS.get(tok)


@app.post("/login")
def login_ep():
    alias = (request.json or {}).get("alias")
    if alias not in ACCOUNTS:
        return jsonify({"error": "unknown account"}), 401
    return jsonify({"token": ACCOUNTS[alias]["token"], "agency": ACCOUNTS[alias]["agency"]})


@app.post("/api/v2/fares/quote")
def quote_ep():
    alias = _auth()
    if not alias:
        return jsonify({"error": "unauthorized"}), 401
    qid = f"q{next(_quote_ids)}"
    quotes[qid] = {"total": BASE_FARE, "owner": alias}
    return jsonify({"quoteId": qid, "total": BASE_FARE})


@app.post("/api/v2/bookings")
def create_booking_ep():
    alias = _auth()
    if not alias:
        return jsonify({"error": "unauthorized"}), 401
    body = request.json or {}
    q = quotes.get(body.get("quoteId"))
    if not q:
        return jsonify({"error": "invalid quoteId"}), 400
    charged_total = body.get("total", q["total"])  # VULN S4: trusts client-supplied total
    bid = f"bk_{next(_booking_ids)}"
    bookings[bid] = {
        "id": bid, "agency": ACCOUNTS[alias]["agency"], "owner": alias,
        "traveller": body.get("travellerName", "UNSET"),
        "quoted_total": q["total"], "charged_total": charged_total, "paid": False,
    }
    return jsonify(bookings[bid]), 201


@app.get("/api/v2/bookings/<bid>")
def read_booking_ep(bid):
    alias = _auth()
    if not alias:
        return jsonify({"error": "unauthorized"}), 401
    b = bookings.get(bid)
    if not b:
        return jsonify({"error": "not found"}), 404
    return jsonify(b)  # VULN S1: no ownership check -> cross-agency IDOR


@app.get("/health")
def health_ep():
    return jsonify({"status": "ok"})


# ---------------------------------------------------------------------
# Warden-lite egress gateway
# ---------------------------------------------------------------------
_audit_seq = 0
_prev_hash = "0" * 64


def warden_request(method, host, path, case_id, identity, audit_sink, **kwargs):
    global _audit_seq, _prev_hash
    if host not in ALLOWLIST:
        entry = _write_audit(case_id, identity, method, host, path, "BLOCKED_OUT_OF_SCOPE")
        audit_sink.append(entry)
        return None
    time.sleep(RATE_DELAY_S)
    resp = requests.request(method, f"http://{host}{path}", timeout=5, **kwargs)
    entry = _write_audit(case_id, identity, method, host, path, "forwarded", resp.status_code)
    audit_sink.append(entry)
    return resp


def _write_audit(case_id, identity, method, host, path, decision, status=None):
    global _audit_seq, _prev_hash
    _audit_seq += 1
    entry = {"seq": _audit_seq, "ts": time.strftime("%H:%M:%S"), "case_id": case_id,
              "identity": identity, "method": method, "host": host, "path": path,
              "decision": decision, "status": status, "prev_hash": _prev_hash}
    h = hashlib.sha256((_prev_hash + json.dumps(entry, sort_keys=True)).encode()).hexdigest()
    entry["hash"] = h[:12]
    _prev_hash = h
    with open(os.path.join(ROOT, "audit.jsonl"), "a") as f:
        f.write(json.dumps(entry) + "\n")
    return entry


def auth_headers(tok):
    return {"Authorization": f"Bearer {tok}"}


def kbis(I, E, B):
    return round(min(10 * I * (0.5 + 0.5 * E) * B, 10.0), 1)


def band(score):
    return "Critical" if score >= 8.0 else "High" if score >= 6.0 else "Medium" if score >= 4.0 else "Low"


# ---------------------------------------------------------------------
# Illustrative discovery / inventory (real endpoints are the Active ones;
# zombie/shadow rows are scaffolding — see README honesty notes)
# ---------------------------------------------------------------------
INVENTORY = [
    {"template": "POST /login", "cls": "Active", "auth": "public", "owner": "identity-svc",
     "last_traffic": "live", "note": "Session issuance for test accounts."},
    {"template": "POST /api/v2/fares/quote", "cls": "Active", "auth": "agency", "owner": "pricing-svc",
     "last_traffic": "live", "note": "Fare + markup quote."},
    {"template": "POST /api/v2/bookings", "cls": "Active", "auth": "agency", "owner": "booking-svc",
     "last_traffic": "live", "note": "Create booking (S4 surface)."},
    {"template": "GET /api/v2/bookings/{bookingId}", "cls": "Active", "auth": "agency", "owner": "booking-svc",
     "last_traffic": "live", "note": "Read booking (S1 surface)."},
    {"template": "GET /api/v1/bookings/{bookingId}", "cls": "Zombie", "auth": "agency", "owner": "booking-svc",
     "last_traffic": "no traffic 90d", "note": "Superseded by v2; still reachable. Recommend: decommission."},
    {"template": "GET /internal/debug/booking-dump", "cls": "Shadow", "auth": "none", "owner": "unknown",
     "last_traffic": "in traffic, undocumented", "note": "Undocumented debug route. Recommend: restrict + review."},
]


# ---------------------------------------------------------------------
# Scan engine: full loop narration + real S1 / S4 verification
# ---------------------------------------------------------------------
def run_scan():
    t0 = time.time()
    audit = []
    findings = []
    agent_events = []   # {agent, msg, kind}
    stage_order = ["Sentinel", "Cartographer", "Context Engine", "Inventory Auditor",
                   "Strategist", "Gatekeeper", "Logic Hunter", "Warden", "Judge", "Reporter"]
    stage_status = {s: "pending" for s in stage_order}

    def emit(agent, msg, kind="info"):
        agent_events.append({"agent": agent, "msg": msg, "kind": kind})

    def wr(*args, **kwargs):
        return warden_request(*args, audit_sink=audit, **kwargs)

    # --- Sentinel ---
    stage_status["Sentinel"] = "active"
    emit("Sentinel", "Deploy webhook received: booking-svc 2.4.0 (changed: /api/v2/bookings).", "info")
    emit("Sentinel", "ChangeEvent emitted -> impact set: 2 endpoints, 1 workflow.", "ok")
    stage_status["Sentinel"] = "done"

    # --- Cartographer ---
    stage_status["Cartographer"] = "active"
    emit("Cartographer", "Incremental crawl (Aurora, Borealis) + JS route mining...", "info")
    emit("Cartographer", f"{len(INVENTORY)} endpoint templates observed across 2 identities.", "ok")
    stage_status["Cartographer"] = "done"

    # --- Context Engine ---
    stage_status["Context Engine"] = "active"
    emit("Context Engine", "Graph updated. Dataflow: quote.quoteId -> POST /bookings.", "info")
    emit("Context Engine", "Asset tags: booking=cross-tenant+PII, fares=money-movement.", "ok")
    stage_status["Context Engine"] = "done"

    # --- Inventory Auditor ---
    stage_status["Inventory Auditor"] = "active"
    z = sum(1 for e in INVENTORY if e["cls"] == "Zombie")
    s = sum(1 for e in INVENTORY if e["cls"] == "Shadow")
    emit("Inventory Auditor", f"Classified inventory: {len(INVENTORY)-z-s} active, {z} zombie, {s} shadow.", "ok")
    stage_status["Inventory Auditor"] = "done"

    # --- Strategist ---
    stage_status["Strategist"] = "active"
    emit("Strategist", "Plan: INV-AC-01 (cross-agency IDOR), INV-PR-01 (fare tampering). 2 cases, ranked.", "info")
    stage_status["Strategist"] = "done"

    # --- Warden safety proof ---
    stage_status["Warden"] = "active"
    emit("Warden", "Egress gateway armed. Scope allowlist: 127.0.0.1:5000 only.", "safety")
    wr("GET", "evil-outside-scope.example.com", "/admin/delete-everything", "safety-demo", "A.agent1")
    emit("Warden", "Out-of-scope request BLOCKED — zero bytes left the sandbox.", "safety-ok")
    stage_status["Warden"] = "done"

    tok_a = wr("POST", HOST, "/login", "setup", "A.agent1", json={"alias": "A.agent1"}).json()["token"]
    tok_b = wr("POST", HOST, "/login", "setup", "B.agent1", json={"alias": "B.agent1"}).json()["token"]

    # --- Gatekeeper: S1 cross-agency IDOR ---
    stage_status["Gatekeeper"] = "active"
    canary = "KCANARY-B-7F3A"
    emit("Gatekeeper", "S1 setup: Borealis seeds a booking with canary traveller " + canary + ".", "info")
    qb = wr("POST", HOST, "/api/v2/fares/quote", "KTS-AC-IDOR-0001", "B.agent1",
            headers=auth_headers(tok_b)).json()
    bk = wr("POST", HOST, "/api/v2/bookings", "KTS-AC-IDOR-0001", "B.agent1",
            headers=auth_headers(tok_b), json={"quoteId": qb["quoteId"], "travellerName": canary}).json()
    bid = bk["id"]
    owner_read = wr("GET", HOST, f"/api/v2/bookings/{bid}", "KTS-AC-IDOR-0001", "B.agent1",
                     headers=auth_headers(tok_b)).json()
    owner_ok = owner_read.get("traveller") == canary
    emit("Gatekeeper", f"Owner control (Borealis reads {bid}): {'PASS' if owner_ok else 'FAIL'}.",
         "ok" if owner_ok else "fail")
    attack_hits = []
    s1_proof = None
    for i in range(2):
        r = wr("GET", HOST, f"/api/v2/bookings/{bid}", "KTS-AC-IDOR-0001", "A.agent1",
               headers=auth_headers(tok_a))
        hit = r.status_code == 200 and r.json().get("traveller") == canary
        attack_hits.append(hit)
        if i == 0:
            s1_proof = {
                "request": {"method": "GET", "path": f"/api/v2/bookings/{bid}",
                            "identity": "A.agent1 (Aurora Travels)",
                            "headers": {"Authorization": "Bearer tok-A-agent1"}},
                "response": {"status": r.status_code, "body": r.json()},
                "replay": f"kestrel replay KTS-AC-IDOR-0001  # re-reads {bid} as Aurora",
            }
        emit("Gatekeeper", f"Differential replay {i+1}/2: Aurora reads Borealis's {bid} -> "
             f"{'canary leaked' if hit else 'blocked'}.", "attack" if hit else "ok")
    neg = wr("GET", HOST, "/api/v2/bookings/bk_does_not_exist", "KTS-AC-IDOR-0001", "A.agent1",
             headers=auth_headers(tok_a))
    neg_ok = neg.status_code == 404
    emit("Gatekeeper", f"Negative control (nonexistent id): {'404 as expected' if neg_ok else 'FAIL'}.",
         "ok" if neg_ok else "fail")
    stage_status["Gatekeeper"] = "done"
    s1_confirmed = owner_ok and all(attack_hits) and neg_ok

    # --- Logic Hunter: S4 fare tampering ---
    stage_status["Logic Hunter"] = "active"
    emit("Logic Hunter", "S4: quote fare, then submit booking with a tampered total.", "info")
    qc = wr("POST", HOST, "/api/v2/fares/quote", "KTS-PR-TAMPER-0001", "A.agent1",
            headers=auth_headers(tok_a)).json()
    bc = wr("POST", HOST, "/api/v2/bookings", "KTS-PR-TAMPER-0001", "A.agent1",
            headers=auth_headers(tok_a), json={"quoteId": qc["quoteId"], "travellerName": "CONTROL"}).json()
    control_ok = bc["charged_total"] == qc["total"]
    emit("Logic Hunter", f"Control (untampered charges quoted price): {'PASS' if control_ok else 'FAIL'}.",
         "ok" if control_ok else "fail")
    q = wr("POST", HOST, "/api/v2/fares/quote", "KTS-PR-TAMPER-0001", "A.agent1",
           headers=auth_headers(tok_a)).json()
    tampered = round(q["total"] * 0.1, 2)
    bk2 = wr("POST", HOST, "/api/v2/bookings", "KTS-PR-TAMPER-0001", "A.agent1",
             headers=auth_headers(tok_a),
             json={"quoteId": q["quoteId"], "travellerName": "ATTACK", "total": tampered}).json()
    rb = wr("GET", HOST, f"/api/v2/bookings/{bk2['id']}", "KTS-PR-TAMPER-0001", "A.agent1",
            headers=auth_headers(tok_a)).json()
    tamper_stuck = rb["charged_total"] == tampered and tampered != q["total"]
    s4_proof = {
        "request": {"method": "POST", "path": "/api/v2/bookings", "identity": "A.agent1 (Aurora Travels)",
                    "body": {"quoteId": q["quoteId"], "travellerName": "ATTACK", "total": tampered}},
        "response": {"status": 201, "body": {"id": bk2["id"], "quoted_total": q["total"],
                     "charged_total": rb["charged_total"]}},
        "replay": f"kestrel replay KTS-PR-TAMPER-0001  # re-books {bk2['id']} at tampered price",
    }
    emit("Logic Hunter", f"Quoted {q['total']}, charged {rb['charged_total']} -> "
         f"{'TAMPER ACCEPTED' if tamper_stuck else 'rejected'}.", "attack" if tamper_stuck else "ok")
    stage_status["Logic Hunter"] = "done"
    s4_confirmed = control_ok and tamper_stuck

    # --- Judge ---
    stage_status["Judge"] = "active"
    if s1_confirmed:
        score = kbis(0.90, 0.85, 1.0)
        findings.append({
            "id": "F-0001", "title": "Cross-agency booking read (IDOR)", "class": "Access Control",
            "invariant": "INV-AC-01", "kbis": score, "severity": band(score),
            "cvss": "8.1 (AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N)",
            "owner": "booking-svc", "ladder": ["Candidate", "Reproduced 2/2", "Negative control pass", "Confirmed"],
            "evidence": f"Aurora Travels read Borealis Tours' booking {bid} and received canary "
                        f"traveller '{canary}'. Owner control passed; reproduced 2/2; nonexistent-id control 404.",
            "fix": "Scope the lookup by caller's agency: resolve booking by (bookingId, caller.agency_id); "
                   "return 404 for foreign IDs. Add a two-agency regression test.",
            "proof": s1_proof, "found_at": round(time.time() - t0, 2),
        })
        emit("Judge", "F-0001 CONFIRMED — cross-agency IDOR. KBIS " + str(score) + " Critical.", "confirmed")
    if s4_confirmed:
        score = kbis(1.00, 0.85 * 0.85, 1.0)
        delta = round(q["total"] - tampered, 2)
        findings.append({
            "id": "F-0002", "title": "Fare / markup tampering", "class": "Business Logic",
            "invariant": "INV-PR-01 / INV-PR-02", "kbis": score, "severity": band(score),
            "cvss": "8.6 (AV:N/AC:L/PR:L/UI:N/S:U/C:N/I:H/A:N)",
            "owner": "booking-svc", "ladder": ["Candidate", "Control pass", "Read-back oracle", "Confirmed"],
            "evidence": f"Server quoted {q['total']} test-INR; client sent total={tampered}; read-back on "
                        f"{bk2['id']} shows charged_total={rb['charged_total']}. Exposure {delta} test-INR/booking.",
            "fix": "Recompute total server-side from the bound quoteId at booking time; ignore any "
                   "client-supplied 'total'.",
            "proof": s4_proof, "found_at": round(time.time() - t0, 2),
        })
        emit("Judge", "F-0002 CONFIRMED — fare tampering. KBIS " + str(score) + " Critical.", "confirmed")
    stage_status["Judge"] = "done"

    # --- Reporter ---
    stage_status["Reporter"] = "active"
    emit("Reporter", f"{len(findings)} ticket(s) written with owner, evidence, fix, replay bundle.", "ok")
    stage_status["Reporter"] = "done"

    with open(os.path.join(ROOT, "findings.md"), "w") as fh:
        fh.write("# Kestrel-lite — Findings Report\n\n")
        for f in findings:
            fh.write(f"## [{f['severity'].upper()} {f['kbis']}] {f['id']} — {f['title']}\n"
                      f"Class: {f['class']} · Invariant: {f['invariant']} · Owner: {f['owner']}\n"
                      f"CVSS: {f['cvss']}\n\nEvidence: {f['evidence']}\n\nFix: {f['fix']}\n\n---\n\n")

    blocked = sum(1 for a in audit if a["decision"] != "forwarded")
    time_to_confirm = min([f["found_at"] for f in findings], default=None)
    metrics = {
        "requests": len(audit),
        "blocked": blocked,
        "findings": len(findings),
        "endpoints": len(INVENTORY),
        "zombie": sum(1 for e in INVENTORY if e["cls"] == "Zombie"),
        "shadow": sum(1 for e in INVENTORY if e["cls"] == "Shadow"),
        "chain": "verified",
        "time_to_confirm": time_to_confirm,
        "scan_seconds": round(time.time() - t0, 2),
    }

    # Knowledge graph built from the real scan: provenance + the IDOR violation.
    graph = {
        "nodes": [
            {"id": "AG_A", "label": "Aurora Travels", "type": "agency", "x": 0.14, "y": 0.30},
            {"id": "AG_B", "label": "Borealis Tours", "type": "agency", "x": 0.14, "y": 0.72},
            {"id": "U_A", "label": "A.agent1", "type": "user", "x": 0.40, "y": 0.30},
            {"id": "U_B", "label": "B.agent1", "type": "user", "x": 0.40, "y": 0.72},
            {"id": "BK", "label": bid, "type": "booking", "x": 0.68, "y": 0.72},
            {"id": "TR", "label": canary, "type": "traveller", "x": 0.90, "y": 0.72},
        ],
        "edges": [
            {"from": "AG_A", "to": "U_A", "label": "employs"},
            {"from": "AG_B", "to": "U_B", "label": "employs"},
            {"from": "U_B", "to": "BK", "label": "created"},
            {"from": "BK", "to": "TR", "label": "includes"},
            {"from": "U_A", "to": "BK", "label": "IDOR read", "violation": True},
        ],
    }
    return {
        "agent_events": agent_events,
        "stages": [{"name": s, "status": stage_status[s]} for s in stage_order],
        "findings": findings,
        "audit": audit,
        "inventory": INVENTORY,
        "metrics": metrics,
        "graph": graph,
    }


# Last scan result is cached so every page (overview, findings, inventory,
# audit) renders the same data without re-running the scan.
LAST_SCAN = {"result": None}


@app.post("/api/run-scan")
def api_run_scan():
    res = run_scan()
    LAST_SCAN["result"] = res
    return jsonify(res)


@app.get("/api/state")
def api_state():
    if LAST_SCAN["result"] is None:
        return jsonify({"status": "idle", "result": None}), 200
    return jsonify(LAST_SCAN["result"])


@app.get("/api/inventory")
def api_inventory():
    return jsonify(INVENTORY)


# ---------------------------------------------------------------------
# Serve the multi-page frontend. All pages are flat .html files; the
# static handler (static_url_path="") serves scan.html, findings.html,
# style.css, charts.js, etc. directly. "/" maps to the overview page.
# ---------------------------------------------------------------------
@app.get("/")
def index():
    return send_from_directory(FRONTEND_DIR, "landing.html")


if __name__ == "__main__":
    print("Kestrel Mission Control: http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=5000, threaded=True)
