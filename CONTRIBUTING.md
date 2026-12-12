# Contributing

Keep the five component boundaries and the existing safety gates intact.
The [integration runbook](docs/integration/RUNBOOK.md) describes the
non-dispatching deployment and local checks; the [decision register](docs/integration/DECISIONS.md)
records the outstanding owner and independent review requirements. Use only
authorized synthetic fixtures for local testing.

Before opening a change, run the tests and formatting checks relevant to the
affected component, and describe the behavior change, verification, and any
skips. Preserve runtime databases, uncertain receipts, and local credentials.
Do not commit secrets, private evaluator labels, or local evidence artifacts.
See [SECURITY.md](SECURITY.md) for private vulnerability reporting guidance.
