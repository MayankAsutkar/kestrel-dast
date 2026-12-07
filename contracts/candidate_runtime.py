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
        set(document) - {"observation_service", "generation"} != fields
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
        state = CandidateController(document["state_path"], None, "")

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
                    run_id=run_id, target_ref=context.target_ref, after=after
                )

            async def refresh(self, bearer, *, run_id, target_ref):
                identities.require(
                    bearer, role="controller", run_id=run_id, target_ref=target_ref
                )
                graph = await state.refresh_via_transport(
                    peer, run_id=run_id, target_ref=target_ref
                )
                return graph.model_dump()

        backend = ControllerBackend()
    elif service == "verification":
        from verification.review_v11 import validate_candidate_evidence

        class VerificationBackend:
            def refresh(self, bearer, *, run_id, target_ref):
                identities.require(
                    bearer, role="controller", run_id=run_id, target_ref=target_ref
                )
                item = document["batches"].get(run_id)
                if not isinstance(item, dict) or set(item) != {"evidence", "expected"}:
                    raise ValueError("reviewed synthetic evidence unavailable")
                if (
                    item["expected"]["run_id"] != run_id
                    or item["expected"]["target_ref"] != target_ref
                ):
                    raise ValueError("verification context mismatch")
                result = validate_candidate_evidence(
                    item["evidence"],
                    expected=item["expected"],
                    now=datetime.now(UTC),
                    synthetic_only=True,
                )
                return {"status": result, "source": "test_fixture", "finding": None}

        backend = VerificationBackend()
    else:
        raise ValueError(
            "candidate runtime registration is not implemented for this service"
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
