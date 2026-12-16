"""Build and boot five isolated images using disposable test credentials and disks."""

import hashlib
import json
import os
import secrets
import subprocess
from contextlib import ExitStack

from deployment.staging import PEERS

network = "kestrel-ci-" + secrets.token_hex(6)
roles = (*PEERS, "controller", "product")


def docker(*args, env=None, check=True):
    return subprocess.run(["docker", *args], check=check, env=env)


def remove(*args):
    docker(*args, check=False)


probe = """
import http.client,json,os,time
def get(host,port,path,headers):
    c=http.client.HTTPConnection(host,port,timeout=5)
    c.request("GET",path,headers=headers)
    r=c.getresponse()
    return r.status,json.loads(r.read())
for i in range(40):
    try:
        code,body=get("localhost",10000,"/livez",{"Host":os.environ["RENDER_EXTERNAL_HOSTNAME"]})
        if code==200 and body=={"connected":True,"execution_ready":False}:
            break
    except OSError:
        pass
    time.sleep(1)
else: raise RuntimeError("Product unavailable")
token=json.loads(os.environ["GOOGLE_SUBJECT_TOKENS"])["demo"]
for i in range(20):
    status,workspace=get("kestrel-stage-controller",8101,"/v1/staging/workspace",{"Authorization":"Bearer "+token})
    assert status==200 and workspace["data"]["revisions"][0]["workspace"]=="alpha"
    if workspace["data"]["services"]=={"discovery":"unavailable","verification":"blocked","warden":"unavailable"}:
        break
    time.sleep(1)
else: raise RuntimeError("Invalid readiness")
assert get("localhost",10000,"/v1/staging/workspace",{"Host":os.environ["RENDER_EXTERNAL_HOSTNAME"]})[0]==404
assert os.getuid()==10001
"""
private = """
import http.client,os,time,sys
for i in range(30):
    try:
        c=http.client.HTTPConnection("localhost",int(sys.argv[1]),timeout=2)
        c.request("GET","/v1/health",headers={"Authorization":"Bearer "+os.environ["KESTREL_SERVICE_TOKEN"]})
        r=c.getresponse()
        assert r.status==int(sys.argv[2])
        break
    except OSError:
        time.sleep(1)
else: raise RuntimeError("Private service missing")
assert os.getuid()==10001
"""


def main():
    hosts = {r: "kestrel-stage-" + r for r in roles}
    names = {r: network + "-" + r for r in roles}
    tokens = {r: secrets.token_urlsafe(32) for r in PEERS}
    users = {s: secrets.token_urlsafe(32) for s in ("admin", "demo")}
    env = {r: {"KESTREL_SERVICE_TOKEN": tokens[r]} for r in PEERS}
    env["warden"]["KESTREL_WARDEN_ANCHOR_KEY"] = secrets.token_hex(32)
    env["controller"] = {
        "KESTREL_IDENTITIES": json.dumps(
            {
                token: {
                    "identity_ref": "google-" + hashlib.sha256(s.encode()).hexdigest(),
                    "targets": [] if s == "admin" else ["alpha"],
                    "roles": ["viewer"],
                }
                for s, token in users.items()
            }
        ),
        "KESTREL_STAGING_CATALOG": json.dumps(
            [{"workspace": "alpha", "revision": "r1", "endpoints": []}]
        ),
    }
    for role in PEERS:
        env["controller"][f"KESTREL_{role.upper()}_TOKEN"] = tokens[role]
        env["controller"][f"KESTREL_{role.upper()}_HOST"] = hosts[role]
    domain = "kestrel-stage-product.onrender.com"
    env["product"] = {
        "GOOGLE_OAUTH_ENABLED": "true",
        "GOOGLE_CLIENT_ID": "offline",
        "GOOGLE_CLIENT_SECRET": secrets.token_urlsafe(32),
        "GOOGLE_SUBJECT_TOKENS": json.dumps(users),
        "RENDER_EXTERNAL_HOSTNAME": domain,
        "GOOGLE_REDIRECT_URI": f"https://{domain}/auth/google/callback",
        "KESTREL_ADMIN_SUB": "admin",
        "KESTREL_CONTROLLER_HOST": hosts["controller"],
    }
    with ExitStack() as stack:
        docker("network", "create", "--internal", network)
        stack.callback(remove, "network", "rm", network)
        for role, name in names.items():
            docker("build", "-t", name, "-f", f"deployment/{role}.Dockerfile", ".")
            stack.callback(remove, "image", "rm", name)
            docker("volume", "create", name)
            stack.callback(remove, "volume", "rm", name)
            docker(
                "run",
                "-d",
                "--name",
                name,
                "--network",
                network,
                "--network-alias",
                hosts[role],
                "-v",
                name + ":/var/data",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                *(arg for key in env[role] for arg in ("-e", key)),
                name,
                env={**os.environ, **env[role]},
            )
            stack.callback(remove, "rm", "-f", name)
            if role in PEERS:
                docker(
                    "exec",
                    name,
                    "python",
                    "-c",
                    private,
                    str(8102 + PEERS.index(role)),
                    "200" if role == "verification" else "503",
                )
        product = names["product"]
        docker("exec", product, "python", "-c", probe)
        marker = "/var/data/product/restart-check"
        docker("exec", product, "python", "-c", f"open('{marker}','x').close()")
        docker("restart", names["controller"], product)
        docker("exec", product, "python", "-c", probe)
        docker("exec", product, "python", "-c", f"open('{marker}').close()")


if __name__ == "__main__":
    main()
