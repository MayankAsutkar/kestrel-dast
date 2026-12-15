# Kestrel synthetic demo on Vercel and Render

**RELEASE_BLOCKED** remains in force. This guide covers a public tour and a private operator demonstration using generated examples. It provides no live testing, independent containment evidence, blind evaluation or D01–D07 activation. Never connect this deployment to a real target, peer, database or credential.

## What visitors can do

| Destination | Entry points | Boundary |
| --- | --- | --- |
| Vercel | `/`, `/landing.html`, `/demo.html`, `/presentation.html` | Public static assets only. Judges need no credentials. No API calls or authenticated pages in the package. |
| Render Web Service | `/`, `/api/session`, `/api/v1/…`, `/readyz` | The login shell is public. One trusted operator can use Mission Control on the same HTTPS origin as Product. |
| Inside the Render container | `127.0.0.1:8195` | Synthetic fixture Controller only. No separate service, ingress, public fixture route or operational peer. |
| Private installation | Existing [integrated runbook](../integration/RUNBOOK.md) | The five services and Nginx remain local and deny-all. The demo uses neither Compose file. |

The Vercel console link is ordinary navigation. No token, cookie, credentialed CORS or readiness signal crosses between sites. The static status identifies the public synthetic tour. It says nothing about Render health. The original Product landing page retains its local metadata check.

## Mayank’s review checklist

