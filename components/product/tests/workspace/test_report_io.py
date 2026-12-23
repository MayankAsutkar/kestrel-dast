"""No external services. Consume genuine Product exports from the in-process fixture."""

import json

import pytest

from workspace.report_io import export_markdown, parse_report


@pytest.fixture
def product(harness):
    harness.login()
    run_id = harness.start_run()
    assert harness.approve(run_id).status_code == 200
    response = harness.client.get(f"/api/v1/runs/{run_id}/report.json")
    assert response.status_code == 200
    return response.json()


@pytest.fixture
def snapshot():
    return {
        "report_schema": "kestrel.workspace.report",
        "report_version": "1.0",
        "name": "Review <script>",
        "revision": "v1",
        "description": "Check [details](https://ignored.invalid)\n# Heading",
        "generated_at": "2026-01-01",
        "endpoints": [
            {"method": "POST", "path": "/a|b", "classification": "active", "origin": "Manual entry"}
        ],
        "findings": [
            {
                "id": "discard-record-id",
                "title": "Member access",
                "severity": "medium",
                "status": "in_review",
                "detail": "Bearer cannotretainsensitivecredentials",
                "remediation": "key check",
                "origin": "Synthetic fixture",
            }
        ],
        "history": [{"action": "create", "detail": "password=redactme", "created_at": "2026-01-01"}],
    }


def test_product_projection(product):
    product["audit"] = {"raw": "do not store"}
    result = parse_report(product)
    assert result["run_id"] == "fx-run-0001"
    assert result["origin"] == "Synthetic fixture"
    assert result["revision"] == "r1"
    assert len(result["endpoints"]) == len(product["inventory"]["data"]["snapshot"]["endpoints"])
    assert result["findings"][0]["status"] == "confirmed"
    assert result["findings"][0]["origin"] == "Synthetic fixture"
    assert (
        result["findings"][0]["detail"]
        == product["findings"]["data"]["groups"]["confirmed"][0]["business_impact"]
    )
    assert "do not store" not in json.dumps(result)
    product["product"].update(mode="integrated", data_origin="INTEGRATED")
    assert parse_report(product)["origin"] == "Synthetic fixture"


def test_reject_mismatched_report(product):
    product["inventory"] = {"status": "available", "data": None}
    with pytest.raises(ValueError):
        parse_report(product)


def test_reject_mismatched_records(product):
    item = product["findings"]["data"]["groups"]["confirmed"][0]
    item["status"] = "candidate"
    with pytest.raises(ValueError):
        parse_report(product)
    product["findings"] = {"status": "unavailable"}
    assert parse_report(product)["endpoints"]
    product["inventory"]["data"]["snapshot"]["target_ref"] = "other"
    with pytest.raises(ValueError):
        parse_report(product)


def test_openapi_paths_only():
    result = parse_report(
        {
            "openapi": "3.1.0",
            "info": {"version": "v2"},
            "servers": [{"url": "https://ignore.invalid"}],
            "paths": {
                "/items/{id}": {"parameters": [], "get": {"description": "skip"}, "patch": {}},
                "/other": {"$ref": "https://ignore.invalid/path.json"},
                "x-metadata": {"extra": "skip"},
            },
        }
    )
    assert result["findings"] == []
    assert result["revision"] == "v2"
    assert result["endpoints"] == [
        {"path": "/items/{id}", "method": method, "origin": "OpenAPI document", "classification": "unknown"}
        for method in ("GET", "PATCH")
    ]


@pytest.mark.parametrize(
    "path", ["https://ignore.invalid", "//host", "/a#frag", "/a?token=hide", "/\x00", "/" + "x" * 512]
)
def test_reject_invalid_paths(path):
    with pytest.raises(ValueError) as error:
        parse_report({"openapi": "3.0.0", "paths": {path: {"get": {}}}})
    assert path not in str(error.value)


@pytest.mark.parametrize(
    "document",
    [
        {},
        None,
        [],
        {"openapi": "3.0.0", "paths": "invalid"},
        {"openapi": "3.0.0", "paths": {"/empty": {"get": None}}},
        {"openapi": "3.0.0", "paths": {"/empty": {"parameters": []}}},
        {"openapi": "3.0.0", "paths": {f"/{i}": {"get": {}} for i in range(201)}},
        {
            "report_schema": "kestrel.product.report",
            "report_version": "1.0",
            "run": {"data": {"run_id": "secret_value"}},
        },
    ],
)
def test_malformed_document_has_sanitized_error(document):
    with pytest.raises(ValueError) as error:
        parse_report(document)
    assert "secret_value" not in str(error.value)


def test_workspace_projection(snapshot):
    snapshot["findings"][0]["remediation"] = "x" * 2048
    result = parse_report(snapshot)
    row = result["findings"][0]
    assert row["status"] == "in_review" and row["origin"] == "Synthetic fixture"
    assert len(row["remediation"]) == 2000
    assert "id" not in row and "history" not in result
    assert "[REDACTED]" in row["detail"]
    snapshot["findings"] *= 151
    with pytest.raises(ValueError, match="150 findings"):
        parse_report(snapshot)


def test_workspace_export_escapes_untrusted_text(snapshot):
    text = export_markdown(snapshot)
    assert "&lt;script&gt;" in text and "\n# Heading" not in text
    assert "[details](" not in text and "https://" not in text and r"/a\|b" in text
    assert "Synthetic fixture" in text and "Manual entry" in text
    assert "Member access" in text and "key check" in text
    assert "discard-record-id" not in text and "redactme" not in text
    assert "cannotretainsensitivecredentials" not in text
