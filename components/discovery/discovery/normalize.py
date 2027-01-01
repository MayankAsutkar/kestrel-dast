"""Normalize bounded observations from the component's synthetic fixture app."""

import re
from collections import defaultdict
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, StringConstraints

from .contracts import Corpus, FixtureRow, Ref, Refs, Strict, Timestamp

STATIC = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
NUMERIC = re.compile(r"[0-9]{1,18}")


class CaptureRow(Strict):
    evidence_ref: Ref
    identity_ref: Ref
    role: Ref
    method: Literal["GET", "HEAD"]
    path: Annotated[str, StringConstraints(max_length=512)]
    field_names: Refs
    observed_at: Timestamp


class Capture(Strict):
    target_ref: Ref
    revision: Ref
    requests: Annotated[list[CaptureRow], Field(min_length=1, max_length=256)]


def normalize(capture: Capture):
    groups = defaultdict(list)
    observations_by_ref = {}
    for row in capture.requests:
        if row.path.startswith("//") or any(
            ord(char) < 32 or ord(char) == 127 for char in row.path
        ):
            raise ValueError("Expected a relative synthetic request path")
        parsed = urlsplit(row.path)
        if (
            parsed.scheme
            or parsed.netloc
            or parsed.fragment
            or not parsed.path.startswith("/")
        ):
            raise ValueError("Expected a relative synthetic request path")
        parts = tuple(parsed.path[1:].split("/")) if parsed.path != "/" else ()
        if any(
            not (STATIC.fullmatch(part) or NUMERIC.fullmatch(part)) for part in parts
        ):
            raise ValueError("Unsupported synthetic path segment")
        signature = (parts, row.model_dump(exclude={"path"}))
        if row.evidence_ref in observations_by_ref:
            if observations_by_ref[row.evidence_ref] != signature:
                raise ValueError("Conflicting captured evidence reference")
            continue
        observations_by_ref[row.evidence_ref] = signature
        shape = tuple(None if NUMERIC.fullmatch(part) else part for part in parts)
        groups[row.method, shape].append((row, parts))

    observations = []
    unresolved = []
    for (_, shape), group in groups.items():
        numeric = [index for index, part in enumerate(shape) if part is None]
        supported = all(
            len({parts[index] for _, parts in group}) > 1 for index in numeric
        )
        # A one-off numeric value supplies too little evidence for a template.
        if not supported:
            unresolved.extend(row.evidence_ref for row, _ in group)
            continue
        template = "/" + "/".join(
            part if part is not None else f"{{param{numeric.index(index) + 1}}}"
            for index, part in enumerate(shape)
        )
        for row, _ in group:
            observations.append(
                FixtureRow(
                    **row.model_dump(exclude={"path"}),
                    route_template=template,
                    source="traffic",
                )
            )
    if not observations:
        raise ValueError("No supported observations in capture")
    return Corpus(
        target_ref=capture.target_ref,
        revision=capture.revision,
        observations=observations,
    ), sorted(set(unresolved))
