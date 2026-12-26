"""Make a web page of 10 random FDA comments, including their attached letters.

    python src/fda_reading_page.py

The chosen IDs are kept, so comments you have read can stay out of the test set.
"""
import html
import json
import random
import sys
import webbrowser
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "fda"
SOURCE = DATA / "comments.jsonl"
CHOSEN = DATA / "reading_ids.json"
PAGE = DATA / "reading_page.html"
COUNT = 10

STYLE = """body{font:17px/1.6 Georgia,serif;max-width:720px;margin:32px auto;
padding:0 16px;color:#222;background:#fff}article{border-top:1px solid #bbb;
padding:16px 0}h2{font-size:20px;margin:0}h3{font-size:16px;margin:16px 0 4px}
.info{color:#555;font-size:15px}.text{white-space:pre-wrap;overflow-wrap:anywhere}"""


def main():
    if not SOURCE.exists():
        sys.exit("No comments found. Run fda_get_comments.py first.")
    with SOURCE.open(encoding="utf-8") as f:
        rows = {r["id"]: r for r in map(json.loads, f)}
    if CHOSEN.exists():
        ids = json.loads(CHOSEN.read_text(encoding="utf-8"))
    else:
        ids = random.Random(1).sample(sorted(rows), min(COUNT, len(rows)))
        CHOSEN.write_text(json.dumps(ids, indent=1), encoding="utf-8")

    contents, articles = "", ""
    for n, i in enumerate(ids, 1):
        row = rows[i]
        pieces = [("Typed comment", row["typed"])]
        pieces += [(f"Attached: {x['file']}", x["text"]) for x in row["letters"]]
        words = sum(len(text.split()) for _, text in pieces)
        title = html.escape(row["title"] or "No title")
        contents += f"<li><a href='#c{n}'>{title}</a> ({words:,} words)</li>"
        body = "".join(
            f"<h3>{html.escape(name)}</h3><div class=text>"
            f"{html.escape(text or '(no readable text)')}</div>"
            for name, text in pieces)
        articles += (
            f"<article id=c{n}><h2>{n}. {title}</h2><p class=info>{words:,} words | "
            f'<a target=_blank href="https://www.regulations.gov/comment/{i}">{i}</a>'
            f"</p>{body}</article>")
    PAGE.write_text(
        "<!doctype html><html lang=en><meta charset=utf-8><title>FDA comments to "
        f"read</title><style>{STYLE}</style><h1>{len(ids)} random FDA comments</h1>"
        f"<ol>{contents}</ol>{articles}</html>", encoding="utf-8")
    print(f"Saved {PAGE}")
    webbrowser.open(PAGE.as_uri())


if __name__ == "__main__":
    main()
