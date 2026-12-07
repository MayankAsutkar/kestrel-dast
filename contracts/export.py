"""Export the reviewed-source contract candidate; never claims team ratification.

Run from repository root. JSON Schemas are portable artifacts; the source models
also enforce UTC timestamps and domain rules not captured in JSON Schema alone.
"""

import argparse
import hashlib
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
for component in ("controller", "discovery", "verification", "product", "warden"):
    sys.path.insert(0, str(ROOT / "components" / component))

MODELS = {
    "contracts.additions": "Observation BudgetReservation",
    "controller.contracts": "TargetProfile ChangeEvent Limits RunRequest HaltRequest RetestRequest ApprovalRequest ApprovalSummary AuditRecord AuditVerification",
    "controller.orchestration": "GraphSnapshot ImpactSet PolicyDecision ExecutionResult Finding RetestResult VerifyResult",
    "discovery.contracts": "Discover Impact",
    "verification.contracts": "TestPlan EvidenceRecord PlanInput VerifyInput RetestPlanInput RetestResultInput PlanResponse VerifyResponse Health Capabilities",
    "warden.contracts": "AuthorizeRequest ObserveRequest ApprovalDecisionRequest",
    "server.schemas": "Envelope ErrorEnvelope Health Capabilities Run RunEvent GraphSnapshot Finding UsageRecord AuditPage Approval HaltResult",
}


def artifacts():
    schemas = {}
    for module, names in MODELS.items():
        source = importlib.import_module(module)
        for name in names.split():
            key = module.replace(".", "_") + "_" + name
            schema = getattr(source, name).model_json_schema(by_alias=True)
            schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
            schemas[key] = schema
    content = json.dumps(schemas, sort_keys=True, indent=2) + "\n"
    manifest = {
        "status": "REVIEW_CANDIDATE",
        "ratified": False,
        "contract_version": "1.0",
        "v3_text_sha256": "1df4c2bcc08c6b95dfa9953a60c10558d7ea01ef1d1beca0ed59e41b351f4892",
        "schemas_sha256": hashlib.sha256(content.encode()).hexdigest(),
        "schema_count": len(schemas),
        "limitations": [
            "Variants preserve baseline producer spellings; not a single agreed freeze.",
            "Authorization, UTC validation, expiry and binding require runtime tests.",
            "No owner or independent safety approvals recorded.",
        ],
    }
    return content, json.dumps(manifest, sort_keys=True, indent=2) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for name, content in zip(("schemas.json", "manifest.json"), artifacts()):
        path = ROOT / "contracts" / name
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                raise SystemExit(f"Contract artifact drift: {name}")
        else:
            path.write_text(content, encoding="utf-8")
    print(
        "Contract candidate artifacts verified"
        if args.check
        else "Contract candidate exported"
    )


if __name__ == "__main__":
    main()
