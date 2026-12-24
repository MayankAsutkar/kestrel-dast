# Kestrel account workspace

The account site runs on [kestrel-dast.vercel.app](https://kestrel-dast.vercel.app/) with a same-origin FastAPI service and a Neon Postgres database. The older Render operator service and `/demo.html` are separate synthetic demonstrations. The workspace has no target client, live scanner or connection to the operator service.

## Use the workspace

1. For a new account, select **Continue with Google** or **Create account**. Password accounts use a unique username and a password with 15 to 128 characters. Save the one-time recovery code privately. Recovery issues a replacement code and ends previous sessions. There is no email reset.
2. Create a project with a name and revision. Use **Import JSON** for an OpenAPI 3.x document with paths, a Kestrel product report v1.0 or a workspace export. Remove personal data, secrets and tokens before upload. The service extracts inventory and finding records without fetching external references. Imports add records and skip duplicates. They do not restore prior activity history.
3. Add endpoints, record findings and save review decisions. Resolutions are manual judgments. Export a JSON or Markdown report from **Reports**. Select your username in the header for sign-in settings and permanent account deletion.

## Google sign-in

If you already use a Kestrel password, sign in with it and select your username, then **Link Google**. Enter your current password and choose the Google account to connect. Signing in with a new Google identity from the welcome screen creates a separate account. The service never merges accounts based on an email address. Google-only accounts use Google for recovery. Deletion requires the same Google identity and explicit confirmation.

Use an OAuth **Web application** client in [Google Auth Platform](https://console.cloud.google.com/auth/clients). Register `https://kestrel-dast.vercel.app` exactly as an authorized JavaScript origin. Check the audience and publishing status for the intended users. The popup uses a JavaScript callback. No redirect URI or OAuth client secret is used. Configure only the public ID as `GOOGLE_CLIENT_ID` in Vercel Production and deploy again after a change. Removing this setting disables Google access, including for Google-only accounts.

Only `/google.html` loads Google Identity Services. A five-minute browser-bound challenge is consumed in Postgres before the server verifies the Google ID token. The server stores a hash of the subject as a unique account association. It discards the token and profile. See the [workspace privacy notice](https://kestrel-dast.vercel.app/privacy.html).

For release verification, confirm `GET /api/auth/google/config` returns enabled, verify the actual authorized origin in Google Cloud, and complete the Google account chooser on the production domain using a consenting account. A staging hostname is not the production origin.

The deployment accepts up to 100 active accounts. Each account can store up to 24 projects and 2.5 MB of project JSON. Each project holds up to 750 KB, 200 endpoints, 150 findings and the latest 250 activity entries. Uploads are limited to 1.4 MB. Review storage, database usage and quotas before increasing limits. An export is useful for offline reference. No independent backup system is configured by this deployment.

## Test and release

Use Python 3.13 and an isolated loopback PostgreSQL database. Install `components/product/requirements-dev.lock`, `deployment/workspace-requirements.txt` and Playwright with Chromium. Set `KESTREL_TEST_DATABASE_URL` to a disposable local PostgreSQL URL without query options. The tests use temporary schemas. Never use production credentials in local test variables.

- From `components/product`, run `python -m pytest tests -q`, `ruff check .` and `ruff format --check .`.
- From the repository root, run `python deployment/workspace_browser.py` to exercise sign-up, private projects, inventory, reports, recovery and deletion in offline desktop and mobile browsers. Set `KESTREL_TEST_CHROMIUM` only if a custom local executable is needed.
- Check out the tested release commit on `deployment/hosted-product`. Run `python deployment/package_workspace.py .state/workspace-release` with a fresh output path. The script copies only listed files from Git HEAD. It embeds the commit ID and creates a separate Vercel configuration. The repository root configuration builds the old demonstration.
- Link the generated directory to the existing Vercel project `kestrel-dast`. Keep the pooled Neon `DATABASE_URL` in production environment variables. Do not download or commit it. The database role must be able to create the workspace tables and indexes on first use. Each process initializes the schema under an advisory lock.
- From the generated directory run `vercel deploy --prod --skip-domain`. Check the deployment status, static assets, access controls and `/api/ready` against the exact commit before running `vercel promote <deployment-id>`. Use the project’s protected deployment access for staging. Do not disable project protection.
- From the repository root, run `python deployment/workspace_smoke.py --origin https://kestrel-dast.vercel.app --revision <full-git-sha>` to verify the public API. The check creates and deletes its own temporary account, including all associated data. It never prints passwords or cookies.
- If checks fail, promote the previous known-good workspace deployment. A rollback to a static tour will interrupt account access. Preserve the Neon connection and data during a rollback.

No secrets are placed in JavaScript. Session cookies expire after 12 hours. The API requires an exact origin for writes and a session-bound CSRF header for authenticated writes. Access is account-specific. Monitor registration capacity, database usage and availability through Vercel and Neon.
