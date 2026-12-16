"""Single-worker Render launcher. Only the public Product accepts browser traffic."""

import hashlib
import hmac
import json
import os
import re
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import NamedTemporaryFile

import uvicorn
from starlette.responses import JSONResponse

PORTS = {"controller": 8101, "discovery": 8102, "verification": 8103, "warden": 8104}
PEERS = ("discovery", "verification", "warden")
DATA = Path("/var/data")
GOOGLE = {
    "GOOGLE_OAUTH_ENABLED",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "GOOGLE_REDIRECT_URI",
    "GOOGLE_SUBJECT_TOKENS",
}


def secret(name):
    value = os.environ[name]
    if not re.fullmatch("[A-Za-z0-9_-]{43,128}", value):
        raise ValueError("Expected an independent random service credential")
    return value


def internal(name):
    host = os.environ[f"KESTREL_{name.upper()}_HOST"]
    if not re.fullmatch(r"kestrel-stage-" + name + r"(?:-[a-z0-9]{1,24})?", host):
        raise ValueError("Use the service's private Render hostname")
    return f"http://{host}:{PORTS[name]}"


class HealthOnly:
    """Keep the native peer readiness response, including 503 and error bodies."""

    def __init__(self, app, token, shutdown=None):
        self.app = app
        self.header = b"Bearer " + token.encode()
        self.shutdown = shutdown

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan" and self.shutdown is not None:
            try:
                return await self.app(scope, receive, send)
            finally:
                self.shutdown()
        if scope["type"] == "http":
            headers = [v for k, v in scope["headers"] if k.lower() == b"authorization"]
            if (
                scope["method"] != "GET"
                or scope["path"] != "/v1/health"
                or scope["query_string"]
                or len(headers) != 1
                or not hmac.compare_digest(headers[0], self.header)
            ):
                return await JSONResponse({"denied": True}, status_code=403)(
                    scope, receive, send
                )
        return await self.app(scope, receive, send)


def peer(name, root):
    token = secret("KESTREL_SERVICE_TOKEN")
    record = {
        "principal_id": "health",
        "targets": [],
        "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
    }
    if name == "discovery":
        from discovery.api import create_app

        app = create_app()
    elif name == "verification":
        from verification.api import create_app

        os.environ["KESTREL_SERVICE_TOKENS"] = json.dumps([{**record, "runs": []}])
        app = create_app(enable_p1_mock=False, integrated_policy_approved=False)
    elif name == "warden":
        from warden.api import create_app
        from warden.service import Settings

        key = secret("KESTREL_WARDEN_ANCHOR_KEY")
        if token == key:
            raise ValueError("Separate Warden key required")
        with NamedTemporaryFile(mode="w", delete=False) as handle:
            json.dump({"principals": [{**record, "roles": ["viewer"]}]}, handle)
        try:
            app = create_app(
                replace(
                    Settings.from_env(),
                    anchor_dir=str(root / "anchor"),
                    policy_file="/app/no-policy",
                    principals_file=handle.name,
                )
            )
        finally:
            Path(handle.name).unlink()
        return HealthOnly(app, token, app.state.svc.store.close)
    else:
        raise ValueError("Unknown service")
    return HealthOnly(app, token)


def product(root, transport=None):
    from server.accounts import Accounts
    from server.app import create_app
    from server.config import load_settings

    host = os.environ["RENDER_EXTERNAL_HOSTNAME"]
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,61}[a-z0-9]\.onrender\.com", host):
        raise ValueError("Expected Render Product hostname")
    settings = replace(
        load_settings({**os.environ, "KESTREL_CONTROLLER_URL": internal("controller")}),
        staging_origin="https://" + host,
    )
    mapping = settings.google_subject_tokens
    if (
        not settings.google_oauth_enabled
        or len(mapping) > 256
        or any(not re.fullmatch("[A-Za-z0-9_-]{43,128}", v) for v in mapping.values())
    ):
        raise ValueError("Expected enrolled Google identities and strong tokens")
    accounts = Accounts(
        root / "accounts.sqlite3", os.environ["KESTREL_ADMIN_SUB"], mapping
    )
    return create_app(settings, transport=transport, accounts=accounts)


def configure(name, root):
    allowed = {
        "product": GOOGLE | {"KESTREL_CONTROLLER_HOST", "KESTREL_ADMIN_SUB"},
        "controller": {"KESTREL_STAGING_CATALOG", "KESTREL_IDENTITIES"}
        | {
            f"KESTREL_{p.upper()}_{field}" for p in PEERS for field in ("HOST", "TOKEN")
        },
        "discovery": {"KESTREL_SERVICE_TOKEN"},
        "verification": {"KESTREL_SERVICE_TOKEN"},
        "warden": {"KESTREL_SERVICE_TOKEN", "KESTREL_WARDEN_ANCHOR_KEY"},
    }[name]
    if any(
        k.startswith(("KESTREL_", "GOOGLE_", "UVICORN_")) and k not in allowed
        for k in os.environ
    ):
        raise ValueError("Unexpected staging configuration")
    if os.getenv("WEB_CONCURRENCY", "1") != "1":
        raise ValueError("Single worker only")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with NamedTemporaryFile(dir=root):
        pass
    os.environ.update(
        KESTREL_MODE="integrated",
        KESTREL_CONTRACT_VERSION="1.0",
        KESTREL_STATE_DIR=str(root),
        KESTREL_REVISION=os.getenv("RENDER_GIT_COMMIT", "unknown"),
    )
    if name == "controller":
        tokens = {secret(f"KESTREL_{p.upper()}_TOKEN") for p in PEERS}
        if len(tokens) != 3 or tokens.intersection(
            json.loads(os.environ["KESTREL_IDENTITIES"])
        ):
            raise ValueError("Reused credential")
        os.environ["KESTREL_READ_ONLY_STAGING"] = "1"
        for p in PEERS:
            os.environ[f"KESTREL_{p.upper()}_URL"] = internal(p)


def main(name):
    os.umask(0o077)
    if not any(
        line.split()[4] == str(DATA)
        for line in Path("/proc/self/mountinfo").read_text().splitlines()
    ):
        raise ValueError("Persistent volume missing")
    root = DATA / name
    configure(name, root)
    if name == "product":
        app = product(root)
    elif name == "controller":
        from controller.api import app
    else:
        app = peer(name, root)
    port = int(os.environ.get("PORT", "10000")) if name == "product" else PORTS[name]
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=port,
        workers=1,
        proxy_headers=False,
        access_log=False,
        ws="none",
        timeout_graceful_shutdown=20,
    )


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Exception as error:  # noqa: BLE001 - startup errors may include secrets
        raise SystemExit(
            f"Staging startup failed ({type(error).__name__}). Check volume and configuration."
        ) from None
