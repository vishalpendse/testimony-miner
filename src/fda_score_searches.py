"""Work out which search found the most useful passages.

    python src/fda_score_searches.py

Reads the reviewer's marks in my_passage_scores.xlsx and applies the rule that was written
in fda_test_questions.py before there were any results.
"""
import json
import sys
from collections import Counter

from openpyxl import load_workbook

from fda_compare_labels import interval
from fda_get_comments import save
from fda_test_questions import ANSWERABLE, FOLDER, MODES, PASSAGE_FILE, TOP

NAMES = {"keyword": "Keyword", "meaning": "Embedding", "both": "Both combined"}
LEAD = 10  # points another search must win by to replace keyword


def read_marks():
    """The mark for every (question number, passage ID)."""
    sheet = load_workbook(PASSAGE_FILE, data_only=True)["Passages"]
    marks, problems = {}, []
    for row in range(4, sheet.max_row + 1):
        question, mark, pid = (sheet[f"{c}{row}"].value for c in "ADF")
        if question is None and pid is None:
            continue
        mark = str(mark or "").strip().capitalize()
        if mark not in ("Yes", "Partly", "No"):
            problems.append(f"  row {row}: {mark or 'empty'}")
        marks[int(question), pid] = mark
    if problems:
        sys.exit("These rows need Yes, Partly or No in the Helps? column:\n"
                 + "\n".join(problems))
    return marks


def versus(a, b, yes):
    """How many questions search a did better and worse on than search b."""
    pairs = list(zip(yes[a], yes[b]))
    return sum(x > y for x, y in pairs), sum(x < y for x, y in pairs)


def choose(yes, slots):
    """Apply the rule. Returns the chosen search."""
    total = {m: sum(yes[m]) for m in MODES}
    passed = []
    for m in ("both", "meaning"):  # a tie between these two goes to both
        better, worse = versus(m, "keyword", yes)
        lead = 100 * (total[m] - total["keyword"]) / slots
        ok = lead >= LEAD and better > worse
        print(f"  {NAMES[m]} against keyword: {lead:+.0f} points, better on {better} "
              f"questions, worse on {worse}: {'passes' if ok else 'does not pass'}")
        if ok:
            passed.append(m)
    return max(passed, key=total.get) if passed else "keyword"


def main():
    if not PASSAGE_FILE.exists():
        sys.exit(f"Can't find {PASSAGE_FILE}")
    marks = read_marks()
    found = json.loads((FOLDER / "test_searches.json").read_text(encoding="utf-8"))
    for n, q in enumerate(ANSWERABLE, 1):
        for m in MODES:
            missing = [i for i in found[q][m] if (n, i) not in marks]
            if missing:
                sys.exit(f"Question {n}: no mark for {missing}. Was a row removed?")

    given = Counter(marks.values())
    print(f"Marks read: {len(marks)} (" + ", ".join(
        f"{given[x]} {x}" for x in ("Yes", "Partly", "No")) + ")")

    slots = TOP * len(ANSWERABLE)  # a search that finds fewer than 3 loses those
    yes = {m: [] for m in MODES}
    print("\nSearch          Marked Yes        Likely range   Yes or Partly   "
          "Questions with a Yes")
    summary = {}
    for m in MODES:
        got = [[marks[n, i] for i in found[q][m]] for n, q in enumerate(ANSWERABLE, 1)]
        yes[m] = [g.count("Yes") for g in got]
        size, hits = slots, sum(yes[m])
        partly = hits + sum(g.count("Partly") for g in got)
        low, high = interval(hits, size)
        some = sum(y > 0 for y in yes[m])
        print(f"{NAMES[m]:<15} {hits:>2} of {size} = {hits / size:>4.0%}   "
              f"{low:.0%} to {high:.0%}     {partly:>2} = {partly / size:>4.0%}       "
              f"{some} of {len(got)}")
        summary[m] = {"yes": hits, "partly_or_yes": partly, "shown": size,
                      "range": [low, high], "questions_with_yes": some,
                      "yes_per_question": yes[m]}

    print("\nYes marks per question (out of 3)\n Q  Keyword  Embedding  Both")
    for n, q in enumerate(ANSWERABLE):
        print(f"{n + 1:>2}  {yes['keyword'][n]:^7}  {yes['meaning'][n]:^9}  "
              f"{yes['both'][n]:^4}  {q}")

    print("\nThe rule")
    winner = choose(yes, slots)
    # Only the combined search limits passages per commenter, so show whether
    # that limit could have mattered.
    alone = {m: sum(len(found[q][m]) == 3
                    and len({i.rsplit("-p", 1)[0] for i in found[q][m]}) == 1
                    for q in ANSWERABLE) for m in ("keyword", "meaning")}
    print("\nQuestions where all 3 passages came from one comment: "
          f"keyword {alone['keyword']}, embedding {alone['meaning']}")
    summary.update(winner=winner, marks=dict(given), one_comment=alone)
    save(FOLDER / "search_results.json", json.dumps(summary, indent=1).encode("utf-8"))
    print(f"\nChosen search: {NAMES[winner].upper()}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
