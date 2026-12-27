"""Make the Excel file for labelling passages by hand, without the AI's answers.

    python src/fda_make_labels.py

It picks 50 commenters at random whose letters the reviewer has not read, and one
random passage from each, so no long letter dominates. Five practice passages come
from letters already read. A file that may be filled in is never overwritten.
"""
import json
import math
import random
import sys

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

from fda_extract_passages import TOPICS
from fda_get_comments import DATA
from fda_search import load_passages

COUNT, PRACTICE, SEED = 50, 5, 7
FOLDER = DATA / "checks"
FILE = FOLDER / "my_labels.xlsx"

EXAMPLES = {  # invented for this guide, not taken from any comment
    "performance metrics": "Report sensitivity as well as overall accuracy.",
    "evaluation methods": "Compare the tool with usual care in real clinics.",
    "data sources and quality": "Build a shared registry of device results.",
    "drift, updates and response": "Retrain or withdraw a model once accuracy falls.",
    "people using AI": "Train nurses to question the tool's advice.",
    "who is responsible": "Manufacturers, not clinics, should do the monitoring.",
    "standards and certification": "Require testing by an accredited outside lab.",
    "regulatory approach": "Match the rules to how risky the device is.",
    "cost and support": "Rural hospitals need funding to do this.",
    "transparency": "Tell patients when AI helped make a decision.",
    "fairness": "Check results separately for each age group.",
    "privacy and security": "Remove names before device data is shared.",
    "other": "A clear opinion that fits none of the topics above.",
}
FONT = "Arial"
DARK, FILL, LINE = "1F3A4D", "FFF9DB", "C9CED3"
SIDE = Side(style="thin", color=LINE)
BOX = Border(left=SIDE, right=SIDE, top=SIDE, bottom=SIDE)
HEADERS = [("No.", 6), ("Passage", 88), ("Opinion?", 12), ("Main topic", 27),
           ("Second topic\n(only if needed)", 27), ("Unsure?", 10), ("Notes", 34),
           ("Original", 11), ("Passage ID", 27)]


def put(ws, cell, value, bold=False, size=11, color="222222", fill=None,
        wrap=True, center=False):
    c = ws[cell]
    # Text starting with "=" must stay text, or Excel would treat it as a formula.
    c.value = value
    c.font = Font(name=FONT, bold=bold, size=size, color=color)
    c.alignment = Alignment(wrap_text=wrap, vertical="center" if center else "top",
                            horizontal="center" if center else "left")
    if fill:
        c.fill = PatternFill("solid", fgColor=fill)
    return c


