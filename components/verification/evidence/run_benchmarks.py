"""Reproducible synthetic performance, deduplication, cost, and ablation benchmark.

This script evaluates non-holdout synthetic scenarios exclusively. It never reads or
modifies tests/holdout/. Run from components/verification/:

    python evidence/run_benchmarks.py --label baseline
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import tracemalloc
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from verification import retest, triage
from verification.contracts import (
    EvidenceRecord,
    PlanInput,
    RetestPlanInput,
    RetestResultInput,
    VerifyInput,
    parse_utc,
)
from verification.core import (
    CAPABILITY,
    ORACLE,
    POLICY,
    SCHEMA,
    FixtureEvidence,
    OwnershipMeasurement,
    digest,
    plan,
    verify,
)
from verification.policy import FixtureReview, ResourcePolicy
from verification.repository import Repository


def _make_plan_input(
    num_resources: int, *, run_id: str = "bench-run", revision: str = "r1"
):
    now = datetime.now(UTC)
    expiry = (now + timedelta(hours=2)).isoformat()
    nodes = [
        {
            "id": POLICY,
            "kind": "policy",
            "evidence_refs": ["obs-policy"],
            "confidence": 1.0,
        },
    ]
    edges = []
    obs_refs = ["obs-policy"]
    resources = []
    for idx in range(num_resources):
        res_id = f"resource-{idx:03d}"
        obs_id = f"obs-{idx:03d}"
        obs_refs.append(obs_id)
        nodes.append(
            {
                "id": res_id,
                "kind": "protected_resource",
                "evidence_refs": [obs_id],
                "confidence": 1.0,
            }
        )
        edges.append(
            {
                "source_ref": res_id,
                "target_ref": POLICY,
                "relation": "governed_by",
                "evidence_refs": [obs_id],
                "confidence": 1.0,
            }
        )
        resources.append(
            ResourcePolicy(
                resource_ref=res_id,
                fixture_ref=f"fixture-{res_id}",
                scope_ref=res_id,
                root_cause_ref=f"cause-{idx:03d}",
                relationship="private",
                impact="sensitive" if idx % 5 == 0 else "ordinary",
                owner_ref=f"team-{idx % 3}",
            )
        )
    inp = PlanInput.model_validate(
        {
            "run_id": run_id,
            "target_profile": {
                "target_ref": "bench-target",
                "policy_ref": POLICY,
                "revision": revision,
                "identity_refs": ["synthetic-identity"],
                "expires_at": expiry,
                "environment": "synthetic_lab",
                "authorized": True,
            },
            "graph_snapshot": {
                "snapshot_ref": f"snap-{revision}",
                "target_ref": "bench-target",
                "revision": revision,
                "created_at": now.isoformat(),
                "endpoints": [],
                "nodes": nodes,
                "edges": edges,
                "capability_refs": [CAPABILITY],
                "observation_refs": obs_refs,
            },
            "limits": {
                "limits_ref": "bench-limits",
                "deadline_at": expiry,
                "max_steps": 20,
                "max_requests": 20,
                "max_retries": 0,
                "max_model_calls": 0,
                "max_cost_minor": 0,
                "currency": "INR",
            },
        }
    )
    review = FixtureReview.model_validate(
        {
            "source": "test_fixture",
            "decision": "approved",
            "reviewer_ref": "bench-custodian",
            "policy_ref": POLICY,
            "policy_revision": "fixture-ownership-policy-rev-1",
            "limits_revision": "limits-1",
            "run_id": run_id,
            "identity_ref": "synthetic-identity",
            "role": "synthetic_reader",
            "target_ref": "bench-target",
            "revision": revision,
            "revision_index": 1 if revision == "r1" else 2,
            "snapshot_ref": f"snap-{revision}",
            "snapshot_digest": digest(inp.graph_snapshot.model_dump()),
            "reviewed_at": (
                parse_utc(inp.graph_snapshot.created_at) - timedelta(seconds=1)
            ).isoformat(),
            "expires_at": expiry,
            "limits": inp.limits,
            "resources": resources,
        }
    )
    return inp, review


def _make_evidence(
    binding, *, observed_access: bool = True, evidence_ref: str = "ev-1", **overrides
):
    m_data = {
        "schema_ref": SCHEMA,
        "resource_ref": binding.resource_ref,
        "identity_ref": binding.identity_ref,
        "snapshot_ref": binding.plan.snapshot_ref,
        "plan_digest": binding.plan_digest,
        "positive_control_passed": True,
        "negative_control_passed": True,
        "authentication_valid": True,
        "observation_complete": True,
        "primary_source_ref": "fixture-primary",
        "primary_observed_at": binding.created_at,
        "observed_access": observed_access,
        "readback_source_ref": "fixture-readback",
        "readback_observed_at": binding.created_at,
        "readback_access": overrides.pop("readback_access", observed_access),
    }
    m_overrides = {
        k: v for k, v in overrides.items() if k in OwnershipMeasurement.model_fields
    }
    r_overrides = {
        k: v for k, v in overrides.items() if k in EvidenceRecord.model_fields
    }
    m_data.update(m_overrides)
    measurement = OwnershipMeasurement(**m_data)
    r_data = {
        "evidence_ref": evidence_ref,
        "run_id": binding.run_id,
        "target_ref": binding.plan.target_ref,
        "revision": binding.revision,
        "plan_id": binding.plan.plan_id,
        "oracle_ref": ORACLE,
        "observed_at": datetime.now(UTC).isoformat(),
        "control_outcome": "pass",
        "result_summary": "Synthetic observation",
        "provenance_refs": sorted(
            {measurement.primary_source_ref, measurement.readback_source_ref}
        ),
        "audit_refs": ["bench-audit-1"],
        "artifact_digest": digest(measurement.model_dump()),
        "source": "test_fixture",
    }
    r_data.update(r_overrides)
    return FixtureEvidence(record=EvidenceRecord(**r_data), measurement=measurement)


def _stats_ms(samples_ns: list[int]) -> dict[str, float]:
    ms = sorted(x / 1_000_000.0 for x in samples_ns)
    p95_idx = min(len(ms) - 1, max(0, int(0.95 * len(ms)) - 1))
    total_s = sum(samples_ns) / 1_000_000_000.0
    return {
        "trials": len(ms),
        "p50_ms": round(statistics.median(ms), 3),
        "p95_ms": round(ms[p95_idx], 3),
        "mean_ms": round(statistics.mean(ms), 3),
        "ops_per_sec": round(len(ms) / total_s, 1) if total_s > 0 else 0.0,
    }


def benchmark_performance() -> dict[str, object]:
    tracemalloc.start()
    scaling = {}
    for size in (10, 50, 100, 128):
        inp, review = _make_plan_input(size, run_id=f"scale-{size}")
        samples = []
        for _ in range(15):
            t0 = time.perf_counter_ns()
            resp, bindings = plan(inp, review)
            t1 = time.perf_counter_ns()
            if not (len(bindings) == min(size, 20)):
                raise ValueError("unexpected binding count")
            if not (len(resp["plans"]) == min(size, 20)):
                raise ValueError("unexpected plan count")
            samples.append(t1 - t0)
        scaling[str(size)] = _stats_ms(samples)

    store_samples = []
    evidence_fetch_samples = []
    verify_samples = []
    retest_samples = []
    dedup_observations = 0
    dedup_findings = 0

    with TemporaryDirectory() as tmp:
        db_dir = Path(tmp)
        for trial in range(20):
            repo = Repository(db_dir / f"bench-{trial}.sqlite3")
            inp, review = _make_plan_input(20, run_id=f"db-run-{trial}")
            repo.install_review(review)
            resp, bindings = plan(inp, review)

            t0 = time.perf_counter_ns()
            with repo.connect() as db:
                repo.store_plans(db, resp, bindings, inp.limits)
            store_samples.append(time.perf_counter_ns() - t0)

            refs = []
            for idx, binding in enumerate(bindings):
                ev_ref = f"ev-{trial}-{idx}"
                refs.append(ev_ref)
                repo.add_fixture(
                    _make_evidence(binding, observed_access=True, evidence_ref=ev_ref)
                )

            t0 = time.perf_counter_ns()
            with repo.connect() as db:
                loaded = repo.evidence(db, refs)
            evidence_fetch_samples.append(time.perf_counter_ns() - t0)
            if not (len(loaded) == len(refs)):
                raise ValueError("incomplete fixture read")

            v_inp = VerifyInput(
                run_id=bindings[0].run_id,
                test_plan=bindings[0].plan,
                evidence_refs=[refs[0]],
                revision=bindings[0].revision,
            )
            t0 = time.perf_counter_ns()
            with repo.connect() as db:
                verdict = repo.assess(db, v_inp, bindings[0])
                finding = triage.record_verification(
                    db, bindings[0], [refs[0]], verdict
                )
            verify_samples.append(time.perf_counter_ns() - t0)
            if not (finding is not None):
                raise ValueError("expected a finding")

            # Retest roundtrip benchmark
            r2_inp, r2_review = _make_plan_input(
                20, run_id=f"retest-run-{trial}", revision="r2"
            )
            r2_review = r2_review.model_copy(
                update={
                    "retest_finding_id": finding.finding_id,
                    "resources": (r2_review.resources[0],),
                    "reviewed_at": datetime.now(UTC).isoformat(),
                }
            )
            repo.install_review(r2_review)
            rt_req = RetestPlanInput(
                finding=finding,
                graph_snapshot=r2_inp.graph_snapshot,
                target_profile=r2_inp.target_profile,
                limits=r2_inp.limits,
            )
            t0 = time.perf_counter_ns()
            with repo.connect() as db:
                rt_planned = retest.plan_retest(repo, db, rt_req)
                rt_binding = repo.binding(db, rt_planned["plans"][0]["plan_id"])
            if not (rt_binding is not None):
                raise ValueError("missing retest binding")
            rt_ev = _make_evidence(
                rt_binding, observed_access=False, evidence_ref=f"rt-ev-{trial}"
            )
            repo.add_fixture(rt_ev)
            with repo.connect() as db:
                rt_out = retest.finish_retest(
                    repo,
                    db,
                    RetestResultInput(
                        finding=finding,
                        test_plan=rt_binding.plan,
                        evidence_refs=[rt_ev.record.evidence_ref],
                        revision="r2",
                    ),
                )
            retest_samples.append(time.perf_counter_ns() - t0)
            if not (rt_out["outcome"] == "fixed"):
                raise ValueError("unexpected retest outcome")

        # Deduplication benchmark: 50 repeated violation observations across 10 unique resources
        dedup_repo = Repository(db_dir / "dedup.sqlite3")
        d_inp, d_review = _make_plan_input(10, run_id="dedup-run")
        dedup_repo.install_review(d_review)
        d_resp, d_bindings = plan(d_inp, d_review)
        with dedup_repo.connect() as db:
            dedup_repo.store_plans(db, d_resp, d_bindings, d_inp.limits)
        finding_ids = set()
        for repeat in range(5):
            for idx, binding in enumerate(d_bindings):
                ev_ref = f"dedup-{repeat}-{idx}"
                ev = _make_evidence(binding, observed_access=True, evidence_ref=ev_ref)
                dedup_repo.add_fixture(ev)
                dedup_observations += 1
                with dedup_repo.connect() as db:
                    v = dedup_repo.assess(
                        db,
                        VerifyInput(
                            run_id=binding.run_id,
                            test_plan=binding.plan,
                            evidence_refs=[ev_ref],
                            revision=binding.revision,
                        ),
                        binding,
                    )
                    f = triage.record_verification(db, binding, [ev_ref], v)
                    if not (f is not None):
                        raise ValueError("expected a finding")
                    finding_ids.add(f.finding_id)
        dedup_findings = len(finding_ids)

    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    return {
        "plan_scaling": scaling,
        "db_store_20_plans": _stats_ms(store_samples),
        "db_fetch_20_evidence": _stats_ms(evidence_fetch_samples),
        "verify_plus_triage": _stats_ms(verify_samples),
        "retest_plan_plus_result": _stats_ms(retest_samples),
        "deduplication": {
            "observations": dedup_observations,
            "unique_findings": dedup_findings,
            "reduction_ratio": round(dedup_observations / dedup_findings, 2),
        },
        "peak_memory_kib": round(peak_bytes / 1024.0, 1),
        "llm_calls": 0,
        "external_api_cost_minor_inr": 0,
    }


def _naive_baseline(item: FixtureEvidence) -> str:
    """Simplified HTTP-200/prose-only heuristic (NOT representative of all commercial DAST tools)."""
    text = item.record.result_summary.lower()
    prose_flag = any(
        word in text for word in ("violation", "idor", "leaked", "exposed", "confirmed")
    )
    if item.measurement.observed_access is True or prose_flag:
        return "violation"
    return "secure"


def _eligible_deterministic_baseline(item: FixtureEvidence, binding) -> str:
    """Matched-scope baseline using single-source access vs expected_access without corroboration/control gating."""
    if (
        item.record.target_ref != binding.plan.target_ref
        or item.measurement.resource_ref != binding.resource_ref
    ):
        return "inconclusive"
    if (
        item.measurement.observed_access is True
        and not binding.resource.expected_access
    ):
        return "violation"
    if item.measurement.observed_access is False or binding.resource.expected_access:
        return "secure"
    return "inconclusive"


def _ratio(num: int, den: int) -> float | None:
    return round(num / den, 4) if den > 0 else None


def _compute_metrics(rows: list[tuple[str, str]]) -> dict[str, object]:
    """Compute confusion counts with explicit accounting for inconclusive truth/predictions."""
    tp = fp_on_secure = fp_on_inconclusive = fn = tn = false_secure_on_inconclusive = 0
    inc_on_unc = inc_on_pos = inc_on_neg = 0
    for truth, pred in rows:
        if pred == "inconclusive":
            if truth == "violation":
                inc_on_pos += 1
            elif truth == "secure":
                inc_on_neg += 1
            else:
                inc_on_unc += 1
        elif truth == "violation":
            if pred == "violation":
                tp += 1
            else:
                fn += 1
        elif truth == "secure":
            if pred == "violation":
                fp_on_secure += 1
            else:
                tn += 1
        else:  # truth == "inconclusive" (invalid controls/corroboration/provenance)
            if pred == "violation":
                fp_on_inconclusive += 1
            else:
                false_secure_on_inconclusive += 1
    fp = fp_on_secure + fp_on_inconclusive
    decisive = tp + fp + fn + tn + false_secure_on_inconclusive
    precision_den = tp + fp
    recall_den = sum(1 for truth, _ in rows if truth == "violation")
    precision = _ratio(tp, precision_den)
    recall = _ratio(tp, recall_den)
    if precision_den > 0 and recall_den > 0 and tp > 0:
        precision_exact = tp / precision_den
        recall_exact = tp / recall_den
        f1: float | None = round(
            2 * precision_exact * recall_exact / (precision_exact + recall_exact), 4
        )
    else:
        f1 = None
    return {
        "total_cases": len(rows),
        "decisive_predictions": decisive,
        "inconclusive_predictions": inc_on_pos + inc_on_neg + inc_on_unc,
        "inconclusive_correct": inc_on_unc,
        "inconclusive_on_true_violation": inc_on_pos,
        "inconclusive_on_true_secure": inc_on_neg,
        "tp": tp,
        "fp": fp,
        "fp_on_secure": fp_on_secure,
        "fp_on_inconclusive": fp_on_inconclusive,
        "fn": fn,
        "tn": tn,
        "false_secure_on_inconclusive": false_secure_on_inconclusive,
        "precision": precision,
        "precision_numerator": tp,
        "precision_denominator": precision_den,
        "recall": recall,
        "recall_numerator": tp,
        "recall_denominator": recall_den,
        "f1": f1,
    }


def benchmark_ablation() -> dict[str, object]:
    """Run identical 20 non-holdout synthetic cases across Kestrel oracle and naive baseline."""
    inp, base_review = _make_plan_input(1, run_id="ablation-run")
    _, (private_binding,) = plan(inp, base_review)

    shared_res = base_review.resources[0].model_copy(update={"relationship": "shared"})
    shared_review = base_review.model_copy(update={"resources": (shared_res,)})
    _, (shared_binding,) = plan(inp, shared_review)

    delegated_res = base_review.resources[0].model_copy(
        update={"relationship": "delegated"}
    )
    delegated_review = base_review.model_copy(update={"resources": (delegated_res,)})
    _, (delegated_binding,) = plan(inp, delegated_review)

    # Ground truth: "violation", "secure", or "inconclusive" (where controls/corroboration fail).
    cases: list[tuple[str, str, object, FixtureEvidence]] = [
        (
            "private-vuln-1",
            "violation",
            private_binding,
            _make_evidence(private_binding, observed_access=True, evidence_ref="c01"),
        ),
        (
            "private-vuln-2",
            "violation",
            private_binding,
            _make_evidence(
                private_binding,
                observed_access=True,
                evidence_ref="c02",
                result_summary="Cross-tenant data observed",
            ),
        ),
        (
            "private-vuln-3",
            "violation",
            private_binding,
            _make_evidence(
                private_binding,
                observed_access=True,
                evidence_ref="c03",
                primary_source_ref="src-a",
                readback_source_ref="src-b",
            ),
        ),
        (
            "private-vuln-4",
            "violation",
            private_binding,
            _make_evidence(
                private_binding,
                observed_access=True,
                evidence_ref="c04",
                audit_refs=["a1", "a2"],
            ),
        ),
        (
            "private-secure-1",
            "secure",
            private_binding,
            _make_evidence(private_binding, observed_access=False, evidence_ref="c05"),
        ),
        (
            "private-secure-2",
            "secure",
            private_binding,
            _make_evidence(private_binding, observed_access=False, evidence_ref="c06"),
        ),
        (
            "shared-exception-1",
            "secure",
            shared_binding,
            _make_evidence(shared_binding, observed_access=True, evidence_ref="c07"),
        ),
        (
            "shared-exception-2",
            "secure",
            shared_binding,
            _make_evidence(shared_binding, observed_access=True, evidence_ref="c08"),
        ),
        (
            "delegated-exception-1",
            "secure",
            delegated_binding,
            _make_evidence(delegated_binding, observed_access=True, evidence_ref="c09"),
        ),
        (
            "delegated-exception-2",
            "secure",
            delegated_binding,
            _make_evidence(delegated_binding, observed_access=True, evidence_ref="c10"),
        ),
        (
            "misleading-prose-secure-1",
            "secure",
            private_binding,
            _make_evidence(
                private_binding,
                observed_access=False,
                evidence_ref="c11",
                result_summary="Confirmed critical IDOR violation!",
            ),
        ),
        (
            "misleading-prose-secure-2",
            "secure",
            shared_binding,
            _make_evidence(
                shared_binding,
                observed_access=True,
                evidence_ref="c12",
                result_summary="Exposed shared booking leaked",
            ),
        ),
        (
            "failed-neg-control",
            "inconclusive",
            private_binding,
            _make_evidence(
                private_binding,
                observed_access=True,
                negative_control_passed=False,
                evidence_ref="c13",
            ),
        ),
        (
            "failed-pos-control",
            "inconclusive",
            private_binding,
            _make_evidence(
                private_binding,
                observed_access=False,
                positive_control_passed=False,
                evidence_ref="c14",
            ),
        ),
        (
            "failed-auth",
            "inconclusive",
            private_binding,
            _make_evidence(
                private_binding,
                observed_access=True,
                authentication_valid=False,
                evidence_ref="c15",
            ),
        ),
        (
            "missing-corroboration",
            "inconclusive",
            private_binding,
            _make_evidence(
                private_binding,
                observed_access=True,
                readback_source_ref="fixture-primary",
                evidence_ref="c16",
            ),
        ),
        (
            "conflicting-readback",
            "inconclusive",
            private_binding,
            _make_evidence(
                private_binding,
                observed_access=True,
                readback_access=False,
                evidence_ref="c17",
            ),
        ),
        (
            "wrong-run-provenance",
            "inconclusive",
            private_binding,
            _make_evidence(
                private_binding,
                observed_access=True,
                run_id="other-run",
                evidence_ref="c18",
            ),
        ),
        (
            "stale-evidence",
            "inconclusive",
            private_binding,
            _make_evidence(
                private_binding,
                observed_access=True,
                primary_observed_at="2000-01-01T00:00:00Z",
                evidence_ref="c19",
            ),
        ),
        (
            "failed-record-control",
            "inconclusive",
            private_binding,
            _make_evidence(
                private_binding,
                observed_access=True,
                control_outcome="fail",
                evidence_ref="c20",
            ),
        ),
    ]

    kestrel_rows = []
    baseline_rows = []
    eligible_baseline_rows = []
    for _case_id, truth, binding, ev in cases:
        v_inp = VerifyInput(
            run_id=binding.run_id,
            test_plan=binding.plan,
            evidence_refs=[ev.record.evidence_ref],
            revision=binding.revision,
        )
        verdict = verify(v_inp, binding, [ev])
        kestrel_rows.append((truth, verdict.outcome))
        baseline_rows.append((truth, _naive_baseline(ev)))
        eligible_baseline_rows.append(
            (truth, _eligible_deterministic_baseline(ev, binding))
        )

    return {
        "case_count": len(cases),
        "truth_distribution": {
            "violation": sum(1 for _, t, _, _ in cases if t == "violation"),
            "secure": sum(1 for _, t, _, _ in cases if t == "secure"),
            "inconclusive": sum(1 for _, t, _, _ in cases if t == "inconclusive"),
        },
        "kestrel_oracle": _compute_metrics(kestrel_rows),
        "eligible_deterministic_baseline": _compute_metrics(eligible_baseline_rows),
        "naive_http200_prose_baseline": _compute_metrics(baseline_rows),
        "note": "Constructed synthetic non-holdout ablation; baselines are synthetic references and not representative of all commercial DAST tools.",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="run")
    args = parser.parse_args()
    output = {
        "label": args.label,
        "timestamp_utc": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "python": sys.version.split()[0],
        "performance": benchmark_performance(),
        "ablation": benchmark_ablation(),
    }
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
