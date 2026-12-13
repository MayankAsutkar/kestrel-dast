# Google identity integration — design proposal

**Status: not implemented; requires security review and an approved PR #22 baseline.** The current login button is intentionally disabled. The scoped Controller-token login remains the only operational human sign-in path in this UI. No Google identity, role, or session is simulated.

## Proposed flow

Use a maintained Python OpenID Connect/OAuth client compatible with the Product's FastAPI runtime. Product should initiate a server-side Authorization Code flow with PKCE, one-time `state`, and OIDC `nonce`; keep short-lived transactions in a bounded server-side store. Use only `openid email` (add `profile` only if its display name is needed). Do not request offline access. On callback, consume the transaction once, exchange the code server-to-server, and use the library to validate signature, issuer, audience, expiry and nonce. Require verified email only where the approved account policy says so. Key the external identity by `(issuer, sub)`, never email alone.

Only after identity verification should Product resolve that subject against an explicit server-managed Kestrel identity mapping and current account state. Unknown identities are denied or shown an access-pending message. No default role, domain-derived privilege, browser-supplied role or automatic account creation. The resulting Kestrel session must use the reviewed BFF session implementation, rotate its identifier, retain CSRF protections, and re-check current authorization. Do not retain Google tokens after identity establishment unless an approved requirement needs them; do not send Google tokens to Controller.

### Controller contract gate

Before any Google-authenticated human can access operational APIs, the team must approve how the Product conveys the human principal, effective role and target/run scope to Controller. The existing scoped-token contract must not become one shared unrestricted credential behind a Google login. If Controller cannot securely authorize the delegated principal and object scope, keep operational API access unavailable to these identities. This proposal does not alter the Controller contract or Warden.

## Configuration proposal (names are not active settings)

Add only after the backend design is approved. Keep all values server-side; deployment secrets belong in the secret manager, not this repository or browser assets.

```dotenv
GOOGLE_OAUTH_ENABLED=false
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GOOGLE_REDIRECT_URI=
KESTREL_PUBLIC_BASE_URL=
```

Reuse the approved session secret rather than introducing a second session key. `GOOGLE_REDIRECT_URI` must be an exact registered backend callback URI. Integrated deployments require HTTPS and a validated canonical public URL. The current UI has no callback endpoint; do not register a callback until its reviewed route exists. No `.env` file or credentials were added.

## Identity and authorization mapping

Map the immutable provider `(iss, sub)` to an existing Kestrel principal and the existing server-side roles/scopes. Mapping data must be administered through an already authorized mechanism or protected deployment configuration. Re-evaluate account disablement, role changes, resource scope and session revocation at the server. Email domain may be an additional admission condition only when based on validated claims; it never grants a role. Keep human principals, scoped operator tokens, internal service identities and synthetic fixture identities distinct.

## Session and failure controls

Use the reviewed session store: cryptographically random IDs, rotation on login, bounded capacity, idle and absolute expiry, revocation, secure HttpOnly cookies, deployment-appropriate SameSite, CSRF on state changes, and safe trusted-proxy handling. Rate-limit initiation, callbacks and failed token logins. Bound and expire unauthenticated OAuth transactions separately; rejected callbacks must not allocate an authenticated session. Validate return destinations against local relative paths to prevent open redirects. Fail closed on provider or upstream errors. Kestrel logout invalidates its session; it does not promise to sign the user out of Google.

## Test plan before enabling

Use a mocked provider locally for valid approved subject, unknown subject, disabled identity, cancel/error callback, invalid/replayed state, invalid/replayed nonce, bad signature, issuer/audience mismatch, expiry, unverified email policy, callback replay, provider outage, open redirect, transaction-capacity exhaustion and callback rate limits. Assert that failures create no authenticated session and leak no tokens. Test role and object boundaries, cross-target/run denial, role revocation, CSRF, logout, session rotation, expiry and capacity under the approved security baseline. A genuine Google sign-in remains unverified until an authorized OAuth client and test account are configured.

## Google Cloud owner checklist

The exact callback remains TBD until a backend route is approved. Afterwards: select the authorized Google Cloud project; configure Google Auth Platform/consent and the appropriate internal or external audience; register test users if required; create a Web application OAuth client; register the exact backend callback URI (scheme, host, path and trailing slash must match); add authorized JavaScript origins only if the selected flow requires them; place client ID and secret in the server secret manager; enable the flag only in the intended environment; test with an authorized account; rotate/revoke a secret if exposed; complete applicable production verification requirements. Never send a client secret through chat, an issue, or this repository.

Google's current guidance describes the server-side web flow and exact redirect URI matching in [Using OAuth 2.0 for Web Server Applications](https://developers.google.com/identity/protocols/oauth2/web-server) and the required OIDC nonce/replay protection in [OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect). Verify current console requirements when configuring the actual project.
