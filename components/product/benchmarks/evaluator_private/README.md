# evaluator_private/

Held-out ground-truth labels are owned by the **independent evaluator**, not by
the product team or the scanner agents. Nothing but this README is committed
here (enforced by `.gitignore`), and the runner refuses
`label_origin: "evaluator_private"` labels stored anywhere else in this
repository (exit code 3).

Recommended: keep private labels outside the repo entirely and pass the path:

    python -m benchmarks.runner.cli score --report kestrel=report.json --labels /secure/path/labels.json --require-live
