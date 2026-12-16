# Kestrel integrated staging runbook

**RELEASE_BLOCKED** · Yasharth owns implementation, deployment, testing and rollback. This is a paid, read-only staging candidate. Prem retains release authority under the project register. Get the account owner's explicit spending approval and the designated credential custodian's approval for access and storage. Independent reviewers must accept the evidence separately. Do not assign any deployment step to another engineer.

## 1. What this environment provides

The existing [Vercel site](https://kestrel-dast.vercel.app) and [synthetic console](https://kestrel-dast.onrender.com) remain separate. Keep both running unchanged through acceptance. The new Render hostname is assigned during provisioning. Never reuse the synthetic service's hostname, password, disk or OAuth settings.

```mermaid
flowchart TD
  B[Browser] --> V[Vercel public tour]
  V -->|Navigation only| P[Product on Render]
  B -->|HTTPS session| P
  B <-->|OIDC redirect| G[Google]
  P -->|Code exchange and JWKS| G
  P --> A[(Accounts and exports)]
  P -->|Scoped server request| C[Private Controller]
  C --> S[(History and ledger)]
  C -->|Health only| D[Private Discovery]
  C -->|Health only| T[Private Verification]
  C -->|Health only| W[Private Warden]
```

Use the five separate images below. Each builds from repository root `.` using its adjacent `.dockerignore` with an exact file allowlist. Use BuildKit and a clean, reviewed checkout. No private runtime files, parent repository archives, .env files or local databases in the build tree. Each image uses a pinned Python base, its component lock, UID 10001 and the same single-process launcher `deployment/staging.py` with a fixed role. Leave the Docker command blank. Existing local, candidate and synthetic entrypoints remain separate.

| Render name | Dockerfile | Listener | State under /var/data | Actual boundary |
|---|---|---|---|---|
| kestrel-stage-discovery | deployment/discovery.Dockerfile | private 8102 | discovery/ reserved | Integrated V1 returns 503. Snapshot and fixture event tables are standalone-only. No fallback. |
| kestrel-stage-verification | deployment/verification.Dockerfile | private 8103 | verification/verification.sqlite3 | Scoped health principal with no runs or targets. Policy unapproved. Native readiness false. Planning, triage, reviewer, finding and retest code remains gated. |
| kestrel-stage-warden | deployment/warden.Dockerfile | private 8104 | warden/warden.db and warden/anchor/ | Viewer with no targets. No policy or observer. Native health 503. Existing approvals, receipts, halt and audit storage stay private. No authorization calls admitted. |
| kestrel-stage-controller | deployment/controller.Dockerfile | private 8101 | controller/controller.sqlite3 | Per-subject viewers, imported synthetic labels, scoped historical runs, events, findings, budget and idempotency tables. No limits, target enrollment, replay, dispatch or write endpoints. |
| kestrel-stage-product | deployment/product.Dockerfile | public HTTPS to PORT | product/accounts.sqlite3 | Google sign-in, same-origin Mission Control, account changes and scoped report archive. One worker and one instance. |

Render private services have internal DNS within the same workspace and region. Other services in that network can reach listeners. Use a dedicated trusted workspace if possible. Credentials and the health-only wrappers restrict application requests. Internal connections use private HTTP without mTLS. Private DNS, non-root containers and service credentials do not enforce a default-deny outbound policy. Render outbound IPs identify origins and cannot prove containment. Product requires external Google access. No approved independent network enforcement, separate immutable anchor or D07 evidence exists for this topology. Do not deploy operational testing here. See [private networking](https://render.com/docs/private-network), [private services](https://render.com/docs/private-services), [outbound IPs](https://render.com/docs/outbound-ip-addresses) and [Blueprint reference](https://render.com/docs/blueprint-spec).

## 2. Prerequisites and costs

Before provisioning, approve the billed workspace, five paid instances, disk capacity, Singapore region and data residency, access to the private records, backup destination and spending ceiling. Use only project-owned synthetic labels and enrolled test accounts. Require repository review, green mandatory CI and the staging workflow on the exact commit. Verify Google access, Render repository permission and existing Vercel project access. Do not sync a Blueprint as a dry run. Its initial sync can incur charges.

| Monthly USD estimate | Compute | Disk | Subtotal |
|---|---:|---:|---:|
| Product | 7 | 0.25 | 7.25 |
| Controller | 7 | 0.25 | 7.25 |
| Discovery | 7 | 0.25 | 7.25 |
| Verification | 7 | 0.25 | 7.25 |
| Warden | 7 | 0.25 | 7.25 |
| **B. Integrated staging** | **35** | **1.25** | **36.25** |

- **A. Existing demonstration** can cost $0 within eligible personal, non-commercial Vercel Hobby use and Render free quotas. Render free web instances sleep after 15 idle minutes, take about a minute to wake and have ephemeral files. Free web services cannot receive private traffic or attach persistent disks. Confirm the hackathon use qualifies before relying on Hobby.
- **B. Staging** assumes five 0.5 CPU, 512 MB instances (`0.5c-512mb`), one 1 GB disk each, SQLite at $0 separate database cost, no paid workspace upgrade and usage within allowances. Paid services avoid free idle sleep. Check the actual workspace allowance, including bandwidth already used by the demo. Budget $0.15 per additional public outbound GB. Same-region private traffic stays internal. Add any taxes, build usage, paid workspace, Vercel upgrade, monitoring, encrypted offsite copies, restoration traffic and temporary restore environments. Offsite backup cost is retained GB times the selected storage tariff plus requests and retrieval. No independent backup provider is configured. Recheck prices before purchase.
- **C. Operational environment** needs a separately approved design with enforced egress and network segmentation, independent audit retention, protected key custody, monitoring, recovery exercises and capacity testing. Compute, database, network controls and independent review costs require quotes. The staging total cannot price an operational deployment.

Pricing references checked 16 December 2026 · [Render pricing](https://render.com/pricing), [bandwidth](https://render.com/docs/outbound-bandwidth), [free services](https://render.com/docs/free), [persistent disks](https://render.com/docs/disks), [Vercel Hobby](https://vercel.com/docs/plans/hobby).

## 3. Reproduce checks before any upload

From the reviewed branch on Windows with Python 3.13, Node 22, Git and a Linux Docker engine. Stop on any nonzero exit. Use a fresh checkout with no dist directory. The image check creates only disposable local resources and an internal Docker network. It does not contact Google or publish ports.

```powershell
git status --short --branch
git rev-parse HEAD
$Venv = Join-Path $env:TEMP ("kestrel-test-" + [guid]::NewGuid().ToString("N"))
py -3.13 -m venv $Venv
$Python = Join-Path $Venv 'Scripts\python.exe'
& $Python -m pip install -r components/product/requirements-dev.lock PyYAML==6.0.3 playwright==1.55.0
& $Python -m pip check
& $Python -m playwright install chromium
& $Python deployment/check_stage.py
& $Python deployment/check.py
& $Python -m pytest -q deployment/test_staging.py deployment/test_stage_browser.py
Push-Location components/product
& $Python -m pytest -q tests
node --test tests/ui/logic.test.mjs tests/ui/dom_safety.test.mjs
Pop-Location
& $Python -m deployment.stage_images
```

The staging browser suite simulates Google and transfers the server-issued session into Chromium. The signed-token suite uses local keys. Neither supplies evidence of actual provider consent or cloud routing. The workflow checks named secret patterns and the exact context inventory. Run the repository owner's full secret scan before publication too.

## 4. Google project and bootstrap

1. In [Google Cloud Console](https://console.cloud.google.com/) select or create a dedicated project. In Google Auth Platform choose **Get started** if required. Under **Branding** set the application name, support address, developer contacts and accurate home page. Provide a privacy notice covering Google subject, profile, access logs, report retention, deletion and contact. Use domains you control and verify them where Google requires it. Resolve any domain or consent verification issue before wider publication.
2. Under **Audience**, use External and Testing for personal accounts. Add only named test users, including the bootstrap administrator and two separate testers. Choose Internal only for a qualifying organization. Under **Data Access** request only `openid email profile`. Do not request offline access or unrelated scopes. Keep Testing until consent, data handling, branding and applicable verification are accepted. A test user still needs Kestrel enrollment.
3. Under **Clients** create an OAuth client of type **Web application**. Save its client ID and secret in a restricted vault. No JavaScript origin is required for this server flow. Once Render assigns the actual Product URL, add the exact HTTPS origin plus `/auth/google/callback` to **Authorized redirect URIs**. No trailing slash, wildcard, query, Vercel hostname or synthetic console URL. Put the identical full URI in Product. The only start route is `GET /auth/google`.
4. Before bootstrap, obtain each stable Google `sub` through an approved, independently verified Google identity assertion for the intended account. Verify issuer, signature, expiry, audience and subject in the trusted enrollment process. An email address, unverified token decoder or self-reported ID is insufficient. If the approved identity record is missing, leave enrollment blocked. Never paste an ID token, OAuth code, passwords or bearer secrets into chat or Git. Record the reviewed administrator, approver and date privately.
5. Reserve a separate Google subject for administration with **zero** Controller targets. Use an independent random token per subject. The Controller identifier is `google-` plus the lowercase SHA-256 hex digest of the UTF-8 subject, including the administrator. The application never promotes by email. The administrator is inserted only when the Product database initializes and must match on subsequent boots. A different configured administrator causes startup failure. For replacement, take the service offline, back up, verify the new identity and use a reviewed migration preserving change history. There is no public recovery or automatic reassignment route.

For each credential generate 32 random bytes privately using a vault generator or the following on a trusted workstation without shell transcription. Run the first command separately for every user and every peer. Run the second for the Warden anchor. Store the results directly in the vault. The third computes the identifier locally without placing the subject on the command line.

```powershell
py -3.13 -c "import secrets; print(secrets.token_urlsafe(32))"
py -3.13 -c "import secrets; print(secrets.token_hex(32))"
py -3.13 -c "import hashlib,getpass; print('google-'+hashlib.sha256(getpass.getpass('Verified subject ').encode()).hexdigest())"
```

Google references · [OIDC validation](https://developers.google.com/identity/openid-connect/openid-connect), [consent and scopes](https://developers.google.com/workspace/guides/configure-oauth-consent), [web server OAuth](https://developers.google.com/identity/protocols/oauth2/web-server).

## 5. Render settings and rollout

Use **New → Blueprint** only after spending approval. Select the authorized repository and `deployment/full-stack`, set the Blueprint path to `render.full-stack.yaml`, inspect all five proposed new service names and disks, and reject any change to existing services. Disable Blueprint auto-sync separately from service auto-deploy. The file pins service auto-deploy off. Disable previews that could create paid replicas. Leave root directory blank. If using manual service creation follow the same order and values in the table. Select Docker as runtime, use repository root as build context, and choose Private Service for the first four roles.

1. Configure the three private peers first. Use a different `KESTREL_SERVICE_TOKEN` per peer and an additional `KESTREL_WARDEN_ANCHOR_KEY` on Warden only. Record each private hostname from Connect → Internal. No public domain or web service for any peer.
2. Configure Controller with `KESTREL_DISCOVERY_TOKEN`, `KESTREL_VERIFICATION_TOKEN` and `KESTREL_WARDEN_TOKEN` matching those three respective peer secrets. The Blueprint supplies `KESTREL_DISCOVERY_HOST`, `KESTREL_VERIFICATION_HOST` and `KESTREL_WARDEN_HOST` from the private host property. In manual setup use the exact single-label internal names without scheme or port. The launcher accepts the service name with an optional Render suffix. If the assigned name differs, review DNS and adjust the strict allowlist before deployment.
3. Set `KESTREL_IDENTITIES` and `KESTREL_STAGING_CATALOG` on Controller using compact JSON. The following examples are templates. Replace every angle-bracket placeholder locally. Each subject must have its own viewer token, including the administrator. Only reviewed shared target assignments permit shared reads. Use different targets for isolation testing.

```json
{
  "<admin-token>":{"identity_ref":"google-<admin-hash>","roles":["viewer"],"targets":[]},
  "<first-token>":{"identity_ref":"google-<first-hash>","roles":["viewer"],"targets":["alpha"]},
  "<second-token>":{"identity_ref":"google-<second-hash>","roles":["viewer"],"targets":["beta"]}
}
```

```json
[{"workspace":"alpha","revision":"r1","endpoints":["booking-read"]},{"workspace":"beta","revision":"r2","endpoints":["catalog-read"]}]
```

4. Product uses `KESTREL_CONTROLLER_HOST` from the private Controller, `GOOGLE_OAUTH_ENABLED=true`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `KESTREL_ADMIN_SUB` and `GOOGLE_SUBJECT_TOKENS`. The last value has this shape.

```json
{"<admin-sub>":"<admin-token>","<first-sub>":"<first-token>","<second-sub>":"<second-token>"}
```

5. All secret or identity fields marked `sync: false` require manual entry. Do not reuse a shared environment group. If the assigned Product URL is unknown on initial sync, leave Product unready using an invalid callback value, record the assigned external hostname and then set the exact authorized callback in both places. Verify it against Render's `RENDER_EXTERNAL_HOSTNAME`. The launcher requires the default onrender.com hostname. Custom domains require a separately reviewed change. Never point the old demo at these variables.
6. All services set `WEB_CONCURRENCY=1`. Render supplies Product `PORT` and normally `RENDER_GIT_COMMIT`. The launcher supplies integrated mode, contract 1.0, revision, state directory and internal URLs. Do not add KESTREL or GOOGLE overrides, candidate registration, policy grants, proxy overrides or worker flags. Unexpected variables in these namespaces stop startup. Access logging is disabled in Uvicorn. Confirm provider and upstream logs exclude callback queries, headers and secrets before real sign-in.
7. Deploy manually at the reviewed SHA in dependency order. A Blueprint can start services concurrently. Retry dependent starts only once their prerequisites pass. Check disks are real mounts at `/var/data`, writable by UID 10001, and that schema creation succeeds. Refuse ephemeral fallback. Verify internal DNS and private listener inventory in Render. Product uses `/livez` for an HTTPS health check with its actual Host header. Private service probes are internal only. Ensure provider health requests pass the pinned host before advertising the URL.

## 6. Acceptance and user lifecycle

Run the following with the actual assigned origin. Record UTC time, commit, image IDs, redacted status, browser size, and reviewer. Keep identity data and raw logs private.

```powershell
$Product = (Read-Host 'Assigned HTTPS Product origin without trailing slash').TrimEnd('/')
Invoke-RestMethod "$Product/livez"
(Invoke-RestMethod "$Product/v1/health").data
(Invoke-RestMethod "$Product/api/meta").data
```

- Expect HTTP 200 from `/livez` with connected true and execution_ready false only when Controller mode, administrator binding and local account lookup pass. Product `/v1/health` must still return ready false. Controller `/v1/health` reports integrated and ready false. An unexpected true is a stop condition. A connection or HTTP 200 alone cannot satisfy operational release.
- In the private network verify authenticated peer `GET /v1/health` with each matching service secret through a protected runtime check. Discovery and Warden should return 503. Verification should return 200 and readiness false. All other peer paths, wrong tokens and mutations are refused. The Controller treats 503 as unavailable and successful negative health as blocked. Invalid responses never grant readiness. Check private service types and absence of external routes in the dashboard. Test loss of a disposable staging peer before inviting testers. Preserve the error state. The UI cannot distinguish a 503 from a disconnected peer without private diagnostics.
- Open the new Product HTTPS URL directly in desktop Chrome and a 390 px mobile browser. Confirm Google is enabled and raw token entry is absent. Sign in with a Google test account mapped but still pending. Expect denial. Complete an actual administrator sign-in, verify Google redirects to the exact callback and then local root. Check secure HttpOnly Strict session, Lax transaction cookie, no token storage, no callback parameters retained and blocked execution banner. The session cookie is opaque and rotated on successful login. Code flow uses S256 PKCE, nonce, single-use state, pinned Google metadata, RS256, issuer, audience, expiration and verified email checks.
- Under **My workspace → Account administration**, confirm the subject out of band. Select viewer or exporter, then Apply. The administrator manages enrollment only. Viewer reads scoped history. Exporter also generates authorized reports. Operator and reviewer retain existing project semantics outside this profile and cannot be issued here. Each change adds a UTC audit event, increments generation and invalidates old sessions. Reload before retrying stale edits. No account is created from public login. Adding a subject requires both secret maps, coordinated manual redeploy, then administrator approval. Keep the account register below 256 entries, maximum 64 application scopes per user. Environment size limits may reduce these limits.
- In separate browser profiles verify first and second accounts see alpha and beta respectively. Check the revision selector and synthetic endpoint labels. No Discovery evidence, live graph or finding is inferred from these labels. History is limited to the newest 100 scoped runs and 100 scoped revisions. A fresh deployment contains no runs. Where controlled historical records exist, check run, event, graph, inventory, evidence, approvals, audit, usage and retest history by run ID. Unavailable peer sections must stay unavailable. Only isolated project-owned test history is permissible. Never import private operational records to populate these views. No UI or API action should register targets, dispatch, halt, approve or request a retest in this profile.
- Test cross-scope reads, report and ticket denial, administrator denial, callback reuse, cancellation, provider outage, logout and revocation. Reports require fresh scope and exporter rights. JSON and Markdown generation archive a sanitized JSON snapshot. Last saved JSON requires the same subject and a fresh authorized run read. Tickets are generated separately. The local suite uses a synthetic blocked run to test export. If hosted history is empty, record hosted report acceptance as pending.
- Revoke in Product first, check a previously open session is rejected, then remove or rotate the matching Controller and Product credentials and restart both services. An administrator role change does not revoke an exposed bearer on the private Controller. Never reassign a token. Review sessions and changes after recovery. Sessions expire at 15 minutes idle or one hour absolute by default. One process holds up to 64 sessions and eight concurrent admissions. In-memory OAuth state expires after five minutes. Login limits may be shared behind Render proxies because forwarded addresses are ignored. Test burst behavior without relaxing the controls.
- Restart Product and Controller. Expect reauthentication, retained role history and retained catalog. Compare cross-scope denials after restart. Stop testing on stale access, unexpected active capability, data loss, credential leakage, or readiness mismatch.

## 7. Storage, backups and rollback

Each role owns its SQLite files on its own disk. The existing transaction models and security ledgers stay in place. Product schema version 1 stores account subject, role, generation, access changes and the ten latest distinct report payloads per owner/run. No bearer token, Google token, profile or session is persisted there. Treat subjects and reports as restricted personal data. Unknown schema or a bootstrap mismatch stops startup. Controller uses an additive `staging_revisions_v1` table. Repeating a matching manifest is idempotent. Changing an existing workspace/revision is refused. Issue a new revision instead. Removing a manifest item does not delete historical records. No existing database conversion is required.

SQLite preserves the current locking, idempotency, immutable reference and recovery behavior. A mounted Render disk restricts deployment to one instance and can introduce restart downtime. Avoid concurrent deployments. Alert on disk pressure, growing WAL files, lock timeouts, rejected sign-ins, unexpected ready states and failed backups. Managed PostgreSQL could support multiple workers only after SQL, transaction, migration, concurrency and failover parity tests and a shared session/admission design. A dedicated controlled environment is required for independent evidence and isolation. Neither alternative is configured here.

1. Quiesce changes and exports. Back up before each rollout and at least daily under an approved retention policy. Use the SQLite backup API for each existing database from the owning service. The example below targets Product in a Linux service shell. Adjust only the verified database path for each role. Reserve capacity first. The local copy is temporary and requires independent encrypted storage.
2. Store synchronized Warden database and anchor log, evidence files if present, exact release configuration and versioned key references as a protected set. Never put raw secrets, backups or logs into Git, CI artifacts or static hosting. Export through an approved encrypted backup channel with its own access controls and verify hashes. Render disk snapshots are supplementary. A colocated anchor is not independent custody.
3. Restore into empty isolated volumes with the matching reviewed image and protected configuration. Verify backup hashes, SQLite integrity and foreign keys, schema versions, immutable references and audit continuity before opening access. Reconcile administrator identity and every subsequent revocation against a separately protected register before restoring secret mappings. Invalidate all sessions and rotate compromised credentials. If continuity is uncertain, remain denied and escalate to the designated reviewer.
4. Compare users, scopes, report digests, revisions, audit sequence, budget ledger, receipts and idempotency counts before and after a disposable restart. Retest denied mutations and expired credentials. Record the achieved recovery time and recovery point. The local account backup test covers only SQLite copy and reopen. Multi-volume recovery remains a hosted exercise.

```sh
python - <<'PY'
from contextlib import closing
from pathlib import Path
import hashlib, os, sqlite3, time
os.umask(0o077)
source = Path('/var/data/product/accounts.sqlite3')
backup = source.with_name(source.name + '.' + str(time.time_ns()) + '.backup')
with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as src:
    with closing(sqlite3.connect(backup)) as dst:
        src.backup(dst)
        assert dst.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert not dst.execute('PRAGMA foreign_key_check').fetchall()
with backup.open('rb') as stream:
    print(backup.name, hashlib.file_digest(stream, 'sha256').hexdigest())
PY
```

For rollback, stop new sign-ins and changes, preserve a backup and record the failed SHA. Use Render manual deployment of the previously accepted commit with its matching secret versions. Verify schema compatibility before reusing a disk. Image rollback does not rewind data. Restore a verified backup only on an isolated volume and reconcile revocations first. For the first failed launch leave staging offline and retain the existing synthetic service. Never point the demo at a staging disk or delete a volume to clear a startup error.

## 8. Vercel CLI handoff

Yasharth, use the existing project only after the new origin passes independent HTTPS acceptance and the account owner approves linking it. Record the current production deployment URL for rollback. Use PowerShell from the candidate root and a signed-in, reviewed Vercel CLI. The packaging script builds in a fresh temporary folder and returns a static-only directory containing 23 public files and a header configuration. The public tour remains synthetic. No backend, secrets, .git directory, node_modules or project source should be in the upload.

```powershell
$Product = Read-Host 'Approved HTTPS Product origin without trailing slash'
$Site = & .\deployment\prepare_static.ps1 -ProductOrigin $Product
if (-not $Site) { throw 'No validated static directory' }
Push-Location -LiteralPath $Site
Get-ChildItem -Recurse -Force -File | Select-Object FullName
vercel whoami
vercel link --yes --scope yasharthpoddars-projects --project kestrel-dast
if ($LASTEXITCODE -ne 0) { throw 'Verify existing Vercel project access' }
vercel deploy --scope yasharthpoddars-projects
Pop-Location
```

Verify the preview URL returned by CLI. Check the landing page, local fonts, 3D visualizations, read-only demo, presentation, 404, CSP and navigation to the approved Product. Verify login, logout and denial on desktop and mobile again. No automatic production update. Only after a separate production decision, prepare an unaliased production deployment, test its exact URL, and promote only that URL.

```powershell
Push-Location -LiteralPath $Site
vercel deploy --prod --skip-domain --scope yasharthpoddars-projects
Pop-Location
```

```powershell
Push-Location -LiteralPath $Site
$Accepted = Read-Host 'Independently tested and approved production deployment URL'
vercel promote $Accepted --scope yasharthpoddars-projects
Pop-Location
```

For website rollback, promote the recorded prior working deployment through the same project after confirming its immutable URL. Verify the public alias and old demo link. See [link](https://vercel.com/docs/cli/link), [deploy](https://vercel.com/docs/cli/deploy) and [promote](https://vercel.com/docs/cli/promote).

## 9. Troubleshooting

| Symptom | Safe response |
|---|---|
| Startup refused | Check disk mount, UID permissions, exact role variables, private names and port, single worker, JSON, bootstrap identity and immutable revision conflicts. Logs intentionally omit configuration values. |
| Google button disabled or fixture banner | Verify the URL. The existing demo intentionally disables Google. Check Product metadata without adding variables to demo_runtime. |
| Redirect mismatch or rejected enrollment | Compare scheme, exact hostname and path, test audience, verified subject, active role, token pair and digest. Restart sign-in with a fresh state. Never use token fallback. |
| 400, 403, 409 or 429 | Use the pinned HTTPS origin. Check role, CSRF and generation. Wait for rate limit expiry. Never trust arbitrary forwarding headers. |
| Liveness fails | Verify Controller private DNS, administrator mapping with empty scope, disk and HTTP contract. A successful liveness response still means execution is blocked. |
| Empty inventory or unavailable peers | Confirm synthetic catalog labels and assigned scopes. Inspect private health. Never enable a fixture backend, candidate registration or Warden policy to clear a warning. |
| Missing imports or network tests fail | Install the pinned locks in separate environments. Reproduce on a socket-capable CI host with Docker. Keep the failing jobs mandatory. |

## 10. Independent acceptance register

The authoritative documents remain [DECISIONS](../integration/DECISIONS.md), [RELEASE_ACCEPTANCE](../integration/RELEASE_ACCEPTANCE.md), [FINAL_OWNER_REVIEW_PACKET](../integration/FINAL_OWNER_REVIEW_PACKET.md) and [COMPETITION_PREP](../integration/COMPETITION_PREP.md). Yasharth gathers evidence for the exact reviewed commit and image digests. Prem confirms authorized owners and reviewers and makes the final release decision. Preserve existing custody requirements. Independent review cannot be self-certified.

| Gate | Present behavior | Required evidence and safe check | Review authority |
|---|---|---|---|
| D01 | Explicit viewers and revoked Product sessions. Integrated operational identities remain blocked. | Ratify service identity, expiry, rotation, revocation and custody. Demonstrate wrong scope and retired credentials denied on isolated records. | Credential custodian and identity reviewer |
| D02 | No active limits or Warden policy. | Ratify immutable limits, deadlines and policy binding. Verify mismatched revisions and expired references are refused offline. | Policy and budget owners |
| D03 | Approval actions denied. | Verify canonical binding and reviewer delegation with isolated negative cases. No operational approvals. | Authorized independent reviewer |
| D04 | No execution or receipt replay. | Reconcile signed authoritative receipt, idempotency and recovery evidence from controlled test records. Unknown outcomes must stay blocked. | Recovery and receipt owners |
| D05 | Manifest source labeled synthetic. No acquired findings asserted. | Review independent evidence, acquisition provenance, fixture separation and abstention on missing proof. | Evidence reviewer and independent evaluator |
| D06 | Product distinguishes connection from readiness. | Capture hosted browser, TLS, Google, privacy, role, report, denial and outage evidence at both screen sizes. | Product reviewer and account owner |
| D07 | Health-only peers. No independent egress assurance. | Require independently observed isolation, protected audit anchoring and recovery in a separately controlled environment. Review a deny-only exercise. | Independent containment reviewer and release authority |

Keep operational release blocked until all required signatures, exact-image evidence, acceptance checks and applicable independent evaluation are in the owner packet. A hosted read-only console never enables scanning or establishes blind benchmark results.
