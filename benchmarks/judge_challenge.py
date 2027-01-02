"""Run one judge-selected, blind-to-detector challenge in the local Docker lab."""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import secrets
import subprocess
import time
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import httpx

from benchmarks.live_v5_eval import CATEGORIES, PATCH
from integration.live_lab.cli import ROOT
from integration.live_lab.docker_cli import (
    SESSION_ROOT,
    active_session,
    event,
    wait_for_scan,
)
from integration.live_lab.evidence_contract import (
    capture_implementation_provenance,
    load_session_provenance,
)

SERVICES = (
    "target",
    "fixture2",
    "sentinel",
    "warden",
    "discovery",
    "verification",
    "controller",
    "product",
)


def challenge_bank() -> list[tuple[str, ...]]:
    categories = tuple(sorted(CATEGORIES))
    return [
        faults
        for count in range(3, len(categories) + 1)
        for faults in itertools.combinations(categories, count)
    ]


def select_faults(seed: str, nonce: str) -> tuple[str, ...]:
    bank = challenge_bank()
    position = int(hashlib.sha256(f"{seed}:{nonce}".encode()).hexdigest(), 16) % len(
        bank
    )
    return bank[position]


def score(verification: dict, faults: tuple[str, ...]) -> dict:
    rows = []
    counts = {name: 0 for name in ("tp", "fp", "tn", "fn", "inconclusive")}
    for category, field in CATEGORIES.items():
        observed = verification.get(field, "unavailable")
        expected = "violation" if category in faults else "secure"
        if observed not in {"violation", "secure"}:
            result = "inconclusive"
        elif observed == "violation":
            result = "tp" if expected == "violation" else "fp"
        else:
            result = "fn" if expected == "violation" else "tn"
        counts[result] += 1
        rows.append(
            {
                "category": category,
                "expected": expected,
                "observed": observed,
                "result": result,
            }
        )
    precision_denominator = counts["tp"] + counts["fp"]
    recall_denominator = counts["tp"] + counts["fn"]
    precision = counts["tp"] / precision_denominator if precision_denominator else None
    recall = counts["tp"] / recall_denominator if recall_denominator else None
    f1_denominator = 2 * counts["tp"] + counts["fp"] + counts["fn"]
    f1 = 2 * counts["tp"] / f1_denominator if f1_denominator else None
    if counts["inconclusive"]:
        precision = recall = f1 = None
    return {
        "counts": counts,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "rows": rows,
    }


