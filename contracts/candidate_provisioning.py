"""Pinned operator provisioning for isolated candidates, never API caller data."""

import hashlib
import hmac
import sqlite3
from datetime import UTC, datetime

from .review_v11 import (
    ReviewedRunContext,
    ScopedIdentityRegistry,
    ScopedPrincipal,
    Strict,
    canonical,
)


class ProvisioningDocument(Strict):
    schema_version: str
    generation: int
    principals: list[ScopedPrincipal]
    contexts: list[ReviewedRunContext]


class Provisioner:
    def __init__(self, path, operator_key):
        if not isinstance(operator_key, bytes) or len(operator_key) < 32:
            raise ValueError("pinned operator key required")
        self.path, self.key = str(path), operator_key
        with sqlite3.connect(self.path) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS provisioning (generation INTEGER PRIMARY KEY, digest TEXT NOT NULL, body TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS provisioned_runs (run_id TEXT PRIMARY KEY, body TEXT NOT NULL)"
            )

    def load(self, document, signature, policies):
        encoded = canonical(document)
        if not isinstance(signature, str) or not hmac.compare_digest(
            hmac.new(self.key, encoded, hashlib.sha256).hexdigest(), signature
        ):
            raise PermissionError("untrusted provisioning")
        parsed = ProvisioningDocument.model_validate(document)
        if parsed.schema_version != "1.1" or parsed.generation < 1:
            raise ValueError("unsupported provisioning")
        registry = ScopedIdentityRegistry(parsed.principals)
        if len({c.run_id for c in parsed.contexts}) != len(parsed.contexts):
            raise ValueError("duplicate context")
        for context in parsed.contexts:
            policy = policies.get(context.policy_ref)
            if (
                policy is None
                or policy.bundle.target_ref != context.target_ref
                or policy.bundle.revision != context.policy_revision
                or policy.digest != context.policy_digest
            ):
                raise ValueError("independent policy mismatch")
            limits = policy.limits.get(context.limits_ref)
            identity = policy.identities.get(context.identity_ref)
            if (
                limits is None
                or identity is None
                or context.observation_capability_ref not in identity.capabilities
                or context.limits_revision != limits.revision
                or context.limits_digest != policy.limits_digest(context.limits_ref)
                or context.capability_digest
                != policy.capability_digest(context.observation_capability_ref)
            ):
                raise ValueError("independent limits or identity mismatch")
            if min(
                datetime.fromisoformat(context.expires_at),
                datetime.fromisoformat(policy.bundle.expires_at),
                datetime.fromisoformat(limits.deadline_at),
            ) <= datetime.now(UTC):
                raise ValueError("expired provisioning")
        digest = hashlib.sha256(encoded).hexdigest()
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            latest = db.execute(
                "SELECT generation,digest FROM provisioning ORDER BY generation DESC LIMIT 1"
            ).fetchone()
            if latest and (
                parsed.generation < latest[0]
                or parsed.generation == latest[0]
                and latest[1] != digest
            ):
                raise ValueError("provisioning rollback or mutation")
            for context in parsed.contexts:
                body = canonical(context.model_dump()).decode()
                prior = db.execute(
                    "SELECT body FROM provisioned_runs WHERE run_id=?",
                    (context.run_id,),
                ).fetchone()
                if prior and prior[0] != body:
                    raise ValueError("reviewed run is immutable")
                db.execute(
                    "INSERT OR IGNORE INTO provisioned_runs VALUES (?,?)",
                    (context.run_id, body),
                )
            db.execute(
                "INSERT OR IGNORE INTO provisioning VALUES (?,?,?)",
                (parsed.generation, digest, encoded.decode()),
            )
        return registry, parsed.contexts
