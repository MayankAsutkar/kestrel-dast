"""CLI entrypoint for the Verification V4 bounded benchmark harness."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from benchmarks.harness import render_markdown, run_files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run matched-budget comparative evaluation for Kestrel Verification."
    )
    parser.add_argument(
        "--cases",
        type=Path,
        default=Path("benchmarks/synthetic_fixture/cases.json"),
        help="Path to unlabelled benchmark workload scenarios.",
    )
    parser.add_argument(
        "--labels",
        type=Path,
        default=Path("benchmarks/synthetic_fixture/labels.synthetic.json"),
        help="Path to ground-truth evaluator labels (never passed to planners/oracles).",
    )
    parser.add_argument(
        "--require-blind",
        action="store_true",
        help="Refuse runs unless label_origin=='evaluator_private'.",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=None,
        help="Optional output path for structured JSON results.",
    )
    parser.add_argument(
        "--out-md",
        type=Path,
        default=None,
        help="Optional output path for Markdown summary table.",
    )
    args = parser.parse_args(argv)
    try:
        report = run_files(args.cases, args.labels, require_blind=args.require_blind)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    rendered_json = json.dumps(report, indent=2)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(rendered_json + "\n", encoding="utf-8")
    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(render_markdown(report), encoding="utf-8")
    print(rendered_json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
