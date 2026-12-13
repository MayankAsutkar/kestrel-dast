# Google identity integration

**Implementation status:** server-side OAuth/OIDC code is reconciled with the security baseline; Google sign-in remains disabled by default. A fresh genuine login on this reconciled candidate remains an acceptance gate. The button becomes available only when the server has valid OAuth configuration and an explicit subject-to-scoped-token enrollment map. This feature does not authorize users by email domain and does not change Controller or Warden contracts.

## Authorization model

Google establishes a human identity. Product accepts only a verified Google ID token with the expected issuer, audience, expiry and nonce. The immutable `(issuer, sub)` identity is then looked up in `GOOGLE_SUBJECT_TOKENS`, a protected server-side map to a unique, individually scoped Controller token. Product calls `GET /v1/auth/session` with that token before creating or rotating the bounded Product session. The token remains in server memory and is used for every subsequent Controller request; Controller continues to enforce roles and target scopes on each operation.

Every enrolled Google subject must have a distinct Controller token that Controller itself binds to the intended Kestrel principal and only the approved roles/scopes. Tokens must not be shared across subjects or mapped to a service identity. Product cannot infer Controller's role/scope map from the V1 session response, so enrollment requires operator review against Controller's trusted identity configuration. If this mapping cannot be maintained, leave Google OAuth disabled and continue using scoped-token login.

No Google token is sent to Controller, persisted after callback handling, or returned to browser code. The browser receives only the existing opaque `HttpOnly` Product session cookie and in-memory CSRF token. The optional profile in `/api/session` contains only the verified name/email needed for the header; it contains no Google subject, ID token, access token, Controller token, role, or scope. Sign-out invalidates the Kestrel session only; it does not sign the user out of their Google account.

## Flow and protections

`GET /auth/google` creates state, nonce and an S256 PKCE verifier; only the challenge is sent to Google. A short-lived (five-minute), bounded, process-local record binds state, nonce, verifier, a fixed `/` return path, and a random browser-binding cookie. That cookie is `HttpOnly`, `SameSite=Lax`, scoped to the callback path and Secure for integrated operation. The callback consumes state once and verifies the browser binding before code exchange. Authlib performs the authorization-code exchange and ID-token signature/claim verification against Google's pinned discovery document and JWKS; accepted signing is constrained to RS256. Unknown or unverified identities are denied before session allocation. Provider, mapping, or Controller failures fail closed with generic UI messages.

OAuth initiation and callback have bounded per-process rate limits; transaction and Product session stores are also bounded. These controls currently have the same single-process limitation as the existing in-memory Product session store. Do not run multiple Product workers or replicas with OAuth enabled until these stores and rate limits use an approved shared, atomic backend. Existing CSRF checks for Product mutations, same-origin checks, session rotation, idle/absolute session expiration and logout are preserved. OAuth state is additional to, not a replacement for, application CSRF.

Google OAuth may be enabled only in integrated mode with secure cookies. Production callback URIs must be HTTPS. The sole HTTP exception is explicitly gated local development: the process must bind loopback, `KESTREL_PORT` must match, and the callback must be exactly `http://localhost:<port>/auth/google/callback`. No arbitrary return URL is accepted. Callback parameters are scrubbed by a fixed-path redirect after processing.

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

The feature uses the existing `KESTREL_SESSION_TTL_S`, `KESTREL_SESSION_IDLE_TTL_S`, `KESTREL_MAX_SESSIONS`, and `KESTREL_COOKIE_SECURE` settings. Do not set integrated cookies insecure. Local Google callback cookie protection still uses Secure because Google OAuth is restricted to integrated mode.

## Google Cloud setup

1. Select an authorized Google Cloud project and open Google Auth Platform. Configure the consent screen/audience appropriate to the organization: use **Internal** only for an eligible Workspace organization; otherwise use **External** and add authorized test users while in testing.
2. Create an OAuth client of type **Web application**. Register this exact development redirect URI: `http://localhost:8315/auth/google/callback`. Production must use the exact HTTPS URI of the deployed callback. No JavaScript origin is required by this server-side redirect flow.
3. Store the client ID and client secret in the local secret manager or deployment secret store. Set the environment variables above without committing a `.env` file. The only requested scopes are `openid email profile`; no offline access or refresh token is requested.
4. Create/confirm one distinct scoped Controller identity token per approved Google `sub`. Add the subject-to-token mapping only to protected Product configuration after reviewing each Controller principal's roles and targets. Do not map all users to one operator/service token.
5. Start Product locally with loopback bind and integrated Controller config, integrated execution still blocked, and the exact callback. Confirm `/api/meta` reports Google auth enabled, then sign in with an authorized test account. Unknown Google accounts must be denied and must not consume Product session capacity.
6. For production, use HTTPS callback and secure cookies, restrict the Google audience appropriately, complete any required Google app verification, and use separate testing/production OAuth clients and secrets. Rotate/revoke a client secret immediately if exposed. Disable the feature by setting `GOOGLE_OAUTH_ENABLED=false`, removing the identity mapping, or revoking the user's scoped Controller token.

Google requires the redirect URI to exactly match the registered URI and permits localhost HTTP for local testing; its current server flow is documented in [Using OAuth 2.0 for Web Server Applications](https://developers.google.com/identity/protocols/oauth2/web-server). Google recommends using `sub`, not email, as the stable account identifier and validating signature, issuer, audience and expiry; see [OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect). Recheck the Google Cloud console requirements at configuration time.

## Verification status and tests

Automated tests use a deterministic mocked identity provider and local Controller fixture. They must cover successful mapped identity, unknown identity, token rejection, invalid/replayed/expired state, browser binding, duplicate parameters, cancellation, provider failure, session capacity, session rotation, logout, token-login regression, configuration validation, and public-demo isolation. Authlib's token validator is separately exercised with signed local ID tokens/JWKS for valid and invalid signature, issuer, audience, nonce, expiry and email verification. These tests are not a genuine Google login.

A genuine Google login remains **not verified** until an authorized Google Cloud web OAuth client, its callback registration and a controlled test account are configured. Never request or commit the client secret. The security-hardening PR and final integrated session-admission review must be approved before enabling this for deployment. Integrated DAST remains governed by the existing D01–D07/Warden controls and is not started by authentication.

## Post-merge reconciliation (13 December 2026)

Both login paths validate the canonical Controller admission response, including its mode, before rotating the same SessionStore. They share the bounded in-flight admission counter; the Controller retains its shared SQLite admission limit. Invalid or incompatible responses allocate no session. Existing ASCII token validation, fresh CSRF, idle/absolute expiry and logout remain authoritative.

OAuth refuses known multi-worker environment settings (`WEB_CONCURRENCY`, `UVICORN_WORKERS`, `KESTREL_PRODUCT_WORKERS`) other than `1`. This cannot detect arbitrary external replicas or launcher flags: deployment review must enforce exactly one process and replica. Multi-worker OAuth is unsupported until shared atomic session, transaction and rate-limit mechanisms are approved.

The explicit localhost exception also supports a standalone synthetic Controller for genuine identity-only login checks, with secure localhost cookies. This proves neither integrated deployment nor DAST acceptance. Default deployment and Compose keep OAuth disabled. Human security review and fresh genuine-login evidence are required before merge/enablement.
