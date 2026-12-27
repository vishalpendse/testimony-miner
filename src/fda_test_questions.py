"""Test the question tool on 20 fixed questions, in two stages.

    python src/fda_test_questions.py                  stage 1: compare the searches
    python src/fda_test_questions.py --answers MODE   stage 2: judge the answers

Stage 1 takes the top 3 passages from each kind of search for the 15 answerable
questions, pools and shuffles them, and hides which search found them.
Stage 2 answers all 20 questions with the search chosen after stage 1. MODE is
keyword, meaning or both. Finished work is saved, so it can be stopped and rerun.

Decided before seeing any results:
  - main measure: the share of a search's top 3 passages marked Yes
  - keyword search is kept unless another search beats it by 10 points or more
    AND does better on more questions than it does worse
"""
import argparse
import json
import math
import random
import sys

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from fda_ask import VERSION, AskError, Assistant
from fda_get_comments import DATA, save
from fda_make_labels import BOX, DARK, FILL, FONT, put

ANSWERABLE = [
    "What do commenters say about predetermined change control plans?",
    "What do commenters think of the EU AI Act?",
    "What is said about alert fatigue?",
    "Why might accuracy alone be a poor way to judge an AI device?",
    "What should cause a device to get a closer look?",
    "How can we tell if AI works worse for some groups of patients?",
    "What makes it hard to share data between hospitals?",
    "What should happen when a company updates its AI model?",
    "What do nursing organisations want?",
    "What do radiology groups recommend?",
    "Why do some companies prefer flexible rules?",
    "Should monitoring be done by people or by automated systems?",
    "Should low-risk AI devices be monitored less?",
    "Should there be a national registry for AI devices?",
    "What training should clinicians get before using AI?",
]
REFUSE = [
    "How much does the FDA charge to review an AI device?",
    "Which AI device has caused the most deaths?",
    "What salary should staff who monitor AI be paid?",
    "Should the FDA ban AI in prosthetic legs?",
    "Who won the 2024 World Series?",
]
TOP = 3  # passages judged from each kind of search
MODES = ["keyword", "meaning", "both"]
FOLDER = DATA / "checks"
PASSAGE_FILE = FOLDER / "my_passage_scores.xlsx"
ANSWER_FILE = FOLDER / "my_answer_scores.xlsx"


def saved(name):
    path = FOLDER / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def store(name, data):
    save(FOLDER / f"{name}.json",
         json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))


def run_searches():
    """The top passages from each search, for every answerable question."""
    name, done = "test_searches", saved("test_searches")
    helpers = {m: Assistant(m) for m in MODES}
    for n, q in enumerate(ANSWERABLE, 1):
        if q in done:
            continue
        print(f"\r{n} of {len(ANSWERABLE)}: {q[:60]:<60}", end="", flush=True)
        # The plain ranking of each search, before any limit per commenter.
        done[q] = {m: [p["id"] for _, p in helpers[m].engines[0].search(q, TOP)]
                   for m in ("keyword", "meaning")}
        done[q]["both"] = [p["id"] for p in helpers["both"].find(q, TOP)]
        store(name, done)
    print()
    return done, helpers["both"].passages


def run_answers(mode):
    """One answer per question, using the chosen search."""
    name = f"test_answers_{VERSION}_{mode}"
    done, helper = saved(name), Assistant(mode)
    for n, q in enumerate(ANSWERABLE + REFUSE, 1):
        if q not in done:
            print(f"\r{n} of {len(ANSWERABLE + REFUSE)}: {q[:60]:<60}", end="",
                  flush=True)
            done[q] = helper.ask(q)
            store(name, done)
    print()
    return done


def table(wb, title, note, headers, rows, choices):
    """A sheet with a header row and yellow cells to fill in."""
    ws = wb.create_sheet(title)
    ws.sheet_view.showGridLines = False
    put(ws, "A1", note, bold=True, size=12, wrap=False)
    letters = "ABCDEFGHIJ"[:len(headers)]
    first, last = 4, 3 + len(rows)
    score = next(c for c, (_, _, fillable) in zip(letters, headers) if fillable)
    ws["A2"] = f'="Done: "&COUNTA({score}{first}:{score}{last})&" of {len(rows)}"'
    ws["A2"].font = Font(name=FONT, size=11)
    for col, (name, width, _) in zip(letters, headers):
        put(ws, f"{col}3", name, bold=True, color="FFFFFF", fill=DARK, center=True)
        ws.column_dimensions[col].width = width
    ws.row_dimensions[3].height = 34
    for r, row in enumerate(rows, first):
        tallest = 1
        for col, value, (_, width, fillable) in zip(letters, row, headers):
            is_link = isinstance(value, str) and value.startswith("https://")
            c = put(ws, f"{col}{r}", "Open" if is_link else value,
                    fill=FILL if fillable else None, center=fillable or is_link)
            if isinstance(value, str) and not is_link:
                c.data_type = "s"
                tallest = max(tallest, sum(math.ceil((len(line) + 1) / (width * 0.95))
                                           for line in value.split("\n")))
            if is_link:
                c.hyperlink = value
                c.font = Font(name=FONT, size=11, color="0563C1", underline="single")
            c.border = BOX
        ws.row_dimensions[r].height = min(400, max(34, tallest * 15 + 8))
    for col, options in choices.items():
        rule = DataValidation(type="list", formula1=f'"{options}"', allow_blank=True)
        rule.showErrorMessage, rule.error = True, "Please choose from the list."
        ws.add_data_validation(rule)
        rule.add(f"{col}{first}:{col}{last}")
    ws.freeze_panes = "B4"
    ws.sheet_view.zoomScale = 90
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    return ws


