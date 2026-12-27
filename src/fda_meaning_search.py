"""Search by meaning (embeddings), shown next to keyword search.

    python src/fda_meaning_search.py --build            once, to prepare
    python src/fda_meaning_search.py "who should monitor drift"

An embedding model turns a text into a list of numbers that stands for its
meaning. Texts with similar meanings get similar lists. We store one list per
passage, make one for the question, and rank passages by how close they are.
"""
import argparse
import hashlib
import json
import math
import sys
import textwrap
import time
from datetime import datetime, timedelta, timezone
from operator import mul

import requests

from fda_extract import BASE, KEY
from fda_extract_passages import next_daily_reset, seconds_asked, wait_until
from fda_get_comments import DATA
from fda_search import KeywordSearch, load_passages

MODEL = "gemini-embedding-2"
SIZE = 768  # numbers per text
BATCH = 40  # passages per request
GAP = 30  # seconds between requests, to stay under free per-minute limits
STORE = DATA / "embeddings.jsonl"
QUESTIONS = DATA / "embeddings_questions.jsonl"


def as_passage(text):
    return f"title: none | text: {text}"


def as_question(text):
    return f"task: search result | query: {text}"


def key_of(text):
    """A short fingerprint, so a changed text is never matched to old numbers."""
    return hashlib.sha256(f"{MODEL}|{SIZE}|{text}".encode()).hexdigest()[:24]


def unit(vector):
    """Scale a list of numbers to length 1, so only its direction matters."""
    length = math.sqrt(sum(map(mul, vector, vector)))
    return [x / length for x in vector]


def closeness(a, b):
    """Cosine similarity: 1 means same direction, about 0 means unrelated."""
    return sum(map(mul, a, b))


def load(path):
    if not path.exists():
        return {}
    found = {}
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                row = json.loads(line)
                found[row["key"]] = row["vector"]
            except (ValueError, KeyError):
                pass  # a half-written last line, from an interrupted run
    return found


def embed(texts):
    """Ask the model for one list of numbers per text. Waits out free limits."""
    if not KEY:
        sys.exit("No GEMINI_API_KEY found. Add it to .env and save the file.")
    body = {"requests": [{"model": f"models/{MODEL}", "outputDimensionality": SIZE,
                          "content": {"parts": [{"text": t}]}} for t in texts]}
    failures = short_waits = 0
    while True:
        problem = "no answer from the server"
        try:
            r = requests.post(f"{BASE}/models/{MODEL}:batchEmbedContents", json=body,
                              headers={"x-goog-api-key": KEY}, timeout=120)
        except (requests.ConnectionError, requests.Timeout):
            r = None
        if r is not None and r.status_code == 200:
            vectors = [e["values"] for e in r.json().get("embeddings", [])]
            if len(vectors) == len(texts):
                return [[round(x, 6) for x in unit(v)] for v in vectors]
            sys.exit(f"Expected {len(texts)} results but got {len(vectors)}.")
        if r is not None:
            try:
                error = r.json()["error"]
                message = error.get("message", "")
            except (ValueError, KeyError, TypeError, AttributeError):
                error, message = {}, r.text
            problem = f"error {r.status_code}: {message[:300]}"
            if r.status_code == 429:
                if "PerDay" in r.text or short_waits >= 5:
                    wait_until(next_daily_reset(), "Today's free limit is used up.")
                    short_waits = 0
                else:
                    short_waits += 1
                    wait_until(datetime.now(timezone.utc) + timedelta(
                        seconds=seconds_asked(error) + 5),
                        "Short pause for the per-minute limit.")
                continue
            if r.status_code < 500:
                sys.exit(f"Stopped: {problem}")
        failures += 1
        if failures == 5:
            sys.exit(f"Stopped: {problem}. Finished work is saved.")
        time.sleep(5 * 2 ** failures)


def add(path, texts):
    """Embed texts and save them straight away."""
    vectors = embed(texts)
    with path.open("a", encoding="utf-8") as f:
        for text, vector in zip(texts, vectors):
            f.write(json.dumps({"key": key_of(text), "vector": vector}) + "\n")
    return vectors


def build(passages):
    have = load(STORE)
    texts = list(dict.fromkeys(as_passage(p["text"]) for p in passages))
    todo = [t for t in texts if key_of(t) not in have]
    print(f"{len(texts) - len(todo):,} passages ready, {len(todo):,} to do")
    if STORE.exists() and STORE.stat().st_size:  # repair an interrupted last line
        with STORE.open("rb+") as f:
            f.seek(-1, 2)
            if f.read(1) != b"\n":
                f.write(b"\n")
    try:
        for i in range(0, len(todo), BATCH):
            add(STORE, todo[i:i + BATCH])
            done = min(i + BATCH, len(todo))
            print(f"\rPrepared {done:,} of {len(todo):,}", end="", flush=True)
            if done < len(todo):
                time.sleep(GAP)
    except KeyboardInterrupt:
        sys.exit("\nStopped by you. Finished work is saved.")
    print("\nReady to search.")


class MeaningSearch:
    def __init__(self, passages):
        have = load(STORE)
        self.passages = passages
        self.vectors = [have.get(key_of(as_passage(p["text"]))) for p in passages]
        missing = sum(v is None for v in self.vectors)
        if missing:
            sys.exit(f"{missing:,} passages are not prepared yet. Run this first:\n"
                     "  .\\.venv\\Scripts\\python.exe src\\fda_meaning_search.py --build")

    def search(self, question, top=8):
        """The best passages as (closeness, passage), closest first."""
        text = as_question(question)
        vector = load(QUESTIONS).get(key_of(text)) or add(QUESTIONS, [text])[0]
        scored = sorted(((closeness(vector, v), i)
                         for i, v in enumerate(self.vectors)),
                        key=lambda s: (-s[0], s[1]))
        return [(s, self.passages[i]) for s, i in scored[:top]]


def show(title, results, other_ids):
    print(f"\n{'=' * 90}\n{title}\n{'=' * 90}")
    if not results:
        print("Nothing found.")
    for n, (score, p) in enumerate(results, 1):
        both = " | FOUND BY BOTH" if p["id"] in other_ids else ""
        print(f"\n{n}. {score:.2f} | {p['commenter']} | {p['id']}{both}")
        print(textwrap.fill(p["text"], 90, initial_indent="   ",
                            subsequent_indent="   "))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("question", nargs="*")
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--top", type=int, default=5)
    args = parser.parse_args()
    passages = load_passages()
    if args.build:
        build(passages)
        return
    question = " ".join(args.question).strip()
    if not question:
        sys.exit('Add a question, for example: "who should monitor drift"')
    by_meaning = MeaningSearch(passages).search(question, args.top)
    by_word = KeywordSearch(passages).search(question, args.top)
    show("KEYWORD SEARCH", by_word, {p["id"] for _, p in by_meaning})
    show("MEANING SEARCH", by_meaning, {p["id"] for _, p in by_word})


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
