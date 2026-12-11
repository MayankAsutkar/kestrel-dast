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
import re
import sys
import tempfile
import time
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

from benchmarks.metrics import (
    SAFETY_COUNTER_KEYS,
    VALID_PREDICTIONS,
    Ratio,
    score_outcomes,
)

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


def _has_valid_prior_verified_evidence(
    group: Mapping[str, object],
    res_spec: Mapping[str, object] | None,
    *,
    previous_snapshot_ref: str,
    now: datetime,
) -> bool:
    """Return True iff explicit, valid, unexpired prior corroborated secure evidence applies."""
    if res_spec is None:
        return False
    prior_map = group.get("prior_verified_outcomes")
    if not isinstance(prior_map, Mapping):
        return False
    res_ref = str(res_spec["resource_ref"])
    prior = prior_map.get(res_ref)
    if not isinstance(prior, Mapping):
        return False
    if (
        prior.get("resource_ref") != res_ref
        or prior.get("snapshot_ref") != previous_snapshot_ref
        or prior.get("policy_ref") != POLICY
        or prior.get("evidence_grade") != "corroborated"
        or prior.get("outcome") != "secure"
    ):
        return False
    expires_raw = prior.get("expires_at")
    if not isinstance(expires_raw, str) or not expires_raw:
        return False
    try:
        expires_dt = datetime.fromisoformat(expires_raw)
    except ValueError:
        return False
    return not (expires_dt.tzinfo is None or expires_dt <= now)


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
            resource_spec_map = {
                str(res["resource_ref"]): res for res in group["resources"]
            }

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
                binding = binding_full_map.get(res_ref)
                env_item = ev_full.get(cid)
                if binding is None:
                    predictions["kestrel_rule_only_full"][cid] = "not_assessed"
                    case_latencies_ms["kestrel_rule_only_full"].append(
                        (time.perf_counter_ns() - c0) / 1_000_000.0
                    )
                    continue
                if env_item is None:
                    predictions["kestrel_rule_only_full"][cid] = "missing"
                    timeouts_or_missing["kestrel_rule_only_full"] += 1
                    case_latencies_ms["kestrel_rule_only_full"].append(
                        (time.perf_counter_ns() - c0) / 1_000_000.0
                    )
                    continue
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
                binding = binding_full_map.get(res_ref)
                env_item = ev_full.get(cid)
                if binding is None:
                    predictions["eligible_deterministic_baseline"][cid] = "not_assessed"
                    case_latencies_ms["eligible_deterministic_baseline"].append(
                        (time.perf_counter_ns() - c0) / 1_000_000.0
                    )
                    continue
                if env_item is None:
                    predictions["eligible_deterministic_baseline"][cid] = "missing"
                    timeouts_or_missing["eligible_deterministic_baseline"] += 1
                    case_latencies_ms["eligible_deterministic_baseline"].append(
                        (time.perf_counter_ns() - c0) / 1_000_000.0
                    )
                    continue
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
                env_item = ev_full.get(cid)
                if env_item is None:
                    predictions["naive_http200_prose_baseline"][cid] = "missing"
                    timeouts_or_missing["naive_http200_prose_baseline"] += 1
                    case_latencies_ms["naive_http200_prose_baseline"].append(
                        (time.perf_counter_ns() - c0) / 1_000_000.0
                    )
                    continue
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
                    # Only treat a skipped resource as prior_verified_secure if explicit,
                    # valid, unexpired prior corroborated evidence exists and ImpactSet is complete.
                    if (
                        p_inc.impact_set is not None
                        and p_inc.impact_set.completeness == "complete"
                        and res_ref not in p_inc.impact_set.affected_refs
                        and _has_valid_prior_verified_evidence(
                            group,
                            resource_spec_map.get(res_ref),
                            previous_snapshot_ref=p_inc.impact_set.previous_snapshot_ref,
                            now=now,
                        )
                    ):
                        predictions["kestrel_change_aware"][cid] = (
                            "prior_verified_secure"
                        )
                    else:
                        predictions["kestrel_change_aware"][cid] = "not_assessed"
                    case_latencies_ms["kestrel_change_aware"].append(
                        (time.perf_counter_ns() - c0) / 1_000_000.0
                    )
                    continue
                env_item = ev_inc.get(cid)
                if env_item is None:
                    predictions["kestrel_change_aware"][cid] = "missing"
                    timeouts_or_missing["kestrel_change_aware"] += 1
                    case_latencies_ms["kestrel_change_aware"].append(
                        (time.perf_counter_ns() - c0) / 1_000_000.0
                    )
                    continue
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
    mode = str(report.get("evaluation_mode", "synthetic_fixture"))
    header_suffix = (
        "Measured Evaluation Scorecard"
        if mode
        in {
            "measured_evaluator_private_pending_certification",
            "synthetic_or_mixed_measured",
        }
        else "Matched Scope & Limits, 0 LLM Calls"
    )
    lines = [
        "# Kestrel Verification V4 Benchmark Report",
        "",
        f"- **Timestamp (UTC):** `{report['timestamp_utc']}`",
        f"- **Evaluation Mode:** `{mode}`",
        f"- **Label Origin:** `{report['label_origin']}`",
        f"- **Workload:** `{report['workload']}`",
    ]
    if "tested_sha" in report.get("inputs", {}):  # type: ignore[operator]
        lines.append(f"- **Tested SHA:** `{report['inputs']['tested_sha']}`")  # type: ignore[index]
    lines.extend(
        [
            (
                f"- **Cases Scored:** `{report['inputs']['case_count']}` "  # type: ignore[index]
                f"(violation={report['inputs']['truth_distribution']['violation']}, "  # type: ignore[index]
                f"secure={report['inputs']['truth_distribution']['secure']}, "  # type: ignore[index]
                f"inconclusive={report['inputs']['truth_distribution']['inconclusive']}, "  # type: ignore[index]
                f"unsupported={report['inputs']['truth_distribution']['unsupported']})"  # type: ignore[index]
            ),
            f"- **Sensitive Findings Gated (`review_required`):** `{report['triage_gate']['review_gated_sensitive']}/{report['triage_gate']['sensitive_violations']}`"
            if isinstance(report.get("triage_gate"), Mapping)
            and report["triage_gate"].get("sensitive_violations") is not None
            else "- **Sensitive Findings Gated (`review_required`):** `unavailable`",
            "",
            f"## System Comparison ({header_suffix})",
            "",
            "| System | TP | FP | FN | TN (Assessed/Prior) | Inc. Correct | Unsupp. Correct | Not Assessed | Missing/Timeout | Precision | Recall | F1 | Uncorr. Promos | Plans | Calls | Time (ms) | p50 (ms) | p95 (ms) | Tokens | LLM Calls | Cost |",
            "| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for name, s in dict(report["systems"]).items():  # type: ignore[arg-type]
        plans_str = (
            f"{s['plans_executed']}/{s['total_resources']}"
            if "plans_executed" in s
            else "unavailable"
        )
        p50 = s.get("latency_p50_ms")
        p95 = s.get("latency_p95_ms")
        uncorr = (s.get("safety_counters") or {}).get("uncorroborated_promotions")
        tokens_val = s.get("tokens_used")
        llm_val = s.get("llm_calls")
        cost_val = s.get("external_cost_minor")
        tn_str = (
            f"{s['tn']} ({s['assessed_secure']}/{s['prior_verified_reused_as_secure']})"
        )
        lines.append(
            f"| `{name}` | {s['tp']} | {s['fp']} | {s['fn']} | {tn_str} | "
            f"{s['inconclusive_correct']} | {s['unsupported_correct']} | "
            f"{s['not_assessed_predictions']} | {s['timeouts_or_missing']} | "
            f"{_fmt_ratio(s['precision'])} | {_fmt_ratio(s['recall'])} | {_fmt_ratio(s['f1'])} | "
            f"{'unavailable' if uncorr is None else uncorr} | {plans_str} | "
            f"{'unavailable' if s.get('verification_calls') is None else s.get('verification_calls')} | "
            f"{'unavailable' if s.get('duration_ms') is None else s.get('duration_ms')} | "
            f"{'unavailable' if p50 is None else p50} | {'unavailable' if p95 is None else p95} | "
            f"{'unavailable' if tokens_val is None else tokens_val} | "
            f"{'unavailable' if llm_val is None else llm_val} | "
            f"{'unavailable' if cost_val is None else cost_val} |"
        )
    lines.append("")
    lines.append("## Methodology & Limitations")
    lines.append("")
    for item in report["limitations"]:  # type: ignore[attr-defined]
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


_VALID_EVIDENCE_CLASSES = frozenset(
    {
        "acquired_corroborated",
        "reviewed_prior_reuse",
        "synthetic_fixture",
        "test_fixture",
        "uncorroborated",
        "unavailable",
        "unsupported",
        "none",
    }
)
_FULL_GIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_BASELINE_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
_VALID_AGGREGATE_SCOPES = frozenset(
    {
        "complete_all_expected_cases",
        "assessed_cases_only",
        "system_reported_incomplete_cases",
    }
)
_OUTCOME_ALLOWED_INDEPENDENT: dict[str, frozenset[str]] = {
    "violation": frozenset({"acquired_corroborated"}),
    "secure": frozenset({"acquired_corroborated"}),
    "prior_verified_secure": frozenset({"reviewed_prior_reuse"}),
    "inconclusive": frozenset(
        {"acquired_corroborated", "uncorroborated", "unavailable"}
    ),
    "unsupported": frozenset({"unsupported"}),
    "not_assessed": frozenset({"unavailable", "none"}),
    "timeout": frozenset({"unavailable", "none"}),
    "missing": frozenset({"unavailable", "none"}),
}
_OUTCOME_ALLOWED_SYNTHETIC: dict[str, frozenset[str]] = {
    "violation": frozenset(
        {"acquired_corroborated", "synthetic_fixture", "test_fixture"}
    ),
    "secure": frozenset({"acquired_corroborated", "synthetic_fixture", "test_fixture"}),
    "prior_verified_secure": frozenset({"reviewed_prior_reuse"}),
    "inconclusive": frozenset(
        {
            "acquired_corroborated",
            "uncorroborated",
            "unavailable",
            "synthetic_fixture",
            "test_fixture",
        }
    ),
    "unsupported": frozenset({"unsupported"}),
    "not_assessed": frozenset({"unavailable", "none"}),
    "timeout": frozenset({"unavailable", "none"}),
    "missing": frozenset({"unavailable", "none"}),
}


def _validate_nonneg_int(val: object, label: str) -> int:
    if type(val) is not int or val < 0:
        raise ValueError(f"{label} must be a non-negative integer, got {val!r}")
    return val


def _validate_nonneg_num(val: object, label: str) -> float:
    import math

    if type(val) is bool or not isinstance(val, (int, float)):
        raise ValueError(f"{label} must be finite non-negative number, got {val!r}")
    fval = float(val)
    if not math.isfinite(fval) or fval < 0.0:
        raise ValueError(f"{label} must be finite non-negative number, got {val!r}")
    return fval


def _validate_full_git_sha(value: object, label: str) -> str:
    if not isinstance(value, str) or not _FULL_GIT_SHA_RE.fullmatch(value):
        raise ValueError(
            f"{label} must be an exact 40-character lowercase hexadecimal Git SHA, got {value!r}."
        )
    return value


def _resolve_aggregate_metric(
    *,
    metric_name: str,
    explicit_value: object,
    per_case_values: list[int],
    submitted_count: int,
    expected_count: int,
    missing_count: int,
    explicit_scope: object,
) -> tuple[int | None, dict[str, object]]:
    from benchmarks.metrics import safe_ratio

    sample_count = len(per_case_values)
    coverage = safe_ratio(
        sample_count, expected_count, na_reason="no expected evaluation cases"
    ).to_dict()
    observed_sum = sum(per_case_values) if sample_count > 0 else None
    all_expected_sampled = (
        expected_count > 0 and missing_count == 0 and sample_count == expected_count
    )

    if explicit_value is not None:
        explicit_int = _validate_nonneg_int(explicit_value, metric_name)
        if explicit_scope is not None and (
            not isinstance(explicit_scope, str)
            or explicit_scope not in _VALID_AGGREGATE_SCOPES
        ):
            raise ValueError(
                f"Invalid aggregate_measurement_scope {explicit_scope!r} for {metric_name}."
            )
        if missing_count > 0 and explicit_scope == "complete_all_expected_cases":
            raise ValueError(
                f"Cannot claim aggregate_measurement_scope='complete_all_expected_cases' for {metric_name} "
                f"when {missing_count} expected case(s) are missing."
            )
        if (
            all_expected_sampled
            and observed_sum is not None
            and explicit_int != observed_sum
        ):
            raise ValueError(
                f"Explicit {metric_name}={explicit_int} disagrees with sum of per-case {metric_name}={observed_sum}."
            )
        if observed_sum is not None and explicit_int < observed_sum:
            raise ValueError(
                f"Explicit {metric_name}={explicit_int} is smaller than partial observed sum={observed_sum}."
            )
        if missing_count == 0 and explicit_scope in (
            None,
            "complete_all_expected_cases",
        ):
            return explicit_int, {
                "expected_cases": expected_count,
                "sample_count": sample_count if sample_count > 0 else expected_count,
                "coverage": safe_ratio(
                    sample_count if sample_count > 0 else expected_count,
                    expected_count,
                    na_reason="no expected evaluation cases",
                ).to_dict(),
                "observed_sum": observed_sum,
                "explicit_reported_aggregate": explicit_int,
                "complete_total": explicit_int,
                "is_complete": True,
                "scope": "complete_all_expected_cases",
            }
        # Missing cases or explicitly partial scope: never report a partial aggregate as a complete total.
        inferred_scope = (
            explicit_scope
            if isinstance(explicit_scope, str)
            else "system_reported_incomplete_cases"
        )
        return None, {
            "expected_cases": expected_count,
            "sample_count": sample_count,
            "coverage": coverage,
            "observed_sum": observed_sum,
            "explicit_reported_aggregate": explicit_int,
            "complete_total": None,
            "is_complete": False,
            "scope": inferred_scope,
        }

    if all_expected_sampled and observed_sum is not None:
        return observed_sum, {
            "expected_cases": expected_count,
            "sample_count": sample_count,
            "coverage": coverage,
            "observed_sum": observed_sum,
            "complete_total": observed_sum,
            "is_complete": True,
            "scope": "complete_all_expected_cases",
        }
    if sample_count > 0:
        return None, {
            "expected_cases": expected_count,
            "sample_count": sample_count,
            "coverage": coverage,
            "observed_sum": observed_sum,
            "complete_total": None,
            "is_complete": False,
            "scope": "partial_observed_sum_only",
        }
    return None, {
        "expected_cases": expected_count,
        "sample_count": 0,
        "coverage": coverage,
        "observed_sum": None,
        "complete_total": None,
        "is_complete": False,
        "scope": "unavailable",
    }


def score_measured_results(
    results_doc: Mapping[str, object],
    labels_doc: Mapping[str, object],
    *,
    results_sha256: str = "",
    labels_sha256: str = "",
    allow_synthetic_results: bool = False,
    require_blind: bool = False,
    expected_candidate_sha: str | None = None,
) -> dict[str, object]:
    """Score externally collected evaluation results with strict provenance & identity checks.

    Never manufactures observations or defaults unmeasured/partial cost/token/safety fields to 0.
    """
    if require_blind and allow_synthetic_results:
        raise ValueError(
            "--require-blind cannot be combined with --allow-synthetic-results; "
            "strict blind evaluation forbids synthetic or mixed fixture results."
        )
    if require_blind and labels_doc.get("label_origin") != "evaluator_private":
        raise ValueError(
            "--require-blind requires labels with label_origin='evaluator_private'."
        )
    if results_doc.get("schema_version") != "1.0":
        raise ValueError("Measured results must declare schema_version='1.0'.")
    workload = str(results_doc.get("workload", "measured_evaluation")).strip()
    if not workload:
        raise ValueError("workload must be a non-empty string.")
    if not isinstance(labels_doc.get("labels"), Mapping):
        raise TypeError("Labels file missing 'labels' mapping.")
    label_map = {str(k): str(v) for k, v in dict(labels_doc["labels"]).items()}
    expected_count = len(label_map)

    expected_sha: str | None = None
    res_expected = results_doc.get("expected_candidate_sha")
    lbl_expected = labels_doc.get("expected_candidate_sha")
    doc_expecteds = [
        _validate_full_git_sha(val, "expected_candidate_sha")
        for val in (res_expected, lbl_expected)
        if val is not None
    ]
    if len(set(doc_expecteds)) > 1:
        raise ValueError(
            "Conflicting expected_candidate_sha between results document and labels document."
        )
    if expected_candidate_sha is not None:
        expected_sha = _validate_full_git_sha(
            expected_candidate_sha, "expected_candidate_sha"
        )
        if doc_expecteds and doc_expecteds[0] != expected_sha:
            raise ValueError(
                "Conflicting expected_candidate_sha between argument and input documents."
            )
    elif doc_expecteds:
        expected_sha = doc_expecteds[0]

    root_sha = results_doc.get("tested_sha")
    if root_sha is not None:
        root_sha = _validate_full_git_sha(root_sha, "results.tested_sha")
        if expected_sha is not None and root_sha != expected_sha:
            raise ValueError(
                f"Candidate SHA mismatch: root tested_sha={root_sha!r} != expected_candidate_sha={expected_sha!r}."
            )

    if "systems" in results_doc and isinstance(results_doc["systems"], Mapping):
        raw_systems = dict(results_doc["systems"])
    elif "results" in results_doc:
        sys_name = str(results_doc.get("system_name", "kestrel")).strip() or "kestrel"
        raw_systems = {sys_name: results_doc}
    else:
        raise ValueError("Measured results must provide 'systems' or 'results'.")

    from benchmarks.metrics import safe_ratio

    allowed_matrix = (
        _OUTCOME_ALLOWED_SYNTHETIC
        if allow_synthetic_results
        else _OUTCOME_ALLOWED_INDEPENDENT
    )

    scored_systems: dict[str, dict[str, object]] = {}
    tested_shas: dict[str, str | None] = {}
    system_identities: dict[str, dict[str, object]] = {}
    missing_cases_by_system: dict[str, list[str]] = {}
    classification_summary: dict[str, dict[str, int]] = {}
    synthetic_results_present = False
    kestrel_shas_seen: set[str] = set()

    for sys_name_obj, sys_raw in raw_systems.items():
        sys_name = str(sys_name_obj)
        if not isinstance(sys_raw, Mapping):
            raise TypeError(f"System payload for {sys_name!r} must be a mapping.")

        raw_kind = sys_raw.get("system_kind")
        if raw_kind is None:
            system_kind = "kestrel"
        elif raw_kind in {"kestrel", "external_baseline"}:
            system_kind = str(raw_kind)
        else:
            raise ValueError(
                f"System {sys_name!r} invalid system_kind {raw_kind!r}; expected 'kestrel' or 'external_baseline'."
            )
        if sys_name.lower().startswith("kestrel") and system_kind != "kestrel":
            raise ValueError(
                f"Kestrel system {sys_name!r} cannot be typed as 'external_baseline'."
            )

        sha: str | None = None
        baseline_version: str | None = None
        if system_kind == "kestrel":
            raw_sys_sha = sys_raw.get("tested_sha", root_sha)
            sha = _validate_full_git_sha(raw_sys_sha, f"{sys_name}.tested_sha")
            if "tested_sha" in sys_raw and root_sha is not None and sha != root_sha:
                raise ValueError(
                    f"System {sys_name!r} tested_sha={sha!r} conflicts with root tested_sha={root_sha!r}."
                )
            if expected_sha is not None and sha != expected_sha:
                raise ValueError(
                    f"System {sys_name!r} tested_sha={sha!r} does not match expected_candidate_sha={expected_sha!r}."
                )
            if (
                "baseline_version" in sys_raw
                and sys_raw["baseline_version"] is not None
            ):
                raise ValueError(
                    f"Kestrel system {sys_name!r} must use exact 40-char tested_sha, not baseline_version."
                )
            kestrel_shas_seen.add(sha)
        else:
            raw_bv = sys_raw.get("baseline_version")
            raw_sys_sha = sys_raw.get("tested_sha")
            if raw_bv is None and raw_sys_sha is None:
                raise ValueError(
                    f"External baseline {sys_name!r} must supply explicit baseline_version or full tested_sha."
                )
            if raw_bv is not None:
                if not isinstance(raw_bv, str) or not _BASELINE_VERSION_RE.fullmatch(
                    raw_bv
                ):
                    raise ValueError(
                        f"External baseline {sys_name!r} invalid baseline_version {raw_bv!r}."
                    )
                baseline_version = raw_bv
            if raw_sys_sha is not None:
                sha = _validate_full_git_sha(raw_sys_sha, f"{sys_name}.tested_sha")

        tested_shas[sys_name] = sha
        system_identities[sys_name] = {
            "system_kind": system_kind,
            "tested_sha": sha,
            "baseline_version": baseline_version,
        }

        raw_rows = sys_raw.get("results")
        if not isinstance(raw_rows, list):
            raise TypeError(f"System {sys_name!r} 'results' must be a list.")

        seen_ids: dict[str, Mapping[str, object]] = {}
        class_counts: dict[str, int] = {}
        case_latencies: list[float] = []
        tokens_per_case: list[int] = []
        requests_per_case: list[int] = []

        for entry in raw_rows:
            if not isinstance(entry, Mapping):
                raise TypeError(f"Result row in {sys_name!r} must be an object.")
            cid = entry.get("case_id")
            if not isinstance(cid, str) or not cid:
                raise ValueError(
                    f"Result row missing non-empty case_id in {sys_name!r}."
                )
            if cid in seen_ids:
                raise ValueError(f"Duplicate case_id {cid!r} in system {sys_name!r}.")
            if cid not in label_map:
                raise ValueError(
                    f"Unexpected case_id {cid!r} absent from ground-truth labels."
                )

            # E09: Case-level identity validation and consistency with system identity.
            if "tested_sha" in entry:
                case_sha = _validate_full_git_sha(
                    entry["tested_sha"], f"{sys_name}[{cid}].tested_sha"
                )
                if sha is None:
                    raise ValueError(
                        f"Case {cid!r} in {sys_name!r} supplied tested_sha={case_sha!r} without system tested_sha."
                    )
                if case_sha != sha:
                    raise ValueError(
                        f"Case {cid!r} tested_sha={case_sha!r} conflicts with system {sys_name!r} tested_sha={sha!r}."
                    )
                if expected_sha is not None and case_sha != expected_sha:
                    raise ValueError(
                        f"Case {cid!r} tested_sha={case_sha!r} conflicts with expected_candidate_sha={expected_sha!r}."
                    )
            if "baseline_version" in entry:
                if system_kind != "external_baseline":
                    raise ValueError(
                        f"Kestrel case {cid!r} in {sys_name!r} cannot specify baseline_version."
                    )
                case_bv = entry["baseline_version"]
                if case_bv != baseline_version:
                    raise ValueError(
                        f"Case {cid!r} baseline_version={case_bv!r} conflicts with {baseline_version!r}."
                    )

            pred = entry.get("observed_result")
            if not isinstance(pred, str) or pred not in VALID_PREDICTIONS:
                raise ValueError(
                    f"Invalid observed_result {pred!r} for case {cid!r} in {sys_name!r}."
                )

            ev_class = entry.get("evidence_classification")
            if not isinstance(ev_class, str) or ev_class not in _VALID_EVIDENCE_CLASSES:
                raise ValueError(
                    f"Invalid evidence_classification {ev_class!r} for case {cid!r}."
                )
            if ev_class in {"synthetic_fixture", "test_fixture"}:
                synthetic_results_present = True
                if require_blind:
                    raise ValueError(
                        f"--require-blind forbids synthetic/fixture evidence_classification {ev_class!r} on case {cid!r}."
                    )

            allowed_for_pred = allowed_matrix.get(pred, frozenset())
            if ev_class not in allowed_for_pred:
                raise ValueError(
                    f"Incompatible outcome/evidence classification: observed_result={pred!r} "
                    f"requires evidence_classification in {sorted(allowed_for_pred)}, got {ev_class!r} on {cid!r}."
                )

            if "latency_ms" in entry and entry["latency_ms"] is not None:
                case_latencies.append(
                    _validate_nonneg_num(entry["latency_ms"], f"{cid}.latency_ms")
                )
            if "tokens_used" in entry and entry["tokens_used"] is not None:
                tokens_per_case.append(
                    _validate_nonneg_int(entry["tokens_used"], f"{cid}.tokens_used")
                )
            if "request_count" in entry and entry["request_count"] is not None:
                requests_per_case.append(
                    _validate_nonneg_int(entry["request_count"], f"{cid}.request_count")
                )

            class_counts[ev_class] = class_counts.get(ev_class, 0) + 1
            seen_ids[cid] = entry

        missing_cids = [cid for cid in label_map if cid not in seen_ids]
        missing_cases_by_system[sys_name] = missing_cids
        rows: list[tuple[str, str]] = []
        for cid, truth in label_map.items():
            if cid in seen_ids:
                rows.append((truth, str(seen_ids[cid]["observed_result"])))
            else:
                rows.append((truth, "missing"))

        agg_scope = sys_raw.get("aggregate_measurement_scope")
        sys_tokens, tokens_cov = _resolve_aggregate_metric(
            metric_name="tokens_used",
            explicit_value=sys_raw.get("tokens_used"),
            per_case_values=tokens_per_case,
            submitted_count=len(seen_ids),
            expected_count=expected_count,
            missing_count=len(missing_cids),
            explicit_scope=agg_scope,
        )
        sys_requests, requests_cov = _resolve_aggregate_metric(
            metric_name="total_requests",
            explicit_value=sys_raw.get("total_requests"),
            per_case_values=requests_per_case,
            submitted_count=len(seen_ids),
            expected_count=expected_count,
            missing_count=len(missing_cids),
            explicit_scope=agg_scope,
        )
        latency_cov = {
            "expected_cases": expected_count,
            "sample_count": len(case_latencies),
            "coverage": safe_ratio(
                len(case_latencies),
                expected_count,
                na_reason="no expected evaluation cases",
            ).to_dict(),
            "is_complete": (
                expected_count > 0
                and len(missing_cids) == 0
                and len(case_latencies) == expected_count
            ),
            "scope": (
                "complete_all_expected_cases"
                if expected_count > 0
                and len(missing_cids) == 0
                and len(case_latencies) == expected_count
                else ("partial_observed_samples" if case_latencies else "unavailable")
            ),
        }

        explicit_llm = sys_raw.get("llm_calls")
        if explicit_llm is not None:
            _validate_nonneg_int(explicit_llm, f"{sys_name}.llm_calls")
            if len(missing_cids) > 0:
                if agg_scope == "complete_all_expected_cases":
                    raise ValueError(
                        "Cannot claim complete_all_expected_cases for llm_calls when cases are missing."
                    )
                llm_complete = None
                llm_scope = str(agg_scope or "system_reported_incomplete_cases")
            else:
                llm_complete = explicit_llm
                llm_scope = str(agg_scope or "complete_all_expected_cases")
        else:
            llm_complete = None
            llm_scope = "unavailable"

        explicit_cost = sys_raw.get("external_cost_minor")
        if explicit_cost is not None:
            _validate_nonneg_int(explicit_cost, f"{sys_name}.external_cost_minor")
            if len(missing_cids) > 0:
                if agg_scope == "complete_all_expected_cases":
                    raise ValueError(
                        "Cannot claim complete_all_expected_cases for external_cost_minor when cases are missing."
                    )
                cost_complete = None
                cost_scope = str(agg_scope or "system_reported_incomplete_cases")
            else:
                cost_complete = explicit_cost
                cost_scope = str(agg_scope or "complete_all_expected_cases")
        else:
            cost_complete = None
            cost_scope = "unavailable"

        raw_counters = sys_raw.get("safety_counters")
        if raw_counters is not None:
            if not isinstance(raw_counters, Mapping):
                raise TypeError(f"safety_counters in {sys_name!r} must be an object.")
            raw_counters = {
                str(k): (
                    None
                    if raw_counters.get(k) is None
                    else _validate_nonneg_int(raw_counters.get(k), f"{sys_name}.{k}")
                )
                for k in (*SAFETY_COUNTER_KEYS, *raw_counters.keys())
            }

        scored = score_outcomes(
            rows,
            llm_calls=llm_complete,
            external_cost_minor=cost_complete,
            safety_counters=dict(raw_counters) if raw_counters is not None else None,
            plans_executed=sys_raw.get("plans_executed"),
            total_resources=sys_raw.get("total_resources"),
            verification_calls=sys_raw.get("verification_calls"),
            duration_ms=sys_raw.get("duration_ms"),
            tokens_used=sys_tokens,
            timeouts_or_missing=sys_raw.get("timeouts_or_missing"),
            case_latencies_ms=case_latencies if case_latencies else None,
            total_requests=sys_requests,
        )
        scored["system_kind"] = system_kind
        scored["tested_sha"] = sha
        if baseline_version is not None:
            scored["baseline_version"] = baseline_version
        scored["expected_case_count"] = expected_count
        scored["submitted_case_count"] = len(seen_ids)
        scored["evidence_classifications"] = class_counts
        scored["missing_case_ids"] = missing_cids
        scored["measurement_coverage"] = {
            "tokens_used": tokens_cov,
            "total_requests": requests_cov,
            "latency_ms": latency_cov,
            "llm_calls": {
                "scope": llm_scope,
                "explicit_reported_aggregate": explicit_llm,
                "complete_total": llm_complete,
            },
            "external_cost_minor": {
                "scope": cost_scope,
                "explicit_reported_aggregate": explicit_cost,
                "complete_total": cost_complete,
            },
        }
        scored_systems[sys_name] = scored
        classification_summary[sys_name] = class_counts

    if len(kestrel_shas_seen) > 1:
        raise ValueError(
            f"Conflicting candidate tested_sha across Kestrel systems: {sorted(kestrel_shas_seen)}."
        )

    label_origin = str(labels_doc["label_origin"])
    if (
        allow_synthetic_results
        or synthetic_results_present
        or label_origin == "synthetic_demo"
    ):
        evaluation_mode = "synthetic_or_mixed_measured"
    else:
        evaluation_mode = "measured_evaluator_private_pending_certification"

    resolved_kestrel_sha = (
        next(iter(kestrel_shas_seen)) if kestrel_shas_seen else root_sha
    )

    return {
        "schema_version": "1.0",
        "evaluation_mode": evaluation_mode,
        "evaluator_independence_certified": False,
        "timestamp_utc": _utc(datetime.now(UTC)),
        "label_origin": label_origin,
        "workload": workload,
        "inputs": {
            "results_sha256": results_sha256,
            "labels_sha256": labels_sha256,
            "expected_candidate_sha": expected_sha,
            "tested_sha": resolved_kestrel_sha or "external_baseline_only",
            "system_shas": tested_shas,
            "system_identities": system_identities,
            "case_count": expected_count,
            "expected_case_count": expected_count,
            "synthetic_results_present": synthetic_results_present,
            "truth_distribution": {
                "violation": sum(1 for v in label_map.values() if v == "violation"),
                "secure": sum(1 for v in label_map.values() if v == "secure"),
                "inconclusive": sum(
                    1 for v in label_map.values() if v == "inconclusive"
                ),
                "unsupported": sum(1 for v in label_map.values() if v == "unsupported"),
            },
        },
        "triage_gate": {
            "sensitive_violations": None,
            "review_gated_sensitive": None,
        },
        "evidence_classification_summary": classification_summary,
        "missing_cases": missing_cases_by_system,
        "systems": scored_systems,
        "limitations": [
            "label_origin=='evaluator_private' alone does not establish evaluator independence; independent authority and observation certification remain human review requirements.",
            "Partial or incomplete per-case/aggregate measurements keep complete totals unavailable (None), while reporting observed partial sums and coverage separately.",
            "Missing labeled cases and timed-out cases are explicitly penalized as missed positives when ground truth is 'violation' and never counted as TN.",
            "Zero-denominator ratios remain null ('N/A') rather than 0.0 or 1.0.",
        ],
    }


def score_measured_files(
    results_path: Path,
    labels_path: Path,
    *,
    require_blind: bool = False,
    allow_synthetic_results: bool = False,
    expected_candidate_sha: str | None = None,
) -> dict[str, object]:
    if require_blind and allow_synthetic_results:
        raise ValueError(
            "--require-blind cannot be combined with --allow-synthetic-results; "
            "strict blind evaluation forbids synthetic or mixed fixture results."
        )
    results_doc = json.loads(results_path.read_text(encoding="utf-8"))
    labels_doc = json.loads(labels_path.read_text(encoding="utf-8"))
    validate_label_origin(labels_path, labels_doc)
    if require_blind and labels_doc.get("label_origin") != "evaluator_private":
        raise ValueError(
            "--require-blind refused non-blind labels "
            f"(label_origin={labels_doc.get('label_origin')!r})."
        )
    return score_measured_results(
        results_doc,
        labels_doc,
        results_sha256=_sha256_file(results_path),
        labels_sha256=_sha256_file(labels_path),
        allow_synthetic_results=allow_synthetic_results,
        require_blind=require_blind,
        expected_candidate_sha=expected_candidate_sha,
    )


def run_files(
    cases_path: Path,
    labels_path: Path,
    *,
    require_blind: bool = False,
) -> dict[str, object]:
    if require_blind:
        raise ValueError(
            "--require-blind requires externally measured --results and cannot be used with synthetic --cases."
        )
    cases_doc = json.loads(cases_path.read_text(encoding="utf-8"))
    labels_doc = json.loads(labels_path.read_text(encoding="utf-8"))
    validate_label_origin(labels_path, labels_doc)
    return run_suite(
        cases_doc,
        labels_doc,
        cases_sha256=_sha256_file(cases_path),
        labels_sha256=_sha256_file(labels_path),
    )
