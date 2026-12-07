# Independent Evaluator Private Labels Directory

Place private blind evaluation labels here ONLY during an independent evaluation run.

- All `*.json`, `*.jsonl`, `*.yaml`, and `*.yml` files inside this directory are
  strictly gitignored (`benchmarks/.gitignore`).
- Never commit hidden/blind evaluator labels to Git, and never expose label files
  to agent prompts, planning inputs, or verification execution inputs.
- For blind runs, pass `--labels /path/to/private/labels.json` explicitly via CLI.
