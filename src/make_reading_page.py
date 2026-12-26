"""Turn 30 random downloaded comments into a web page that is easy to read.

    python src/make_reading_page.py

The page and the list of chosen IDs go in data/, which Git ignores. The IDs are
kept so these comments, which you have seen, can stay out of the final test set.
"""
import html
import json
import random
import re
import sys
import webbrowser
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
CHOSEN = DATA / "reading_ids.json"
PAGE = DATA / "reading_page.html"
COUNT = 30

STYLE = """body{font:17px/1.6 Georgia,serif;max-width:720px;margin:32px auto;
padding:0 16px;color:#222;background:#fff}article{border-top:1px solid #bbb;
padding:16px 0}h2{font-size:18px;margin:0}.info{color:#555;font-size:15px}
.text{white-space:pre-wrap;overflow-wrap:anywhere}"""


def plain(text):
    """Turn the site's HTML line breaks and codes into ordinary text."""
    text = re.sub(r"<br\s*/?>|</p>", "\n", text or "", flags=re.I)
    text = html.unescape(re.sub(r"</?[a-zA-Z][^>]*>", "", text))
    return re.sub(r"\n\s*\n+", "\n\n", text.replace("\r", "")).strip()


def main():
    saved = sorted(p.stem for p in (DATA / "raw").glob("*.json"))
    if not saved:
        sys.exit("No comments found. Run download_comments.py first.")
    if CHOSEN.exists():
        ids = json.loads(CHOSEN.read_text(encoding="utf-8"))
    else:
        ids = random.Random(1).sample(saved, min(COUNT, len(saved)))
        CHOSEN.write_text(json.dumps(ids, indent=1), encoding="utf-8")

    parts = []
    for n, i in enumerate(ids, 1):
        record = json.loads((DATA / "raw" / f"{i}.json").read_text(encoding="utf-8"))
        info = record["data"]["attributes"]
        text = plain(info.get("comment")) or "(nothing typed)"
        files = len(record.get("included") or [])
        note = f" | {files} attached file(s): open the original to read" if files else ""
        parts.append(
            f"<article><h2>{n}. {html.escape(info.get('title') or 'No title')}</h2>"
            f"<p class=info>{len(text.split())} words | <a target=_blank "
            f'href="https://www.regulations.gov/comment/{i}">{i}</a>{note}</p>'
            f"<div class=text>{html.escape(text)}</div></article>")
    PAGE.write_text(
        "<!doctype html><html lang=en><meta charset=utf-8><title>Comments to read"
        f"</title><style>{STYLE}</style><h1>{len(ids)} random comments</h1>"
        + "".join(parts) + "</html>", encoding="utf-8")
    print(f"Saved {PAGE}")
    webbrowser.open(PAGE.as_uri())


if __name__ == "__main__":
    main()