def label_sheet(wb, title, rows, note):
    ws = wb.create_sheet(title)
    put(ws, "A1", note, bold=True, size=12, wrap=False)
    first, last = 4, 3 + len(rows)
    ws["A2"] = (f'="Done: "&COUNTA(C{first}:C{last})&" of {len(rows)}"')
    ws["A2"].font = Font(name=FONT, size=11, color="222222")
    for i, (name, width) in enumerate(HEADERS):
        col = "ABCDEFGHI"[i]
        put(ws, f"{col}3", name, bold=True, color="FFFFFF", fill=DARK, center=True)
        ws.column_dimensions[col].width = width
    ws.row_dimensions[3].height = 34
    for n, p in enumerate(rows, 1):
        r = n + 3
        put(ws, f"A{r}", n, center=True)
        passage = put(ws, f"B{r}", p["text"])
        passage.data_type = "s"
        for col in "CDEF":
            put(ws, f"{col}{r}", None, fill=FILL, center=True)
        put(ws, f"G{r}", None, fill=FILL)
        link = put(ws, f"H{r}", "Open", color="0563C1", center=True)
        link.hyperlink = f"https://www.regulations.gov/comment/{p['comment']}"
        link.font = Font(name=FONT, size=11, color="0563C1", underline="single")
        put(ws, f"I{r}", p["id"], size=9, color="666666", center=True)
        for col in "ABCDEFGHI":
            ws[f"{col}{r}"].border = BOX
        lines = math.ceil(len(p["text"]) / 84) + 1
        ws.row_dimensions[r].height = min(400, max(48, lines * 15))
    topics = f"=Topics!$A$4:$A${3 + len(TOPICS)}"
    for source, area in (('"Yes,No"', f"C{first}:C{last}"),
                         (topics, f"D{first}:E{last}"), ('"Yes"', f"F{first}:F{last}")):
        rule = DataValidation(type="list", formula1=source, allow_blank=True)
        rule.showErrorMessage = True
        rule.error = "Please choose from the list."
        ws.add_data_validation(rule)
        rule.add(area)
    # Red: a topic is missing after "Yes", or filled in after "No".
    ws.conditional_formatting.add(f"D{first}:D{last}", FormulaRule(
        formula=[f'OR(AND($C{first}="Yes",$D{first}=""),'
                 f'AND($C{first}<>"Yes",$D{first}<>""))'],
        fill=PatternFill("solid", bgColor="F6C7C0")))
    ws.freeze_panes = "C4"
    ws.sheet_view.zoomScale = 90
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def main():
    if FILE.exists():
        sys.exit(f"{FILE} already exists, so nothing was changed.\n"
                 "Rename or move it first if you really want a new one.")
    passages = load_passages()
    chosen = DATA / "reading_ids.json"
    read = set(json.loads(chosen.read_text(encoding="utf-8"))) \
        if chosen.exists() else set()
    unread = {}
    for p in passages:
        if p["comment"] not in read and len(p["text"].split()) >= 30:
            unread.setdefault(p["comment"], []).append(p)
    practice_pool = [p for p in passages
                     if p["comment"] in read and len(p["text"].split()) >= 60]
    if len(unread) < COUNT or len(practice_pool) < PRACTICE:
        sys.exit("Not enough passages to choose from. Check passages.jsonl.")
    pick = random.Random(SEED)
    test = [pick.choice(unread[c]) for c in pick.sample(sorted(unread), COUNT)]
    practice = pick.sample(practice_pool, PRACTICE)

    wb = Workbook()
    ws = wb.active
    ws.title = "Start here"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 4
    ws.column_dimensions["B"].width = 104
    put(ws, "A1", "How to label the passages", bold=True, size=16, wrap=False)
    steps = [
        ("Fill in the yellow cells only. Start with the Practice tab, then do Label.", 1),
        ("Read the passage and ask: does the writer recommend, support, oppose or "
         "warn about something, as their own view on policy or practice?", 2),
        ("If yes, set Opinion? to Yes and choose the topic of the MOST IMPORTANT "
         "opinion. Use Second topic only if another is nearly as important.", 2),
        ("If no, set Opinion? to No and leave the topic empty.", 1),
        ("Choose No for: the FDA's own questions, facts, descriptions of the writer's "
         "company or product, headings, reference lists, thanks, and views the writer "
         "only reports from someone else.", 2),
        ("If you can't decide, make your best guess, set Unsure? to Yes, and say why "
         "in Notes. These cases are useful.", 2),
        ("Judge the passage by itself. Use Open only if it makes no sense alone.", 1),
        ("Do NOT look at the AI's results for these comments until you finish.", 1),
        ("A red topic cell means the topic is missing, or is not needed.", 1),
    ]
    for n, (text, lines) in enumerate(steps, 1):
        put(ws, f"A{n + 2}", n, bold=True)
        put(ws, f"B{n + 2}", text, bold=text.startswith("Do NOT"))
        ws.row_dimensions[n + 2].height = 17 * lines + 4
    put(ws, "B13", "Example (invented)", bold=True)
    put(ws, "B14", "Passage: \"We make heart monitors. The FDA should require makers "
                   "to report falls in accuracy within 30 days.\"")
    put(ws, "B15", "Answer: Opinion? = Yes. Main topic = drift, updates and response. "
                   "The first sentence alone would be No.")
    for r in (14, 15):
        ws.row_dimensions[r].height = 34

    label_sheet(wb, "Practice", practice,
                "Practice: 5 passages from comments you have read. Not counted.")
    label_sheet(wb, "Label", test, "Label: 50 passages. These are the ones that count.")

    ws = wb.create_sheet("Topics")
    ws.sheet_view.showGridLines = False
    put(ws, "A1", "Topics: keep this tab open beside you", bold=True, size=14, wrap=False)
    for col, name, width in (("A", "Topic", 30), ("B", "What it covers", 62),
                             ("C", "Example (invented)", 58)):
        put(ws, f"{col}3", name, bold=True, color="FFFFFF", fill=DARK)
        ws.column_dimensions[col].width = width
    for r, (topic, meaning) in enumerate(TOPICS.items(), 4):
        put(ws, f"A{r}", topic, bold=True)
        put(ws, f"B{r}", meaning[0].upper() + meaning[1:])
        put(ws, f"C{r}", EXAMPLES[topic])
        for col in "ABC":
            ws[f"{col}{r}"].border = BOX
        ws.row_dimensions[r].height = 34
    ws.freeze_panes = "A4"

    FOLDER.mkdir(parents=True, exist_ok=True)
    wb.save(FILE)
    print(f"Saved {FILE}")
    print(f"{PRACTICE} practice passages and {COUNT} to label, "
          f"from {len(unread)} commenters not read before.")


if __name__ == "__main__":
    main()
