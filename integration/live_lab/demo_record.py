"""Record an authenticated V1-to-V3 browser rehearsal in the ignored lab session."""

from __future__ import annotations

import json
import time

import httpx
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from .docker_cli import SESSION_ROOT, active_session, deploy
from .run_review import recorded_verdict


def snapshot(client: httpx.Client, token: str) -> tuple[list[dict], list[dict]]:
    headers = {"Authorization": f"Bearer {token}"}
    runs = client.get("http://127.0.0.1:8112/runs", headers=headers)
    findings = client.get("http://127.0.0.1:8112/findings", headers=headers)
    runs.raise_for_status()
    findings.raise_for_status()
    return runs.json(), findings.json()


def wait_for_revision(
    client: httpx.Client, token: str, revision: str
) -> tuple[list[dict], list[dict]]:
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        runs, findings = snapshot(client, token)
        selected = [run for run in runs if run["revision"] == revision]
        if len(selected) > 1:
            raise RuntimeError("Ambiguous rehearsal revision")
        if selected and selected[0]["status"] == "completed":
            run = selected[0]
            detail = run["detail"]
            expected = "violation" if revision == "lab-rev-2" else "secure"
            if (
                recorded_verdict(run) != expected
                or detail.get("accepted") is not True
                or detail.get("review_required") is not False
            ):
                raise RuntimeError("Rehearsal record requires review")
            return runs, findings
        time.sleep(0.5)
    raise RuntimeError(f"{revision} did not complete within 90 seconds")


def main() -> None:
    folder = SESSION_ROOT / active_session()
    credentials = json.loads((folder / "operator.json").read_text())
    with httpx.Client(trust_env=False, timeout=5) as client:
        runs, findings = wait_for_revision(client, credentials["viewer"], "lab-rev-1")
        if len(runs) != 1 or findings:
            raise RuntimeError("recording requires a fresh, secure V1 session")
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

            login_context = browser.new_context()
            login_page = login_context.new_page()
            login_page.goto("http://127.0.0.1:8116/#/login")
            login_page.locator("#tokenInput").fill(credentials["viewer"])
            login_page.get_by_role("button", name="Sign in").click()
            login_page.get_by_role(
                "heading", name="Command Center", exact=True
            ).wait_for()
            signed_in = login_context.storage_state()
            login_context.close()

            context = browser.new_context(
                storage_state=signed_in,
                viewport={"width": 1440, "height": 900},
                record_video_dir=str(folder),
            )
            page = context.new_page()
            page.goto("http://127.0.0.1:8116/#/overview")
            page.get_by_role("heading", name="Command Center", exact=True).wait_for()
            page.wait_for_timeout(1800)
            page.goto("http://127.0.0.1:8116/#/inventory")
            page.get_by_role("heading", name="API Inventory", exact=True).wait_for()
            page.wait_for_timeout(1800)

            deploy("v2")
            _, findings = wait_for_revision(client, credentials["viewer"], "lab-rev-2")
            if len(findings) != 7 or any(item["status"] != "open" for item in findings):
                raise RuntimeError("V2 did not open exactly seven findings")
            if not all(
                item.get("owner_team") and item.get("severity_reason")
                for item in findings
            ):
                raise RuntimeError("V2 findings lack severity or owner details")
            page.goto("http://127.0.0.1:8116/#/findings")
            page.get_by_role("heading", name="Findings", exact=True).wait_for()
            page.get_by_text("Sample owner team", exact=True).first.wait_for()
            page.wait_for_timeout(2000)
            refund = next(
                item for item in findings if item["category"] == "business_logic"
            )
            page.goto(f"http://127.0.0.1:8116/#/finding?id={refund['finding_id']}")
            page.get_by_text("Why this severity", exact=True).wait_for()
            page.get_by_text("Payments team", exact=True).wait_for()
            page.wait_for_timeout(2000)

            deploy("v3")
            runs, findings = wait_for_revision(
                client, credentials["viewer"], "lab-rev-3"
            )
            if (
                len(runs) != 3
                or len(findings) != 7
                or any(
                    item["status"] != "resolved"
                    or item.get("retest_revision") != "lab-rev-3"
                    or not item.get("retest_evidence_refs")
                    or set(item["retest_evidence_refs"]).intersection(
                        item.get("evidence_refs", [])
                    )
                    for item in findings
                )
            ):
                raise RuntimeError("V3 did not resolve all seven findings")
            page.goto("http://127.0.0.1:8116/#/findings")
            page.get_by_role("heading", name="Findings", exact=True).wait_for()
            page.wait_for_timeout(2000)
            page.goto(f"http://127.0.0.1:8116/#/finding?id={refund['finding_id']}")
            page.get_by_text("resolved by recorded retest", exact=True).wait_for()
            page.wait_for_timeout(1800)
            context.close()
            video = folder / "demo-rehearsal.webm"
            page.video.save_as(str(video))
            browser.close()

    summary = {
        "revisions": [run["revision"] for run in runs],
        "v2_open_findings": 7,
        "v3_resolved_findings": len(findings),
        "video": str(video),
    }
    (folder / "demo-rehearsal.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
