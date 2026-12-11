"""CLI entrypoint for the Verification V4 bounded benchmark harness."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from benchmarks.harness import render_markdown, run_files, score_measured_files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run matched-budget synthetic fixture benchmark or score independently measured results."
    )
    parser.add_argument(
        "--cases",
        type=Path,
        default=None,
        help="Path to unlabelled synthetic benchmark workload scenarios (default when --results omitted).",
    )
    parser.add_argument(
        "--results",
        type=Path,
        default=None,
        help="Path to externally measured evaluation results JSON (runs E05 measured-results scorer).",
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
        help="Strict blind evaluation over external --results and evaluator_private labels only.",
    )
    parser.add_argument(
        "--allow-synthetic-results",
        action="store_true",
        help="In non-blind --results mode only, allow fixture-classified positive/secure observations.",
    )
    parser.add_argument(
        "--expected-sha",
        type=str,
        default=None,
        help="Optional exact 40-char frozen Git SHA that Kestrel measured results must match.",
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
    if args.results is not None and args.cases is not None:
        print("ERROR: --cases and --results are mutually exclusive.", file=sys.stderr)
        return 2
    if args.require_blind and args.results is None:
        print(
            "ERROR: --require-blind requires externally measured --results and cannot be used with synthetic --cases.",
            file=sys.stderr,
            flush=True,
        )
        return 2
    if args.require_blind and args.allow_synthetic_results:
        print(
            "ERROR: --require-blind cannot be combined with --allow-synthetic-results.",
            file=sys.stderr,
            flush=True,
        )
        return 2
    if args.allow_synthetic_results and args.results is None:
        print(
            "ERROR: --allow-synthetic-results applies only to --results mode.",
            file=sys.stderr,
            flush=True,
        )
        return 2
    if args.expected_sha is not None and args.results is None:
        print(
            "ERROR: --expected-sha applies only to --results mode.",
            file=sys.stderr,
            flush=True,
        )
        return 2
    try:
        if args.results is not None:
            report = score_measured_files(
                args.results,
                args.labels,
                require_blind=args.require_blind,
                allow_synthetic_results=args.allow_synthetic_results,
                expected_candidate_sha=args.expected_sha,
            )
        else:
            cases_path = (
                args.cases
                if args.cases is not None
                else Path("benchmarks/synthetic_fixture/cases.json")
            )
            report = run_files(
                cases_path, args.labels, require_blind=args.require_blind
            )
    except (ValueError, TypeError) as exc:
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
