# Google identity integration

**Implementation status:** server-side OAuth/OIDC code is implemented, but Google sign-in is disabled by default and no genuine Google login has been performed. The button becomes available only when the server has valid OAuth configuration and an explicit subject-to-scoped-token enrollment map. This feature does not authorize users by email domain and does not change Controller or Warden contracts.

## Authorization model

Google establishes a human identity. Product accepts only a verified Google ID token with the expected issuer, audience, expiry and nonce. The immutable `(issuer, sub)` identity is then looked up in `GOOGLE_SUBJECT_TOKENS`, a protected server-side map to a unique, individually scoped Controller token. Product calls `GET /v1/session` with that token before creating or rotating the bounded Product session. The token remains in server memory and is used for every subsequent Controller request; Controller continues to enforce roles and target scopes on each operation.

Every enrolled Google subject must have a distinct Controller token that Controller itself binds to the intended Kestrel principal and only the approved roles/scopes. Tokens must not be shared across subjects or mapped to a service identity. Product cannot infer Controller's role/scope map from the V1 session response, so enrollment requires operator review against Controller's trusted identity configuration. If this mapping cannot be maintained, leave Google OAuth disabled and continue using scoped-token login.

No Google token is sent to Controller, persisted after callback handling, or returned to browser code. The browser receives only the existing opaque `HttpOnly` Product session cookie and in-memory CSRF token. The optional profile in `/api/session` contains only the verified name/email needed for the header; it contains no Google subject, ID token, access token, Controller token, role, or scope. Sign-out invalidates the Kestrel session only; it does not sign the user out of their Google account.

## Flow and protections

`GET /auth/google` creates state, nonce and an S256 PKCE verifier; only the challenge is sent to Google. A short-lived (five-minute), bounded, process-local record binds state, nonce, verifier, a fixed `/` return path, and a random browser-binding cookie. That cookie is `HttpOnly`, `SameSite=Lax`, scoped to the callback path and Secure whenever OAuth is enabled. The callback consumes state once and verifies the browser binding before code exchange. Authlib performs the authorization-code exchange and ID-token signature/claim verification against Google's pinned discovery document and JWKS; accepted signing is constrained to RS256. Unknown or unverified identities are denied before session allocation. Provider, mapping, or Controller failures fail closed with generic UI messages.

OAuth initiation and callback have bounded per-process rate limits; transaction and Product session stores are also bounded. These controls currently have the same single-process limitation as the existing in-memory Product session store. Do not run multiple Product workers or replicas with OAuth enabled until these stores and rate limits use an approved shared, atomic backend. Existing CSRF checks for Product mutations, same-origin checks, session rotation, idle/absolute session expiration and logout are preserved. OAuth state is additional to, not a replacement for, application CSRF.

Google OAuth requires secure cookies. Production callback URIs must be HTTPS. HTTP is explicitly gated to local development: either Product itself binds loopback and the callback port matches `KESTREL_PORT`, or the fixed V5 Docker lab publishes its container port 8115 on host loopback port 8116. The latter exception requires `KESTREL_MODE=lab`, `KESTREL_LAB_CONTAINER=1`, the fixed Controller URL, and `http://127.0.0.1:8116/auth/google/callback`. No arbitrary return URL is accepted. Callback parameters are scrubbed by a fixed-path redirect after processing.

## Configuration

Keep all values in the deployment secret manager or a gitignored local `.env`; never place real values in source, browser assets, screenshots, tests, audit logs or chat.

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

The local example is only valid on loopback, only for development, and only when Controller is an explicitly approved integrated endpoint. For deployment, use HTTPS and remove `KESTREL_GOOGLE_ALLOW_LOOPBACK_HTTP`. `GOOGLE_SUBJECT_TOKENS` is sensitive server-side configuration, not a frontend/public setting. Each token must be unique and have a narrowly scoped Controller identity; enrollment is deny-by-default. `GOOGLE_OAUTH_ENABLED=false` is the safe default. Missing configuration never falls back to a fixture or token.

### Existing V5 Docker lab on port 8116

The current eight-container lab already mounts a per-service private runtime file at `.live-lab-local/docker/sessions/<active-session>/secrets/product.json`. Enable Google only in that Product file, after reviewing one approved Google `sub` and its unique scoped **viewer** Controller token. Keep its existing lab mode, internal port 8115, bind `0.0.0.0`, and fixed Controller URL. Set `KESTREL_COOKIE_SECURE` to `1` and add these Product-only string entries (substitute real values locally; never commit or send the file):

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

