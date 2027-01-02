# KESTREL final judge demo - local runbook

Keep this file open on the Desktop during the presentation. Run commands in **Windows PowerShell** from `C:\Users\premy\kestrel-dast`. The browser URLs below are for the **local Docker lab**, not a public deployment. You do not need a separate website, frontend server, Google login, or token entry.

## 0. One-time preparation before demo day

These commands finalize the route fixes and this runbook. Run them **once**, before building the lab. If the commit already exists, skip the commit commands and check that `git status --short --branch` is clean.

```powershell
Set-Location C:\Users\premy\kestrel-dast
git add benchmarks/judge_challenge.py integration/live_lab/ui_probe.py docs/integration/JUDGE_PRESENTATION_RUNBOOK.md
git diff --cached --check
git commit -m "Finalize direct-demo presentation routes and runbook"
git push origin main
git status --short --branch
```

Expected status: `## main...origin/main` with no file entries. Record the final SHA with `git rev-parse --short HEAD` and check that GitHub Actions passed for that **same SHA**. Do not merge older deployment branches or change source code after this point. The challenge runner refuses the frozen mode if the working tree or running image does not match the committed source.

Copy this guide to the Desktop (from the repository directory):

```powershell
Copy-Item -LiteralPath .\docs\integration\JUDGE_PRESENTATION_RUNBOOK.md -Destination (Join-Path -Path ([Environment]::GetFolderPath('Desktop')) -ChildPath 'KESTREL_JUDGE_RUNBOOK.md') -Force
```

The Desktop copy is a presentation aid; the committed repository copy is the source of truth.

## 1. Start from a clean local machine

1. Start **Docker Desktop** and wait until its engine is running. Keep it open.
2. Open **Windows PowerShell**. Do not run commands from `C:\Users\premy`; enter the repository first.
3. Check the tools and source state:

```powershell
Set-Location C:\Users\premy\kestrel-dast
py -3.14 --version
docker info --format '{{.ServerVersion}}'
git status --short --branch
git rev-parse --short HEAD
```

The first two commands must succeed. The Git status must show no changed or untracked files and no `ahead`/`behind` marker. If the lab was already started from the **same clean commit**, do not start a second one; use `status` below. If an older lab is active, stop it first (`py -3.14 -m integration.live_lab.docker_cli stop`). Stopping keeps prior session evidence.

## 2. Build and start the local live lab

```powershell
py -3.14 -m integration.live_lab.docker_cli start --direct-demo
py -3.14 -m integration.live_lab.docker_cli status
```

`start` builds a fresh Docker image from the committed checkout, starts eight isolated services, checks health, and triggers the baseline `lab-rev-1` scan. The first build may take time. `status` prints the eight containers and each run's revision, status, check outcome, and open-finding count. Repeat `status` until the baseline run says `completed`; do not inject a challenge into a half-finished run.

Open `http://127.0.0.1:8116/landing.html` in Chrome or Edge, then click **Launch Console**. Confirm the Command Center displays **Local demo** access and live lab data. No Google or token login is needed. The console is also directly reachable at `http://127.0.0.1:8116/index.html#/overview`; the Live Lab page is `http://127.0.0.1:8116/index.html#/lab`. Use `index.html` in these direct-demo URLs: the bare `/` route intentionally returns to the landing page.

Do not expose port 8116 through a tunnel, reverse proxy, LAN binding, or public deployment. Anyone who can access this computer's local port has lab operator access until the lab is stopped.

## 3. Rehearse before the judges arrive

Run this **after** the clean build and baseline scan:

```powershell
py -3.14 -m benchmarks.judge_challenge --seed final-rehearsal --no-pause
py -3.14 -m integration.live_lab.docker_cli status
py -3.14 -m integration.live_lab.ui_probe --direct-demo
```

The rehearsal selects one hidden combination of 3-7 supported fault categories, injects it into the synthetic target, triggers a real KESTREL run, saves the completed prediction before revealing the answer, prints the category score, deploys a clean revision, and waits for a secure retest. `--no-pause` skips only the presentation pause. It does **not** skip the scan or retest. Do not add `--rehearsal`; that flag permits dirty development provenance and is not the frozen judge path.

Pass criteria: the challenge exits normally; its retest line says `all seven checks secure: True` and it does not report unresolved challenge findings; `status` shows the clean retest completed; the UI probe reports every check passed with no browser errors. The UI probe saves a private report and screenshots in the ignored active session directory. It validates the landing-to-console entry, pages, headings, findings, mobile view, and direct-demo access label. It is a **developer UI check**, not the challenge score or production acceptance certificate.

If `ui_probe` cannot launch a browser, install or update local Chrome/Edge and the Python Playwright dependency; do not interpret that environment error as a product pass. If any check fails, inspect the printed failure and fix it **before** the judge run. Any source fix requires a new commit, push, clean rebuild, and rehearsal.

## 4. Five-minute live presentation

Keep **two windows visible**: PowerShell and the local browser. Increase terminal and browser text size so the judges can read them. Do not display `operator.json`, private answer files, tokens, or API keys.

| Time | Action | What to say/show |
| --- | --- | --- |
| 0:00-0:45 | Show the landing page, click **Launch Console**, show the LIVE LAB banner and `status`. | "This is a local, isolated application running now, not a static screenshot. The source is frozen at commit `<SHA>`." |
| 0:45-1:15 | Ask a judge to choose a seed. Enter the command below. | Show the printed selection **commitment**, injected revision, and run ID. Do not reveal the private answer yet. |
| 1:15-3:00 | Wait for "Predictions saved before answer reveal" and the `Press Enter` prompt. **Do not press Enter yet.** Browse the console. | Show **Test Plan**, **API Inventory**, **Findings**, one finding's request/evidence/receipt references, and **Warden Safety Center**. Explain that KESTREL got the deployment event, not the planted labels. |
| 3:00-4:15 | Return to PowerShell and press **Enter once**. | Show the revealed categories and TP/FP/TN/FN/inconclusive counts. Wait for the clean revision and retest to finish. Refresh the console, show **Retest History** and findings resolved with fresh evidence. |
| 4:15-5:00 | State limits and invite a question. | "This proves bounded detection and retesting of a hidden combination of seven reviewed lab categories, not arbitrary zero-day discovery or autonomous source-code repair." |

Judge command (replace the example with their choice; keep the quotes):

```powershell
py -3.14 -m benchmarks.judge_challenge --seed "judge-choice-42"
```

The seed may be any non-empty string up to 128 characters. The runner adds a fresh private nonce, chooses one of **99 combinations** of 3-7 categories, prints a hash commitment before injection, and locks the session so a second challenge cannot run concurrently. KESTREL scans the changed local target; the host runner keeps the answer key outside the service containers. The command pauses after saving the completed prediction, **before** showing the planted faults. The printed score comes from this runner; the separate legacy **Blind Challenge** page is not this run's scorecard.

During the pause, use `http://127.0.0.1:8116/index.html#/lab` for the Live Lab page. The sidebar also links to Test Plan, API Inventory, Findings, Warden Safety Center, and Retest History. If a page seems stale, refresh it and confirm the displayed **run ID and revision** match the injected run printed in PowerShell. Show a confirmed finding, not an inventory review suggestion; distinguish recorded evidence from an illustrative preview.

After Enter, read the actual counts. **TP** = planted fault detected, **TN** = unplanted category correctly secure, **FP** = false alarm, **FN** = missed planted fault. An inconclusive check is not a success. Do not promise a perfect score. The final clean retest is a new scan; it verifies the fix in the **synthetic target**, not an automatic repair of arbitrary website code.

## 5. What the demonstration does and does not prove

- **Does:** randomly hides which of seven supported lab fault categories are active; runs live HTTP tests against a local synthetic application; binds predictions to a completed run and revision; reveals the answer only after prediction capture; performs a clean retest with fresh evidence.
- **Does not:** contain 99 different vulnerability classes, prove an AI model was never pretrained, find every unknown flaw on any website, or edit and repair arbitrary external source code.
- **Safety:** Warden constrains authorized target traffic, identity, budgets, and evidence receipts. Local demo mode removes browser sign-in **only for this loopback lab**; it does not turn off internal authorization or make the app safe to expose publicly.
- **Scope:** original production Controller/Discovery/Verification integration and live Google OAuth remain outside this demonstrated path. The optional AI planner should be described as active only if this particular run's Test Plan/evidence shows model calls; do not claim AI use from the presence of an AI feature alone.

Suggested answer to "Is this hard-coded?": **"The seven test categories and lab application contract are known and reviewed. The judge does not choose from arbitrary vulnerabilities; they choose a seed after our code is frozen. The selected combination is hidden from KESTREL, its prediction is saved before we reveal the labels, and a new run verifies the clean revision. That is a controlled blind-selection demonstration, not unknown zero-day discovery."**

Suggested answer to "Does KESTREL fix the website?": **"In this lab, the runner deploys a clean synthetic target revision. KESTREL detects, records evidence, and verifies that the new revision resolves the findings. It does not autonomously patch arbitrary application code."**

## 6. If something goes wrong

- **Docker or start fails:** check Docker Desktop is running, then `docker info`. Do not run a challenge until `start` and `status` succeed.
- **Already-active session:** run `py -3.14 -m integration.live_lab.docker_cli status`; if it is the wrong/old build, stop it and start again from the final clean commit.
- **Dirty checkout or image mismatch:** stop; do not use `--rehearsal` to bypass the guard. Commit/review intended changes, push, rebuild the lab, and repeat the rehearsal.
- **Challenge interrupted after injection:** once the failed process has exited, run `py -3.14 -m benchmarks.judge_challenge --reset`. It deploys a clean revision and requires all seven checks to be secure. Do not start another challenge before reset finishes.
- **Unexpected result:** show the actual failed or inconclusive result. Do not hide it, silently rerun until success, or call a stale screenshot "live".
- **Browser page fails:** verify `http://127.0.0.1:8116/landing.html`, use `index.html#/...` for direct console links, and check `status`. Do not switch to the old static demo as if it were the live run.

After the presentation, stop the local lab to end direct-demo access:

```powershell
py -3.14 -m integration.live_lab.docker_cli stop
```

This removes the lab containers/networks but retains private run evidence in the ignored `.live-lab-local` session directory. Do not commit or publish those private files.