def apply_faults(faults: tuple[str, ...]) -> str:
    changed = subprocess.run(
        [
            "docker",
            "exec",
            "kestrel-live-v5-target-1",
            "python",
            "-c",
            PATCH,
            json.dumps(faults),
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    return json.loads(changed.stdout.strip())["revision"]


def validate_run(run: dict, run_id: str, revision: str) -> dict:
    detail = run.get("detail", {})
    if (
        run.get("run_id") != run_id
        or run.get("revision") != revision
        or run.get("status") != "completed"
        or detail.get("run_id") != run_id
        or detail.get("revision") != revision
        or detail.get("state") != "completed"
        or detail.get("target_ref") != "tgt-synthetic-lab"
    ):
        raise RuntimeError("completed run does not match this challenge deployment")
    if not detail.get("receipts") or not isinstance(detail.get("verification"), dict):
        raise RuntimeError("completed run lacks verification or Warden receipts")
    return run


def completed_run(client: httpx.Client, token: str, run_id: str, revision: str) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        response = client.get("http://127.0.0.1:8112/runs", headers=headers)
        response.raise_for_status()
        run = next((item for item in response.json() if item["run_id"] == run_id), None)
        if run and run["status"] not in {"queued", "running"}:
            if run["status"] != "completed":
                raise RuntimeError(f"run {run_id} ended with status {run['status']}")
            return validate_run(run, run_id, revision)
        time.sleep(0.5)
    raise RuntimeError(f"run {run_id} did not finish within 120 seconds")


def write_json(path: Path, value: dict) -> None:
    with path.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(value, indent=2, sort_keys=True) + "\n")


@contextmanager
def session_lock(session: str):
    path = SESSION_ROOT / session / "judge-challenge.lock"
    try:
        handle = path.open("x", encoding="utf-8")
    except FileExistsError as error:
        raise RuntimeError(
            f"another challenge owns {path}; finish it before starting another"
        ) from error
    try:
        with handle:
            handle.write(datetime.now(UTC).isoformat())
        yield
    finally:
        path.unlink(missing_ok=True)


def preflight(session: str, *, rehearsal: bool) -> dict:
    recorded = load_session_provenance(
        SESSION_ROOT / session, expected_session=session
    )["implementation"]
    inspected = (
        subprocess.run(
            [
                "docker",
                "inspect",
                "--format",
                "{{.Image}} {{.State.Running}}",
                *(f"kestrel-live-v5-{service}-1" for service in SERVICES),
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        )
        .stdout.strip()
        .splitlines()
    )
    expected = f"{recorded.get('image_digest')} true"
    if len(inspected) != len(SERVICES) or any(row != expected for row in inspected):
        raise RuntimeError("all eight services must run the recorded session image")
    host = capture_implementation_provenance(ROOT, recorded["image_digest"])
    frozen = (
        not host["implementation_dirty"]
        and not recorded.get("implementation_dirty", True)
        and host["implementation_sha"] == recorded.get("implementation_sha")
    )
    if not rehearsal and not frozen:
        raise RuntimeError(
            "judge mode requires committed code and a lab rebuilt from that clean commit; "
            "use --rehearsal only for development"
        )
    return {"host": host, "running_lab": recorded, "frozen": frozen}


def require_same_session(session: str) -> None:
    if active_session() != session:
        raise RuntimeError("active lab session changed during this challenge")


def secure_retest(run: dict) -> bool:
    return all(
        run["detail"]["verification"].get(field) == "secure"
        for field in CATEGORIES.values()
    )


def reset_lab(session: str) -> None:
    wait_for_scan(session)
    token = json.loads(
        (SESSION_ROOT / session / "operator.json").read_text(encoding="utf-8")
    )["operator"]
    with httpx.Client(timeout=10, trust_env=False) as client:
        revision = apply_faults(())
        run_id = event(session, revision)["run_id"]
        run = completed_run(client, token, run_id, revision)
    if not secure_retest(run):
        raise RuntimeError(
            "reset completed but did not verify all seven checks as secure"
        )
    print(
        f"Clean revision {revision}; retest {run_id} verified all seven checks secure."
    )


def run_challenge(
    seed: str, session: str, *, pause: bool = True, rehearsal: bool = False
) -> Path:
    if not seed or len(seed) > 128:
        raise ValueError("seed must contain 1-128 characters")
    provenance = preflight(session, rehearsal=rehearsal)
    folder = SESSION_ROOT / session
    credentials = json.loads((folder / "operator.json").read_text(encoding="utf-8"))
    token = credentials["operator"]
    wait_for_scan(session)
    nonce = secrets.token_hex(16)
    faults = select_faults(seed, nonce)
    challenge_id = uuid.uuid4().hex[:12]
    output = folder / "judge-challenges" / challenge_id
    output.mkdir(parents=True)
    answer = {"seed": seed, "faults": faults, "nonce": nonce}
    write_json(output / "answer.private.json", answer)
    commitment = hashlib.sha256(
        json.dumps(answer, sort_keys=True).encode("utf-8")
    ).hexdigest()
    commit = provenance["host"]["implementation_sha"]
    dirty = provenance["host"]["implementation_dirty"]
    mode = "development_rehearsal" if rehearsal else "frozen_judge_challenge"
    write_json(
        output / "manifest.json",
        {
            "challenge_id": challenge_id,
            "session": session,
            "created_at": datetime.now(UTC).isoformat(),
            "mode": mode,
            "commitment": commitment,
            "provenance": provenance,
        },
    )
    print(f"Mode: {mode}")
    print(f"Implementation: {commit} ({'uncommitted changes' if dirty else 'clean'})")
    print(f"Challenge {challenge_id}: selection committed as {commitment}", flush=True)
    print(f"Running one of {len(challenge_bank())} fault combinations.", flush=True)

    with httpx.Client(timeout=10, trust_env=False) as client:
        require_same_session(session)
        revision = apply_faults(faults)
        run_id = event(session, revision)["run_id"]
        print(
            f"Injected revision {revision}; KESTREL run {run_id} started.", flush=True
        )
        run = completed_run(client, token, run_id, revision)
        write_json(output / "prediction.private.json", run)
        write_json(
            output / "prediction-receipt.json",
            {
                "recorded_at": datetime.now(UTC).isoformat(),
                "run_id": run_id,
                "sha256": hashlib.sha256(
                    (output / "prediction.private.json").read_bytes()
                ).hexdigest(),
            },
        )
        print(
            f"Run {run_id} completed. Predictions saved before answer reveal.",
            flush=True,
        )
        print("Inspect http://127.0.0.1:8116/index.html#/lab now.", flush=True)
        if pause:
            input("Press Enter to reveal the answer and deploy the fix...")

        require_same_session(session)
        if preflight(session, rehearsal=rehearsal) != provenance:
            raise RuntimeError(
                "source or running image changed after challenge selection"
            )
        result = score(run["detail"]["verification"], faults)
        write_json(
            output / "score.json",
            {
                "challenge_id": challenge_id,
                "mode": mode,
                "session": session,
                "provenance": provenance,
                "implementation_sha": commit,
                "working_tree_clean": not dirty,
                "commitment": commitment,
                "answer": answer,
                "run_id": run_id,
                "revision": revision,
                "metrics": run["detail"].get("metrics", {}),
                **result,
            },
        )
        print(f"Planted faults: {', '.join(faults)}", flush=True)
        print(f"Score: {result['counts']}", flush=True)
        for row in result["rows"]:
            print(
                f"  {row['category']}: expected {row['expected']}, "
                f"observed {row['observed']} ({row['result']})",
                flush=True,
            )

        wait_for_scan(session)
        fixed_revision = apply_faults(())
        fixed_run_id = event(session, fixed_revision)["run_id"]
        fixed_run = completed_run(client, token, fixed_run_id, fixed_revision)
        write_json(output / "retest.private.json", fixed_run)
        secure = secure_retest(fixed_run)
        resolved = sum(
            finding["status"] == "resolved"
            for finding in fixed_run["detail"].get("findings", [])
        )
        challenged_findings = {
            finding["finding_id"]
            for finding in run["detail"].get("findings", [])
            if finding["status"] == "open"
        }
        resolved_findings = {
            finding["finding_id"]
            for finding in fixed_run["detail"].get("findings", [])
            if finding["status"] == "resolved"
        }
        write_json(
            output / "retest-summary.json",
            {
                "run_id": fixed_run_id,
                "revision": fixed_revision,
                "all_checks_secure": secure,
                "challenge_findings_resolved": challenged_findings <= resolved_findings,
                "resolved_findings": resolved,
            },
        )
        print(
            f"Fix revision {fixed_revision}; retest {fixed_run_id} completed; "
            f"all seven checks secure: {secure}; findings resolved in retest: {resolved}.",
            flush=True,
        )
        print(f"Private challenge record: {output}", flush=True)
        if not secure or not challenged_findings <= resolved_findings:
            raise RuntimeError(
                "the retest did not confirm and resolve all challenge findings"
            )
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--seed", help="judge-provided seed, chosen after code freeze")
    action.add_argument(
        "--reset",
        action="store_true",
        help="deploy a clean revision after an interruption",
    )
    parser.add_argument(
        "--no-pause", action="store_true", help="skip the presentation pause"
    )
    parser.add_argument(
        "--rehearsal",
        action="store_true",
        help="allow uncommitted host code; label results as development rehearsal",
    )
    args = parser.parse_args()
    try:
        session = active_session()
        with session_lock(session):
            if args.reset:
                reset_lab(session)
            else:
                run_challenge(
                    args.seed,
                    session,
                    pause=not args.no_pause,
                    rehearsal=args.rehearsal,
                )
    except (
        RuntimeError,
        ValueError,
        OSError,
        KeyError,
        EOFError,
        subprocess.SubprocessError,
        httpx.HTTPError,
        KeyboardInterrupt,
    ) as error:
        print(f"Challenge stopped: {type(error).__name__}: {error}")
        print("After any interrupted injection, recover with:")
        print("py -3.14 -m benchmarks.judge_challenge --reset")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