These entries are merged into the existing JSON object, not used to replace it. The file remains gitignored and mounted only into Product. Recreate **only** Product with the active session's `LAB_SESSION_DIR` and `docker compose -f compose.live-lab.yaml -p kestrel-live-v5 up -d --no-build --no-deps --force-recreate product`; do not run `start`, `down`, or a new benchmark. Open `http://127.0.0.1:8116/` for Google sign-in so the initiating browser and callback use the same hostname.

In Google Cloud Console, choose the existing **Web application** OAuth client and register the exact **Authorized redirect URI** `http://127.0.0.1:8116/auth/google/callback` (no trailing slash). Configure the account as an allowed test user if the consent screen is in External testing mode; this is separate from Product's required `sub` enrollment. No JavaScript origin is needed for this server-side flow. After enabling, `/api/meta` must report `google_auth_enabled: true`; verify the Google redirect, callback, refresh, navigation, logout, unknown-subject denial, and scoped-token fallback in the actual browser. Without an authorized client, approved subject, and distinct scoped token, keep OAuth disabled and use the fallback.

The feature uses the existing `KESTREL_SESSION_TTL_S`, `KESTREL_SESSION_IDLE_TTL_S`, `KESTREL_MAX_SESSIONS`, and `KESTREL_COOKIE_SECURE` settings. Do not set integrated or local Google cookies insecure. The localhost HTTP exception still requires Secure cookies.

## Google Cloud setup

1. Select an authorized Google Cloud project and open Google Auth Platform. Configure the consent screen/audience appropriate to the organization: use **Internal** only for an eligible Workspace organization; otherwise use **External** and add authorized test users while in testing.
2. Create an OAuth client of type **Web application**. Register the exact local redirect URI for the deployment being tested: `http://localhost:8315/auth/google/callback` for the standalone example above, or `http://127.0.0.1:8116/auth/google/callback` for the V5 Docker lab. Production must use the exact HTTPS URI of the deployed callback. No JavaScript origin is required by this server-side redirect flow.
3. Store the client ID and client secret in the local secret manager or deployment secret store. Set the environment variables above without committing a `.env` file. The only requested scopes are `openid email profile`; no offline access or refresh token is requested.
4. Create/confirm one distinct scoped Controller identity token per approved Google `sub`. Add the subject-to-token mapping only to protected Product configuration after reviewing each Controller principal's roles and targets. Do not map all users to one operator/service token.
5. For the standalone example, start Product locally with loopback bind and the approved integrated Controller config. For the V5 Docker lab, retain its fixed eight-container topology and recreate Product only after its protected config is complete. Confirm `/api/meta` reports Google auth enabled, then sign in with an authorized test account. Unknown Google accounts must be denied and must not consume Product session capacity.
6. For production, use HTTPS callback and secure cookies, restrict the Google audience appropriately, complete any required Google app verification, and use separate testing/production OAuth clients and secrets. Rotate/revoke a client secret immediately if exposed. Disable the feature by setting `GOOGLE_OAUTH_ENABLED=false`, removing the identity mapping, or revoking the user's scoped Controller token.

Google requires the redirect URI to exactly match the registered URI and permits localhost HTTP for local testing; its current server flow is documented in [Using OAuth 2.0 for Web Server Applications](https://developers.google.com/identity/protocols/oauth2/web-server). Google recommends using `sub`, not email, as the stable account identifier and validating signature, issuer, audience and expiry; see [OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect). Recheck the Google Cloud console requirements at configuration time.

## Verification status and tests

Automated tests use a deterministic mocked identity provider and local Controller fixture. They must cover successful mapped identity, unknown identity, token rejection, invalid/replayed/expired state, browser binding, duplicate parameters, cancellation, provider failure, session capacity, session rotation, logout, token-login regression, configuration validation, and public-demo isolation. Authlib's token validator is separately exercised with signed local ID tokens/JWKS for valid and invalid signature, issuer, audience, nonce, expiry and email verification. These tests are not a genuine Google login.

A genuine Google login remains **not verified** until an authorized Google Cloud web OAuth client, its callback registration and a controlled test account are configured. Never request or commit the client secret. The security-hardening PR and final integrated session-admission review must be approved before enabling this beyond the isolated local lab. Integrated DAST remains governed by the existing D01–D07/Warden controls and is not started by authentication.
