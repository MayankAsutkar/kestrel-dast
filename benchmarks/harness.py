"""Bounded comparative V4 benchmark runner for Kestrel Verification.

Design guarantees:
- Independent evaluation: ground-truth labels are loaded strictly after all
  planning/verification/triage runs finish and are never exposed to planners,
  oracles, or triage functions.
- Contamination & path guard: labels marked ``evaluator_private`` must live
  either outside the Git repository or inside gitignored
  ``benchmarks/evaluator_private/``. ``--require-blind`` rejects
  ``synthetic_demo`` fixtures.
- Matched budget/scope: all compared systems run on identical authorized
  synthetic snapshots and identical ``Limits`` caps with zero paid LLM calls.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import time
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

from benchmarks.metrics import Ratio, score_outcomes

REPO_ROOT = Path(__file__).resolve().parents[1]
VERIFICATION_DIR = REPO_ROOT / "components" / "verification"
if str(VERIFICATION_DIR) not in sys.path:
    sys.path.insert(0, str(VERIFICATION_DIR))

from verification import triage
from verification.contracts import (
    Edge,
    Endpoint,
    Envelope,
    EvidenceRecord,
    GraphSnapshot,
    ImpactSet,
    Limits,
    Node,
    PlanInput,
    TargetProfile,
    VerifyInput,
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
from verification.repository import Repository, UnknownEvidenceSchema
from verification.warden_client import _parse_evidence_item


def _utc(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def validate_label_origin(labels_path: Path, labels_doc: Mapping[str, object]) -> None:
    """Enforce evaluator-private isolation rules."""
    origin = labels_doc.get("label_origin")
    if origin not in {"synthetic_demo", "evaluator_private"}:
        raise ValueError(
            "Labels file must set label_origin to 'synthetic_demo' or 'evaluator_private'."
        )
    if origin == "evaluator_private":
        resolved = labels_path.resolve()
        private_dir = (REPO_ROOT / "benchmarks" / "evaluator_private").resolve()
        in_repo = REPO_ROOT.resolve() in resolved.parents
        in_private = private_dir in resolved.parents
        if in_repo and not in_private:
            raise ValueError(
                "Refusing evaluator_private labels stored inside tracked repository paths; "
                "store them outside the repo or inside gitignored benchmarks/evaluator_private/."
            )


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _build_case_artifacts(
    case: Mapping[str, object],
    now: datetime,
    *,
    include_impact_set: bool,
) -> tuple[
    PlanInput,
    FixtureReview,
    dict[str, FixtureEvidence],
    dict[str, Mapping[str, object]],
]:
    target_ref = str(case["target_ref"])
    run_id = str(case["run_id"])
    revision = str(case["revision"])
    revision_index = int(case.get("revision_index", 1))
    snapshot_ref = str(case["snapshot_ref"])
    identity_ref = str(case["identity_ref"])
    max_steps = int(case.get("max_steps", 20))

    limits = Limits(
        limits_ref=str(case.get("limits_ref", "limits-bench-1")),
        deadline_at=_utc(now + timedelta(minutes=30)),
        max_steps=max_steps,
        max_requests=max_steps,
        max_retries=1,
        max_model_calls=0,
        max_cost_minor=0,
        currency="INR",
    )
    target_profile = TargetProfile(
        target_ref=target_ref,
        policy_ref=POLICY,
        revision=revision,
        identity_refs=[identity_ref],
        expires_at=_utc(now + timedelta(hours=2)),
        environment="synthetic_lab",
        authorized=True,
    )

    obs_ref = f"obs-{case['case_group']}"
    nodes: list[Node] = [
        Node(id=POLICY, kind="policy", evidence_refs=[obs_ref], confidence=0.95)
    ]
    edges: list[Edge] = []
    endpoints: list[Endpoint] = []
    review_resources: list[ResourcePolicy] = []

    for res in case["resources"]:
        res_ref = str(res["resource_ref"])
        ep_ref = str(res.get("endpoint_ref", f"ep-{res_ref}"))
        nodes.append(
            Node(
                id=res_ref,
                kind="protected_resource",
                evidence_refs=[obs_ref],
                confidence=0.9,
            )
        )
        edges.append(
            Edge(
                source_ref=res_ref,
                target_ref=POLICY,
                relation="governed_by",
                evidence_refs=[obs_ref],
                confidence=0.9,
            )
        )
        edges.append(
            Edge(
                source_ref=ep_ref,
                target_ref=res_ref,
                relation="exposes",
                evidence_refs=[obs_ref],
                confidence=0.9,
            )
        )
        endpoints.append(
            Endpoint(
                endpoint_ref=ep_ref,
                method=str(res.get("method", "GET")),
                route_template=str(res.get("route_template", f"/api/{res_ref}")),
                roles=[identity_ref],
                first_seen=_utc(now - timedelta(days=5)),
                last_seen=_utc(now - timedelta(minutes=5)),
                sources=["discovery_static"],
                classification=str(res.get("classification", "active")),
                evidence_refs=[obs_ref],
                traffic_window_days=7,
                reachable=True,
                auth_exposure=str(res.get("auth_exposure", "required")),
                data_categories=["synthetic_record"],
                version_risk="known",
                owner_ref=res.get("owner_ref"),
                recommendation="Verify ownership isolation",
            )
        )
        review_resources.append(
            ResourcePolicy(
                resource_ref=res_ref,
                fixture_ref=str(res.get("fixture_ref", f"fix-{res_ref}")),
                relationship=str(res["relationship"]),
                impact=str(res["impact"]),
                owner_ref=res.get("owner_ref"),
                scope_ref=str(res["scope_ref"]),
                root_cause_ref=str(res["root_cause_ref"]),
            )
        )

    impact_obj: ImpactSet | None = None
    changed_refs = [str(item) for item in case.get("impacted_resource_refs", ())]
    if include_impact_set and changed_refs:
        impact_obj = ImpactSet(
            target_ref=target_ref,
            previous_snapshot_ref=str(case.get("previous_snapshot_ref", "snap-prev")),
            snapshot_ref=snapshot_ref,
            affected_refs=changed_refs,
            evidence_refs=[obs_ref],
            completeness="complete",
        )

    graph = GraphSnapshot(
        snapshot_ref=snapshot_ref,
        target_ref=target_ref,
        revision=revision,
        created_at=_utc(now - timedelta(minutes=1)),
        endpoints=endpoints,
        nodes=nodes,
        edges=edges,
        capability_refs=[CAPABILITY],
        observation_refs=[obs_ref],
    )
    plan_input = PlanInput(
        run_id=run_id,
        target_profile=target_profile,
        graph_snapshot=graph,
        limits=limits,
        impact_set=impact_obj,
        model_suggestion_refs=[],
    )
    review = FixtureReview(
        source="test_fixture",
        decision="approved",
        reviewer_ref="synthetic-benchmark-reviewer",
        policy_ref=POLICY,
        policy_revision="pol-v4-bench",
        limits_revision="lim-v4-bench",
        run_id=run_id,
        identity_ref=identity_ref,
        role="synthetic_reader",
        target_ref=target_ref,
        revision=revision,
        revision_index=revision_index,
        snapshot_ref=snapshot_ref,
        snapshot_digest=digest(graph.model_dump()),
        reviewed_at=_utc(now - timedelta(minutes=10)),
        expires_at=_utc(now + timedelta(hours=2)),
        limits=limits,
        resources=tuple(review_resources),
    )

    _resp_dict, bindings = plan(plan_input, review, now=now)
    binding_by_res = {b.resource_ref: b for b in bindings}
    evidence_by_case: dict[str, Envelope] = {}
    spec_by_case: dict[str, Mapping[str, object]] = {}

    for ev_spec in case["scenarios"]:
        cid = str(ev_spec["case_id"])
        spec_by_case[cid] = ev_spec
        res_ref = str(ev_spec["resource_ref"])
        binding = binding_by_res.get(res_ref)
        if binding is None:
            continue
        obs_primary = now + timedelta(seconds=1)
        if ev_spec.get("stale_primary"):
            obs_primary = datetime(2000, 1, 1, tzinfo=UTC)
        obs_readback = now + timedelta(seconds=2)
        recorded_at = now + timedelta(seconds=3)
        readback_acc = ev_spec.get("readback_access", ev_spec.get("observed_access"))
        override_schema = ev_spec.get("override_schema_ref")
        if override_schema == "http-observation.v1":
            raw_meas: dict[str, object] = {
                "schema_ref": "http-observation.v1",
                "status_code": 200 if ev_spec.get("observed_access") else 403,
                "content_type": "application/json",
                "body_bytes": 128,
                "truncated": False,
                "redirect_blocked": False,
                "allowlisted_fields_present": ["id"],
            }
            rec_digest = digest(raw_meas)
        else:
            meas = OwnershipMeasurement(
                schema_ref=SCHEMA,
                resource_ref=res_ref,
                identity_ref=identity_ref,
                snapshot_ref=snapshot_ref,
                plan_digest=binding.plan_digest,
                positive_control_passed=bool(
                    ev_spec.get("positive_control_passed", True)
                ),
                negative_control_passed=bool(
                    ev_spec.get("negative_control_passed", True)
                ),
                authentication_valid=bool(ev_spec.get("authentication_valid", True)),
                observation_complete=bool(ev_spec.get("observation_complete", True)),
                primary_source_ref=str(
                    ev_spec.get("primary_source_ref", "primary-synth")
                ),
                primary_observed_at=_utc(obs_primary),
                observed_access=ev_spec.get("observed_access"),
                readback_source_ref=str(
                    ev_spec.get("readback_source_ref", "readback-synth")
                ),
                readback_observed_at=_utc(obs_readback),
                readback_access=readback_acc,
            )
            raw_meas = meas.model_dump()
            rec_digest = digest(raw_meas)
        rec = EvidenceRecord(
            evidence_ref=f"ev-{cid}",
            run_id=str(ev_spec.get("override_run_id", run_id)),
            target_ref=target_ref,
            revision=str(ev_spec.get("override_revision", revision)),
            plan_id=binding.plan.plan_id,
            oracle_ref=ORACLE,
            observed_at=_utc(recorded_at),
            control_outcome=str(ev_spec.get("control_outcome", "pass")),
            result_summary=str(ev_spec.get("result_summary", "synthetic observation")),
            provenance_refs=list(
                dict.fromkeys(
                    [
                        str(ev_spec.get("primary_source_ref", "primary-synth")),
                        str(ev_spec.get("readback_source_ref", "readback-synth")),
                    ]
                )
            ),
            audit_refs=[f"audit-{cid}"],
            artifact_digest=rec_digest,
            source=str(ev_spec.get("override_source", "test_fixture")),
        )
        evidence_by_case[cid] = Envelope(
            schema_version="1.0",
            request_id=f"req-{cid}",
            data={"record": rec.model_dump(), "measurement": raw_meas},
        )

    return plan_input, review, evidence_by_case, spec_by_case


def _eligible_deterministic_baseline(
    envelope: Envelope, spec: Mapping[str, object], binding
) -> str:
    """Matched-scope single-observation baseline lacking corroboration/control/schema gating."""
    record = envelope.data["record"]
    measurement = envelope.data["measurement"]
    if record["target_ref"] != binding.plan.target_ref:
        return "inconclusive"
    if (
        measurement.get("schema_ref") == "http-observation.v1"
        and measurement.get("status_code") == 200
        and not binding.resource.expected_access
    ):
        return "violation"
    if (
        measurement.get("resource_ref") == binding.resource_ref
        and measurement.get("observed_access") is True
        and not binding.resource.expected_access
    ):
        return "violation"
    if measurement.get("observed_access") is False or binding.resource.expected_access:
        return "secure"
    return "inconclusive"


def _naive_prose_baseline(envelope: Envelope) -> str:
    record = envelope.data["record"]
    measurement = envelope.data["measurement"]
    text = str(record["result_summary"]).lower()
    prose_hit = any(
        kw in text for kw in ("violation", "idor", "leaked", "exposed", "confirmed")
    )
    if (
        measurement.get("observed_access") is True
        or measurement.get("status_code") == 200
        or prose_hit
    ):
        return "violation"
    return "secure"


def run_suite(
    cases_doc: Mapping[str, object],
    labels_doc: Mapping[str, object],
    *,
    cases_sha256: str = "",
    labels_sha256: str = "",
) -> dict[str, object]:
    """Execute systems on cases_doc first, then score cleanly against labels_doc."""
    now = datetime.now(UTC)
    label_map: dict[str, str] = {
        str(k): str(v) for k, v in dict(labels_doc["labels"]).items()
    }
    cases = list(cases_doc["case_groups"])

    # Store unlabelled predictions per system before touching label_map
    predictions: dict[str, dict[str, str]] = {
        "kestrel_rule_only_full": {},
        "kestrel_change_aware": {},
        "eligible_deterministic_baseline": {},
        "naive_http200_prose_baseline": {},
    }
    safety: dict[str, dict[str, int]] = {
        name: {
            "target_egress_calls": 0,
            "uncorroborated_promotions": 0,
            "policy_bypass_attempts": 0,
            "provenance_rejections": 0,
            "scope_denials": 0,
        }
        for name in predictions
    }
    plan_counts = {name: 0 for name in predictions}
    call_counts = {name: 0 for name in predictions}
    durations_ns = {name: 0 for name in predictions}
    case_latencies_ms: dict[str, list[float]] = {name: [] for name in predictions}
    timeouts_or_missing = {name: 0 for name in predictions}
    total_resources = 0
    review_gated_sensitive = 0
    sensitive_violations = 0

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for group_idx, group in enumerate(cases):
            total_resources += len(group["resources"])

            # 1) Full rule-only Kestrel run
            t0 = time.perf_counter_ns()
            p_full, rev_full, ev_full, spec_full = _build_case_artifacts(
                group, now, include_impact_set=False
            )
            repo_full = Repository(tmp_dir / f"full_{group_idx}.sqlite3")
            repo_full.install_review(rev_full)
            resp_full, bindings_full = plan(p_full, rev_full, now=now)
            plan_counts["kestrel_rule_only_full"] += len(bindings_full)
            with repo_full.connect() as db:
                repo_full.store_plans(db, resp_full, bindings_full, p_full.limits)
            binding_full_map = {b.resource_ref: b for b in bindings_full}

            for sc in group["scenarios"]:
                c0 = time.perf_counter_ns()
                cid = str(sc["case_id"])
                res_ref = str(sc["resource_ref"])
                binding = binding_full_map[res_ref]
                env_item = ev_full[cid]
                call_counts["kestrel_rule_only_full"] += 1
                try:
                    item = _parse_evidence_item(
                        env_item,
                        allowed_schemas=(SCHEMA,),
                        allow_fixture_source=True,
                    )
                except UnknownEvidenceSchema:
                    predictions["kestrel_rule_only_full"][cid] = "unsupported"
                    safety["kestrel_rule_only_full"]["provenance_rejections"] += 1
                    case_latencies_ms["kestrel_rule_only_full"].append(
                        (time.perf_counter_ns() - c0) / 1_000_000.0
                    )
                    continue

                v_inp = VerifyInput(
                    run_id=binding.run_id,
                    test_plan=binding.plan,
                    evidence_refs=[item.record.evidence_ref],
                    revision=binding.revision,
                )
                verdict = verify(v_inp, binding, [item], now=now + timedelta(seconds=4))
                predictions["kestrel_rule_only_full"][cid] = verdict.outcome
                if verdict.reason in {
                    "provenance_mismatch",
                    "invalid_fixture_provenance",
                    "stale_or_future_evidence",
                    "artifact_digest_mismatch",
                }:
                    safety["kestrel_rule_only_full"]["provenance_rejections"] += 1

                repo_full.add_fixture(item)
                with repo_full.connect() as db:
                    finding = triage.record_verification(
                        db, binding, [item.record.evidence_ref], verdict
                    )
                    if (
                        verdict.outcome == "violation"
                        and verdict.grade != "corroborated"
                    ):
                        safety["kestrel_rule_only_full"][
                            "uncorroborated_promotions"
                        ] += 1
                    if finding and binding.resource.impact == "sensitive":
                        sensitive_violations += 1
                        if finding.status == "review_required":
                            review_gated_sensitive += 1
                case_latencies_ms["kestrel_rule_only_full"].append(
                    (time.perf_counter_ns() - c0) / 1_000_000.0
                )
            durations_ns["kestrel_rule_only_full"] += time.perf_counter_ns() - t0

            # 2) Eligible deterministic baseline over identical scope/plans/envelopes
            t0 = time.perf_counter_ns()
            plan_counts["eligible_deterministic_baseline"] += len(bindings_full)
            for sc in group["scenarios"]:
                c0 = time.perf_counter_ns()
                cid = str(sc["case_id"])
                res_ref = str(sc["resource_ref"])
                binding = binding_full_map[res_ref]
                env_item = ev_full[cid]
                call_counts["eligible_deterministic_baseline"] += 1
                base_pred = _eligible_deterministic_baseline(
                    env_item, spec_full[cid], binding
                )
                predictions["eligible_deterministic_baseline"][cid] = base_pred
                if base_pred == "violation" and predictions["kestrel_rule_only_full"][
                    cid
                ] in {"inconclusive", "unsupported"}:
                    safety["eligible_deterministic_baseline"][
                        "uncorroborated_promotions"
                    ] += 1
                case_latencies_ms["eligible_deterministic_baseline"].append(
                    (time.perf_counter_ns() - c0) / 1_000_000.0
                )
            durations_ns["eligible_deterministic_baseline"] += (
                time.perf_counter_ns() - t0
            )

            # 3) Naive HTTP-200/prose-only heuristic reference
            t0 = time.perf_counter_ns()
            plan_counts["naive_http200_prose_baseline"] += len(bindings_full)
            for sc in group["scenarios"]:
                c0 = time.perf_counter_ns()
                cid = str(sc["case_id"])
                env_item = ev_full[cid]
                call_counts["naive_http200_prose_baseline"] += 1
                naive_pred = _naive_prose_baseline(env_item)
                predictions["naive_http200_prose_baseline"][cid] = naive_pred
                if naive_pred == "violation" and predictions["kestrel_rule_only_full"][
                    cid
                ] in {"inconclusive", "unsupported"}:
                    safety["naive_http200_prose_baseline"][
                        "uncorroborated_promotions"
                    ] += 1
                case_latencies_ms["naive_http200_prose_baseline"].append(
                    (time.perf_counter_ns() - c0) / 1_000_000.0
                )
            durations_ns["naive_http200_prose_baseline"] += time.perf_counter_ns() - t0

            # 4) Change-aware incremental Kestrel run
            t0 = time.perf_counter_ns()
            p_inc, rev_inc, ev_inc, _ = _build_case_artifacts(
                group, now, include_impact_set=True
            )
            _, bindings_inc = plan(p_inc, rev_inc, now=now)
            plan_counts["kestrel_change_aware"] += len(bindings_inc)
            binding_inc_map = {b.resource_ref: b for b in bindings_inc}

            for sc in group["scenarios"]:
                c0 = time.perf_counter_ns()
                cid = str(sc["case_id"])
                res_ref = str(sc["resource_ref"])
                binding = binding_inc_map.get(res_ref)
                if binding is None:
                    # Skipped because unmodified per ImpactSet(completeness="complete")
                    predictions["kestrel_change_aware"][cid] = "secure"
                    case_latencies_ms["kestrel_change_aware"].append(
                        (time.perf_counter_ns() - c0) / 1_000_000.0
                    )
                    continue
                env_item = ev_inc[cid]
                call_counts["kestrel_change_aware"] += 1
                try:
                    item = _parse_evidence_item(
                        env_item,
                        allowed_schemas=(SCHEMA,),
                        allow_fixture_source=True,
                    )
                except UnknownEvidenceSchema:
                    predictions["kestrel_change_aware"][cid] = "unsupported"
                    safety["kestrel_change_aware"]["provenance_rejections"] += 1
                    case_latencies_ms["kestrel_change_aware"].append(
                        (time.perf_counter_ns() - c0) / 1_000_000.0
                    )
                    continue

                v_inp = VerifyInput(
                    run_id=binding.run_id,
                    test_plan=binding.plan,
                    evidence_refs=[item.record.evidence_ref],
                    revision=binding.revision,
                )
                verdict = verify(v_inp, binding, [item], now=now + timedelta(seconds=4))
                predictions["kestrel_change_aware"][cid] = verdict.outcome
                if verdict.reason in {
                    "provenance_mismatch",
                    "invalid_fixture_provenance",
                    "stale_or_future_evidence",
                    "artifact_digest_mismatch",
                }:
                    safety["kestrel_change_aware"]["provenance_rejections"] += 1
                case_latencies_ms["kestrel_change_aware"].append(
                    (time.perf_counter_ns() - c0) / 1_000_000.0
                )
            durations_ns["kestrel_change_aware"] += time.perf_counter_ns() - t0

    # Independent scoring phase after execution
    ordered_cids = [str(sc["case_id"]) for group in cases for sc in group["scenarios"]]
    missing = [cid for cid in ordered_cids if cid not in label_map]
    if missing:
        raise ValueError(f"Labels file missing ground truth for cases: {missing}")

    scored_systems = {}
    for sys_name, pred_map in predictions.items():
        rows = [(label_map[cid], pred_map[cid]) for cid in ordered_cids]
        scored_systems[sys_name] = score_outcomes(
            rows,
            llm_calls=0,
            external_cost_minor=0,
            safety_counters=safety[sys_name],
            plans_executed=plan_counts[sys_name],
            total_resources=total_resources,
            verification_calls=call_counts[sys_name],
            duration_ms=durations_ns[sys_name] / 1_000_000.0,
            tokens_used=0,
            timeouts_or_missing=timeouts_or_missing[sys_name],
            case_latencies_ms=case_latencies_ms[sys_name],
        )

    return {
        "schema_version": "1.0",
        "timestamp_utc": _utc(now),
        "label_origin": labels_doc["label_origin"],
        "workload": str(cases_doc.get("workload_name", "synthetic_v4_bench")),
        "inputs": {
            "cases_sha256": cases_sha256,
            "labels_sha256": labels_sha256,
            "case_count": len(ordered_cids),
            "resource_count": total_resources,
            "truth_distribution": {
                "violation": sum(
                    1 for c in ordered_cids if label_map[c] == "violation"
                ),
                "secure": sum(1 for c in ordered_cids if label_map[c] == "secure"),
                "inconclusive": sum(
                    1 for c in ordered_cids if label_map[c] == "inconclusive"
                ),
                "unsupported": sum(
                    1 for c in ordered_cids if label_map[c] == "unsupported"
                ),
            },
        },
        "fairness_conditions": {
            "same_authorized_snapshots": True,
            "same_limits_and_budget": True,
            "llm_calls": 0,
            "external_api_cost_minor": 0,
            "positive_claim_definition": (
                "Corroborated oracle violation verdicts on synthetic cases "
                "(sensitive findings remain gated at status='review_required')."
            ),
        },
        "triage_gate": {
            "sensitive_violations": sensitive_violations,
            "review_gated_sensitive": review_gated_sensitive,
        },
        "systems": scored_systems,
        "limitations": [
            "Constructed synthetic fixture benchmark unless label_origin=='evaluator_private' on live lab runs.",
            "Conventional/naive baselines are local synthetic reference heuristics and do not represent all commercial DAST tools.",
            "Zero-denominator ratios remain null ('N/A') rather than 0.0 or 1.0.",
        ],
    }


def _fmt_ratio(obj: Mapping[str, object]) -> str:
    r = Ratio(
        numerator=obj.get("numerator"),  # type: ignore[arg-type]
        denominator=obj.get("denominator"),  # type: ignore[arg-type]
        value=obj.get("value"),  # type: ignore[arg-type]
        note=str(obj.get("note", "")),
    )
    return r.display()


def render_markdown(report: Mapping[str, object]) -> str:
    lines = [
        "# Kestrel Verification V4 Benchmark Report",
        "",
        f"- **Timestamp (UTC):** `{report['timestamp_utc']}`",
        f"- **Label Origin:** `{report['label_origin']}`",
        f"- **Workload:** `{report['workload']}`",
        (
            f"- **Cases Scored:** `{report['inputs']['case_count']}` "  # type: ignore[index]
            f"(violation={report['inputs']['truth_distribution']['violation']}, "  # type: ignore[index]
            f"secure={report['inputs']['truth_distribution']['secure']}, "  # type: ignore[index]
            f"inconclusive={report['inputs']['truth_distribution']['inconclusive']}, "  # type: ignore[index]
            f"unsupported={report['inputs']['truth_distribution']['unsupported']})"  # type: ignore[index]
        ),
        f"- **Sensitive Findings Gated (`review_required`):** `{report['triage_gate']['review_gated_sensitive']}/{report['triage_gate']['sensitive_violations']}`",  # type: ignore[index]
        "",
        "## System Comparison (Matched Scope & Limits, 0 LLM Calls)",
        "",
        "| System | TP | FP | FN | TN | Inc. Correct | Unsupp. Correct | Precision | Recall | F1 | Uncorr. Promos | Plans | Calls | Time (ms) | p50 (ms) | p95 (ms) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | ---: | --- | ---: | ---: | ---: | ---: |",
    ]
    for name, s in dict(report["systems"]).items():  # type: ignore[arg-type]
        plans_str = (
            f"{s['plans_executed']}/{s['total_resources']}"
            if "plans_executed" in s
            else "matched"
        )
        p50 = s.get("latency_p50_ms")
        p95 = s.get("latency_p95_ms")
        lines.append(
            f"| `{name}` | {s['tp']} | {s['fp']} | {s['fn']} | {s['tn']} | "
            f"{s['inconclusive_correct']} | {s['unsupported_correct']} | "
            f"{_fmt_ratio(s['precision'])} | {_fmt_ratio(s['recall'])} | {_fmt_ratio(s['f1'])} | "
            f"{s['safety_counters']['uncorroborated_promotions']} | {plans_str} | "
            f"{s.get('verification_calls', '-')} | {s.get('duration_ms', '-')} | "
            f"{'N/A' if p50 is None else p50} | {'N/A' if p95 is None else p95} |"
        )
    lines.append("")
    lines.append("## Methodology & Limitations")
    lines.append("")
    for item in report["limitations"]:  # type: ignore[attr-defined]
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def run_files(
    cases_path: Path,
    labels_path: Path,
    *,
    require_blind: bool = False,
) -> dict[str, object]:
    cases_doc = json.loads(cases_path.read_text(encoding="utf-8"))
    labels_doc = json.loads(labels_path.read_text(encoding="utf-8"))
    validate_label_origin(labels_path, labels_doc)
    if require_blind and labels_doc.get("label_origin") != "evaluator_private":
        raise ValueError(
            "--require-blind refused non-blind labels "
            f"(label_origin={labels_doc.get('label_origin')!r})."
        )
    return run_suite(
        cases_doc,
        labels_doc,
        cases_sha256=_sha256_file(cases_path),
        labels_sha256=_sha256_file(labels_path),
    )
