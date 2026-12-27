"""Rewrite only the summaries, using the points that were already scored.

    python src/fda_test_summaries.py

The points stay exactly the same, so the only thing that changes between the two
sets of scores is how the summary is written. Finished work is saved.
"""
import json
import random
import sys

from fda_ask import VERSION, AskError, summarise, with_counts
from fda_test_questions import ANSWERABLE, FOLDER, saved, start, store, table

OLD = "test_answers_a2_both"
NEW = f"test_summaries_{VERSION}"
SCORES = FOLDER / f"my_summary_scores_{VERSION}.xlsx"


def main():
    if SCORES.exists():
        sys.exit(f"{SCORES} already exists, so nothing was changed.\n"
                 "Rename or move it first if you really want a new one.")
    answers, done = saved(OLD), saved(NEW)
    if not answers:
        sys.exit(f"Can't find {OLD}.json in {FOLDER}")
    try:
        for n, q in enumerate(ANSWERABLE, 1):
            if q not in done:
                print(f"\r{n} of {len(ANSWERABLE)}: {q[:60]:<60}", end="", flush=True)
                text, tokens = summarise(q, answers[q]["points"])
                done[q] = {"summary": text, "tokens": tokens}
                store(NEW, done)
    except AskError as error:
        sys.exit(f"\n{error}\nFinished summaries are saved. Run this again later.")
    print()

    order = list(enumerate(ANSWERABLE, 1))
    random.Random(13).shuffle(order)
    rows = []
    for n, q in order:
        points = "\n".join(f"{k}. {p['claim']}"
                           for k, p in enumerate(answers[q]["points"], 1))
        rows.append([n, q, with_counts(done[q]["summary"], answers[q]["points"], True),
                     points, None, None, None])
    wb = start([
        ("Task", "Compare each NEW summary with the points next to it. The points are "
                 "the ones you already scored."),
        ("Matches?", "Yes = everything in the summary is in the points. Partly = it "
                     "adds something, overstates, or gets part of it wrong. No = it "
                     "says something different. The brackets show which "
                     "points each part came from."),
        ("Useful?", "Good, OK or Poor for the whole answer, as if you had asked the "
                    "question on a website.")])
    table(wb, "Summaries", "Is everything in the summary also in the points?",
          [("Q", 6, 0), ("Question", 30, 0), ("New summary", 58, 0), ("Points", 78, 0),
           ("Matches?", 13, 1), ("Useful?", 11, 1), ("Notes", 28, 1)], rows,
          {"E": "Yes,Partly,No", "F": "Good,OK,Poor"})
    wb.save(SCORES)
    print(f"Saved {SCORES}\nTo score: {len(rows)} summaries")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
