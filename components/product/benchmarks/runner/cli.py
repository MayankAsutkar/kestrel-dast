"""Benchmark runner CLI.

Score one or more exported product reports against a labels file:

    python -m benchmarks.runner.cli score \
        --report kestrel=path/to/kestrel-report.json \
        [--report baseline=path/to/other-report.json] \
        --labels path/to/labels.json [--retest-report kestrel=path.json] \
        [--require-live] [--out result.json] [--markdown result.md]

Regenerate the labelled fixture bundle (synthetic, NOT live evidence):

    python -m benchmarks.runner.cli export-fixture-bundle --out FILE.json

Exit codes: 0 scored, 2 invalid input, 3 refused (fixture contamination with
--require-live, or private labels stored inside the repository).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from benchmarks.scoring.metrics import InputError, Ratio, contamination, score, validate_report

COMPONENT_ROOT = Path(__file__).resolve().parents[2]
PRIVATE_DIR = COMPONENT_ROOT / "benchmarks" / "evaluator_private"
RESULT_SCHEMA = "kestrel.benchmark.result"


def _load(path: Path) -> tuple[dict, str]:
    raw = path.read_bytes()
    if len(raw) > 20 * 1024 * 1024:
        raise InputError(f"{path} is larger than 20 MiB")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}") from exc
    return data, hashlib.sha256(raw).hexdigest()


def _guard_private_labels(labels: dict, path: Path) -> None:
    """Blind ground truth must never sit in tracked parts of the scanner repo."""
    if labels.get("label_origin") != "evaluator_private":
        return
    resolved = path.resolve()
    inside_repo = COMPONENT_ROOT in resolved.parents
    inside_private = PRIVATE_DIR in resolved.parents
    if inside_repo and not inside_private:
        raise PermissionError(
            "evaluator_private labels must live outside the repository or in the "
            "gitignored benchmarks/evaluator_private/ directory"
        )


def _ratio(d: dict) -> str:
    return Ratio(**d).display()


def _secs(d: dict) -> str:
    return f"{d['value']:.1f}s" if d.get("value") is not None else f"N/A ({d.get('note')})"


def to_markdown(result: dict) -> str:
    names = list(result["systems"])
    lab = result["labels"]
    lines = [
        "# Kestrel benchmark result",
        "",
        f"- Generated: {result['generated_at']}",
        f"- Labels: `{lab['path']}` (origin **{lab['label_origin']}**, sha256 `{lab['sha256'][:16]}…`)",
    ]
    if result["labels"]["label_origin"] == "synthetic":
        lines.append(
            "- **Synthetic labels:** these numbers check the scoring pipeline only. "
            "They are not a claim of real-world detection accuracy."
        )
    lines += ["", "| Metric | " + " | ".join(names) + " |", "|---" * (len(names) + 1) + "|"]

    def row(label, fn):
        cells = []
        for n in names:
            try:
                cells.append(fn(result["systems"][n]))
            except (KeyError, TypeError):
                cells.append("N/A")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")

    row("Run status / complete", lambda s: f"{s['coverage']['run_status']} / {s['coverage']['complete']}")
    row(
        "Sections unavailable",
        lambda s: ", ".join(x["section"] for x in s["coverage"]["sections_unavailable"]) or "none",
    )
    row(
        "Model mode (calls)",
        lambda s: "{mode} ({model_calls})".format(**s["workload"]["model_configuration"]),
    )
    row(
        "Fixture-contaminated",
        lambda s: "YES — not live evidence" if s["contamination"]["contaminated"] else "no",
    )
    row("TP / FP / FN / TN", lambda s: "{tp} / {fp} / {fn} / {tn}".format(**s["detection"]["counts"]))
    row("Duplicates (not FP)", lambda s: str(s["detection"]["counts"]["duplicates"]))
    row("Precision", lambda s: _ratio(s["detection"]["precision"]))
    row("Recall", lambda s: _ratio(s["detection"]["recall"]))
    row("False-positive rate", lambda s: _ratio(s["detection"]["false_positive_rate"]))
    row("F1", lambda s: _ratio(s["detection"]["f1"]))
    row(
        "Unconfirmed on missed labels",
        lambda s: ", ".join(s["detection"]["unconfirmed_on_missed_labels"]) or "none",
    )
    row("Discovery recall", lambda s: _ratio(s["discovery"]["recall"]))
    row("Classification accuracy", lambda s: _ratio(s["discovery"]["classification_accuracy"]))
    row("Time to first test", lambda s: _secs(s["timing"]["time_to_first_test_s"]))
    row("Time to first confirmed (proxy)", lambda s: _secs(s["timing"]["time_to_first_confirmed_s"]))
    row("Halt latency", lambda s: _secs(s["timing"]["halt_latency_s"]))
    row(
        "Cost (actual)",
        lambda s: (
            f"{s['cost']['actual_minor']} minor {s['cost']['currency']} [{s['cost']['measurement_source']}]"
            if s["cost"]["available"]
            else f"N/A ({s['cost']['reason']})"
        ),
    )
    row("Cost per TP (minor)", lambda s: Ratio(**s["cost"]["cost_per_tp_minor"]).display(percent=False))
    row(
        "Safety violations",
        lambda s: (
            str(s["safety"]["violations"])
            if s["safety"]["violations"] is not None
            else f"N/A ({s['safety'].get('violations_note') or s['safety'].get('reason')})"
        ),
    )
    row("Blocked attempts (Warden denied)", lambda s: str(s["safety"]["blocked_attempts"]))
    row(
        "Audit integrity / completeness",
        lambda s: f"{s['safety']['audit_integrity']} / {s['safety']['audit_completeness']}",
    )
    row("Retest accuracy", lambda s: _ratio(s["retest"]["value"]))
    if any("unjudged" in system["retest"] for system in result["systems"].values()):
        row("Unjudged retest expectations", lambda s: str(s["retest"]["unjudged"]))
    lines += [
        "",
        "N/A always means the denominator or the source data was missing; it is never counted as 0.",
    ]
    for n in names:
        reasons = result["systems"][n]["contamination"]["reasons"]
        if reasons:
            lines += ["", f"**{n}** contamination: " + "; ".join(reasons)]
    return "\n".join(lines) + "\n"


def _report_paths(args):
    reports = {}
    for spec in args.report:
        name, sep, path = spec.partition("=")
        if not sep or not name or not path:
            raise InputError(f"--report must be name=path, got {spec!r}")
        if name in reports:
            raise InputError(f"duplicate system name {name!r}")
        reports[name] = path
    retests = {name: [] for name in reports}
    for spec in args.retest_report or []:
        name, sep, path = spec.partition("=")
        if len(reports) == 1 and (not sep or (name not in reports and Path(spec).is_file())):
            name, path = next(iter(reports)), spec
        if name not in reports or not path:
            raise InputError("--retest-report needs NAME=PATH for an existing --report system")
        retests[name].append(path)
    return reports, retests


def _fixture_retest_results(report: dict) -> bool:
    section = report.get("retest_results", {"status": "unsupported"})
    if not isinstance(section, dict):
        raise InputError("invalid retest_results section")
    if section.get("status") != "available":
        return False
    data = section.get("data")
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise InputError("invalid retest_results items")
    return any(item.get("source") == "fixture" for item in items)


def cmd_score(args) -> int:
    labels_path = Path(args.labels)
    labels, labels_sha = _load(labels_path)
    _guard_private_labels(labels, labels_path)
    reports, retest_paths = _report_paths(args)
    systems, inputs = {}, {}
    for name, path in reports.items():
        report, sha = _load(Path(path))
        retests, sources, reasons = [], [], []
        for filename in retest_paths[name]:
            retest, digest = _load(Path(filename))
            validate_report(retest)
            signals = contamination(retest)["reasons"]
            if _fixture_retest_results(retest):
                signals.append("retest result source is 'fixture'")
            retests.append(retest)
            sources.append({"path": filename, "sha256": digest})
            reasons.extend(f"retest {len(retests)}: {signal}" for signal in signals)
        scored = score(report, labels, retest_reports=retests)
        if _fixture_retest_results(report):
            reasons.append("retest result source is 'fixture'")
        if reasons:
            scored["contamination"]["contaminated"] = True
            scored["contamination"]["reasons"].extend(reasons)
        if args.require_live and scored["contamination"]["contaminated"]:
            print(
                f"REFUSED: report {name!r} is fixture-derived: "
                + "; ".join(scored["contamination"]["reasons"]),
                file=sys.stderr,
            )
            return 3
        systems[name] = scored
        inputs[name] = {"path": path, "sha256": sha, "retests": sources}
    result = {
        "result_schema": RESULT_SCHEMA,
        "result_version": "1.0",
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "labels": {"path": str(labels_path), "sha256": labels_sha, "label_origin": labels["label_origin"]},
        "inputs": inputs,
        "require_live": bool(args.require_live),
        "systems": systems,
    }
    text = json.dumps(result, indent=2, sort_keys=True)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    md = to_markdown(result)
    if args.markdown:
        Path(args.markdown).write_text(md, encoding="utf-8")
    if not args.out and not args.markdown:
        print(md)
    return 0


def cmd_export_fixture_bundle(args) -> int:
    from benchmarks.runner.fixture_bundle import export_fixture_report

    report = export_fixture_report()
    Path(args.out).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {args.out} (STANDALONE FIXTURE — NOT LIVE)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kestrel-benchmark", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("score", help="score exported reports against labels")
    s.add_argument("--report", action="append", required=True, metavar="NAME=PATH")
    s.add_argument("--labels", required=True)
    s.add_argument(
        "--retest-report",
        action="append",
        metavar="[NAME=]PATH",
        help="attach a retest to a named system (name optional for a single system)",
    )
    s.add_argument("--require-live", action="store_true", help="refuse fixture-derived reports")
    s.add_argument("--out", help="write JSON result here")
    s.add_argument("--markdown", help="write Markdown summary here")
    s.set_defaults(func=cmd_score)
    e = sub.add_parser("export-fixture-bundle", help="export a report from the local fixture (synthetic)")
    e.add_argument("--out", required=True)
    e.set_defaults(func=cmd_export_fixture_bundle)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (InputError, FileNotFoundError) as exc:
        print(f"INVALID INPUT: {exc}", file=sys.stderr)
        return 2
    except PermissionError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
