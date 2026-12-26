"""Add the attached letters that you download in your browser.

    python src/fda_letters.py

Each run does three things:
  1. finds letters in your Downloads folder and copies them into data/fda/files
  2. rebuilds data/fda/comments.jsonl with their text
  3. opens a page of links to the letters still missing

Every letter downloads with the same kind of name (attachment_1.pdf), but
Windows records the web address each file came from. That tells us whose it is.
"""
import argparse
import html
import json
import re
import shutil
import sys
import webbrowser
from pathlib import Path

from fda_get_comments import DATA, FILES, RAW, READABLE, build, chosen_files

PAGE = DATA / "letters_to_download.html"


def source_address(path):
    """The web address Windows noted when the browser saved this file."""
    try:
        with open(f"{path}:Zone.Identifier", encoding="utf-8", errors="ignore") as f:
            found = re.search(r"^HostUrl=(\S+)", f.read(), re.M)
    except OSError:
        return None
    return found.group(1).split("?")[0] if found else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, default=Path.home() / "Downloads")
    folder = parser.parse_args().folder
    if not folder.is_dir():
        sys.exit(f"Folder not found: {folder}. Add --folder and its location.")
    FILES.mkdir(parents=True, exist_ok=True)

    wanted = {}  # web address -> (local file name, comment title)
    for path in sorted(RAW.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        title = record["data"]["attributes"].get("title") or record["data"]["id"]
        for name, url in chosen_files(record)[0]:
            wanted[url] = (name, title)
    if not wanted:
        sys.exit("No letters are listed. Run fda_get_comments.py first.")

    added, unknown = 0, []
    for path in sorted(folder.iterdir()):
        if path.suffix.lower().lstrip(".") not in READABLE or not path.is_file():
            continue
        url = source_address(path)
        if url in wanted:
            target = FILES / wanted[url][0]
            if not target.exists():
                shutil.copyfile(path, target)
                added += 1
        elif url is None and path.name.startswith("attachment_"):
            unknown.append(path.name)
    print(f"Added {added} new letters from {folder}")
    if unknown:
        print(f"Could not tell where {len(unknown)} files came from: {unknown[:5]}")

    missing = [(url, title) for url, (name, title) in wanted.items()
               if not (FILES / name).exists()]
    links = "".join(
        f'<li><a target=_blank rel=noopener href="{html.escape(url)}">'
        f"{html.escape(title)}</a></li>" for url, title in missing)
    PAGE.write_text(
        "<!doctype html><html lang=en><meta charset=utf-8><title>Letters to "
        "download</title><style>body{font:17px/1.9 Georgia,serif;max-width:720px;"
        "margin:32px auto;padding:0 16px;color:#222;background:#fff}"
        "a{color:#0645ad}a:visited{color:#8a8a8a}</style>"
        f"<h1>{len(missing)} letters to download</h1><p>Click each one. Links you "
        f"have used turn grey.</p><ol>{links}</ol></html>", encoding="utf-8")
    build()
    if missing:
        webbrowser.open(PAGE.as_uri())


if __name__ == "__main__":
    main()
