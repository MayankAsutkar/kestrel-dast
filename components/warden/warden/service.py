"""Warden orchestration: authorize / execute / observe / approvals / halt / audit / evidence.

Every dispatch path is: policy re-evaluation -> approval consumption + limits + halt (one atomic
reservation) -> audit intent -> gateway -> audit result -> minimal evidence. Any failure on the way
denies or fails closed; nothing here falls back to a fixture."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import uuid
from dataclasses import dataclass
from typing import Any

import httpx

from . import approvals as appr
from .audit import FORWARD_ATTEMPT, FORWARD_RESULT, Anchor, Audit, AuditUnavailable
from .auth import (
    DISPATCH_ROLES,
    EVIDENCE_ROLES,
    HALT_ROLES,
    OBSERVE_ROLES,
    RUN_READ_ROLES,
    Authenticator,
    AuthError,
    Principal,
    require,
)
from .capabilities import FIELD_NAME_RE, Capability, Limits, matches_prohibited
from .contracts import (
    AuthorizeRequest,
    ObserveRequest,
    canonical_json,
    iso,
    sha256_hex,
    utcnow,
)
from .evidence import (
    EvidenceStore,
    judge,
    measure,
    synthetic_amounts,
    synthetic_booking_views,
    synthetic_identifiers,
    synthetic_navigation_links,
    synthetic_path_field,
    synthetic_script_routes,
)
from .gateway import Gateway, GatewayError, GatewayResult, tls_context
from .halt import GLOBAL, HaltRegistry
from .limits import Dispatcher
from .policy import Policy, PolicyError, PolicyStore, evaluate_plan
from .storage import Storage

log = logging.getLogger("warden")

# Reviewed observations that follow links found on the lab entry page and in its script.
LINK_FOLLOWING = ("cap.observe_dynamic", "cap.observe_secondary", "cap.observe_release")

STATUS_HTTP = {
    "completed": 200,
    "denied": 403,
    "awaiting_approval": 409,
    "halted": 409,
    "expired": 409,
    "budget_exhausted": 429,
    "invalid_schema": 400,
    "unsupported": 422,
    "dependency_unavailable": 503,
    "failed": 502,
}


def observation_item(
    req: ObserveRequest, route, cap: Capability, record: dict, measurement: dict, evidence_ref: str
) -> dict:
    """Exact V1 observe item; it does not attest a reviewed run revision."""
    return {
        "observation_id": f"obs-{uuid.uuid4().hex}",
        "target_ref": req.target_ref,
        "run_id": req.run_id,
        "identity_ref": req.identity_ref,
        "endpoint_ref": route.endpoint_ref,
        "method": cap.method,
        "route_template": route.route_template,
        "field_names": measurement.get("allowlisted_fields_present", []),
        "source": "traffic",
        "observed_at": record.get("observed_at", iso(utcnow())),
        "evidence_ref": evidence_ref,
        "confidence": None,
    }


@dataclass
class Settings:
    mode: str
    port: int
    state_dir: str
    anchor_dir: str | None
    anchor_key: str | None
    policy_file: str
    principals_file: str | None
    observer_url: str | None
    observer_token: str | None
    revision: str
    #: Decision W-D03: relayed reviewer credentials are off unless explicitly enabled.
    allow_reviewer_relay: bool = False

    @classmethod
    def from_env(cls) -> Settings:
        e = os.environ
        mode = e.get("KESTREL_MODE", "standalone")
        if mode not in ("standalone", "integrated"):
            raise SystemExit("KESTREL_MODE must be standalone or integrated")
        if e.get("KESTREL_CONTRACT_VERSION", "1.0") != "1.0":
            raise SystemExit("unsupported KESTREL_CONTRACT_VERSION")
        return cls(
            mode=mode,
            port=int(e.get("KESTREL_PORT", "8104")),
            state_dir=e.get("KESTREL_STATE_DIR", "./state"),
            anchor_dir=e.get("KESTREL_WARDEN_ANCHOR_DIR"),
            anchor_key=e.get("KESTREL_WARDEN_ANCHOR_KEY"),
            policy_file=e.get("KESTREL_WARDEN_POLICY_FILE", "./policies/lab-policy.json"),
            principals_file=e.get("KESTREL_WARDEN_PRINCIPALS_FILE"),
            observer_url=e.get("KESTREL_WARDEN_OBSERVER_URL") or None,
            observer_token=e.get("KESTREL_WARDEN_OBSERVER_TOKEN") or None,
            revision=e.get("KESTREL_REVISION", "unknown"),
            allow_reviewer_relay=e.get("KESTREL_WARDEN_ALLOW_REVIEWER_RELAY", "false") == "true",
        )


@dataclass
class Outcome:
    status: str
    reason_code: str
    evidence_refs: list[str]
    audit_refs: list[str]
    cacheable: bool = False

    @property
    def http(self) -> int:
        return STATUS_HTTP[self.status]

    def data(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason_code": self.reason_code,
            "evidence_refs": self.evidence_refs,
            "audit_refs": self.audit_refs,
        }


def destination_ref(cap: Capability | None) -> str:
    if cap is None:
        return "unresolved"
    return f"{cap.origin_ref}|{cap.method} {cap.route_template}"[:200]


class WardenService:
    def __init__(self, settings: Settings):
        self.s = settings
        self.store = Storage(settings.state_dir)
        self.anchor = Anchor(settings.anchor_dir, settings.anchor_key)
        self.audit = Audit(self.store, self.anchor)
        self.halts = HaltRegistry(self.store)
        self.dispatcher = Dispatcher(self.store)
        self.approvals = appr.Approvals(self.store)
        self.evidence = EvidenceStore(self.store)
        self.policies = PolicyStore(settings.policy_file, settings.mode)
        self.auth = Authenticator(
            settings.principals_file, allow_legacy=settings.mode != "integrated"
        )
        self.gateway = Gateway()
        self._pinned: tuple[str, int, str] | None = None
        self._tasks: dict[str, set[asyncio.Task]] = {}
        self.startup_notes: list[str] = []
        self._startup()

    # ------------------------------------------------------------- lifecycle
    def _startup(self) -> None:
        n = self.dispatcher.recover()
        if n:
            self.startup_notes.append(f"{n} in-flight dispatch(es) marked interrupted")
        with self.store.tx() as c:  # a pending idempotent execute has an unknown outcome
            c.execute(
                "UPDATE idempotency SET state='done', status_code=502, response_json=? "
                "WHERE state='pending'",
                (  # a full error ENVELOPE (request_id is rewritten on replay)
                    '{"schema_version":"1.0","request_id":"","error":{"code":"FAILED",'
                    '"message":"interrupted_outcome_unknown; audit_refs=","retryable":false}}',
                ),
            )
        try:
            self.audit.heal_anchor_tail()
        except Exception:  # noqa: BLE001
            log.error("anchor heal failed")
        integrity, _, detail = self.audit.verify_integrity()
        if integrity == "invalid" and not self.store.get_meta("fail_closed"):
            self.store.set_meta("fail_closed", "audit_integrity_invalid")
            log.error("audit integrity invalid at startup: %s", detail)

    def close(self) -> None:
        self.store.close()

    def _readiness(self) -> tuple[bool, dict[str, Any]]:
        fc = self.store.get_meta("fail_closed")
        try:
            self._policy()
            policy_ok = True
        except PolicyError:
            policy_ok = False
        integrity, _, _ = self.audit.verify_integrity()
        ready = policy_ok and self.auth.ready and self.anchor.configured and fc is None
        ready = ready and integrity in ("valid",)
        checks = {
            "policy": policy_ok,
            "auth": self.auth.ready,
            "audit_anchor": self.anchor.configured,
            "audit_integrity": integrity,
            "fail_closed": fc is not None,
        }
        return ready, checks

    def _supported(self, ready: bool) -> tuple[list[str], list[str]]:
        """Executable read-only capability refs and evidence schema ids; empty unless ready."""
        if not ready:
            return [], []
        try:
            p = self._policy()
        except PolicyError:
            return [], []
        refs = sorted(c for c, v in p.capabilities.items() if v.effect_class == "read_only")
        return refs, sorted(p.bundle.evidence_schemas)

    def health(self) -> dict[str, Any]:
        """Contract v1.0 shape exactly (mode, revision, contract_version, readiness, supported
        capabilities): peers parse it strictly. Diagnostics live behind `health_details`."""
        return self._peer_doc()[0]

    def _peer_doc(self) -> tuple[dict[str, Any], list[str]]:
        ready, _ = self._readiness()
        refs, schemas = self._supported(ready)
        doc = {
            "mode": self.s.mode,
            "revision": self.s.revision,
            "contract_version": "1.0",
            "readiness": ready,
            "supported_capabilities": refs,
        }
        return doc, schemas

    def capabilities_doc(self) -> dict[str, Any]:
        doc, schemas = self._peer_doc()
        return {**doc, "evidence_schema_ids": schemas}

    def health_details(self) -> dict[str, Any]:
        ready, checks = self._readiness()
        return {
            "service": "warden",
            "mode": self.s.mode,
            "revision": self.s.revision,
            "contract_version": "1.0",
            "readiness": ready,
            "checks": checks,
            "supported_endpoints": [
                "authorize",
                "execute",
                "observe",
                "evidence",
                "approvals",
                "halt",
                "audit",
                "audit_verification",
                "receipts",
            ],
            "unsupported": ["mutating_dispatch", "browser_traffic", "https_not_exercised_in_tests"],
        }

    # ---------------------------------------------------------- helpers
    def _policy(self) -> Policy:
        """Current policy, pinned to an immutable revision history (decision W-D02): a revision
        number, once seen, can never carry different content, and a lower revision than one
        already seen (rollback) is refused. Both fail closed as PolicyError."""
        pol = self.policies.current(utcnow())
        key = (pol.bundle.policy_ref, pol.bundle.revision, pol.digest)
        if key != self._pinned:
            self._pin_policy(*key)
            self._pinned = key
        return pol

    def _pin_policy(self, policy_ref: str, revision: int, digest: str) -> None:
        with self.store.tx() as c:
            same = c.execute(
                "SELECT digest FROM policy_revisions WHERE policy_ref=? AND revision=?",
                (policy_ref, revision),
            ).fetchone()
            if same is not None:
                if same["digest"] != digest:
                    raise PolicyError("policy revision content changed (revisions are immutable)")
                return
            top = c.execute(
                "SELECT MAX(revision) m FROM policy_revisions WHERE policy_ref=?", (policy_ref,)
            ).fetchone()["m"]
            if top is not None and revision < top:
                raise PolicyError("policy rollback to an older revision refused")
            c.execute(
                "INSERT INTO policy_revisions(policy_ref,revision,digest,first_seen_at) "
                "VALUES(?,?,?,?)",
                (policy_ref, revision, digest, iso(utcnow())),
            )

    def _fail_closed(self) -> str | None:
        return self.store.get_meta("fail_closed")

    def _bind_run(self, principal: Principal, run_id: str, target_ref: str) -> str | None:
        """Returns a denial reason, or None when the run is bound to this target for the caller."""
        if not principal.may_access_target(target_ref):
            return "principal_not_authorized_for_target"
        with self.store.tx() as c:
            row = c.execute("SELECT target_ref FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if row is None:
                c.execute(
                    "INSERT INTO runs(run_id,target_ref,principal,created_at) VALUES(?,?,?,?)",
                    (run_id, target_ref, principal.principal_id, iso(utcnow())),
                )
            elif row["target_ref"] != target_ref:
                return "run_bound_to_other_target"
        return None

    def _audit(
        self,
        run_id: str,
        plan_id: str | None,
        cap: Capability | None,
        decision: str,
        reason: str,
        status: int | None = None,
    ) -> str | None:
        try:
            return self.audit.append(
                run_id, plan_id, destination_ref(cap), decision, reason, status
            )["audit_ref"]
        except AuditUnavailable:
            log.error("audit unavailable while recording %s", decision)
            return None

    def _resolve_secret(self, policy: Policy, identity_ref: str) -> tuple[str, str, str, list[str]]:
        ident = policy.identities[identity_ref]
        secret = os.environ.get(ident.secret_env)
        if not secret:
            raise GatewayError("identity_secret_unavailable", "error")
        value = f"{ident.scheme} {secret}" if ident.scheme else secret
        return ident.header, value, secret, [secret, value]

    # --------------------------------------------------------- authorize
    def authorize(self, principal: Principal, req: AuthorizeRequest) -> dict[str, Any]:
        require(principal, *DISPATCH_ROLES)
        plan = req.test_plan
        if not principal.may_access_target(plan.target_ref):
            raise AuthError(403, "FORBIDDEN_TARGET")
        decision_id = f"dec-{uuid.uuid4().hex}"

        def out(status: str, reason: str, digest: str, cap: Capability | None) -> dict[str, Any]:
            audit_ref = self._audit(req.run_id, plan.plan_id, cap, status, reason)
            return {
                "decision_id": decision_id,
                "plan_id": plan.plan_id,
                "plan_digest": digest,
                "allowed": status == "allowed",
                "status": status if audit_ref else "denied",
                "reason_code": reason if audit_ref else "audit_unavailable",
                "audit_ref": audit_ref or "unavailable",
                "evaluated_at": iso(utcnow()),
            }

        zero = "0" * 64
        if self._fail_closed():
            return out("denied", "fail_closed", zero, None)
        try:
            policy = self._policy()
        except PolicyError:
            return out("denied", "policy_unavailable", zero, None)
        bound = self._bind_run(principal, req.run_id, plan.target_ref)
        if bound:
            return out("denied", bound, zero, None)
        if self.halts.is_halted(req.run_id):
            return out("halted", "run_halted", zero, None)
        ev = evaluate_plan(policy, req.run_id, req.identity_ref, plan, utcnow())
        cap = ev.capability or policy.capabilities.get(plan.capability_ref)
        if ev.status != "allowed":
            return out(ev.status, ev.reason_code, ev.digest or zero, cap)
        if ev.digest is None:
            return out("denied", "incomplete_policy_decision", zero, cap)
        if ev.requires_approval:
            row = self.approvals.request(
                req.run_id,
                plan.plan_id,
                ev.digest,
                plan.target_ref,
                policy.bundle.policy_ref,
                principal.principal_id,
                policy.bundle.approval.ttl_seconds,
                plan.expires_at,
            )
            st = appr.to_status(row)
            mapping = {
                "pending": ("awaiting_approval", "approval_pending"),
                "approve": ("allowed", "approved"),
                "deny": ("denied", "approval_denied"),
                "consumed": ("denied", "approval_consumed"),
                "expired": ("expired", "approval_expired"),
            }
            status, reason = mapping[st]
            return out(status, reason, ev.digest, cap)
        return out("allowed", "policy_allows", ev.digest, cap)

    # ----------------------------------------------------------- execute
    async def execute(self, principal: Principal, req: AuthorizeRequest) -> Outcome:
        require(principal, *DISPATCH_ROLES)
        plan = req.test_plan
        if not principal.may_access_target(plan.target_ref):
            raise AuthError(403, "FORBIDDEN_TARGET")

        def refuse(status: str, reason: str, cap: Capability | None = None) -> Outcome:
            ref = self._audit(req.run_id, plan.plan_id, cap, status, reason)
            return Outcome(status, reason, [], [ref] if ref else [])

        if self._fail_closed():
            return refuse("denied", "fail_closed")
        try:
            policy = self._policy()
        except PolicyError:
            return refuse("dependency_unavailable", "policy_unavailable")
        bound = self._bind_run(principal, req.run_id, plan.target_ref)
        if bound:
            return refuse("denied", bound)
        if self.halts.is_halted(req.run_id):
            return refuse("halted", "run_halted")
        ev = evaluate_plan(policy, req.run_id, req.identity_ref, plan, utcnow())
        cap = ev.capability or policy.capabilities.get(plan.capability_ref)
        if ev.status != "allowed":
            return refuse("expired" if ev.status == "expired" else "denied", ev.reason_code, cap)
        if ev.digest is None or cap is None:
            return refuse("denied", "incomplete_policy_decision", cap)
        approval_id: str | None = None
        if ev.requires_approval:
            row = self.approvals.by_digest(ev.digest)
            if row is None:
                self.approvals.request(
                    req.run_id,
                    plan.plan_id,
                    ev.digest,
                    plan.target_ref,
                    policy.bundle.policy_ref,
                    principal.principal_id,
                    policy.bundle.approval.ttl_seconds,
                    plan.expires_at,
                )
                return refuse("awaiting_approval", "approval_pending", cap)
            st = appr.to_status(row)
            if st == "pending":
                return refuse("awaiting_approval", "approval_pending", cap)
            if st == "expired":
                return refuse("expired", "approval_expired", cap)
            if st == "deny":
                return refuse("denied", "approval_denied", cap)
            if st == "consumed":
                return refuse("denied", "approval_consumed", cap)
            approval_id = row["approval_id"]
        lim = policy.limits[plan.limits_ref]
        params = dict(policy.fixtures[plan.fixture_ref].params)
        oracle = policy.oracles[plan.oracle_ref]
        template = cap.route_template
        if cap.discovered_param is not None:
            resolved = self._resolve_discovered(policy, cap, req.run_id, plan.target_ref, params)
            if resolved is None:
                return refuse("denied", "route_not_discovered", cap)
            template = resolved
        return await self._dispatch(
            principal,
            req.run_id,
            plan.plan_id,
            plan.target_ref,
            policy,
            cap,
            template,
            params,
            req.identity_ref,
            lim,
            approval_id,
            oracle_ref=plan.oracle_ref,
            oracle=oracle,
            snapshot_ref=plan.snapshot_ref,
            all_fields=False,
            op_key=ev.digest,
            fixture_ref=plan.fixture_ref,
        )

    def _resolve_discovered(
        self,
        policy: Policy,
        cap: Capability,
        run_id: str,
        target_ref: str,
        params: dict[str, str],
    ) -> str | None:
        """Turn a slot such as discovered-1 into the page Warden observed in this same run.

        Pages nobody reviewed may be opened only on the disposable synthetic lab."""
        if policy.bundle.environment != "synthetic_lab":
            return None
        slot = re.fullmatch(r"discovered-([1-9])", params.pop(cap.discovered_param or "", ""))
        views = self.evidence.discovered_views(run_id, target_ref)
        if slot is None or int(slot[1]) > len(views):
            return None
        template = cap.route_template.replace(
            "{" + str(cap.discovered_param) + "}", views[int(slot[1]) - 1]
        )
        patterns = [p.pattern for p in policy.bundle.prohibited_route_patterns]
        return None if matches_prohibited(template, patterns) else template

    async def _dispatch(
        self,
        principal: Principal,
        run_id: str,
        plan_id: str,
        target_ref: str,
        policy: Policy,
        cap: Capability,
        template: str,
        params: dict[str, str],
        identity_ref: str,
        lim: Limits,
        approval_id: str | None,
        oracle_ref: str,
        oracle: Any,
        snapshot_ref: str,
        all_fields: bool,
        op_key: str | None = None,
        fixture_ref: str | None = None,
    ) -> Outcome:
        dest = cap.model_copy(update={"route_template": template})
        res = self.dispatcher.reserve(run_id, target_ref, plan_id, lim, policy, approval_id, op_key)
        if not res.ok:
            ref = self._audit(run_id, plan_id, dest, res.status, res.reason_code)
            return Outcome(res.status, res.reason_code, [], [ref] if ref else [])
        if res.dispatch_id is None:
            ref = self._audit(run_id, plan_id, dest, "denied", "missing_reservation")
            return Outcome("denied", "missing_reservation", [], [ref] if ref else [])
        try:
            header, hvalue, _raw, secrets = self._resolve_secret(policy, identity_ref)
        except GatewayError as exc:
            self.dispatcher.finish(res.dispatch_id, "failed", "error")
            ref = self._audit(run_id, plan_id, dest, "failed", exc.reason)
            return Outcome("dependency_unavailable", exc.reason, [], [ref] if ref else [])
        attempt = self._audit(run_id, plan_id, dest, FORWARD_ATTEMPT, "dispatching")
        if attempt is None:
            self.dispatcher.finish(res.dispatch_id, "cancelled", "error")
            self.store.set_meta("fail_closed", "audit_unavailable_before_dispatch")
            return Outcome("dependency_unavailable", "audit_unavailable", [], [])
        origin = policy.origins[cap.origin_ref]
        task = asyncio.ensure_future(
            self.gateway.fetch(
                origin, cap.method, template, params, header, hvalue, run_id, plan_id, lim
            )
        )
        self._tasks.setdefault(run_id, set()).add(task)
        try:
            result: GatewayResult = await task
        except asyncio.CancelledError:
            self.dispatcher.finish(res.dispatch_id, "cancelled", "unknown")
            ref = self._audit(run_id, plan_id, dest, FORWARD_RESULT, "cancelled_outcome_unknown")
            return Outcome("halted", "cancelled_in_flight", [], [attempt] + ([ref] if ref else []))
        except GatewayError as exc:
            self.dispatcher.finish(res.dispatch_id, "failed", exc.result_class)
            ref = self._audit(run_id, plan_id, dest, FORWARD_RESULT, exc.reason)
            status = "denied" if exc.result_class == "denied" else "failed"
            return Outcome(status, exc.reason, [], [attempt] + ([ref] if ref else []))
        finally:
            self._tasks.get(run_id, set()).discard(task)
        rclass = "server_error" if result.status_code >= 500 else "ok"
        self.dispatcher.finish(res.dispatch_id, "completed", rclass)
        reason = "redirect_not_followed" if result.redirect_blocked else "response_recorded"
        result_ref = self._audit(run_id, plan_id, dest, FORWARD_RESULT, reason, result.status_code)
        if result_ref is None:
            self.store.set_meta("fail_closed", "audit_unavailable_after_dispatch")
            return Outcome("dependency_unavailable", "audit_unavailable", [], [attempt])
        m = measure(cap, result)
        if all_fields:
            fields = _sanitized_fields(result)
            m["allowlisted_fields_present"] = fields
        outcome = judge(oracle, result.status_code) if oracle is not None else "unknown"
        if result.redirect_blocked:
            outcome = "unknown"
        env = policy.bundle.environment
        if env == "synthetic_lab" and os.environ.get("WARDEN_LIVE_LAB_EVIDENCE") == "1":
            m["synthetic_identifiers"] = synthetic_identifiers(result)
            m["synthetic_amounts"] = synthetic_amounts(result)
            if cap.capability_ref in LINK_FOLLOWING and template == "/":
                m["lab_navigation_links"] = synthetic_navigation_links(result)
                m["lab_retired_links"] = synthetic_path_field(result, "retired")
                m["lab_script_assets"] = synthetic_path_field(result, "scripts")
            if cap.capability_ref in LINK_FOLLOWING and template.startswith("/assets/"):
                m["lab_script_routes"] = synthetic_script_routes(result)
                m["lab_booking_views"] = synthetic_booking_views(result)
            if cap.capability_ref in LINK_FOLLOWING:
                m["lab_deprecated"] = result.deprecated
            m["execution_binding"] = {
                "identity_ref": identity_ref,
                "fixture_ref": fixture_ref,
                "receipt_id": f"rcp-{res.dispatch_id}",
                "policy_ref": policy.bundle.policy_ref,
                "policy_revision": policy.bundle.revision,
                "capability_ref": cap.capability_ref,
            }
            if cap.discovered_param is not None:
                m["execution_binding"]["route_template"] = template
        try:
            ev_ref = self.evidence.save(
                run_id,
                plan_id,
                target_ref,
                result.app_revision or "unknown",
                oracle_ref,
                outcome,
                m,
                [
                    f"snapshot:{snapshot_ref}",
                    f"policy:{policy.bundle.policy_ref}:rev{policy.bundle.revision}",
                    f"capability:{cap.capability_ref}",
                ],
                [attempt, result_ref],
                "actual_lab" if env == "synthetic_lab" else "approved_staging",
                secrets,
            )
        except ValueError:
            return Outcome("failed", "evidence_redaction_failure", [], [attempt, result_ref])
        status = "completed"
        return Outcome(status, reason, [ev_ref], [attempt, result_ref], cacheable=True)

    # ----------------------------------------------------------- observe
    async def observe(self, principal: Principal, req: ObserveRequest) -> tuple[Outcome, list]:
        require(principal, *OBSERVE_ROLES)
        if not principal.may_access_target(req.target_ref):
            raise AuthError(403, "FORBIDDEN_TARGET")

        def refuse(status: str, reason: str, cap: Capability | None = None) -> tuple[Outcome, list]:
            ref = self._audit(req.run_id, None, cap, status, reason)
            return Outcome(status, reason, [], [ref] if ref else []), []

        if self._fail_closed():
            return refuse("denied", "fail_closed")
        try:
            policy = self._policy()
        except PolicyError:
            return refuse("dependency_unavailable", "policy_unavailable")
        bound = self._bind_run(principal, req.run_id, req.target_ref)
        if bound:
            return refuse("denied", bound)
        if self.halts.is_halted(req.run_id):
            return refuse("halted", "run_halted")
        cap = policy.capabilities.get(req.approved_observation_capability_ref)
        if cap is None or cap.effect_class != "read_only" or cap.kind != "observe":
            return refuse("denied", "unknown_capability", cap)
        if req.target_ref != policy.bundle.target_ref:
            return refuse("denied", "target_not_authorized", cap)
        if cap.risk != "low" or cap.requires_approval:
            return refuse("denied", "observe_requires_low_risk_unapproved", cap)
        ident = policy.identities.get(req.identity_ref)
        if ident is None or cap.capability_ref not in ident.capabilities:
            return refuse("denied", "identity_not_permitted", cap)
        lim = policy.limits.get(req.limits_ref)
        if lim is None:
            return refuse("denied", "unknown_limits", cap)
        observations: list[dict[str, Any]] = []
        plan_id = f"obs-{req.run_id}-{cap.capability_ref}"
        evidence_refs: list[str] = []
        audit_refs: list[str] = []
        last = Outcome("completed", "observation_recorded", [], [])
        approved_links: set[str] | None = None
        for route in cap.observation_routes:
            if (
                cap.capability_ref in LINK_FOLLOWING
                and approved_links is not None
                and route.route_template not in approved_links
            ):
                continue
            if (
                policy.bundle.environment == "synthetic_lab"
                and cap.capability_ref in LINK_FOLLOWING
                and evidence_refs
            ):
                await asyncio.sleep(1.1 / lim.rate_per_second)
            out = await self._dispatch(
                principal,
                req.run_id,
                plan_id,
                req.target_ref,
                policy,
                cap,
                route.route_template,
                {},
                req.identity_ref,
                lim,
                None,
                oracle_ref="orc-observation-none",
                oracle=None,
                snapshot_ref="none",
                all_fields=True,
            )
            audit_refs += out.audit_refs
            if out.status != "completed":
                return Outcome(out.status, out.reason_code, evidence_refs, audit_refs), observations
            evidence_refs += out.evidence_refs
            rec, meas = self.evidence.get(out.evidence_refs[0]) or ({}, {})
            if cap.capability_ref in LINK_FOLLOWING and route.route_template == "/":
                approved_links = (
                    set(meas.get("lab_navigation_links", []))
                    | set(meas.get("lab_retired_links", []))
                    | set(meas.get("lab_script_assets", []))
                )
            if cap.capability_ref in LINK_FOLLOWING and route.route_template.startswith("/assets/"):
                approved_links = (approved_links or set()) | set(meas.get("lab_script_routes", []))
            observations.append(observation_item(req, route, cap, rec, meas, out.evidence_refs[0]))
        last = Outcome(
            "completed", "observation_recorded", evidence_refs, audit_refs, cacheable=True
        )
        return last, observations

    # --------------------------------------------------- receipts (D04)
    def list_receipts(self, principal: Principal, run_id: str) -> list[dict[str, Any]]:
        require(principal, *RUN_READ_ROLES)
        self._require_run_access(principal, run_id)
        return self.dispatcher.receipts(run_id)

    def reconcile_receipt(
        self, principal: Principal, run_id: str, receipt_id: str, resolution: str, reason: str
    ) -> dict[str, Any]:
        require(principal, "operator")
        self._require_run_access(principal, run_id)
        try:
            rec = self.dispatcher.reconcile(run_id, receipt_id, resolution, principal.principal_id)
        except ValueError as exc:
            raise AuthError(409, "RECEIPT_NOT_UNCERTAIN") from exc
        if rec is None:
            raise AuthError(404, "UNKNOWN_RECEIPT")
        self._audit(run_id, rec["plan_id"], None, f"receipt_{resolution}", reason)
        return rec

    # -------------------------------------------------------------- halt
    async def halt(self, principal: Principal, run_id: str, reason_code: str) -> dict[str, Any]:
        require(principal, *HALT_ROLES)
        if run_id != GLOBAL:
            row = self.store.one("SELECT target_ref FROM runs WHERE run_id=?", (run_id,))
            if row is not None and not principal.may_access_target(row["target_ref"]):
                raise AuthError(403, "FORBIDDEN_TARGET")
            # An unseen run may still be halted: a halt only ever removes authority.
        elif not principal.has_role("operator"):
            raise AuthError(403, "FORBIDDEN_ROLE")
        info = self.halts.halt(run_id, reason_code, principal.principal_id)
        self._audit(run_id, None, None, "halted", reason_code)
        victims = (
            [t for ts in self._tasks.values() for t in ts]
            if run_id == GLOBAL
            else list(self._tasks.get(run_id, set()))
        )
        for t in victims:
            t.cancel()
        return info

    # ---------------------------------------------------------- approvals
    def list_approvals(self, principal: Principal, run_id: str) -> list[dict[str, Any]]:
        require(principal, *RUN_READ_ROLES)
        self._require_run_access(principal, run_id)
        return [appr.to_pending_view(r) for r in self.approvals.for_run(run_id)]

    def approval_target(self, approval_id: str) -> str | None:
        row = self.approvals.get(approval_id)
        return row["target_ref"] if row else None

    def decide_approval(
        self,
        principal: Principal,
        approval_id: str,
        decision: str,
        digest: str,
        reason: str,
        relay_by: Principal | None = None,
    ) -> dict[str, Any]:
        require(principal, "reviewer")
        row = self.approvals.get(approval_id)
        if row is None or not principal.may_access_target(row["target_ref"]):
            raise AuthError(404, "UNKNOWN_APPROVAL")
        try:
            policy = self._policy()
        except PolicyError as exc:
            raise AuthError(503, "POLICY_UNAVAILABLE") from exc
        if row["policy_ref"] != policy.bundle.policy_ref:
            raise AuthError(409, "POLICY_CHANGED")
        decided = self.approvals.decide(
            approval_id, decision, digest, reason, principal.principal_id
        )
        tag = "_relayed" if relay_by is not None else ""
        self._audit(row["run_id"], row["plan_id"], None, f"approval_{decision}{tag}", reason)
        return appr.to_contract(decided)

    # -------------------------------------------------- audit / evidence
    def _require_run_access(self, principal: Principal, run_id: str) -> str:
        row = self.store.one("SELECT target_ref FROM runs WHERE run_id=?", (run_id,))
        if row is None or not principal.may_access_target(row["target_ref"]):
            raise AuthError(404, "UNKNOWN_RUN")
        return row["target_ref"]

    def audit_records(self, principal: Principal, run_id: str) -> list[dict[str, Any]]:
        require(principal, *RUN_READ_ROLES)
        self._require_run_access(principal, run_id)
        return self.audit.records(run_id)

    async def audit_verification(self, principal: Principal, run_id: str) -> dict[str, Any]:
        require(principal, *RUN_READ_ROLES)
        self._require_run_access(principal, run_id)
        integrity, count, detail = self.audit.verify_integrity()
        log.info("audit verification run=%s integrity=%s detail=%s", run_id, integrity, detail)
        observed = await self._observer_count(run_id)
        completeness = self.audit.completeness(run_id, observed)
        return {
            "integrity": integrity,
            "record_count": count,
            "checked_at": iso(utcnow()),
            "completeness": completeness,
        }

    async def _observer_count(self, run_id: str) -> int | None:
        if not (self.s.observer_url and self.s.observer_token):
            return None
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=3.0, verify=tls_context()) as c:
                r = await c.get(
                    f"{self.s.observer_url}/__lab/observer/count",
                    params={"run_id": run_id},
                    headers={"X-Observer-Token": self.s.observer_token},
                )
            if r.status_code != 200:
                return None
            return int(r.json()["gateway_requests"])
        except (httpx.HTTPError, ValueError, KeyError):
            return None

    def get_evidence(self, principal: Principal, ref: str) -> dict[str, Any]:
        require(principal, *EVIDENCE_ROLES)
        found = self.evidence.get(ref)
        if found is None:
            raise AuthError(404, "UNKNOWN_EVIDENCE")
        record, meas = found
        if not principal.may_access_target(record["target_ref"]):
            raise AuthError(404, "UNKNOWN_EVIDENCE")
        # `measurement` (singular) is what the Verification reader parses strictly (W-D09).
        return {"record": record, "measurement": meas}

    # -------------------------------------------------------- idempotency
    def idem_begin(self, principal: str, op: str, key: str, body: Any) -> tuple[str, Any]:
        h = sha256_hex(canonical_json(body))
        with self.store.tx() as c:
            row = c.execute(
                "SELECT * FROM idempotency WHERE principal=? AND operation=? AND key=?",
                (principal, op, key),
            ).fetchone()
            if row is None:
                c.execute(
                    "INSERT INTO idempotency(principal,operation,key,request_hash,state,created_at)"
                    " VALUES(?,?,?,?, 'pending', ?)",
                    (principal, op, key, h, iso(utcnow())),
                )
                return "new", None
            if row["request_hash"] != h:
                return "conflict", None
            if row["state"] == "done":
                return "replay", (row["status_code"], row["response_json"])
            return "in_progress", None

    def idem_done(self, principal: str, op: str, key: str, status: int, response_json: str) -> None:
        with self.store.tx() as c:
            c.execute(
                "UPDATE idempotency SET state='done', status_code=?, response_json=? "
                "WHERE principal=? AND operation=? AND key=?",
                (status, response_json, principal, op, key),
            )

    def idem_abandon(self, principal: str, op: str, key: str) -> None:
        with self.store.tx() as c:
            c.execute(
                "DELETE FROM idempotency WHERE principal=? AND operation=? AND key=? AND state='pending'",
                (principal, op, key),
            )


def _sanitized_fields(result: GatewayResult) -> list[str]:
    import json

    try:
        data = json.loads(result.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return []
    if isinstance(data, list):
        data = data[0] if data else {}
    if not isinstance(data, dict):
        return []
    return sorted(k for k in data if isinstance(k, str) and FIELD_NAME_RE.match(k))[:32]
