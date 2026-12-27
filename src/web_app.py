"""The website: a small API plus the page in web/index.html.

    python src/web_app.py        then open http://127.0.0.1:8000

GET  /api/info            counts, saved questions, and whether live ones are allowed
POST /api/ask             {"question": "..."} -> answer with checked quotes
GET  /api/topics          topics with how many comments mention each
GET  /api/topics/{name}   quotes for one topic
"""
import copy
import json
import os
import re
import sys
import threading
import time
from collections import defaultdict, deque

import requests
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import fda_ask
from fda_ask import MARK, AskError, Assistant, tidy
from fda_extract import BASE, KEY
from fda_extract_passages import TOPICS
from fda_get_comments import DATA, ROOT
from fda_meaning_search import (MODEL, QUESTIONS, SIZE, MeaningSearch, as_question,
                                closeness, key_of, load, unit)

DAILY_QUESTIONS = 100  # new questions a day for everyone, so free limits last
PER_VISITOR, WINDOW = 10, 600  # questions one visitor may ask per 10 minutes
LONGEST = 300  # characters in a question
OPINIONS = DATA / "extract" / "v2-lite" / "opinions.jsonl"
CACHE = DATA / "web_answers.jsonl"  # repeated questions are answered from here
SAVED = DATA / "web_saved.jsonl"  # answers anyone may see, made by make_site.py

# Google's terms allow the free Gemini tier only for visitors outside the EEA,
# Switzerland and the UK, and only where Gemini is offered. So live questions are
# open to the countries listed here. Everyone else gets the saved answers.
ONLINE = os.getenv("RENDER") == "true"
LIVE_COUNTRIES = {"CA", "US", "IN", "AU", "NZ"}


class SearchDown(Exception):
    """The embedding service did not answer in time."""


class QuickMeaningSearch(MeaningSearch):
    """Embedding search that gives up quickly instead of waiting for free limits."""

    def __init__(self, ready):
        """Takes over the numbers from a search that is already loaded."""
        self.passages, self.vectors = ready.passages, ready.vectors
        self.known = load(QUESTIONS)

    def vector(self, question):
        text = as_question(question)
        if key_of(text) not in self.known:
            body = {"requests": [{"model": f"models/{MODEL}",
                                  "outputDimensionality": SIZE,
                                  "content": {"parts": [{"text": text}]}}]}
            try:
                r = requests.post(f"{BASE}/models/{MODEL}:batchEmbedContents", json=body,
                                  headers={"x-goog-api-key": KEY}, timeout=15)
                r.raise_for_status()
                self.known[key_of(text)] = unit(r.json()["embeddings"][0]["values"])
            except (requests.RequestException, ValueError, KeyError, IndexError):
                raise SearchDown from None
        return self.known[key_of(text)]

    def search(self, question, top=8):
        vector = self.vector(question)
        scored = sorted(((closeness(vector, v), i) for i, v in enumerate(self.vectors)),
                        key=lambda s: (-s[0], s[1]))
        return [(s, self.passages[i]) for s, i in scored[:top]]


class Tool:
    """Answers questions, using keyword search alone if embeddings are unavailable."""

    def __init__(self):
        self.main = Assistant()
        self.main.engines = [QuickMeaningSearch(e) if isinstance(e, MeaningSearch)
                             else e for e in self.main.engines]
        self.backup = copy.copy(self.main)  # shares the passages, to save memory
        self.backup.mode, self.backup.engines = "keyword", self.main.engines[:1]
        self.comments = len({p["comment"] for p in self.main.passages})
        self.passages = len(self.main.passages)

    def ask(self, question):
        try:
            return self.main.ask(question)
        except SearchDown:
            return self.backup.ask(question)


class Limits:
    """Counts questions in memory. The daily count is read back from the log."""

    def __init__(self, log):
        self.lock, self.visitors = threading.Lock(), defaultdict(deque)
        self.day, self.used = time.strftime("%Y-%m-%d"), 0
        if log.exists():
            with log.open(encoding="utf-8") as f:
                self.used = sum(f'"time": "{self.day}' in line[:40] for line in f)

    def problem(self, visitor):
        """Reserve one question. Returns a message if a limit is reached."""
        with self.lock:
            now, today = time.time(), time.strftime("%Y-%m-%d")
            if today != self.day:
                self.day, self.used = today, 0
                self.visitors.clear()
            recent = self.visitors[visitor]
            while recent and now - recent[0] > WINDOW:
                recent.popleft()
            if len(recent) >= PER_VISITOR:
                return "That's a lot of questions! Please wait a few minutes."
            if self.used >= DAILY_QUESTIONS:
                return ("Today's limit for new questions has been reached. The example "
                        "questions and the topics still work.")
            recent.append(now)
            self.used += 1
            return None


class Countries:
    """Finds a visitor's country. An unknown country is never allowed live questions."""

    def __init__(self):
        from geoip2fast import GeoIP2Fast  # only needed online
        self.table = GeoIP2Fast(geoip2fast_data_file="geoip2fast-ipv6.dat.gz")

    def of(self, request):
        given = request.headers.get("cf-ipcountry", "").upper()
        if given and given not in ("XX", "T1"):
            return given
        try:
            return self.table.lookup(request.headers.get("cf-connecting-ip", "")
                                     ).country_code or ""
        except Exception:  # an odd address must not break the page
            return ""