1. Review the deployment diff against current `main` in [MayankAsutkar/kestrel-dast](https://github.com/MayankAsutkar/kestrel-dast). Verify the five existing acceptance jobs and the separate synthetic deployment check on the exact candidate. Resolve failures before sharing a preview. Do not merge an unreviewed branch.
2. Use a clean Git checkout and separate preview projects with no inherited credentials. Check workspace quotas and account eligibility first. Obtain owner approval before production publication, any paid plan or chargeable resource. The Blueprint creates a service on first sync even with automatic deploys off.
3. For a branch rehearsal, create a **manual** Render Web Service from the reviewed candidate branch. Use the Blueprint on approved main only. For Vercel, prefer the preview-only CLI procedure below until an owner approves the initial Git import, which can create a production deployment immediately.
4. Record candidate SHA, deployment IDs, provider settings, time, response codes and sanitized browser results. Keep access tokens, cookies, reports and private artifacts out of screenshots and CI logs. Share the public tour with judges. The operator keeps the console token.

## Render setup

Connect the Render GitHub integration to the repository. For approved main, choose **New → Blueprint**, select the repository, branch `main` and root `render.yaml`, inspect the proposed single Free service and supply the unsynced secret. Check the [Blueprint reference](https://render.com/docs/blueprint-spec) and review any automatic Blueprint sync settings separately from service deploy triggers.

For a manual preview choose **New → Web Service → Git Provider** and the reviewed branch. Match these settings.

| Setting | Value |
| --- | --- |
| Runtime / instance | Docker / Free, one instance, no scaling, disk or sidecars |
| Root directory | Leave blank (repository root) |
| Dockerfile path | `./components/product/Dockerfile.demo` |
| Docker build context | `./components/product` |
| Docker command | Leave blank. The image runs `python -m demo_runtime`. |
| Health check | `/readyz` |
| Auto-deploy | Off. Deploy a selected, reviewed commit manually. |
| Domain | Use the assigned HTTPS `onrender.com` domain only. Do not attach a custom domain. |

| Variable | Where and how to set it |
| --- | --- |
| `KESTREL_DEMO_TOKEN` | Render secret, required. Generate privately with `python -c "import secrets; print(secrets.token_urlsafe(32))"` in a private terminal. Store only in the operator’s password manager and Render. Use a different value per environment. Never pass it to a build argument, Vercel or a URL. |
| `WEB_CONCURRENCY` | Render, exactly `1` (Blueprint supplies this). |
| `PORT` | Render supplies the public service port. Default 10000. Keep 8195 reserved for loopback. |
| `RENDER_EXTERNAL_HOSTNAME` | Render supplies its external hostname. Used to pin Host and the exact HTTPS Origin. |
| `RENDER_GIT_COMMIT` | Provider-supplied revision for display when available. |
| `KESTREL_CONSOLE_ORIGIN` | Vercel only. Optional public build-time value described below. |

Keep other KESTREL and GOOGLE variables out of this service. It rejects mixed settings. Never use integrated credentials or a shared environment group. The runtime supervises two Uvicorn listeners in one process. It starts the fixture, validates its V1 health over loopback and only then starts Product on `0.0.0.0:$PORT`. A listener failure stops the service. SIGTERM drains Product first. The health check forces fresh fixture validation and returns 503 when unready. Use this path instead of interpreting the HTTP code of `/v1/health` as readiness.

Render terminates TLS. Product ignores forwarded headers, requires the provider Host and rejects missing, duplicate or mismatched Origin on mutations. It validates the token upstream before allocating the one session slot. It retains the fixture admission budget, concurrency limit, CSRF checks and rotating Secure, HttpOnly, SameSite=Strict cookie. The operator is the only principal. Shared fixture records survive logout until process restart. **Do not give judges the token** or use this as a multi-user service.

See [port binding](https://render.com/docs/web-services), [provider variables](https://render.com/docs/environment-variables) and [health-check Host behavior](https://render.com/docs/health-checks).

## Vercel setup

In an owner-approved project, choose **Add New → Project**, import the GitHub repository, verify the production branch is `main`, then confirm the following [project configuration](https://vercel.com/docs/project-configuration/vercel-json).

| Setting | Value |
| --- | --- |
| Root directory | Repository root (`.`) |
| Framework preset | Other |
| Node | 22.x |
| Install command | Empty override, skipped by `vercel.json` |
| Build command | `node deployment/static.mjs` |
| Output directory | `dist` |
| Public environment | Optional `KESTREL_CONSOLE_ORIGIN=https://<assigned-service>.onrender.com` using the verified Render hostname, lowercase, with no path or trailing slash |

Set Preview and Production values separately. Leave Preview unset unless a dedicated preview operator service exists. Rebuild after changing a value. The unset build routes console actions to an explanation with working tour links. Static hosting never proxies sessions. Unknown paths should serve the custom 404 with status 404. Retain HTTPS enforcement and the headers in `vercel.json`. Disable the Vercel Toolbar for the rehearsal if it conflicts with the self-only script policy. Check deployment protection in an incognito window before assuming judges have access.

For an authorized preview without a production Git import, link a clean checkout to a dedicated Vercel project with the settings above. Run `vercel link` and then `vercel deploy` without a production flag. Check the selected scope and preview destination. Do not use a checkout containing private files. Git-connected projects normally build branch previews and publish production-branch updates automatically. Keep production disconnected or gated until approval.

## Rehearsal

1. Verify Render `GET /readyz` gives HTTP 200 and `{"ready":true}`. Confirm `/api/meta` reports standalone, synthetic demo and `standalone_fixture`. Check that `/fixture/state` is unavailable, signed-out run reads return 401 and invalid sign-in does not allocate a slot.
2. On the public URL, open the homepage, guided presentation and read-only demo in an incognito window. Check mobile navigation, desktop 3D scenes, local fonts, demo tabs, slide navigation and a missing path. Confirm no calls to `/api/meta`, no console bundle and no blocked required resources. Inspect CSP, HSTS, frame denial, nosniff, permissions and referrer headers on responses.
3. Follow **Launch Console**. Verify the domain before entering the private synthetic token. If Render is waking, wait about a minute and retry. Check the fixture banner. Verify Secure, HttpOnly and Strict flags without copying cookie values.
4. Open **Onboarding**, select an unused synthetic lab (`lab-1` to `lab-9`), keep the fixture defaults, acknowledge the synthetic lab and register. Start the r1 run. Open **Watch synthetic run**, wait for approval, then open Warden and approve the displayed simulated digest.
5. Follow the run to completion. Inspect inventory, findings, usage, approvals and reports. Export JSON and Markdown and confirm synthetic provenance. Completion records a simulated r1 → r2 deployment for that lab. Select the first finding and request a retest against r2. The existing revision check rejects r1. A completed retest alone establishes no fix.
6. Log out, verify authenticated reads fail, then restart the preview. Verify the old session is gone and previous runs no longer exist. Record hosted results separately from local checks. Do not infer real acquisition or release readiness.

## Local checks and operations

From a clean checkout use Node 22, Python 3.13 and an isolated virtual environment. Install the Product development lock and the test-only dependencies used by the deployment workflow.

```sh
python -m pip install -r components/product/requirements-dev.lock PyYAML==6.0.3 playwright==1.55.0
python -m playwright install chromium
python deployment/check.py
node deployment/static.mjs
python deployment/browser_smoke.py
docker build -f components/product/Dockerfile.demo -t kestrel-demo components/product
cd components/product
python -m pytest tests -q
ruff check .
ruff format --check .
node --test tests/ui/logic.test.mjs tests/ui/dom_safety.test.mjs
```

Run the browser smoke with the console origin unset. It routes requests to packaged files and in-process ASGI apps. CI additionally boots the image twice, checks loopback binding and exercises SIGTERM. For the original Product browser suite follow the [Product instructions](../../components/product/README.md).

| Symptom or operation | Response |
| --- | --- |
| Static build rejects a URL or unexpected files | Verify the origin format and build in a fresh checkout. The packager refuses to publish unknown leftovers. |
| Render 400 or 403 | Use only the assigned origin. Check Host, browser Origin, cookies and fresh CSRF state. Avoid a Vercel rewrite or an additional domain. |
| Login 429 or 503 | Wait for the admission window or check readiness. A lost browser session occupies the sole slot until expiry. Idle timeout is 15 minutes, absolute lifetime one hour. Log out when finished. |
| Stale revision, duplicate registration or exhausted labs | Choose an unused lab for another r1 run or restart the preview for a clean demo. |
| Reset or rotate | Restart clears in-memory sessions, approvals, reports and runs. Rotate the secret in Render and redeploy for a new operator or suspected exposure. No volume or database is needed. |
| Failed rollout | Keep the static tour available with the console variable unset. Restore the last verified Vercel deployment and separately roll Render back to its matching reviewed commit. Recheck readiness and sign-in. Never restore compromised credentials. |

## Cost and account checks

Checked 15 December 2026. USD estimates exclude taxes, domains and overages. Recheck provider pricing, quotas and workspace ownership before accepting a deployment.

- Vercel Hobby is free for eligible personal or non-commercial use under the [terms](https://vercel.com/legal/terms). Confirm the hackathon use qualifies. [Git restrictions](https://vercel.com/docs/git) include commit-author requirements and exclusion of private organization repositories on Hobby. [Pro](https://vercel.com/pricing) starts at $20/month plus applicable seats and usage.
- [Render Free](https://render.com/docs/free) shares 750 instance hours per workspace per calendar month. Bandwidth and build minutes have separate limits. Free web services spin down after 15 idle minutes, typically taking about a minute to wake. Local changes disappear on sleep, restart or redeploy. Reserve time to sign in and reseed before presenting.
- [Always-on Docker hosting](https://render.com/hosting/docker) starts at $7/month for Starter compute, plus any workspace or usage charges. This avoids idle sleep but does not preserve in-memory records across restarts. The Blueprint selects Free. An owner must approve any paid change.
- Expected base total is $0/month when both free plans qualify, $7/month with Hobby and always-on Render, or $27/month with one Pro subscription and Starter compute.
