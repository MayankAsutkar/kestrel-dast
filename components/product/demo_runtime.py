"""Single-process, single-operator synthetic service. No integrated entrypoint."""

import asyncio
import os
import re
import signal
from contextlib import nullcontext
from dataclasses import replace

import uvicorn

from fixtures.controller.fixture_controller import create_fixture_app
from server.app import create_app
from server.config import ConfigError, Settings, load_settings
from server.controller_client import ControllerClient
from server.schemas import Health

FIXTURE_PORT = 8195


def configuration(env: dict[str, str]) -> Settings:
    host = env.get("RENDER_EXTERNAL_HOSTNAME", "")
    if len(host) > 253 or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host):
        raise ConfigError("Expected a single canonical Render hostname")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", env.get("KESTREL_DEMO_TOKEN", "")):
        raise ConfigError("Set a fresh, high-entropy demo operator token")
    if any(key.startswith(("KESTREL_", "GOOGLE_")) and key != "KESTREL_DEMO_TOKEN" for key in env):
        raise ConfigError("Do not mix other Kestrel or OAuth settings with the hosted fixture")
    if any(env.get(key, "1") != "1" for key in ("WEB_CONCURRENCY", "UVICORN_WORKERS")):
        raise ConfigError("The fixture requires a single worker")
    port = env.get("PORT", "10000")
    if not re.fullmatch("[0-9]{1,5}", port) or not 1024 <= int(port) <= 65535 or int(port) == FIXTURE_PORT:
        raise ConfigError("Invalid or conflicting PORT")
    # An explicit configuration prevents inherited URLs, peer credentials or mode switches.
    settings = load_settings(
        {
            "KESTREL_MODE": "standalone",
            "KESTREL_CONTROLLER_URL": f"http://127.0.0.1:{FIXTURE_PORT}",
            "KESTREL_BIND_HOST": "0.0.0.0",  # noqa: S104 - public Product only
            "KESTREL_ALLOW_NON_LOOPBACK_BIND": "1",
            "KESTREL_COOKIE_SECURE": "1",
            "KESTREL_MAX_SESSIONS": "1",
            "KESTREL_PORT": port,
            "KESTREL_REVISION": env.get("RENDER_GIT_COMMIT", "synthetic-demo"),
        }
    )
    return replace(settings, demo_origin=f"https://{host}")


def fixture_app(token: str):
    principal = {"identity_ref": "fx-demo", "roles": ["operator", "viewer", "reviewer"]}
    return create_fixture_app(tokens={token: principal}, step_seconds=0.8, simulate_revision=True)


class ManagedServer(uvicorn.Server):
    # The supervisor owns SIGINT/SIGTERM for both listeners.
    def capture_signals(self):
        return nullcontext()


def listener(app, host: str, port: int):
    return ManagedServer(
        uvicorn.Config(
            app,
            host=host,
            port=port,
            workers=1,
            proxy_headers=False,
            access_log=False,
            server_header=False,
            timeout_graceful_shutdown=6,
            ws="none",
            lifespan="on",
        )
    )


async def verify_fixture(settings: Settings):
    client = ControllerClient(settings.controller_url, 2)
    try:
        health = Health.model_validate(await client.call("GET", "/v1/health"))
        if health.mode != "standalone_fixture" or not health.ready:
            raise RuntimeError("Synthetic fixture unavailable")
    finally:
        await client.aclose()


async def supervise(settings: Settings, token: str, stop: asyncio.Event):
    fixture = listener(fixture_app(token), "127.0.0.1", FIXTURE_PORT)
    product = listener(create_app(settings), settings.bind_host, settings.port)
    servers = [fixture, product]
    tasks = []
    stopping = asyncio.create_task(stop.wait())
    try:
        for server in servers:
            if stop.is_set():
                return
            tasks.append(asyncio.create_task(server.serve()))
            async with asyncio.timeout(15):
                while not server.started:
                    if any(task.done() for task in tasks):
                        raise RuntimeError("Demo listener failed during startup")
                    if stop.is_set():
                        return
                    await asyncio.sleep(0.05)
            if server is fixture:
                await verify_fixture(settings)
        done, _ = await asyncio.wait([*tasks, stopping], return_when=asyncio.FIRST_COMPLETED)
        if stopping not in done:
            raise RuntimeError("Demo listener exited unexpectedly")
    finally:
        stopping.cancel()
        # Drain Product requests before closing their loopback dependency.
        for server, task in reversed(list(zip(servers[: len(tasks)], tasks, strict=True))):
            server.should_exit = True
            await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), timeout=10)


async def main():
    settings = configuration(dict(os.environ))
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop.set))
    await supervise(settings, os.environ["KESTREL_DEMO_TOKEN"], stop)


if __name__ == "__main__":
    asyncio.run(main())
