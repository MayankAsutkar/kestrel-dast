# Kestrel Google identity integration

**Google sign-in is disabled by default.** The server-side OAuth 2.0 and OpenID Connect (OIDC) code has been reconciled with the security baseline. A fresh Google login on this candidate still needs verification. See [Verification and release requirements](#verification-and-release-requirements) before enabling the feature outside the isolated local lab.

Product shows the Google sign-in button only when the server has valid OAuth settings and an explicit mapping from approved Google subjects to scoped Controller tokens. Email domains grant no access. The Controller and Warden contracts remain unchanged.

## How sign-in works

1. **Start the transaction.** `GET /auth/google` creates state, a nonce and a PKCE verifier. Product sends Google the S256 challenge and keeps the verifier on the server. A bounded, process-local store holds the state, nonce, verifier, fixed return path (`/`) and browser binding for five minutes.
2. **Bind the callback to the browser.** Product sets a random, callback-only cookie with `HttpOnly`, `SameSite=Lax` and `Secure`. The callback consumes the state once and checks the browser binding before exchanging the authorization code.
3. **Verify the identity.** Authlib exchanges the code and verifies the Google ID token using Google’s pinned discovery document and JSON Web Key Set (JWKS). Product accepts only RS256 signatures and checks the issuer, audience, expiry, nonce and email verification status.
4. **Check enrollment.** Product identifies the account by the verified issuer and subject (`sub`). For the trusted Google issuer, Product looks up `sub` in the protected server-side `GOOGLE_SUBJECT_TOKENS` map. Unknown or unverified accounts cannot obtain a session.
5. **Request Controller admission.** Product calls `GET /v1/auth/session` with the enrolled Controller token. It validates the response, including the Controller mode, before creating or rotating the Product session. Controller enforces roles and target scopes on every subsequent request.
6. **Finish the callback.** Product redirects to `/` to clear callback parameters from the address bar. Provider, mapping or Controller failures deny access and produce a generic message.

### Session and data handling

- Product keeps the scoped Controller token in server memory. It never forwards Google tokens to Controller, retains them after callback processing or exposes them to browser code.
- The browser receives an opaque `HttpOnly` Product session cookie and an in-memory CSRF token. The optional profile in `/api/session` contains only the verified name and email needed for the header. It excludes the Google subject, all tokens, roles and scopes.
- Product retains same-origin and CSRF checks for mutations, session rotation, idle and absolute expiry, and logout. OAuth state protects the login transaction separately from application CSRF checks.
- Signing out ends the Kestrel session. The user stays signed in to Google.

## Before enabling Google sign-in

### Review each Controller identity

Assign each approved Google subject a **unique, individually scoped Controller token**. Confirm that Controller binds the token to the intended Kestrel principal with only the approved roles and targets. Never share a token across subjects or use a service identity.

The V1 session response does not expose the full role and scope mapping. An operator must check each enrollment against Controller’s trusted identity configuration. If the mapping cannot be maintained, keep `GOOGLE_OAUTH_ENABLED=false` and use scoped-token login. Missing configuration never grants access through a fixture or default token.

### Run one Product process and one replica

OAuth transactions, Product sessions and rate limits for initiation and callback are bounded and process-local. Run exactly **one Product worker in one replica**. See [Post-merge reconciliation](#post-merge-reconciliation-13-december-2026) for startup checks and deployment limits.

### Choose the callback for your environment

| Environment | Authorized redirect URI | Conditions |
| --- | --- | --- |
| Standalone local example | `http://localhost:8315/auth/google/callback` | Product binds to loopback and the callback port matches `KESTREL_PORT`. |
| V5 Docker lab | `http://127.0.0.1:8116/auth/google/callback` | The fixed lab publishes container port `8115` on host loopback port `8116`. |
| Production | `https://<product-host>/auth/google/callback` | Use the deployed HTTPS hostname and remove `KESTREL_GOOGLE_ALLOW_LOOPBACK_HTTP`. |

Register the exact URI, including the scheme, hostname, port and path. Omit the trailing slash. Start sign-in on the same hostname as the callback. Switching between `localhost` and `127.0.0.1` can break the browser binding.

**Secure cookies are required in every environment.** Only the two local configurations above permit HTTP with `KESTREL_GOOGLE_ALLOW_LOOPBACK_HTTP=1`. Product accepts only the fixed return path.

## Google Cloud setup

1. Open Google Auth Platform in an authorized Google Cloud project. Choose **Internal** only for an eligible Workspace organization. Otherwise, choose **External** and add approved test users while the app is in testing. Google test-user access and Kestrel subject enrollment are separate requirements.
2. Select or create a **Web application** OAuth client. For the V5 lab, use the existing client. Add the exact **Authorized redirect URI** from the table above. This server-side flow requires no JavaScript origin.
3. Store the client ID and client secret in the appropriate secret store. Product requests only `openid email profile`. It requests neither offline access nor a refresh token.
4. Review each Controller identity and add its Google subject mapping to Product’s protected configuration.
5. For production, use separate OAuth clients and secrets for testing and deployment. Restrict the audience and complete any required Google app verification.

## Product configuration

Keep real credentials and subject mappings in a deployment secret manager, a Git-ignored local `.env` or the lab’s private Product file. Never include them in source code, browser assets, screenshots, tests, audit logs or chat. Revoke or rotate an exposed client secret immediately.

Product continues to use `KESTREL_SESSION_TTL_S`, `KESTREL_SESSION_IDLE_TTL_S`, `KESTREL_MAX_SESSIONS` and `KESTREL_COOKIE_SECURE`.

### Standalone local example

This example requires an explicitly approved integrated Controller endpoint and a loopback-only Product bind. Use it only for authorized local development. The isolated synthetic Controller option is described under [Post-merge reconciliation](#post-merge-reconciliation-13-december-2026).

```dotenv
KESTREL_MODE=integrated
KESTREL_BIND_HOST=127.0.0.1
KESTREL_PORT=8315
KESTREL_CONTROLLER_URL=https://<approved-controller-host>
KESTREL_COOKIE_SECURE=1
GOOGLE_OAUTH_ENABLED=true
GOOGLE_CLIENT_ID=<web-client-id>
GOOGLE_CLIENT_SECRET=<server-only-client-secret>
GOOGLE_REDIRECT_URI=http://localhost:8315/auth/google/callback
KESTREL_GOOGLE_ALLOW_LOOPBACK_HTTP=1
GOOGLE_SUBJECT_TOKENS={"<approved-google-subject>":"<unique-scoped-controller-token>"}
```

Start Product with the approved configuration and open `http://localhost:8315/`.

### Existing V5 Docker lab on port 8116

Keep the existing eight-container lab running. Review one approved Google `sub` and its unique scoped **viewer** Controller token. Edit only the private file mounted into Product for the active session.

```text
.live-lab-local/docker/sessions/<active-session>/secrets/product.json
```

Keep `KESTREL_MODE=lab`, `KESTREL_LAB_CONTAINER=1`, the internal port `8115`, the bind address `0.0.0.0` and the fixed Controller URL. Preserve the host loopback mapping to port `8116`.

**Merge these string entries into the existing JSON object.** Preserve all other keys. The subject map is a JSON-encoded string inside this file.

```json
{
  "KESTREL_COOKIE_SECURE": "1",
  "KESTREL_GOOGLE_ALLOW_LOOPBACK_HTTP": "1",
  "GOOGLE_OAUTH_ENABLED": "true",
  "GOOGLE_CLIENT_ID": "<existing Google Web application client ID>",
  "GOOGLE_CLIENT_SECRET": "<server-only client secret>",
  "GOOGLE_REDIRECT_URI": "http://127.0.0.1:8116/auth/google/callback",
  "GOOGLE_SUBJECT_TOKENS": "{\"<approved Google sub>\":\"<unique scoped viewer Controller token>\"}"
}
```

Keep the file Git-ignored and mounted only into Product. With `LAB_SESSION_DIR` set to the active session directory, recreate **only Product**.

```sh
docker compose -f compose.live-lab.yaml -p kestrel-live-v5 up -d --no-build --no-deps --force-recreate product
```

Do not run `start`, `down` or a new benchmark. Open `http://127.0.0.1:8116/` and follow the browser checks below.

## Verification and release requirements

**A fresh Google login on this candidate remains unverified.** Before merge or enablement beyond the isolated local lab, obtain fresh login evidence, approval of the security-hardening PR and final approval of the integrated session-admission review. Keep OAuth disabled in the default deployment and Compose configuration.

Authentication never starts an integrated DAST run. Existing D01–D07 and Warden controls continue to govern those runs.

### Browser acceptance checklist

Use an authorized Google Cloud web client, its registered callback and a controlled test account. Keep the client secret private.

- [ ] Confirm that `/api/meta` reports `google_auth_enabled: true` in the configured test environment.
- [ ] Sign in with an enrolled account. Verify the Google redirect, callback and return to `/` without callback parameters.
- [ ] Refresh the page and navigate within Kestrel. Confirm the same user remains signed in.
- [ ] Sign out and confirm that the Kestrel session is invalidated.
- [ ] Try an unenrolled Google account that can reach the callback. Confirm denial without consuming Product session capacity.
- [ ] Confirm that scoped-token login still works independently.

### Automated coverage

Tests use a deterministic, mocked identity provider and a local Controller fixture. Required coverage includes mapped and unknown identities, rejected tokens, invalid or expired state, state replay, browser binding, duplicate parameters, cancellation, provider failure, session capacity, rotation, logout, scoped-token login, configuration validation and public-demo isolation.

Separate Authlib tests use locally signed ID tokens and a local JWKS to exercise valid tokens and failures involving signatures, issuer, audience, nonce, expiry and email verification. A genuine Google login still requires the browser checks above.

## Post-merge reconciliation (13 December 2026)

Both Google and scoped-token login validate the canonical Controller admission response, including its mode, before creating or rotating a session in the same `SessionStore`. Both share a bounded counter for in-flight admissions. Controller retains its shared SQLite admission limit. Invalid or incompatible responses allocate no session. ASCII token validation, fresh CSRF tokens, idle and absolute expiry, and logout remain in force.

OAuth rejects values other than `1` for `WEB_CONCURRENCY`, `UVICORN_WORKERS` and `KESTREL_PRODUCT_WORKERS` when set. These checks cannot detect arbitrary launcher flags or external replicas. Deployment review must confirm one process and one replica. Multiple workers or replicas remain unsupported until approved shared, atomic storage and controls cover sessions, OAuth transactions and rate limits.

The explicit localhost exception also permits a standalone synthetic Controller with secure localhost cookies. A genuine Google login in that setup verifies identity only. Integrated deployment and DAST acceptance require separate evidence.

## Disabling access

Set `GOOGLE_OAUTH_ENABLED=false` to disable Google sign-in globally. To withdraw an individual enrollment, remove the subject mapping. Revoke the corresponding scoped Controller token to withdraw its Controller access.

## Google references

Recheck Google’s current requirements when configuring the client.

- [Using OAuth 2.0 for Web Server Applications](https://developers.google.com/identity/protocols/oauth2/web-server)
- [OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect)