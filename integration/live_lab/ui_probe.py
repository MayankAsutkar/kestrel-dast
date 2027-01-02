"""Developer-performed browser validation of every live Product presentation route."""

from __future__ import annotations

import argparse
import json
import re
from datetime import UTC, datetime

import httpx
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from .docker_cli import SESSION_ROOT, active_session
from .evidence_contract import (
    PROBE_KIND,
    SAFE_ID_RE,
    load_session_provenance,
    sha256_file,
)

ROUTES = {
    "overview": "Command Center",
    "onboarding": "Targets & Runs",
    "inventory": "API Inventory",
    "graph": "Knowledge Graph",
    "deployments": "Deployment Intelligence",
    "plan": "Test Plan",
    "scan": "Activity Timeline",
    "replay": "Mission Replay",
    "findings": "Findings",
    "warden": "Warden Safety Center",
    "cost": "Budget & Cost",
    "reports": "Reports",
    "retest": "Retest History",
    "evaluation": "Evaluation & Business Value",
    "lab": "Live Lab",
    "challenge": "Blind Challenge",
}
# Live Lab and Blind Challenge stay reachable by URL but are not listed in the sidebar.
NAV_ROUTES = [route for route in ROUTES if route not in ("lab", "challenge")]
# Sidebar labels that differ from the page heading.
NAV_LABELS = {"evaluation": "Evaluation"}


