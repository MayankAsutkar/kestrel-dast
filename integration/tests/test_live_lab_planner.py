"""The model can only add approved tests; bad, slow or missing models change nothing."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from integration.live_lab import planner

PAGES = ["invoice"]


@pytest.fixture()
def model(monkeypatch):
    seen, real = [], httpx.AsyncClient

    def use(reply, status=200):
        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            if isinstance(reply, Exception):
                raise reply
            content = reply if isinstance(reply, str) else json.dumps(reply)
            return httpx.Response(
                status,
                json={
                    "choices": [{"message": {"content": content}}],
                    "usage": {"total_tokens": 120},
                },
            )

        monkeypatch.setattr(
            planner.httpx,
            "AsyncClient",
            lambda **_: real(transport=httpx.MockTransport(handler)),
        )
        return seen

    monkeypatch.setenv("LAB_AI_API_KEY", "private-key")
    monkeypatch.delenv("LAB_AI_URL", raising=False)
    monkeypatch.delenv("LAB_AI_MODEL", raising=False)
    return use


def ask(*more):
    return asyncio.run(planner.suggest({"new_pages": PAGES}, *more))


def test_off_without_configuration(monkeypatch):
    monkeypatch.delenv("LAB_AI_URL", raising=False)
    monkeypatch.delenv("LAB_AI_API_KEY", raising=False)
    assert ask() == {"status": "off", "tests": [], "rejected": []}


def test_only_approved_unique_tests_are_kept(model):
    good = {"test": "payment_expired_login", "reason": "Holds <b>payments</b>"}
    seen = model(
        {
            "summary": "One new page",
            "tests": [
                good,
                good,
                {"test": "page_expired_login", "reason": "Kestrel runs this itself"},
                {"test": "delete_all_bookings", "reason": "x"},
                {"test": ["refund_visitor"], "reason": "x"},
                "http://evil.invalid",
            ],
        }
    )
    plan = ask()
    assert plan["status"] == "planned" and plan["tokens"] == 120
    assert [(t["test"], t["source"]) for t in plan["tests"]] == [
        ("payment_expired_login", "ai")
    ]
    assert "<" not in plan["tests"][0]["reason"] and len(plan["rejected"]) == 5
    assert str(seen[0].url) == f"{planner.GEMINI_URL}/chat/completions"
    assert seen[0].headers["authorization"] == "Bearer private-key"
    assert "private-key" not in json.dumps(plan) + seen[0].content.decode()


def test_second_question_has_results_and_only_tests_not_yet_run(model):
    again = {"test": "refund_visitor", "reason": "x"}
    new = {"test": "fare_visitor", "reason": "Same cause"}
    seen = model({"summary": "Found a cause", "tests": [again, new]})
    results = [{"check": "Refund record", "page": "/x", "result": "PROBLEM FOUND"}]
    plan = ask(results, frozenset({"refund_visitor"}))
    assert [t["test"] for t in plan["tests"]] == ["fare_visitor"]
    assert len(plan["rejected"]) == 1
    body = json.loads(seen[0].content)
    question = json.loads(body["messages"][1]["content"])
    assert question["results"] == results
    assert "refund_visitor" not in question["approved_tests"]


def test_too_many_suggestions_are_cut(model):
    model({"tests": [{"test": name, "reason": ""} for name in planner.AI_TESTS]})
    assert len(ask()["tests"]) == planner.MAX_EXTRA


@pytest.mark.parametrize(
    "reply",
    [
        "not json",
        "[]",
        {"tests": "all"},
        {},
        httpx.ReadTimeout("slow"),
        httpx.ConnectError("down"),
    ],
)
def test_bad_or_missing_model_adds_nothing(model, reply):
    model(reply)
    plan = ask()
    assert plan["status"] == "unavailable" and plan["tests"] == [] and plan["error"]


def test_service_errors_are_plain_and_do_not_leak(model):
    model("private-key echoed by the service", status=429)
    plan = ask()
    assert "limit" in plan["error"] and "private-key" not in json.dumps(plan)


@pytest.mark.parametrize("status,calls", [(503, 2), (429, 2), (401, 1)])
def test_busy_model_hands_over_but_a_bad_key_stops(monkeypatch, status, calls):
    asked, real = [], httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(json.loads(request.content)["model"])
        if len(asked) == 1:
            return httpx.Response(status)
        plan = json.dumps({"summary": "", "tests": []})
        return httpx.Response(200, json={"choices": [{"message": {"content": plan}}]})

    monkeypatch.setattr(
        planner.httpx,
        "AsyncClient",
        lambda **_: real(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setenv("LAB_AI_API_KEY", "private-key")
    monkeypatch.delenv("LAB_AI_URL", raising=False)
    monkeypatch.delenv("LAB_AI_MODEL", raising=False)
    plan = ask()
    assert asked == list(planner.GEMINI_MODELS[:calls])
    assert plan["model"] == asked[-1]
    assert plan["status"] == ("planned" if calls == 2 else "unavailable")
