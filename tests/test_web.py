"""Automated tests for the website. They use stand-ins, so they cost nothing.

    python -m pytest tests
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from fastapi.testclient import TestClient  # noqa: E402

import web_app  # noqa: E402
from fda_ask import AskError  # noqa: E402


def point(name, comment, quote="a real quote from the comment"):
    return {"claim": f"{name} says so.", "quote": quote, "commenter": name,
            "comment": comment, "passage": comment + "-p001"}


class FakeTool:
    comments, passages = 3, 9

    def __init__(self):
        self.calls, self.error = 0, None

    def ask(self, question):
        self.calls += 1
        if self.error:
            raise AskError(self.error)
        base = {"question": question, "shown": ["x"] * 12, "seconds": 1.0}
        if "football" in question:
            return {**base, "answered": False, "summary": "", "points": []}
        return {**base, "answered": True,
                "summary": "Test updates first [1, 2, 3]. Tell users <b>why</b> [3, 99].",
                "points": [point("ARJUN KAARAT", "F-1"), point("Arjun Kaarat", "F-1"),
                           point("Hospital B", "F-2")]}


@pytest.fixture
def site(tmp_path):
    tool = FakeTool()
    topics = {"fairness": [{"name": "Hospital B", "quote": "be fair", "url": "u"}]}
    app = web_app.create_app(tool, topics, tmp_path / "log.jsonl",
                             tmp_path / "cache.jsonl")
    return TestClient(app), tool, tmp_path


def ask(client, question="What should happen after an update?"):
    return client.post("/api/ask", json={"question": question})


def test_answer_counts_each_commenter_once(site):
    data = ask(site[0]).json()
    marks = [p for p in data["summary"] if "points" in p]
    assert marks[0] == {"points": [0, 1, 2], "sources": 2}
    assert marks[1] == {"points": [2], "sources": 1}  # point 99 does not exist
    assert data["points"][0]["name"] == "Arjun Kaarat"
    assert data["points"][0]["claim"] == "Arjun Kaarat says so."
    assert data["points"][2]["url"].endswith("/comment/F-2")


def test_refusal(site):
    data = ask(site[0], "Who won the football game?").json()
    assert data["answered"] is False and data["points"] == []


@pytest.mark.parametrize("question", ["", "   ", "hi", "x" * 301])
def test_bad_questions_never_reach_the_ai(site, question):
    assert ask(site[0], question).status_code == 400
    assert site[1].calls == 0


def test_repeated_question_is_not_paid_for_twice(site):
    ask(site[0])
    ask(site[0], "  what should happen AFTER an update ")
    assert site[1].calls == 1


def test_saved_answers_survive_a_restart(site):
    client, tool, folder = site
    ask(client)
    again = web_app.create_app(tool, {}, folder / "log.jsonl", folder / "cache.jsonl")
    assert ask(TestClient(again)).status_code == 200 and tool.calls == 1


def test_visitor_limit(site):
    codes = [ask(site[0], f"Is question number {i} fine?").status_code
             for i in range(web_app.PER_VISITOR + 1)]
    assert codes[-1] == 429 and set(codes[:-1]) == {200}


def test_daily_limit_counts_the_log(site, monkeypatch):
    _, tool, folder = site
    monkeypatch.setattr(web_app, "DAILY_QUESTIONS", 2)
    today = web_app.time.strftime("%Y-%m-%dT%H:%M:%S")
    line = json.dumps({"time": today, "question": "q"}) + "\n"
    (folder / "log.jsonl").write_text(line * 2)
    app = web_app.create_app(tool, {}, folder / "log.jsonl", folder / "c.jsonl")
    assert ask(TestClient(app)).status_code == 429 and tool.calls == 0


def test_ai_errors_are_hidden_from_visitors(site):
    site[1].error = "error 400: secret internal detail"
    reply = ask(site[0])
    assert reply.status_code == 503 and "secret" not in reply.text


def test_topics_and_page(site):
    client = site[0]
    assert client.get("/api/topics").json()[0]["comments"] == 1
    assert client.get("/api/topics/fairness").json()[0]["quote"] == "be fair"
    assert client.get("/api/topics/nope").status_code == 404
    page = client.get("/")
    assert page.status_code == 200 and "GEMINI" not in page.text
    assert client.get("/web/krill.svg").status_code == 200
    assert client.get("/web/../.env").status_code == 404
    assert client.get("/web/%2e%2e/.gitignore").status_code == 404


class FakeCountries:
    def of(self, request):
        return request.headers.get("where", "")


@pytest.mark.parametrize("where, allowed", [
    ("CA", True), ("US", True), ("GB", False), ("DE", False), ("", False)])
def test_live_questions_depend_on_country(tmp_path, where, allowed):
    tool, question = FakeTool(), "Is this a saved question?"
    saved = {web_app.same(question): {"question": question, "answered": True}}
    app = web_app.create_app(tool, {}, tmp_path / "log.jsonl", tmp_path / "c.jsonl",
                             saved, FakeCountries())
    client = TestClient(app, headers={"where": where})
    assert client.get("/api/info").json() == {
        "comments": 3, "passages": 9, "live": allowed, "saved": [question]}
    assert ask(client).status_code == (200 if allowed else 403)
    assert tool.calls == int(allowed)
    assert ask(client, question).status_code == 200  # saved ones work everywhere
    assert tool.calls == int(allowed)


def test_country_lookup():
    pytest.importorskip("geoip2fast")
    find = web_app.Countries()

    class Request:
        def __init__(self, **headers):
            self.headers = {k.replace("_", "-"): v for k, v in headers.items()}

    assert find.of(Request(cf_ipcountry="ca")) == "CA"
    assert find.of(Request(cf_connecting_ip="81.2.69.142")) == "GB"
    assert find.of(Request(cf_connecting_ip="2607:f2c0::1")) == "CA"  # newer style
    assert find.of(Request(cf_ipcountry="XX", cf_connecting_ip="8.8.8.8")) == "US"
    for odd in ({}, {"cf_connecting_ip": "nonsense"}, {"cf_connecting_ip": "10.0.0.1"}):
        assert find.of(Request(**odd)) not in web_app.LIVE_COUNTRIES


def test_keyword_search_takes_over_when_embeddings_fail():
    class Down:
        def ask(self, question):
            raise web_app.SearchDown

    tool = web_app.Tool.__new__(web_app.Tool)
    tool.main, tool.backup = Down(), FakeTool()
    assert tool.ask("Does the backup work?")["answered"]
