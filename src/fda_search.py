"""Keyword search over the passages (BM25), written by hand. No AI involved.

    python src/fda_search.py "who should monitor drift"

How a passage earns points, for each word of the question it contains:
  - rare words count more than common ones          (rarity)
  - repeats help, but less and less each time       (K)
  - a long passage gets less credit for each match  (B)
"""
import json
import math
import re
import sys
import textwrap
from collections import Counter

from fda_get_comments import DATA

K = 1.5   # how much repeated words help
B = 0.75  # how strongly long passages are marked down

IGNORE = set("""a about all also an and any are as at be been being but by can could
did do does for from had has have how i if in into is it its may might more most
must no not of on or our shall should so some such than that the their them then
there these they this those to was we were what when where which who whom whose why
will with would you your""".split())


def stem(word):
    """Trim common endings so 'monitors' and 'monitoring' both match 'monitor'."""
    for ending in ("ings", "ing", "edly", "ed", "ies", "es", "s", "ly"):
        if word.endswith(ending) and len(word) - len(ending) >= 4:
            if ending == "s" and word.endswith(("ss", "us", "is")):
                break
            word = word[:-len(ending)] + ("y" if ending == "ies" else "")
            break
    return word[:-1] if word.endswith("e") and len(word) > 4 else word


def words(text):
    found = re.findall(r"[a-z0-9]+", text.lower())
    return [stem(w) for w in found if w not in IGNORE]


class KeywordSearch:
    def __init__(self, passages):
        self.passages = passages
        self.counts = [Counter(words(p["text"])) for p in passages]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.average = sum(self.lengths) / len(passages)
        self.containing = Counter(w for c in self.counts for w in c)

    def rarity(self, word):
        n, has = len(self.passages), self.containing[word]
        return math.log(1 + (n - has + 0.5) / (has + 0.5))

    def score(self, question_words, i):
        total = 0.0
        for w in question_words:
            times = self.counts[i][w]
            if times:
                size = 1 - B + B * self.lengths[i] / self.average
                total += self.rarity(w) * times * (K + 1) / (times + K * size)
        return total

    def search(self, question, top=8):
        """The best passages as (score, passage), highest score first."""
        wanted = set(words(question))
        scored = [(self.score(wanted, i), i) for i in range(len(self.passages))]
        scored = sorted((s for s in scored if s[0] > 0), key=lambda s: (-s[0], s[1]))
        return [(s, self.passages[i]) for s, i in scored[:top]]


def load_passages():
    source = DATA / "passages.jsonl"
    if not source.exists():
        sys.exit("passages.jsonl is missing. Run fda_passages.py first.")
    with source.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def main():
    question = " ".join(sys.argv[1:]).strip()
    if not question:
        sys.exit('Add a question, for example: "who should monitor drift"')
    engine = KeywordSearch(load_passages())
    wanted = sorted(set(words(question)))
    print("Searching for: " + ", ".join(
        f"{w} (in {engine.containing[w]} passages)" for w in wanted))
    results = engine.search(question)
    if not results:
        print("Nothing found.")
    for n, (score, p) in enumerate(results, 1):
        print(f"\n{n}. score {score:.1f} | {p['commenter']} | {p['id']}")
        print(textwrap.fill(p["text"], 90, initial_indent="   ",
                            subsequent_indent="   "))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
