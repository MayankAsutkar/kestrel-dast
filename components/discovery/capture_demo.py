"""Capture a fixed read-only journey in an in-process synthetic ASGI app."""

import asyncio
import json
import tempfile
import tracemalloc
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

import httpx
from fastapi import FastAPI

from discovery.api import create_app
from discovery.normalize import Capture, normalize
from fixture_requests import envelope, payload


def fixture_app(revision):
    app = FastAPI()

    @app.get("/cards/{card_id}")
    async def card(card_id: int):
        return (
            {"title": "Demo card"}
            if revision == "one"
            else {"title": "Demo card", "format": "demo"}
        )

    @app.get("/shelves")
    async def shelves():
        return {"label": "Demo shelf"}

    return app


async def capture(revision):
    rows = []
    transport = httpx.ASGITransport(app=fixture_app(revision))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://fixture.invalid"
    ) as client:
        for index, path in enumerate(
            ("/cards/101?view=fixture", "/cards/102", "/shelves"), 1
        ):
            response = await client.get(path)
            response.raise_for_status()
            rows.append(
                dict(
                    evidence_ref=f"{revision}-{index}",
                    identity_ref="i-reader",
                    role="reader",
                    method=response.request.method,
                    path=response.request.url.raw_path.decode("ascii"),
                    field_names=sorted(response.json()),
                    observed_at=datetime.now(UTC).isoformat(),
                )
            )
    return Capture(target_ref="display", revision=revision, requests=rows)


async def run():
    timings = {}
    tracemalloc.start()
    try:
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            fixtures = workspace / "fixtures"
            fixtures.mkdir()
            started = perf_counter()
            for revision in ("one", "two"):
                corpus, unresolved = normalize(await capture(revision))
                if unresolved:
                    raise ValueError("fixture capture contains unresolved references")
                (fixtures / f"{revision}.json").write_text(
                    corpus.model_dump_json(), encoding="utf-8"
                )
            timings["capture_and_normalize_ms"] = round(
                (perf_counter() - started) * 1000, 2
            )

            transport = httpx.ASGITransport(
                app=create_app(workspace / "state", fixture_dir=fixtures)
            )
            async with httpx.AsyncClient(
                transport=transport, base_url="http://discovery.invalid"
            ) as client:

                async def post(path, data, key):
                    result = await client.post(
                        path, json=envelope(data), headers={"Idempotency-Key": key}
                    )
                    result.raise_for_status()
                    return result.json()["data"]

                started = perf_counter()
                before, after = [
                    await post(
                        "/v1/discover",
                        payload(
                            revision,
                            [f"{revision}-{index}" for index in range(1, 4)],
                            target="display",
                        ),
                        revision,
                    )
                    for revision in ("one", "two")
                ]
                timings["two_snapshot_requests_ms"] = round(
                    (perf_counter() - started) * 1000, 2
                )
                started = perf_counter()
                impact = await post(
                    "/v1/impact",
                    dict(
                        previous_snapshot_ref=before["snapshot_ref"],
                        snapshot_ref=after["snapshot_ref"],
                        ChangeEvent=dict(
                            event_id="local-fixture-revision",
                            target_ref="display",
                            revision="two",
                            previous_revision="one",
                            observed_at=after["created_at"],
                            source="deploy",
                            source_verified=False,
                            affected_refs=[],
                            evidence_refs=[],
                        ),
                    ),
                    "compare",
                )
                timings["impact_request_ms"] = round(
                    (perf_counter() - started) * 1000, 2
                )
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return dict(
        origin="read_only_synthetic_asgi_capture",
        timings=timings,
        peak_traced_python_bytes=peak,
        snapshots=[before, after],
        impact=impact,
    )


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