def start(guide):
    """A new workbook whose first tab explains how to score."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Start here"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 14, 108
    put(ws, "A1", "How to score", bold=True, size=16, wrap=False)
    guide = guide + [("Rules", "Fill in the yellow cells only. Go with your first "
                               "honest reading.")]
    for r, (name, text) in enumerate(guide, 3):
        put(ws, f"A{r}", name, bold=True)
        put(ws, f"B{r}", text)
        ws.row_dimensions[r].height = math.ceil(len(text) / 100) * 16 + 10
    return wb


def passage_file(done, passages):
    by_id = {p["id"]: p for p in passages}
    mix, found = random.Random(11), []
    for n, q in enumerate(ANSWERABLE, 1):
        pool = sorted({i for ids in done[q].values() for i in ids})
        mix.shuffle(pool)
        found += [[n, q, by_id[i]["commenter"].removeprefix("Comment from ") + ":\n"
                   + by_id[i]["text"], None, None, i] for i in pool]
    wb = start([
        ("Question", "Would this passage help someone answer the question?"),
        ("Yes", "It answers at least part of the question."),
        ("Partly", "It is related and somewhat useful, but does not really answer."),
        ("No", "It only shares the subject or some of the words."),
        ("Hidden", "Passages are in random order and the file does not say which "
                   "search found them. Please don't try to work it out.")])
    table(wb, "Passages", "Would this passage help answer the question?",
          [("Q", 6, 0), ("Question", 34, 0), ("Passage", 92, 0), ("Helps?", 12, 1),
           ("Notes", 28, 1), ("Passage ID", 27, 0)], found, {"D": "Yes,Partly,No"})
    wb.save(PASSAGE_FILE)
    print(f"Saved {PASSAGE_FILE}\nTo score: {len(found)} passages")


def answer_file(done):
    points, answers = [], []
    # Shuffled, so refusals are not all at the end.
    order = list(enumerate(ANSWERABLE + REFUSE, 1))
    random.Random(12).shuffle(order)
    for n, q in order:
        a = done[q]
        text = "The comments I found don't answer this question."
        if a["answered"]:
            text = "SUMMARY: " + a["summary"] + "\n" + "\n".join(
                f"{k}. {p['claim']}" for k, p in enumerate(a["points"], 1))
        answers.append([n, q, text, None, None, None, None])
        points += [[f"{n}.{k}", q, p["claim"], p["quote"], None, None,
                    f"https://www.regulations.gov/comment/{p['comment']}"]
                   for k, p in enumerate(a["points"], 1)]
    wb = start([
        ("Tab 1", "Points. Does the QUOTE support the CLAIM? Fully = everything in the "
                  "claim is in the quote. Partly = the claim adds something the quote "
                  "does not say. No = the quote does not support it."),
        ("Tab 2", "Answers. Right to answer or refuse? Yes if it answered a question "
                  "the comments cover, or refused one they don't. Summary matches the "
                  "points? Check that it adds nothing and gets agreement or "
                  "disagreement right. Leave it empty for refusals. Useful? Your "
                  "overall view."),
        ("Example", "Claim: 'Org X wants yearly audits by the FDA.' Quote: 'devices "
                    "should be audited every year'. Score: Partly, because the quote "
                    "does not say who does the audit. (Invented.)")])
    table(wb, "1 Points", "Does the quote support the claim?",
          [("No.", 7, 0), ("Question", 32, 0), ("Claim (AI)", 48, 0),
           ("Quote (checked)", 60, 0), ("Supported?", 13, 1), ("Notes", 28, 1),
           ("Original", 11, 0)], points, {"E": "Fully,Partly,No"})
    table(wb, "2 Answers", "Judge the whole answer.",
          [("Q", 6, 0), ("Question", 34, 0), ("Answer", 86, 0),
           ("Right to answer\nor refuse?", 17, 1), ("Summary matches\nthe points?", 18, 1),
           ("Useful?", 11, 1), ("Notes", 28, 1)], answers,
          {"D": "Yes,No", "E": "Yes,Partly,No", "F": "Good,OK,Poor"})
    wb.save(ANSWER_FILE)
    print(f"Saved {ANSWER_FILE}\nTo score: {len(points)} points, {len(answers)} answers")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--answers", choices=MODES)
    mode = parser.parse_args().answers
    FOLDER.mkdir(parents=True, exist_ok=True)
    file = ANSWER_FILE if mode else PASSAGE_FILE
    if file.exists():
        sys.exit(f"{file} already exists, so nothing was changed.\n"
                 "Rename or move it first if you really want a new one.")
    try:
        if mode:
            answer_file(run_answers(mode))
        else:
            passage_file(*run_searches())
    except AskError as error:
        sys.exit(f"\n{error}\nFinished questions are saved. Run this again later.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
