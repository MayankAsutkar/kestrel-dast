# Security review — product component (self-review, external review pending)

## Threats and controls

| Threat | Control | Test |
|---|---|---|
| Hostile target text → XSS in the UI | DOM builder with allowlisted tags/attrs; text nodes only; no `innerHTML`/`eval`; CSP `script-src 'self'`; hrefs pass `safeHref` | `dom_safety.test.mjs`, E2E inert-text check |
| Token theft from the browser | Controller token kept server-side; HttpOnly + SameSite=Strict cookie; CSRF value in memory; no persistent storage | `test_login_cookie_flags_and_token_never_returned`, E2E storage check |
| CSRF / cross-origin mutation | CSRF header (hmac compare) + Origin check + Idempotency-Key on every POST/DELETE | `test_mutation_requires_csrf_and_idempotency`, `test_cross_origin_post_refused` |
| Hidden side effects from page reads | GET routes only read; fixture mutation counter verified | `test_get_requests_are_side_effect_free`, E2E |
| Malicious / broken upstream | Strict pydantic DTOs (`extra=forbid`), duplicate keys, NaN, size cap (streamed), redirect refusal, version check, run-binding checks | `test_client_rejects_bad_upstream`, malformed / stale scenarios, `test_out_of_order_events_rejected` |
| SSRF / open proxy | Fixed allowlist of Controller routes; path IDs regex-validated; controller URL from config only (no credentials / path / query); standalone loopback-only | `test_path_parameters_validated`, `test_config_fails_closed`, `test_client_refuses_non_contract_paths` |
| Fixture data mistaken for live | Mode separation, upstream mode check, banners, report labels, benchmark contamination refusal | `test_integrated_mode_refuses_fixture_controller`, `test_cli_require_live_refuses_fixture` |
| Secrets in exports | Sanitizer: bearer, JWT, key=value secrets, Luhn-valid card numbers, control/bidi chars, length bound | `test_sanitizer_redacts` |
| Blind labels leaking to scanners | `.gitignore`; runner refuses private labels in repo | `test_cli_refuses_private_labels_inside_repo` |
| Resource exhaustion | 64 KB request bodies, bounded pagination (10 pages), bounded sessions (LRU), bounded polling with backoff | config + UI tests |

## Residual risks

- Sessions are in memory: a restart signs everyone out, and there is no
  multi-instance support.
- Integrated deployments must sit behind HTTPS (secure cookies are forced).
  TLS termination is out of scope for this component.
- Fixture test hooks (`/fixture/state`, `/fixture/scenario`) exist only in
  the fixture double, never in the product. Do not expose the fixture beyond
  loopback.
- No external penetration test or reviewer sign-off yet.

## Dependencies (pinned; licenses read from installed package metadata)

| Package | Version | License | Use |
|---|---|---|---|
| fastapi | 0.165.1 | MIT | BFF + fixture |
| starlette | 1.10.0 | BSD-3-Clause | ASGI / static files |
| pydantic / pydantic_core | 2.14.4 / 2.50.5 | MIT | strict DTOs |
| httpx / httpcore | 0.29.0 / 1.0.9 | BSD-3-Clause | upstream client |
| uvicorn | 0.55.0 | BSD-3-Clause | server |
| anyio, h11, annotated-types, annotated-doc, typing-inspection | see `requirements.lock` | MIT | transitive |
| idna, click | 3.21, 8.5.1 | BSD-3-Clause | transitive |
| certifi | 2026.11.20 | MPL-2.0 | transitive |
| typing_extensions | 4.16.0 | PSF-2.0 | transitive |
| opentelemetry-api | 1.46.1 | Apache-2.0 | transitive (fastapi) |
| colorama (Windows) | 0.4.6 | BSD | transitive |
| pytest, ruff (dev) | 9.2.0, 0.17.6 | MIT | tests / lint |
| @playwright/test, playwright, playwright-core (dev) | 1.65.2 | Apache-2.0 | E2E |

The UI ships no third-party JavaScript and loads nothing from a CDN.
