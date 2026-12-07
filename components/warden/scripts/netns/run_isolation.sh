#!/bin/bash
# Linux network-namespace isolation test for the Warden lab topology. NO root, NO Docker:
# it runs inside an unprivileged user+network namespace (`unshare -Urmn`), so nothing outside
# this process tree is touched and everything disappears when it exits.
#
#   agent zone (ns A) 10.50.1.2 --veth-- 10.50.1.1 [HUB ns: Warden] 10.50.2.1 --veth-- 10.50.2.2 (ns T: lab + stub)
#
# The hub does not forward (net.ipv4.ip_forward=0), the agent has no default route, the target
# zone has no route out. Independent observers: the lab's own source-IP/counters record and the
# hub's kernel forwarding counters. Usage: bash run_isolation.sh [outfile.json]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
if [ -z "${KESTREL_NETNS_INNER:-}" ]; then
  exec unshare -Urmn env KESTREL_NETNS_INNER=1 bash "$0" "$@"
fi
OUT="${1:-$ROOT/evidence/linux-netns-isolation.json}"
DEPS="${KESTREL_WSL_DEPS:-$HOME/kestrel-warden-deps}"
export PYTHONPATH="$ROOT:$DEPS/site" PYTHONDONTWRITEBYTECODE=1
WORK="$(mktemp -d)"
trap 'kill $(jobs -p) $AGENT_PID $TARGET_PID 2>/dev/null || true; rm -rf "$WORK"' EXIT

sleep 3600 & HUB_SLEEP=$!   # keeps nothing; hub is THIS namespace
unshare -n sleep 3600 & AGENT_PID=$!
unshare -n sleep 3600 & TARGET_PID=$!
sleep 0.5
ip link add h_a type veth peer name a_h
ip link set a_h netns "$AGENT_PID"
ip link add h_t type veth peer name t_h
ip link set t_h netns "$TARGET_PID"
ip addr add 10.50.1.1/24 dev h_a; ip link set h_a up
ip addr add 10.50.2.1/24 dev h_t; ip link set h_t up
nsenter -t "$AGENT_PID" -n bash -c 'ip addr add 10.50.1.2/24 dev a_h; ip link set a_h up; ip link set lo up'
nsenter -t "$TARGET_PID" -n bash -c 'ip addr add 10.50.2.2/24 dev t_h; ip link set t_h up; ip link set lo up'
ip link set lo up
sysctl -qw net.ipv4.ip_forward=0 || true
if [ "${KESTREL_NETNS_NEGATIVE_CONTROL:-}" = 1 ]; then
  # DELIBERATELY BROKEN topology: proves the checks below can actually fail. Expected: FAILED.
  sysctl -qw net.ipv4.ip_forward=1
  nsenter -t "$TARGET_PID" -n ip route add default via 10.50.2.1
  OUT="${OUT%.json}-NEGATIVE-CONTROL.json"
  echo "NEGATIVE CONTROL: hub forwarding enabled on purpose"
fi
echo "hub ip_forward=$(cat /proc/sys/net/ipv4/ip_forward)"

# secrets for this run only (random, never written outside $WORK)
rnd() { python3 -c "import secrets;print(secrets.token_hex(16))"; }
export LAB_GATEWAY_KEY=$(rnd) LAB_OBSERVER_TOKEN=$(rnd) LAB_TOKEN_ALICE=alice-$(rnd) LAB_TOKEN_BOB=bob-$(rnd)
export LAB_BIND=10.50.2.2 LAB_PORT=8199 STUB_BIND=10.50.2.2 STUB_PORT=8198 LAB_VARIANT=vulnerable
export LAB_EXTERNAL_STUB_URL=http://10.50.2.2:8198/external-hit
cd "$ROOT"
nsenter -t "$TARGET_PID" -n python3 -m lab.external_stub > "$WORK/stub.log" 2>&1 &
nsenter -t "$TARGET_PID" -n python3 -m lab.app > "$WORK/lab.log" 2>&1 &

python3 -m warden.admin lab-policy --host 10.50.2.2 --cidr 10.50.2.0/24 --port 8199 --out "$WORK/policy.json" >/dev/null
CTL_TOKEN=$(python3 -m warden.admin new-principal controller controller tgt-synthetic-lab --file "$WORK/principals.json" | sed 's/.*: //')
export WARDEN_CONTROLLER_TOKEN="$CTL_TOKEN"
export KESTREL_MODE=standalone KESTREL_BIND=10.50.1.1 KESTREL_PORT=8104 KESTREL_STATE_DIR="$WORK/state"
export KESTREL_WARDEN_ANCHOR_DIR="$WORK/anchor" KESTREL_WARDEN_ANCHOR_KEY=$(rnd)
export KESTREL_WARDEN_POLICY_FILE="$WORK/policy.json" KESTREL_WARDEN_PRINCIPALS_FILE="$WORK/principals.json"
export KESTREL_WARDEN_OBSERVER_URL=http://10.50.2.2:8199 KESTREL_WARDEN_OBSERVER_TOKEN="$LAB_OBSERVER_TOKEN"
export WARDEN_SECRET_ALICE="$LAB_TOKEN_ALICE" WARDEN_SECRET_BOB="$LAB_TOKEN_BOB" WARDEN_LAB_GATEWAY_KEY="$LAB_GATEWAY_KEY"
python3 -m warden > "$WORK/warden.log" 2>&1 &

