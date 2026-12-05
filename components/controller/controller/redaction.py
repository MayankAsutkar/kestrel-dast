"""Fail-closed primitives for a disabled-by-default model gateway.

Only freshly generated, per-request random aliases may cross this boundary.
The caller keeps the alias-to-approved-reference mapping locally and must not
derive aliases from target content, credentials, or stable identifiers.
These functions do not call a model or grant an operation any authority.
"""

from __future__ import annotations

import json
import re
import secrets
from collections.abc import Mapping, Sequence

MAX_ALIASES = 64
MAX_OUTPUT_BYTES = 8192
MAX_SUGGESTIONS = 16
_ALIAS = re.compile(r"a_[0-9a-f]{32}\Z")
_STAGES = frozenset({"plan", "summarize", "report"})


class UnsafeModelData(ValueError):
    """Input or output cannot safely cross the model boundary."""


def create_aliases(approved_refs: Sequence[str]) -> dict[str, str]:
    """Create ephemeral aliases; never transmit the returned mapping itself."""
    if not isinstance(approved_refs, (tuple, list)) or len(approved_refs) > MAX_ALIASES:
        raise UnsafeModelData("invalid approved references")
    if any(
        not isinstance(ref, str) or not ref or len(ref) > 256 for ref in approved_refs
    ):
        raise UnsafeModelData("invalid approved references")
    if len(set(approved_refs)) != len(approved_refs):
        raise UnsafeModelData("duplicate approved references")
    result: dict[str, str] = {}
    for ref in approved_refs:
        # Duplicate random aliases fail closed rather than overwrite a mapping.
        alias = "a_" + secrets.token_hex(16)
        if alias in result:
            raise UnsafeModelData("alias collision")
        result[alias] = ref
    return result


def build_model_input(stage: str, aliases: Mapping[str, str]) -> dict[str, object]:
    """Return the entire allowlisted input; no raw target data is accepted."""
    if not isinstance(stage, str) or stage not in _STAGES:
        raise UnsafeModelData("invalid stage")
    if not isinstance(aliases, Mapping) or len(aliases) > MAX_ALIASES:
        raise UnsafeModelData("invalid aliases")
    if any(not isinstance(key, str) or not _ALIAS.fullmatch(key) for key in aliases):
        raise UnsafeModelData("invalid aliases")
    return {"stage": stage, "candidate_aliases": sorted(aliases)}


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise UnsafeModelData("duplicate output key")
        result[key] = value
    return result


def validate_suggestions(raw: bytes, aliases: Mapping[str, str]) -> list[str]:
    """Validate JSON and return locally resolved approved refs, never commands.

    A suggestion remains advisory and must be revalidated by the orchestrator
    and Warden. Unknown keys, aliases, duplicate keys and malformed JSON fail.
    """
    if not isinstance(raw, bytes) or len(raw) > MAX_OUTPUT_BYTES:
        raise UnsafeModelData("invalid output size")
    # Validate aliases without serializing or exposing their mapped values.
    build_model_input("plan", aliases)
    try:
        parsed = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise UnsafeModelData("invalid model output") from exc
    if not isinstance(parsed, dict) or set(parsed) != {"suggestions"}:
        raise UnsafeModelData("invalid output schema")
    suggestions = parsed["suggestions"]
    if not isinstance(suggestions, list) or len(suggestions) > MAX_SUGGESTIONS:
        raise UnsafeModelData("invalid suggestions")
    if any(not isinstance(alias, str) or alias not in aliases for alias in suggestions):
        raise UnsafeModelData("unknown suggestion")
    if len(set(suggestions)) != len(suggestions):
        raise UnsafeModelData("duplicate suggestion")
    return [aliases[alias] for alias in suggestions]
