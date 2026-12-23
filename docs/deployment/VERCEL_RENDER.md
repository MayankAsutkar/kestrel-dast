# Kestrel synthetic demo on Vercel and Render

For the current sign-in site, follow [the account workspace deployment guide](WORKSPACE.md). Deploying this older demonstration to the same Vercel project would replace the account site.

Use branch `deployment/hosted-product` for both deployments. Deploy Render first so the Vercel build can link directly to the console.

| Service | Entry points | Access |
| --- | --- | --- |
| Vercel | `/`, `/landing.html`, `/demo.html` | Public, read-only tour with synthetic examples |
| Render | `/#/login`, `/readyz`, `/api/meta` | One operator session on the Render HTTPS origin |
| Fixture Controller | `127.0.0.1:8195` | Private to the Render container |

The hosted console generates synthetic runs, approvals, findings and retest results. It makes no requests to external targets. The [integrated deployment](../integration/RUNBOOK.md) and its release decisions remain separate.

The [Render Blueprint](../../render.yaml) selects the Free plan. Check account eligibility, usage limits and possible charges on both providers before deploying. An idle service may need time to start. Restarting or redeploying clears all sessions and demo records.

## Deploy the operator console

Use the repository's `deployment/hosted-product` branch and root `render.yaml` to create a Render Blueprint. Review the proposed service before syncing. For an existing web service, match these settings and deploy the desired commit manually.

| Setting | Value |
| --- | --- |
| Runtime | Docker, one instance, root directory and command left blank |
| Dockerfile | `./components/product/Dockerfile.demo` |
| Build context | `./components/product` |
| Health check | `/readyz` |
| Automatic deploys | Off |
| `WEB_CONCURRENCY` | `1` |
| `KESTREL_DEMO_TOKEN` | Private Render secret for the operator |

Generate a fresh token in a private terminal with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Keep it in Render and the operator’s password manager. Never put it in a URL, build argument, repository, screenshot or Vercel setting. The service rejects other `KESTREL_*` and `GOOGLE_*` variables. Google login is disabled.

Render provides `PORT` and `RENDER_EXTERNAL_HOSTNAME`. The service checks the assigned host and the exact HTTPS origin for browser changes. Use the assigned Render domain directly for sign-in and all session requests.

Open `/readyz` on that domain. Expect HTTP 200 with `{"ready":true}`. A 503 means the fixture is unavailable. Verify that `/api/meta` reports `product_mode` as `standalone`, `synthetic_demo` as `true` and Controller health mode as `standalone_fixture`. If present, compare `product_revision` with the deployed commit.

## Deploy the public tour

Build the same branch on Vercel using [vercel.json](../../vercel.json). Select the repository root, the **Other** framework preset and Node 22. The install step is empty. The build runs `node deployment/static.mjs` and publishes only `dist`.

Set `KESTREL_CONSOLE_ORIGIN` in the intended Vercel environment to the verified lowercase HTTPS origin, for example `https://example.onrender.com`. Omit the trailing slash, path and fragment. Rebuild after changes.

- With an origin, the 20-file build sends console links to `/#/login` on Render.
- With the variable unset, the 21-file build adds `/unavailable.html` and keeps the tour available.

The public package includes local fonts, graphics, licenses and the JavaScript for the landing page and read-only demo. Console modules and evaluation data stay on Render. The public tour makes no API requests. The **Public synthetic demo** label describes the data and gives no indication of service health.

## Verify the deployment

1. In a signed-out browser, open the Vercel homepage and **Explore Demo**. Check the mobile menu, desktop graphics, inventory tab and a missing page. Expect HTTP 404 for the missing page.
2. Follow **Launch Console** and verify the Render hostname and `/#/login` before entering the token. Confirm the **STANDALONE FIXTURE — NOT LIVE** banner.
3. In **Targets & Runs**, choose an unused `lab-1` through `lab-9`, keep the defaults, acknowledge the lab and register it. Start the `r1` run. Choose **Watch synthetic run** and wait for `awaiting_approval`.
4. Open **Warden Safety Center** and approve the displayed simulated digest. After completion, inspect **API Inventory** and export the JSON and Markdown reports.
5. Completing `r1` advances that lab to `r2`. Open the first finding, request a retest and open its report. Verify the original finding ID, both revisions and the scripted `fixed` outcome.
6. Sign out. Confirm the login page requires the token again. Sign-out releases the session slot and leaves the records in memory. An abandoned session expires after 15 idle minutes or one hour in total.

Record the commit, deployment IDs and observed results without tokens or cookies. If a rollout fails, restore the last verified deployments or unset the console origin and rebuild the tour. Rotate an exposed token in Render and redeploy the service.

For an automated read-only check, run `python deployment/smoke_hosted.py --origin https://example.onrender.com --revision <full-commit-sha>` with the assigned origin and deployed SHA. To exercise the authenticated workflow, supply the token privately through the process environment as `KESTREL_DEMO_TOKEN` and add `--lab lab-9` with an unused lab. The check consumes that lab, creates two synthetic runs, validates their reports and signs out. The console suggests the next available lab and lists recent runs after sign-in until the service restarts.

## Local checks

Run from a clean checkout with Python 3.13 and Node 22. Use the same `KESTREL_CONSOLE_ORIGIN` setting for the static build and browser test. Start with a fresh output directory when changing configurations. The packager rejects unexpected files.

```sh
python -m pip install -r components/product/requirements-dev.lock PyYAML==6.0.3 playwright==1.55.0
python -m playwright install chromium
python deployment/check.py
node deployment/static.mjs
python deployment/browser_smoke.py
cd components/product
python -m pytest -q tests/contract/test_cloud_demo.py
npm test
```

The packaging check verifies both configurations, links, module imports and Docker file exclusions. The Chromium test uses packaged assets and in-process services to exercise sign-in, approval, reports, retest and logout. The [deployment workflow](../../.github/workflows/synthetic-demo.yml) also builds the image and checks readiness, loopback binding, shutdown and restart. Verify the deployed URLs separately.
