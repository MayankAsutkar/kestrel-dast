# Static synthetic preview

This preview is a public, read-only illustration for judges. It contains no Controller, Product API, authentication, Warden runtime, scanning engine, live findings, or private evidence. The full verification laboratory stays in its approved isolated environment. This preview does not satisfy production release gates.

Build from a reviewed `main` commit:

```sh
node deployment/build_static_preview.mjs
```

The build writes only 18 allowlisted files to `.integration-local/static-preview/` (ignored by Git): `index.html`, `demo.html`, favicon and bird blueprint SVGs, three CSS files, four JavaScript files, four font files, and three accompanying license files. Do not publish the repository root or `components/product/ui` directly. Inspect the generated directory before uploading it as a static hosting artifact.

The landing and demo links are relative so project subpaths work. Console links lead to the read-only demo, and the landing status is fixed as `STATIC SYNTHETIC DEMO`. The exported landing script excludes the Product status request; browser checks require zero operational API requests and zero page errors.

With the Product development dependencies installed, validate locally:

```sh
components/product/node_modules/.bin/playwright test --config deployment/playwright.static.config.mjs
```

The browser test serves only the generated directory on `127.0.0.1`, checks desktop and mobile navigation, synthetic interactions, horizontal overflow, asset responses, API requests, and page errors.

The Pages workflow is manual-only and runs its build only from `main`. Its artifact path is exactly `.integration-local/static-preview`, and only the deploy job receives Pages write and OIDC permissions. Before a permitted run, configure the repository's Pages source to GitHub Actions and require owner review on the `github-pages` environment. The proposed project URL is `https://mayankasutkar.github.io/kestrel-dast/`; confirm the actual URL in the deployment output. Publication requires separate owner approval. GitHub Pages is for this project showcase, not the operational application.
