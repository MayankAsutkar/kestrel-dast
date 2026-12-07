"""Offline authoritative Dispatcher-to-operation receipt association."""


def associate_dispatch_receipt(dispatcher, registry, *, operation_id, receipt_id, bearer):
    """Resolve the operation key from Warden storage, never a caller outcome."""
    import json
    import sqlite3

    with sqlite3.connect(registry.path) as db:
        row = db.execute(
            "SELECT binding FROM bound_operations WHERE operation_id=?", (operation_id,)
        ).fetchone()
    if row is None:
        raise ValueError("unknown operation")
    binding = json.loads(row[0])
    context = binding["context"]
    rows = dispatcher.store.query(
        "SELECT * FROM dispatches WHERE run_id=? AND op_key=?",
        (context["run_id"], binding["idempotency_key"]),
    )
    matches = [row for row in rows if "rcp-" + str(row["id"]) == receipt_id]
    if (
        len(matches) != 1
        or matches[0]["target_ref"] != context["target_ref"]
        or matches[0]["plan_id"] != binding["plan_id"]
    ):
        raise ValueError("authoritative operation key mismatch")
    receipt = dispatcher._receipt(matches[0])
    return registry.attach(operation_id, receipt, bearer=bearer)
