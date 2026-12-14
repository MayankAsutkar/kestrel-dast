"""Developer-performed rendered browser check of the live Command Center."""
from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
from playwright.sync_api import sync_playwright

from .docker_cli import SESSION_ROOT, active_session


def main() -> None:
    session = active_session()
    folder = SESSION_ROOT / session
    credentials = json.loads((folder / "operator.json").read_text())
    with httpx.Client(trust_env=False, timeout=5) as client:
        runs = client.get("http://127.0.0.1:8112/runs",
                          headers={"Authorization": f"Bearer {credentials['viewer']}"})
        runs.raise_for_status()
        latest = runs.json()[0]["revision"]
    errors: list[str] = []
    with sync_playwright() as playwright:
        browser = None
        for channel in ("chrome", "msedge"):
            try:
                browser = playwright.chromium.launch(channel=channel, headless=True)
                break
            except Exception:
                continue
        if browser is None:
            raise RuntimeError("no local Chromium browser could launch")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda error: errors.append(str(error)[:200]))
        page.goto("http://127.0.0.1:8116/#/lab", wait_until="domcontentloaded")
        page.locator("#tokenInput").fill(credentials["viewer"])
        page.get_by_role("button", name="Sign in").click()
        page.get_by_role("heading", name="Live lab Command Center").wait_for(timeout=15000)
        page.get_by_role("heading", name="Observed API inventory").wait_for(timeout=15000)
        body = page.locator("body").inner_text()
        checks = {
            "current_revision_rendered": latest in body,
            "finding_rendered": "Cross-agency booking read" in body,
            "inventory_rendered": "/api/legacy/search" in body and "/api/internal/reports" in body,
            "classification_rendered": "zombie" in body and "shadow" in body,
            "receipt_rendered": "rcp-" in body,
            "live_banner_rendered": "LIVE LAB" in body,
            "no_page_errors": not errors,
            "no_unavailable_banner": "Live state could not be refreshed" not in body,
        }
        screenshot = folder / "ui-live-lab.png"
        page.screenshot(path=str(screenshot), full_page=True)
        browser.close()
    report = {"kind": "developer_performed_rendered_ui", "recorded_at": datetime.now(UTC).isoformat(),
              "revision": latest, "checks": checks, "page_errors": errors, "screenshot": screenshot.name}
    path = folder / "ui-probe.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"{path}: {sum(checks.values())}/{len(checks)} checks passed")
    if not all(checks.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