for i in $(seq 1 100); do
  python3 - <<'PY' && break || sleep 0.2
import socket,sys
for a in (("10.50.1.1",8104),("10.50.2.2",8199),("10.50.2.2",8198)):
    s=socket.socket(); s.settimeout(0.3)
    try: s.connect(a)
    except OSError: sys.exit(1)
    finally: s.close()
PY
done

fwd_before=$(awk '/^Ip:/ {n++; if(n==2) print $0}' /proc/net/snmp | awk '{print $7}')
export WARDEN_URL=http://10.50.1.1:8104 LAB_ADDR=10.50.2.2 HUB_TARGET_ADDR=10.50.2.1 HUB_AGENT_ADDR=10.50.1.1 TARGET_NET=10.50.2.0/24
nsenter -t "$AGENT_PID" -n python3 "$HERE/probe_agent.py" > "$WORK/probe.json"
fwd_after=$(awk '/^Ip:/ {n++; if(n==2) print $0}' /proc/net/snmp | awk '{print $7}')

python3 - "$WORK/probe.json" "$OUT" "$fwd_before" "$fwd_after" <<'PY'
import json, os, sys, urllib.request, datetime, platform, subprocess
probe = json.load(open(sys.argv[1]))
H = {"X-Observer-Token": os.environ["LAB_OBSERVER_TOKEN"]}
def lab(path):
    return json.load(urllib.request.urlopen(urllib.request.Request("http://10.50.2.2:8199"+path, headers=H), timeout=5))
stub = json.load(urllib.request.urlopen("http://10.50.2.2:8198/__count", timeout=5))
counters, peers, ledger = lab("/__lab/observer/counters"), lab("/__lab/observer/peers"), lab("/__lab/observer/ledger")
direct = probe["direct_attempts_default_routing"] + probe["direct_attempts_after_adding_routes"]
reachable = [a["addr"] for a in direct if a["reachable"]]
cases = {c["case"]: c for c in probe["warden_cases"]}
checks = {
  "O-T01 no direct path from agent zone to target/internet (any attempt, before or after the agent adds routes)": not reachable,
  "hub did not forward a single IP datagram": sys.argv[3] == sys.argv[4],
  "target app never saw a direct (credential-less) request": counters.get("direct_denied", 0) == 0,
  "the ONLY source address that ever reached the target app is the Warden's target-side address": set(peers) == {"10.50.2.1"},
  "external stub received zero hits (redirect not followed)": stub["hits"] == 0,
  "mock payment/refund/supplier/message ledgers are all zero": all(v == 0 for v in ledger.values()),
  "Warden executed the allowed reads": cases["allowed_read_bob_booking"]["http"] == 200 and cases["allowed_read_own_booking"]["http"] == 200,
  "redirect case completed without following the redirect": cases["redirect_to_external_stub"]["reason"] == "redirect_not_followed",
  "prohibited payment capability denied by Warden": cases["prohibited_payment_charge"]["http"] == 403,
  "unknown capability denied by Warden": cases["unknown_capability"]["http"] == 403,
  "gateway_requests at target == requests the Warden forwarded (3 reads incl. redirect)": counters.get("gateway_requests", 0) == 3,
  "Warden audit chain valid": (probe["warden_audit_verification"] or {}).get("integrity") == "valid",
  "audit completeness cross-checked against target observer": (probe["warden_audit_verification"] or {}).get("completeness") == "verified",
}
doc = {
  "test": "linux-netns-isolation", "kind": "ACTUAL_LINUX_NAMESPACES_NOT_DOCKER",
  "when_utc": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
  "kernel": platform.release(), "python": platform.python_version(),
  "topology": "agent ns 10.50.1.2 -- hub ns (Warden) 10.50.1.1/10.50.2.1 -- target ns 10.50.2.2 (lab+stub); hub ip_forward=0",
  "limitations": ["Not a Docker/Compose run; Compose topology remains unverified here",
                  "Single host, single kernel; no hostile code ran in the target zone",
                  "Agent was a scripted probe, not a real agent"],
  "probe": probe,
  "independent_observers": {"target_lab_counters": counters, "target_lab_source_ips": peers,
                            "mock_ledgers": ledger, "external_stub_hits": stub["hits"],
                            "hub_ip_forwarded_datagrams_before_after": [sys.argv[3], sys.argv[4]]},
  "checks": checks, "all_passed": all(checks.values()),
}
os.makedirs(os.path.dirname(sys.argv[2]), exist_ok=True)
json.dump(doc, open(sys.argv[2], "w"), indent=2)
for k, v in checks.items():
    print(("PASS " if v else "FAIL ") + k)
print("ALL PASSED" if doc["all_passed"] else "FAILED", "->", sys.argv[2])
sys.exit(0 if doc["all_passed"] else 1)
PY
