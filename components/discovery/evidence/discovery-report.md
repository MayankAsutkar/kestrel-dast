# Offline discovery verification

Python 3.12 on Windows. Eleven tests exercised the actual ASGI application, fixture normalization and temporary SQLite state. Coverage includes deduplication, role provenance, strict request validation and size, persistence, request replay, conflicting fixture event IDs, revision diffs, unknown history, template ambiguity, inferred OpenAPI and integrated-mode rejection.

## Captured traffic

The capture demo exercised three read-only HTTP requests per revision against a synthetic ASGI app. Two observed numeric values produced the `/cards/{param1}` route. The normalizer strips query values, removes numeric identifiers from accepted templates, and withholds single-sample numeric paths from the inventory. The app changed a response field between revisions. The resulting impact identified one changed endpoint and kept the unchanged shelves endpoint out of the impact set. Completeness is partial because the capture consists of a bounded fixture journey.

See `capture-output.json` for both snapshots, the impact and measured wall-clock times. The reported peak is traced Python allocation during the in-process capture and demo, not total process RSS.

## Authored metadata corpus

The metadata demo recorded three fixture snapshots. The archive fixture matched 2 of 2 labelled endpoints and 3 of 3 labelled role edges. This fixture was authored alongside the component. It is not an independent or blind evaluation. The catalog revision diff identified two affected endpoint references. See `demo-output.json` for the generated evidence.

## Open items

Integrated Warden observation, live deploy-event authentication, workflow dependency inference, historical classification, and held-out evaluation by a teammate remain open. No real-target or peer requests were made. Ruff, Docker build and external OpenAPI validation were not run. Team baseline and feature commit SHAs are pending placement in the checkout.
