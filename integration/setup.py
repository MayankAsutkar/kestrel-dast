"""Generate deny-all local deployment secrets; never enrolls a target.

Existing configurations are never overwritten. Windows file permissions inherit
from the operator workspace; keep this ignored directory on private storage.
"""

import hashlib
import json
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    destination = ROOT / ".integration-local"
    destination.mkdir(mode=0o700, exist_ok=True)
    names = [
        "controller",
        "discovery",
        "verification",
        "warden",
        "product",
        "principals",
    ]
    if any((destination / f"{name}.json").exists() for name in names):
        raise SystemExit("Configuration exists; reuse it. No files overwritten.")
    discovery, verification, warden, verifier_warden = [
        secrets.token_urlsafe(32) for _ in range(4)
    ]
    documents = {
        "controller": {
            "KESTREL_IDENTITIES": "{}",
            "KESTREL_LIMITS": "{}",
            "KESTREL_DISCOVERY_TOKEN": discovery,
            "KESTREL_VERIFICATION_TOKEN": verification,
            "KESTREL_WARDEN_TOKEN": warden,
        },
        "discovery": {"KESTREL_SERVICE_TOKEN": discovery},
        "verification": {
            "KESTREL_SERVICE_TOKEN": verification,
            "KESTREL_SERVICE_TOKENS": json.dumps(
                {
                    verification: {
                        "principal_id": "controller",
                        "targets": [],
                        "runs": [],
                    }
                }
            ),
            "KESTREL_WARDEN_TOKEN": verifier_warden,
        },
        "warden": {"KESTREL_WARDEN_ANCHOR_KEY": secrets.token_hex(32)},
        "product": {},
        "principals": {
            "principals": [
                {
                    "principal_id": name,
                    "roles": roles,
                    "targets": [],
                    "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
                }
                for name, token, roles in (
                    ("controller", warden, ["controller"]),
                    ("verification", verifier_warden, ["verifier"]),
                )
            ]
        },
    }
    for name, document in documents.items():
        path = destination / f"{name}.json"
        with path.open("x", encoding="utf-8") as stream:
            json.dump(document, stream, indent=2)
        path.chmod(0o600)
    print(
        "Generated scoped deny-all configuration. No target policy or operator access enabled."
    )


if __name__ == "__main__":
    main()
