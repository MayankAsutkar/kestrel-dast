"""Developer-performed browser validation of every live Product presentation route."""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime

import httpx
from playwright.sync_api import sync_playwright

from .docker_cli import SESSION_ROOT, active_session


ROUTES = {
    "lab": "Live Lab", "overview": "Command Center", "onboarding": "Targets & runs",
    "scan": "Activity Timeline", "deployments": "Deployment intelligence",
    "inventory": "API Inventory", "graph": "Knowledge Graph", "findings": "Findings",
    "retest": "Retest history", "replay": "Mission Replay", "warden": "Warden Safety Center",
    "cost": "Budget & Cost", "reports": "Reports", "candidate": "Synthetic candidate",
}


def main() -> None:
    session = active_session()
    folder = SESSION_ROOT / session
    credentials = json.loads((folder / "operator.json").read_text())
    headers = {"Authorization": f"Bearer {credentials['viewer']}"}
    with httpx.Client(trust_env=False, timeout=5) as client:
        runs_response = client.get("http://127.0.0.1:8112/runs", headers=headers)
        findings_response = client.get("http://127.0.0.1:8112/findings", headers=headers)
        runs_response.raise_for_status()
        findings_response.raise_for_status()
        runs = runs_response.json()
        findings = findings_response.json()
    revision = runs[0]["revision"] if runs else "no-run"
    errors: list[str] = []
    checks: dict[str, bool] = {}
    headings: dict[str, str] = {}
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
        page.on("console", lambda message: errors.append(message.text[:200]) if message.type == "error" else None)
        page.goto("http://127.0.0.1:8116/#/lab", wait_until="domcontentloaded")
        page.locator("#tokenInput").fill(credentials["viewer"])
        page.get_by_role("button", name="Sign in").click()
        page.locator("#content h1").wait_for(timeout=15000)
        checks["full_navigation"] = page.locator("#nav a").count() == len(ROUTES)
        checks["live_origin"] = "LIVE LAB" in page.locator("#originBanner").inner_text()
        for route, heading in ROUTES.items():
            page.goto(f"http://127.0.0.1:8116/#/{route}", wait_until="domcontentloaded")
            page.locator("#content h1").wait_for(timeout=15000)
            actual = page.locator("#content h1").first.inner_text()
            headings[route] = actual
            body = page.locator("#content").inner_text()
            checks[f"route_{route}"] = actual == heading and "Page failed to load" not in body
            checks[f"origin_{route}"] = "LIVE LAB" in page.locator("#originBanner").inner_text()
            if route == "inventory" and runs:
                observed = runs[0]["detail"].get("inventory", [])
                checks["inventory_matches_acquired"] = all(item["path"] in body for item in observed)
                page.screenshot(path=str(folder / f"ui-inventory-{revision}.png"), full_page=True)
            if route == "overview" and runs:
                checks["current_revision_matches_acquired"] = runs[0]["revision"] in body
            if route == "lab" and runs:
                checks["selected_checks_match_acquired"] = all(
                    item["plan_id"] in body for item in runs[0]["detail"].get("tests", []))
            if route == "deployments":
                checks["deployment_revisions_match_acquired"] = all(item["revision"] in body for item in runs)
            if route == "graph" and runs:
                checks["graph_evidence_matches_acquired"] = all(
                    item["evidence_ref"] in body for item in runs[0]["detail"].get("inventory", [])
                    if item.get("evidence_ref"))
            if route == "warden" and runs:
                checks["warden_receipts_match_acquired"] = all(
                    item["receipt_id"] in body for item in runs[0]["detail"].get("receipts", []))
            if route == "cost" and runs:
                count = runs[0]["detail"].get("metrics", {}).get("request_count")
                checks["request_count_matches_acquired"] = count is not None and bool(
                    re.search(rf"Warden requests\s+{count}\b", body))
            if route == "retest" and runs:
                checks["retests_match_acquired"] = all(
                    item["title"] in body for run in runs for item in run["detail"].get("findings", [])
                    if item.get("status") == "resolved")
            if route == "findings":
                checks["findings_match_acquired"] = all(item["title"] in body for item in findings)
                checks["finding_row_count"] = page.locator("#content table tbody tr").count() == max(len(findings), 1)
            if route == "candidate":
                checks["candidate_separate"] = "intentionally unavailable in LIVE LAB mode" in body
            if route == "overview":
                page.screenshot(path=str(folder / f"ui-command-center-{revision}.png"), full_page=True)
        if findings:
            fid = findings[0]["finding_id"]
            page.goto(f"http://127.0.0.1:8116/#/finding?id={fid}", wait_until="domcontentloaded")
            page.locator("#content h1").wait_for(timeout=15000)
            checks["finding_detail"] = page.locator("#content h1").inner_text() == findings[0]["title"]
        page.goto("http://127.0.0.1:8116/#/overview", wait_until="domcontentloaded")
        page.get_by_role("navigation", name="Pages").get_by_role("link", name="API Inventory").click()
        page.get_by_role("heading", name="API Inventory").wait_for(timeout=15000)
        checks["sidebar_link_navigation"] = page.url.endswith("#/inventory")
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto("http://127.0.0.1:8116/#/overview", wait_until="domcontentloaded")
        page.locator("#content h1").wait_for(timeout=15000)
        checks["mobile_command_center"] = page.locator("#content h1").inner_text() == "Command Center"
        page.screenshot(path=str(folder / f"ui-mobile-{revision}.png"), full_page=True)
        for static_page in ("landing.html", "demo.html", "presentation.html"):
            response = page.goto(f"http://127.0.0.1:8116/{static_page}", wait_until="domcontentloaded")
            checks[f"static_{static_page}"] = response is not None and response.status == 200 and page.locator("h1").count() > 0
            if static_page == "presentation.html":
                checks["presentation_replay_label"] = "SYNTHETIC PRESENTATION" in page.locator("body").inner_text()
        page.goto("http://127.0.0.1:8116/#/overview", wait_until="domcontentloaded")
        page.get_by_role("button", name="Sign out").click()
        page.locator("#tokenInput").wait_for(state="visible", timeout=10000)
        checks["logout_auth_gate"] = page.locator("#tokenInput").is_visible()
        checks["no_browser_errors"] = not errors
        browser.close()
    report = {"kind": "developer_performed_product_route_probe", "recorded_at": datetime.now(UTC).isoformat(),
              "revision": runs[0]["revision"] if runs else None, "checks": checks, "headings": headings,
              "browser_errors": errors}
    path = folder / f"ui-probe-{revision}.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"{path}: {sum(checks.values())}/{len(checks)} checks passed")
    if not all(checks.values()):
        print(json.dumps({k: v for k, v in checks.items() if not v}, indent=2))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
