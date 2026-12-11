"""Opt-in synthetic candidate registration from pinned operator configuration.

Only fixture observations are accepted. No execute/authorize route exists.
"""

import hashlib
import hmac
import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from .candidate_transport import register_candidate, unique
from .review_v11 import (
    ReviewedObservationBatch,
    ReviewedRunContext,
    ScopedIdentityRegistry,
    ScopedPrincipal,
    canonical,
)


def configure_candidate(app, service, backend=None):
    if backend is not None:
        register_candidate(app, backend)
        return
    if os.getenv("KESTREL_CANDIDATE_REGISTRATION", "disabled") != "synthetic":
        return
    path = os.environ["KESTREL_CANDIDATE_CONFIG"]
    key = Path(os.environ["KESTREL_CANDIDATE_OPERATOR_KEY_FILE"]).read_bytes()
    if len(key) < 32:
        raise ValueError("candidate operator key too short")
    envelope = json.loads(Path(path).read_bytes(), object_pairs_hook=unique)
    if set(envelope) != {"document", "signature"}:
        raise ValueError("invalid candidate configuration")
    document = envelope["document"]
    if not hmac.compare_digest(
        hmac.new(key, canonical(document), hashlib.sha256).hexdigest(),
        envelope["signature"],
    ):
        raise ValueError("untrusted candidate configuration")
    fields = {
        "schema_version",
        "service",
        "principals",
        "contexts",
        "batches",
        "state_path",
    }
    if (
        set(document)
        - {
            "observation_service",
            "verification_service",
            "generation",
            "attestation_key_hex",
            "acquisition_key_hex",
        }
        != fields
        or document["schema_version"] != "1.1"
        or document["service"] != service
    ):
        raise ValueError("candidate configuration mismatch")
    identities = ScopedIdentityRegistry(
        [ScopedPrincipal.model_validate(item) for item in document["principals"]]
    )
    contexts = [
        ReviewedRunContext.model_validate(item) for item in document["contexts"]
    ]
    if len({context.run_id for context in contexts}) != len(contexts) or any(
        datetime.fromisoformat(context.expires_at) <= datetime.now(UTC)
        for context in contexts
    ):
        raise ValueError("duplicate or expired candidate context")
    generation = document.get("generation", 1)
    if type(generation) is not int or generation < 1:
        raise ValueError("invalid configuration generation")
    batches = (
        {
            run: ReviewedObservationBatch.model_validate(batch)
            for run, batch in document["batches"].items()
        }
        if service in {"discovery", "warden"}
        else {}
    )
    if any(
        item.source != "synthetic_fixture"
        for batch in batches.values()
        for item in batch.items
    ):
        raise ValueError("only synthetic candidate input accepted")
    if service == "discovery":
        from discovery.review_v11 import CandidateDiscovery

        class Observer:
            def fetch(self, context):
                return batches[context.run_id].model_dump()

        observer = Observer()
        if "observation_service" in document:
            from .candidate_transport import NetworkObservationSource

            source = document["observation_service"]
            if set(source) != {"origin", "token"}:
                raise ValueError("invalid observation service configuration")
            observer = NetworkObservationSource(source["origin"], source["token"])
        backend = CandidateDiscovery(
            document["state_path"], identities, contexts, observer
        )
    elif service == "warden":

        class ObservationBackend:
            def refresh(self, bearer, *, run_id, target_ref):
                identities.require(
                    bearer, role="discovery", target_ref=target_ref, run_id=run_id
                )
                context = next(
                    (
                        c
                        for c in contexts
                        if c.run_id == run_id and c.target_ref == target_ref
                    ),
                    None,
                )
                if context is None:
                    raise ValueError("unknown reviewed context")
                batch = batches[run_id]
                if any(
                    item.context_digest != context.binding_digest
                    for item in batch.items
                ):
                    raise ValueError("observation context mismatch")
                return batch.model_dump()

        backend = ObservationBackend()
    elif service == "controller":
        from controller.review_v11 import CandidateController

        from .candidate_transport import NetworkCandidateClient

        source = document.get("observation_service")
        if not isinstance(source, dict) or set(source) != {"origin", "token"}:
            raise ValueError("fixed Discovery service required")
        peer = NetworkCandidateClient(source["origin"], source["token"])
        vpeer = None
        if "verification_service" in document:
            vsource = document["verification_service"]
            if not isinstance(vsource, dict) or set(vsource) != {"origin", "token"}:
                raise ValueError("invalid Verification service configuration")
            vpeer = NetworkCandidateClient(vsource["origin"], vsource["token"])
        state = CandidateController(document["state_path"], None, "", contexts=contexts)

        class ControllerBackend:
            def project(self, bearer, run_id, after=""):
                context = next((c for c in contexts if c.run_id == run_id), None)
                if context is None:
                    raise ValueError("unknown candidate run")
                identities.require(
                    bearer,
                    role="controller",
                    run_id=run_id,
                    target_ref=context.target_ref,
                )
                return state.project(
                    run_id=run_id,
                    target_ref=context.target_ref,
                    after=after,
                    expected_context=context,
                )

            async def refresh(self, bearer, *, run_id, target_ref):
                identities.require(
                    bearer, role="controller", run_id=run_id, target_ref=target_ref
                )
                context = next(
                    (
                        c
                        for c in contexts
                        if c.run_id == run_id and c.target_ref == target_ref
                    ),
                    None,
                )
                if context is None:
                    raise ValueError("unknown candidate run")
                if datetime.fromisoformat(context.expires_at) <= datetime.now(UTC):
                    raise ValueError("reviewed candidate run expired")
                graph = await state.refresh_via_transport(
                    peer, run_id=run_id, target_ref=target_ref
                )
                if graph.revision != context.revision or graph.target_ref != target_ref:
                    raise ValueError("candidate discovery revision scope mismatch")
                payload = graph.model_dump()
                if vpeer is not None:
                    payload[
                        "verification"
                    ] = await state.refresh_verification_via_transport(
                        vpeer,
                        run_id=run_id,
                        target_ref=target_ref,
                        expected_revision=context.revision,
                        expected_context=context,
                    )
                return payload

        backend = ControllerBackend()
    elif service == "verification":
        import os as _os
        from pathlib import Path as _Path

        from verification.review_v11 import (
            CandidateVerificationStore,
            _sha256_hex,
            evaluate_candidate_verification,
            validate_candidate_evidence,
        )

        from .authorization_attestation import verify as verify_decision_attestation

        verification_store = CandidateVerificationStore(document["state_path"])

        def _load_key(env_name: str, hex_field: str) -> bytes | None:
            key_path = _os.getenv(env_name)
            if key_path:
                raw = _Path(key_path).read_bytes()
                if len(raw) >= 32:
                    return raw
            raw_hex = document.get(hex_field)
            if isinstance(raw_hex, str) and len(raw_hex) >= 64:
                return bytes.fromhex(raw_hex)
            return None

        class VerificationBackend:
            def refresh(self, bearer, *, run_id, target_ref):
                identities.require(
                    bearer, role="controller", run_id=run_id, target_ref=target_ref
                )
                context = next(
                    (
                        c
                        for c in contexts
                        if c.run_id == run_id and c.target_ref == target_ref
                    ),
                    None,
                )
                now = datetime.now(UTC)
                if context is None:
                    raise ValueError("reviewed verification context unavailable")
                if datetime.fromisoformat(context.expires_at) <= now:
                    raise ValueError("reviewed verification context expired")
                if not context.revision or context.revision == "unknown":
                    raise ValueError("unreviewed context revision")

                item = document["batches"].get(run_id)
                if not isinstance(item, dict):
                    raise TypeError("reviewed synthetic evidence unavailable")
                expected = item.get("expected")
                evidence = item.get("evidence")
                if not isinstance(expected, dict) or not isinstance(evidence, dict):
                    raise TypeError("reviewed synthetic evidence unavailable")
                if (
                    expected.get("run_id") != run_id
                    or expected.get("target_ref") != target_ref
                    or expected.get("revision") != context.revision
                ):
                    raise ValueError("verification context mismatch")

                if set(item) == {"evidence", "expected"}:
                    result = validate_candidate_evidence(
                        evidence,
                        expected=expected,
                        now=now,
                        synthetic_only=True,
                    )
                    if (
                        isinstance(evidence.get("record"), dict)
                        and isinstance(evidence.get("measurement"), dict)
                        and evidence["record"].get("evidence_ref")
                    ):
                        assess_key = f"{run_id}:{target_ref}:{expected['plan_id']}"
                        rec_digest = _sha256_hex(
                            {
                                "record": evidence["record"],
                                "measurement": evidence["measurement"],
                            }
                        )
                        verification_store.record_assessment(
                            assessment_key=assess_key,
                            run_id=run_id,
                            target_ref=target_ref,
                            plan_id=expected["plan_id"],
                            revision=expected["revision"],
                            revision_index=int(expected.get("revision_index", 1)),
                            evidence_ref=evidence["record"]["evidence_ref"],
                            record_digest=rec_digest,
                            outcome_body={
                                "status": result,
                                "source": "test_fixture",
                                "finding": None,
                            },
                            finding=None,
                        )
                    return {"status": result, "source": "test_fixture", "finding": None}

                allowed_keys = {
                    "evidence",
                    "expected",
                    "resource_policy",
                    "source_mode",
                    "decision_attestation",
                    "operation_id",
                    "retest",
                }
                if not set(item) <= allowed_keys or "resource_policy" not in item:
                    raise ValueError("unsupported verification batch shape")
                source_mode = item.get("source_mode", "synthetic")
                if source_mode not in {"synthetic", "acquired"}:
                    raise ValueError("unsupported verification source mode")

                trusted_expected = dict(expected)
                if "decision_attestation" in item or source_mode == "acquired":
                    att_key = _load_key(
                        "KESTREL_CANDIDATE_ATTESTATION_KEY_FILE",
                        "attestation_key_hex",
                    )
                    if (
                        att_key is None
                        or "decision_attestation" not in item
                        or not item.get("operation_id")
                    ):
                        raise ValueError("missing attested authorization decision")
                    decision = verify_decision_attestation(
                        item["decision_attestation"],
                        key=att_key,
                        context=context,
                        operation_id=item["operation_id"],
                        now=now,
                    )
                    if (
                        decision.get("allowed") is not True
                        or decision.get("plan_id") != expected.get("plan_id")
                        or decision.get("plan_digest")
                        != expected.get("authorization_digest")
                    ):
                        raise ValueError("attested decision authorization mismatch")
                    trusted_context_fields = {
                        "context_digest": context.binding_digest,
                        "operation_id": item["operation_id"],
                        "policy_digest": context.policy_digest,
                        "limits_digest": context.limits_digest,
                        "authorization_digest": decision["plan_digest"],
                        "policy_ref": context.policy_ref,
                        "policy_revision": context.policy_revision,
                    }
                    for field_name, field_value in trusted_context_fields.items():
                        if (
                            field_name in trusted_expected
                            and trusted_expected[field_name] is not None
                            and str(trusted_expected[field_name]) != str(field_value)
                        ):
                            raise ValueError("expected context binding mismatch")
                        trusted_expected[field_name] = field_value

                acq_key = (
                    _load_key(
                        "KESTREL_CANDIDATE_ACQUISITION_KEY_FILE",
                        "acquisition_key_hex",
                    )
                    if source_mode == "acquired"
                    else None
                )
                return evaluate_candidate_verification(
                    evidence,
                    expected=trusted_expected,
                    resource_policy=item["resource_policy"],
                    now=now,
                    synthetic_only=(source_mode == "synthetic"),
                    acquisition_key=acq_key,
                    require_acquisition_signature=(source_mode == "acquired"),
                    retest=item.get("retest"),
                    store=verification_store,
                )

        backend = VerificationBackend()
    else:
        raise ValueError(
            "candidate runtime registration is not implemented for this service"
        )
    with sqlite3.connect(document["state_path"] + ".configuration") as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS configuration (generation INTEGER PRIMARY KEY, digest TEXT NOT NULL)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS reviewed_contexts (run_id TEXT PRIMARY KEY, body TEXT NOT NULL)"
        )
        db.execute("BEGIN IMMEDIATE")
        fingerprint = hashlib.sha256(canonical(document)).hexdigest()
        previous = db.execute(
            "SELECT generation,digest FROM configuration ORDER BY generation DESC LIMIT 1"
        ).fetchone()
        if previous and (
            generation < previous[0]
            or generation == previous[0]
            and fingerprint != previous[1]
        ):
            raise ValueError("candidate configuration rollback or mutation")
        for context in contexts:
            encoded_context = canonical(context.model_dump()).decode()
            prior_context = db.execute(
                "SELECT body FROM reviewed_contexts WHERE run_id=?", (context.run_id,)
            ).fetchone()
            if prior_context and prior_context[0] != encoded_context:
                raise ValueError("candidate reviewed run context is immutable")
            db.execute(
                "INSERT OR IGNORE INTO reviewed_contexts VALUES (?,?)",
                (context.run_id, encoded_context),
            )
        db.execute(
            "INSERT OR IGNORE INTO configuration VALUES (?,?)",
            (generation, fingerprint),
        )
    register_candidate(app, backend)
    if service == "controller":
        from fastapi import Request
        from fastapi.responses import JSONResponse

        @app.get("/v1/candidate/runs/{run_id}")
        async def projection(request: Request, run_id: str, after: str = ""):
            try:
                data = backend.project(
                    request.headers.get("Authorization", ""), run_id, after
                )
                return {
                    "schema_version": "1.0",
                    "request_id": "candidate-projection",
                    "data": data,
                }
            except (ValueError, PermissionError):
                return JSONResponse(
                    {
                        "schema_version": "1.0",
                        "request_id": "candidate-projection",
                        "error": {
                            "code": "denied",
                            "message": "Candidate projection unavailable in scope",
                            "retryable": False,
                        },
                    },
                    status_code=403,
                )