def visitor(request):
    """The visitor's address. Online, the direct connection is Render's own proxy."""
    direct = request.client.host if request.client else "?"
    return request.headers.get("cf-connecting-ip", direct) if ONLINE else direct


def link(comment):
    return f"https://www.regulations.gov/comment/{comment}"


def for_page(result):
    """Only what the page needs. Each mark like [2, 6] becomes a list of points."""
    points = [{"claim": p["claim"].replace(p["commenter"], tidy(p["commenter"])),
               "quote": p["quote"], "name": tidy(p["commenter"]),
               "url": link(p["comment"])} for p in result["points"]]
    parts, end = [], 0
    for mark in MARK.finditer(result["summary"]):
        parts.append({"text": result["summary"][end:mark.start()]})
        used = sorted({int(n) - 1 for n in mark[1].split(",")
                       if 1 <= int(n) <= len(points)})
        if used:
            parts.append({"points": used,
                          "sources": len({points[i]["name"] for i in used})})
        end = mark.end()
    parts.append({"text": result["summary"][end:]})
    return {"question": result["question"], "answered": result["answered"],
            "summary": [p for p in parts if p.get("points") or p.get("text")],
            "points": points, "sources": len({p["name"] for p in points}),
            "read": len(result["shown"]), "seconds": result["seconds"]}


def load_topics(path):
    """Topic name -> quotes. Gemini's own wording is left out on purpose."""
    topics = {name: [] for name in TOPICS}
    if path.exists():
        with path.open(encoding="utf-8") as f:
            for row in map(json.loads, f):
                if row["topic"] in topics and row.get("quote"):
                    topics[row["topic"]].append({
                        "name": tidy(row["commenter"].removeprefix("Comment from ")),
                        "quote": row["quote"], "url": link(row["comment"])})
    return {name: sorted(rows, key=lambda r: r["name"].casefold())
            for name, rows in topics.items() if rows}


class Question(BaseModel):
    question: str


def same(question):
    """Questions that differ only in capitals, spaces or end marks count as one."""
    return re.sub(r"\s+", " ", question).strip(" ?.!").casefold()


def read_answers(path):
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        return {row["key"]: row["answer"] for row in map(json.loads, f)
                if row["version"] == fda_ask.VERSION}


def create_app(tool, topics, log, cache_path, saved=None, countries=None):
    """countries is None on a laptop, where every question is allowed."""
    app = FastAPI(title="Testimony miner", docs_url="/api/docs", redoc_url=None)
    limits, saved = Limits(log), saved or {}
    cache = {**read_answers(cache_path), **saved}

    def live(request):
        return countries is None or countries.of(request) in LIVE_COUNTRIES

    def sorry(status, message):
        return JSONResponse({"message": message}, status)

    @app.middleware("http")
    async def safe_headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/", include_in_schema=False)
    def page():
        return FileResponse(ROOT / "web" / "index.html")

    app.mount("/web", StaticFiles(directory=ROOT / "web"))  # pictures

    @app.get("/api/info")
    def info(request: Request):
        return {"comments": tool.comments, "passages": tool.passages,
                "live": live(request), "saved": [a["question"] for a in saved.values()]}

    @app.post("/api/ask")
    def ask(body: Question, request: Request):
        question = re.sub(r"\s+", " ", body.question).strip()
        if len(question) < 8:
            return sorry(400, "Please type a full question.")
        if len(question) > LONGEST:
            return sorry(400, f"Please keep it under {LONGEST} characters.")
        key = same(question)
        if key in cache:
            return cache[key]
        if not live(request):
            return sorry(403, "New questions aren't available in your country yet. "
                              "The saved questions below all work.")
        problem = limits.problem(visitor(request))
        if problem:
            return sorry(429, problem)
        try:
            answer = for_page(tool.ask(question))
        except AskError as error:
            # Details stay in the terminal. Visitors get a plain message.
            print("Could not answer:", error)
            return sorry(503, "The AI service is busy or over its free limit. "
                              "Please try again later.")
        cache[key] = answer
        with cache_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"version": fda_ask.VERSION, "key": key,
                                "answer": answer}, ensure_ascii=False) + "\n")
        return answer

    @app.get("/api/topics")
    def topic_list():
        rows = [{"name": name, "about": TOPICS[name], "quotes": len(quotes),
                 "comments": len({q["url"] for q in quotes})}
                for name, quotes in topics.items()]
        return sorted(rows, key=lambda r: -r["comments"])

    @app.get("/api/topics/{name}")
    def topic(name: str):
        if name not in topics:
            return sorry(404, "No such topic.")
        return topics[name]

    return app


def main():
    print("Loading the comments...")
    try:
        tool = Tool()
    except AskError as error:
        sys.exit(str(error))
    if ONLINE:
        fda_ask.LONGEST_PAUSE = 8  # a visitor is waiting
    app = create_app(tool, load_topics(OPINIONS), fda_ask.LOG, CACHE,
                     read_answers(SAVED), Countries() if ONLINE else None)
    port = int(os.getenv("PORT", "8000"))
    print(f"Ready, using {tool.main.mode} search." + ("" if ONLINE else
          f" Open http://127.0.0.1:{port}\nPress Ctrl+C here to stop."), flush=True)
    uvicorn.run(app, host="0.0.0.0" if ONLINE else "127.0.0.1", port=port,
                log_level="warning")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
