"""Drive the CLI through the in-process Product and standalone fixture."""

import json
import sys
from contextlib import nullcontext

import httpx
import pytest

from scripts import demo_flow
from tests.conftest import OPERATOR, TARGET


class Clock:
    now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.fixture
def demo(harness, monkeypatch, tmp_path):
    monkeypatch.setenv("KESTREL_DEMO_TOKEN", OPERATOR)
    monkeypatch.setattr(demo_flow, "time", Clock())
    monkeypatch.setattr(demo_flow.httpx, "Client", lambda **kwargs: nullcontext(harness.client))

    # TestClient has no network timeout. Only the CLI clock advances in these tests.
    request = harness.client.request

    def in_process(method, url, **kwargs):
        kwargs.pop("timeout", None)
        return request(method, url, **kwargs)

    monkeypatch.setattr(harness.client, "request", in_process)

    def invoke(timeout="10", *, reuse_target=False):
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "demo_flow.py",
                "--product",
                "http://testserver",
                "--timeout",
                timeout,
                "--out-dir",
                str(tmp_path),
                *(["--reuse-target"] if reuse_target else []),
            ],
        )
        result = demo_flow.main()
        assert len(harness.app.state.sessions) == 0
        return result

    return invoke


def test_demo_exports_completed_fixture_run(demo, tmp_path, capsys):
    assert demo() == 0
    run = json.loads((tmp_path / "report-fx-run-0001.json").read_bytes())["run"]["data"]
    assert (run["run_id"], run["status"], run["stage"]) == ("fx-run-0001", "completed", "REPORT")
    md = (tmp_path / "report-fx-run-0001.md").read_text(encoding="utf-8")
    assert "- Status: completed (stage REPORT)" in md
    assert OPERATOR not in capsys.readouterr().out


def test_demo_reuse_is_explicit_and_keeps_existing_expiry(demo, harness, tmp_path, capsys):
    harness.login()
    existing = {**TARGET, "expires_at": "2098-01-01T00:00:00Z"}
    assert harness.post("/api/v1/targets", existing).status_code == 200

    assert demo() == 1
    assert "HTTP 409" in capsys.readouterr().err
    assert not harness.state.runs
    assert not list(tmp_path.iterdir())

    assert demo(reuse_target=True) == 0
    assert harness.state.targets["lab-1"] == existing
    assert (tmp_path / "report-fx-run-0001.json").exists()


def test_demo_reuse_cannot_create_a_missing_target(demo, harness, tmp_path, capsys):
    assert demo(reuse_target=True) == 1
    assert "HTTP 404" in capsys.readouterr().err
    assert not harness.state.targets
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("timeout", ["0", "-1", "nan", "inf"])
def test_demo_rejects_invalid_timeout_before_login(demo, harness, timeout):
    with pytest.raises(SystemExit) as exc:
        demo(timeout)
    assert exc.value.code == 2
    assert harness.state.admission_attempts == 0


@pytest.mark.parametrize("timeout", ["0.1", "1e-30"])
def test_demo_timeout_stops_before_export(demo, harness, tmp_path, capsys, timeout):
    harness.state.step_seconds = 3600
    assert demo(timeout) == 1
    assert "Timed out" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())
    assert demo_flow.time.now <= float(timeout)


@pytest.mark.parametrize("status", ["denied", "failed", "halted", "uncertain"])
def test_demo_rejects_unsuccessful_run(demo, harness, monkeypatch, tmp_path, capsys, status):
    get = harness.client.get

    def failed_run(path, **kwargs):
        if path.endswith("/fx-run-0001"):
            harness.state.runs["fx-run-0001"].status = status
        return get(path, **kwargs)

    monkeypatch.setattr(harness.client, "get", failed_run)
    assert demo() == 1
    assert status in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("suffix", ["/fx-run-0001", "/report.json", "/report.md"])
def test_demo_http_errors_prevent_both_writes(demo, harness, monkeypatch, tmp_path, capsys, suffix):
    get = harness.client.get

    def missing(path, **kwargs):
        if path.endswith(suffix):
            return httpx.Response(404, request=httpx.Request("GET", f"http://testserver{path}"))
        return get(path, **kwargs)

    monkeypatch.setattr(harness.client, "get", missing)
    assert demo() == 1
    assert "HTTP 404" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("extension", ["json", "md"])
@pytest.mark.parametrize("field", ["run_id", "status"])
def test_demo_rejects_mismatched_exports(demo, harness, monkeypatch, tmp_path, capsys, extension, field):
    get = harness.client.get

    def mismatch(path, **kwargs):
        response = get(path, **kwargs)
        if not path.endswith(f"/report.{extension}"):
            return response
        if extension == "json":
            body = response.json()
            body["run"]["data"][field] = "fx-run-0002" if field == "run_id" else "pending"
            return httpx.Response(200, json=body)
        text = response.text
        if field == "run_id":
            text = text.replace("- Run: fx-run-0001", "- Run: fx-run-0002")
        else:
            text = text.replace("- Status: completed", "- Status: pending")
        return httpx.Response(200, headers={"Content-Type": "text/markdown"}, text=text)

    monkeypatch.setattr(harness.client, "get", mismatch)
    assert demo() == 1
    assert "does not match completed run" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())
