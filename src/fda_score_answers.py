"""Add up the reviewer's scores for the answers.

    python src/fda_score_answers.py

Reads my_answer_scores.xlsx and, once it exists, the newest summary scores.
"""
import json
import sys
from collections import Counter

from openpyxl import load_workbook

from fda_ask import VERSION
from fda_compare_labels import interval
from fda_get_comments import save
from fda_test_questions import ANSWER_FILE, ANSWERABLE, FOLDER


def read(path, tab, columns):
    """Rows of the chosen columns, with marks tidied."""
    sheet = load_workbook(path, data_only=True)[tab]
    return [[sheet[f"{c}{r}"].value for c in columns]
            for r in range(4, sheet.max_row + 1) if sheet[f"A{r}"].value is not None]


def tally(title, marks, allowed, report):
    """Print the count and share of each mark, with a range for the first."""
    marks = [str(m or "empty").strip() for m in marks]
    wrong = sorted(set(marks) - set(allowed))
    if wrong:
        sys.exit(f"{title}: expected {', '.join(allowed)} but found {', '.join(wrong)}")
    count, total = Counter(marks), len(marks)
    low, high = interval(count[allowed[0]], total)
    print(f"{title}\n  " + ", ".join(f"{m} {count[m]}" for m in allowed)
          + f"   ->  {allowed[0]} {count[allowed[0]]} of {total} = "
          f"{count[allowed[0]] / total:.0%} (likely range {low:.0%} to {high:.0%})\n")
    report[title] = {"counts": dict(count), "total": total, "range": [low, high]}


def main():
    report = {}
    tally("Quote supports the claim", [m for _, m in read(ANSWER_FILE, "1 Points", "AE")],
          ("Fully", "Partly", "No"), report)
    answers = read(ANSWER_FILE, "2 Answers", "ADEF")
    real = [a for a in answers if int(a[0]) <= len(ANSWERABLE)]
    other = [a for a in answers if int(a[0]) > len(ANSWERABLE)]
    tally("Right to answer (questions the comments cover)", [a[1] for a in real],
          ("Yes", "No"), report)
    tally("Right to refuse (questions they don't cover)", [a[1] for a in other],
          ("Yes", "No"), report)
    tally("Summary matches the points, first version", [a[2] for a in real if a[2]],
          ("Yes", "Partly", "No"), report)
    tally("Useful, first version", [a[3] for a in real if a[3]],
          ("Good", "OK", "Poor"), report)
    new = FOLDER / f"my_summary_scores_{VERSION}.xlsx"
    if new.exists():
        rows = read(new, "Summaries", "AEF")
        tally("Summary matches the points, new version", [r[1] for r in rows],
              ("Yes", "Partly", "No"), report)
        tally("Useful, new version", [r[2] for r in rows], ("Good", "OK", "Poor"),
              report)
    save(FOLDER / "answer_results.json", json.dumps(report, indent=1).encode("utf-8"))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