def expected_heading(route: str, runs: list) -> str:
    # The report is titled with the run it reports on (the latest deployment by default).
    if route == "reports" and runs:
        return f"Run report · {runs[0]['revision']}"
    return ROUTES[route]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--direct-demo", action="store_true")
    args = parser.parse_args()
    console_base = (
        "http://127.0.0.1:8116/index.html"
        if args.direct_demo
        else "http://127.0.0.1:8116"
    )
    session = active_session()
    folder = SESSION_ROOT / session
    credentials = json.loads((folder / "operator.json").read_text())
    headers = {"Authorization": f"Bearer {credentials['viewer']}"}
    with httpx.Client(trust_env=False, timeout=5) as client:
        runs_response = client.get("http://127.0.0.1:8112/runs", headers=headers)
        findings_response = client.get(
            "http://127.0.0.1:8112/findings", headers=headers
        )
        runs_response.raise_for_status()
        findings_response.raise_for_status()
        runs = runs_response.json()
        findings = findings_response.json()
    revision = runs[0]["revision"] if runs else "no-run"
    if not SAFE_ID_RE.fullmatch(revision):
        raise ValueError(f"unsafe revision identifier: {revision!r}")
    provenance = load_session_provenance(folder, expected_session=session)
    errors: list[str] = []
    requests: list[str] = []
    checks: dict[str, bool] = {}
    headings: dict[str, str] = {}
    screenshots: dict[str, str] = {}
    screenshot_sha256: dict[str, str] = {}

    def capture(key: str, filename: str) -> None:
        target = folder / filename
        page.screenshot(path=str(target), full_page=True)
        screenshots[key] = filename
        screenshot_sha256[key] = sha256_file(target)

    with sync_playwright() as playwright:
        last_error = None
        for channel in ("chrome", "msedge"):
            try:
                browser = playwright.chromium.launch(channel=channel, headless=True)
                break
            except PlaywrightError as exc:
                last_error = exc
        else:
            raise RuntimeError("no local Chromium browser could launch") from last_error
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda error: errors.append(str(error)[:200]))
        page.on(
            "console",
            lambda message: (
                errors.append(message.text[:200]) if message.type == "error" else None
            ),
        )
        page.on(
            "response",
            lambda response: (
                requests.append(f"{response.status} {response.url.split('8116')[-1]}")
                if "/api/" in response.url
                else None
            ),
        )
        page.on(
            "requestfailed",
            lambda request: requests.append(f"FAILED {request.url.split('8116')[-1]}"),
        )
        page.goto("http://127.0.0.1:8116/", wait_until="domcontentloaded")
        if args.direct_demo:
            page.wait_for_url("**/landing.html", timeout=15000)
            page.locator(".headerCta").wait_for(timeout=10000)
            page.wait_for_function(
                "document.querySelector('.headerCta')?.getAttribute('href') === '/index.html#/overview'"
            )
            page.locator(".headerCta").click()
            page.get_by_role("heading", name="Command Center", exact=True).wait_for(
                timeout=15000
            )
            checks["direct_demo_landing_opens_console"] = (
                page.locator("#tokenInput").count() == 0
            )
        else:
            page.wait_for_url("**/landing.html", timeout=15000)
            checks["signed_out_root_redirects_to_landing"] = page.url.endswith(
                "/landing.html"
            )
            page.goto("http://127.0.0.1:8116/#/login", wait_until="domcontentloaded")
            page.locator("#tokenInput").fill(credentials["viewer"])
            page.get_by_role("button", name="Sign in").click()
        page.get_by_role("heading", name="Command Center", exact=True).wait_for(
            timeout=15000
        )
        checks["default_command_center"] = (
            page.locator("#content h1").inner_text() == "Command Center"
        )
        nav_labels = [
            re.sub(r"^\s*\d+\s*", "", label).strip()
            for label in page.locator("#nav a").all_text_contents()
        ]
        checks["full_navigation"] = nav_labels == [
            NAV_LABELS.get(route, ROUTES[route]) for route in NAV_ROUTES
        ]
        checks["desktop_sidebar_fits"] = page.locator("#nav").evaluate(
            "nav => nav.scrollHeight <= nav.clientHeight"
        )
        checks["sidebar_routes"] = page.locator("#nav a").evaluate_all(
            "nodes => nodes.map(node => node.getAttribute('href'))"
        ) == [f"#/{route}" for route in NAV_ROUTES]
        checks["presentation_link_removed"] = (
            page.locator('a[href*="presentation"]').count() == 0
        )
        page.keyboard.press("Control+k")
        page.get_by_role("searchbox", name="Search commands").fill("Judge Presentation")
        checks["presentation_search_removed"] = (
            page.locator("#commandPalette a").count() == 0
        )
        page.keyboard.press("Escape")
        checks["live_origin"] = page.locator("#originBanner").is_hidden()
        for route in ROUTES:
            heading = expected_heading(route, runs)
            page.goto(f"{console_base}/#/{route}", wait_until="domcontentloaded")
            try:
                page.get_by_role("heading", name=heading, exact=True).wait_for(
                    timeout=15000
                )
            except Exception as exc:
                detail = page.locator("#content").inner_text()[:300]
                state = page.evaluate(
                    "async () => { const m = await import('/js/app.js'); return {token: m.state.token, route: m.state.route.page, authenticated: m.state.session.authenticated}; }"
                )
                raise RuntimeError(
                    f"route {route} did not render at {page.url}: {detail}; state: {state}; browser errors: {errors}; requests: {requests[-20:]}"
                ) from exc
            actual = page.locator("#content h1").first.inner_text()
            headings[route] = actual
            body = page.locator("#content").inner_text()
            checks[f"route_{route}"] = (
                actual == heading and "Page failed to load" not in body
            )
            checks[f"origin_{route}"] = page.locator("#originBanner").is_hidden()
            if route == "inventory" and runs:
                observed = runs[0]["detail"].get("inventory", [])
                checks["inventory_matches_acquired"] = all(
                    item["path"] in body for item in observed
                )
                capture("inventory", f"ui-inventory-{revision}.png")
            if route == "overview" and runs:
                checks["current_revision_matches_acquired"] = (
                    runs[0]["revision"] in body
                )
            if route == "lab" and runs:
                tests = runs[0]["detail"].get("tests", [])
                planned = runs[0]["detail"].get("planned_checks")
                checks["selected_checks_match_acquired"] = (
                    bool(tests) and f"{len(tests)} of {planned} reviewed checks" in body
                )
            if route == "deployments":
                checks["deployment_revisions_match_acquired"] = all(
                    item["revision"] in body for item in runs
                )
            if route == "graph" and runs:
                # Node labels are shortened on screen; each node's <title> holds the full ID.
                titles = set(page.locator("svg.labGraph title").all_text_contents())
                checks["graph_evidence_matches_acquired"] = all(
                    item["evidence_ref"] in titles
                    for item in runs[0]["detail"].get("inventory", [])
                    if item.get("evidence_ref")
                )
            if route == "warden" and runs:
                checks["warden_receipts_match_acquired"] = all(
                    item["receipt_id"] in body
                    for item in runs[0]["detail"].get("receipts", [])
                )
            if route == "cost" and runs:
                count = runs[0]["detail"].get("metrics", {}).get("request_count")
                checks["request_count_matches_acquired"] = count is not None and bool(
                    re.search(rf"Warden requests\s+{count}\b", body, re.IGNORECASE)
                )
            if route == "retest" and runs:
                checks["retests_match_acquired"] = all(
                    item["title"] in body
                    for run in runs
                    for item in run["detail"].get("findings", [])
                    if item.get("status") == "resolved"
                )
            if route == "findings":
                checks["findings_match_acquired"] = all(
                    item["title"] in body for item in findings
                )
                checks["finding_row_count"] = page.locator(
                    "#content table tbody tr"
                ).count() == max(len(findings), 1)
            if route == "challenge":
                checks["challenge_expected_hidden"] = (
                    "Hidden from Kestrel" in body or "No challenge selected" in body
                )
                capture("challenge", f"ui-challenge-{revision}.png")
            if route == "overview":
                capture("command_center", f"ui-command-center-{revision}.png")
        if findings:
            fid = findings[0]["finding_id"]
            page.goto(
                f"http://127.0.0.1:8116/#/finding?id={fid}",
                wait_until="domcontentloaded",
            )
            page.locator("#content h1").wait_for(timeout=15000)
            checks["finding_detail"] = (
                page.locator("#content h1").inner_text() == findings[0]["title"]
            )
        page.goto(f"{console_base}/#/overview", wait_until="domcontentloaded")
        page.get_by_role("heading", name="Command Center", exact=True).wait_for(
            timeout=15000
        )
        page.get_by_role("navigation", name="Pages").get_by_role(
            "link", name="API Inventory"
        ).click()
        page.get_by_role("heading", name="API Inventory").wait_for(timeout=15000)
        checks["sidebar_link_navigation"] = page.url.endswith("#/inventory")
        if len(runs) > 1:
            selected = runs[1]
            page.locator("#runInput").fill(selected["run_id"])
            page.get_by_role("button", name="Open run").click()
            page.get_by_role("navigation", name="Pages").get_by_role(
                "link", name="Deployment Intelligence"
            ).click()
            page.get_by_role("heading", name="Deployment Intelligence").wait_for(
                timeout=15000
            )
            checks["selected_run_persists"] = (
                f"run={selected['run_id']}" in page.url
                and selected["run_id"] in page.locator("#content").inner_text()
            )
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(f"{console_base}/#/overview", wait_until="domcontentloaded")
        page.locator("#content h1").wait_for(timeout=15000)
        checks["mobile_command_center"] = (
            page.locator("#content h1").inner_text() == "Command Center"
        )
        capture("mobile_command_center", f"ui-mobile-{revision}.png")
        page.goto(f"{console_base}/#/challenge", wait_until="domcontentloaded")
        page.get_by_role("heading", name="Blind Challenge", exact=True).wait_for(
            timeout=15000
        )
        checks["mobile_challenge"] = (
            page.locator("#content h1").inner_text() == "Blind Challenge"
        )
        checks["mobile_challenge_no_page_overflow"] = page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )
        capture("mobile_challenge", f"ui-challenge-mobile-{revision}.png")
        for static_page in ("landing.html", "demo.html"):
            response = page.goto(
                f"http://127.0.0.1:8116/{static_page}", wait_until="domcontentloaded"
            )
            checks[f"static_{static_page}"] = (
                response is not None
                and response.status == 200
                and page.locator("h1").count() > 0
            )
        response = page.request.get("http://127.0.0.1:8116/presentation.html")
        checks["presentation_route_removed"] = (
            response is not None and response.status == 404
        )
        page.goto("http://127.0.0.1:8116/#/overview", wait_until="domcontentloaded")
        if args.direct_demo:
            page.locator("#authBox").get_by_text("Local demo").wait_for(timeout=10000)
            checks["direct_demo_access_labeled"] = (
                page.get_by_role("button", name="Sign out").count() == 0
            )
        else:
            page.get_by_role("button", name="Sign out").click()
            page.wait_for_url("**/landing.html", timeout=10000)
            after = page.request.get("http://127.0.0.1:8116/api/lab/runs")
            checks["logout_auth_gate"] = (
                page.url.endswith("/landing.html") and after.status == 401
            )
        checks["no_browser_errors"] = not errors
        browser.close()
    report = {
        "kind": "developer_direct_demo_route_probe" if args.direct_demo else PROBE_KIND,
        "session": session,
        "recorded_at": datetime.now(UTC).isoformat(),
        "revision": runs[0]["revision"] if runs else None,
        "implementation": provenance["implementation"],
        "checks": checks,
        "headings": headings,
        "sidebar_entries": nav_labels,
        "browser_errors": errors,
        "screenshots": screenshots,
        "screenshot_sha256": screenshot_sha256,
    }
    prefix = "ui-direct-demo" if args.direct_demo else "ui-probe"
    path = folder / f"{prefix}-{revision}.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"{path}: {sum(checks.values())}/{len(checks)} checks passed")
    if not all(checks.values()):
        print(json.dumps({k: v for k, v in checks.items() if not v}, indent=2))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
