"""Measure first rendered finding after the fixed V1-to-V2 lab deployment."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import UTC, datetime

import httpx
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from .docker_cli import ROOT, SESSION_ROOT, active_session


def main() -> None:
    folder = SESSION_ROOT / active_session()
    credentials = json.loads((folder / "operator.json").read_text())
    with httpx.Client(
        base_url="http://127.0.0.1:8112", trust_env=False, timeout=5
    ) as client:
        headers = {"Authorization": f"Bearer {credentials['viewer']}"}
        runs = client.get("/runs", headers=headers)
        runs.raise_for_status()
        if (
            len(runs.json()) != 1
            or runs.json()[0]["revision"] != "lab-rev-1"
            or runs.json()[0]["status"] != "completed"
        ):
            raise RuntimeError(
                "presentation probe requires a fresh completed V1 session"
            )
        with sync_playwright() as playwright:
            last_error = None
            for channel in ("chrome", "msedge"):
                try:
                    browser = playwright.chromium.launch(channel=channel, headless=True)
                    break
                except PlaywrightError as exc:
                    last_error = exc
            else:
                raise RuntimeError(
                    "no local Chromium browser could launch"
                ) from last_error
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto("http://127.0.0.1:8116/#/lab", wait_until="domcontentloaded")
                page.locator("#tokenInput").fill(credentials["viewer"])
                page.get_by_role("button", name="Sign in").click()
                page.get_by_role("heading", name="Live lab Command Center").wait_for(
                    timeout=15000
                )
                if "Cross-agency booking read" in page.locator("body").inner_text():
                    raise RuntimeError("baseline already displays the finding")
                deployed = subprocess.run(
                    [sys.executable, "-m", "integration.live_lab.docker_cli", "v2"],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=True,
                )
                event = json.loads(deployed.stdout.strip().splitlines()[-1])
                deadline = time.monotonic() + 30
                presented_at = None
                while time.monotonic() < deadline:
                    if "Cross-agency booking read" in page.locator("body").inner_text():
                        presented_at = datetime.now(UTC)
                        break
                    page.wait_for_timeout(50)
                if presented_at is None:
                    raise RuntimeError("finding was not rendered within 30 seconds")
            finally:
                browser.close()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            response = client.get(f"/runs/{event['run_id']}", headers=headers)
            response.raise_for_status()
            detail = response.json()
            if detail["state"] == "completed":
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("V2 run did not complete after presentation")
    t0 = datetime.fromisoformat(detail["timestamps"]["T0"])
    t5 = datetime.fromisoformat(detail["timestamps"]["T5"])
    if presented_at < t5 or not any(
        f["category"] == "access_control" for f in detail["findings"]
    ):
        raise RuntimeError("rendered finding lacks completed verification")
    report = {
        "kind": "developer_performed_browser_presentation_latency",
        "run_id": event["run_id"],
        "revision": event["revision"],
        "T0_deployment_received": t0.isoformat(),
        "T5_first_finding_verified": t5.isoformat(),
        "T6_first_finding_observed_in_dom": presented_at.isoformat(),
        "change_to_verification_ms": round((t5 - t0).total_seconds() * 1000, 3),
        "verification_to_presentation_ms": round(
            (presented_at - t5).total_seconds() * 1000, 3
        ),
        "change_to_presentation_ms": round(
            (presented_at - t0).total_seconds() * 1000, 3
        ),
        "observation_method": "headless Chromium DOM poll at 50 ms; Command Center refreshes every 2 s",
    }
    path = folder / "presentation.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"{path}: change-to-presentation {report['change_to_presentation_ms']} ms")


if __name__ == "__main__":
    main()
