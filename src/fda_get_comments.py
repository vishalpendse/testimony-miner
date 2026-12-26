"""Download the typed comments on FDA docket FDA-2025-N-4203.

    python src/fda_get_comments.py

Results go in data/fda/comments.jsonl, one comment per line. The site does not
let programs fetch attached letters, so those are added by fda_letters.py.
Safe to stop and rerun: saved comments are skipped.
"""
import html
import json
import os
import re
import sys
import time
import zipfile
from pathlib import Path

import requests
from dotenv import load_dotenv
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "fda"
RAW, FILES = DATA / "raw", DATA / "files"
DOCKET = "FDA-2025-N-4203"
PAUSE = 0.5  # seconds between requests, to be polite to the server
READABLE = ["pdf", "docx", "txt"]  # if a letter comes in several, first wins

load_dotenv(ROOT / ".env")
BASE = os.getenv("REGULATIONS_BASE_URL", "https://api.regulations.gov/v4")
KEY = (os.getenv("REGULATIONS_API_KEY") or "").strip()


def get(path, **params):
    """Ask the API for one thing. Retry brief failures; explain lasting ones."""
    problem = ""
    for attempt in range(4):
        try:
            r = requests.get(f"{BASE}/{path}", params=params,
                             headers={"X-Api-Key": KEY}, timeout=60)
        except (requests.ConnectionError, requests.Timeout):
            problem = "could not reach the server"
        else:
            if r.status_code == 200:
                time.sleep(PAUSE)
                return r.json()
            if r.status_code == 403:
                sys.exit("Key rejected (403). Check the key in .env.")
            if r.status_code == 429:
                sys.exit("Request limit reached. Progress is saved. "
                         "Wait an hour, then run the same command again.")
            problem = f"server answered {r.status_code}"
            if r.status_code < 500:
                break
        time.sleep(2 ** attempt)
    sys.exit(f"Stopped at '{path}': {problem}. Progress is saved; try again.")


def list_comments():
    ids = set()
    for doc in get("documents", **{"filter[docketId]": DOCKET})["data"]:
        for page in range(1, 21):
            result = get("comments", **{
                "filter[commentOnId]": doc["attributes"]["objectId"],
                "page[size]": 250, "page[number]": page, "sort": "documentId"})
            ids.update(item["id"] for item in result["data"])
            if len(result["data"]) < 250:
                break
    return sorted(ids)


def save(path, content):
    """Write under a temporary name first, so a stop never leaves half a file."""
    part = path.with_name(path.name + ".part")
    part.write_bytes(content)
    part.replace(path)


def chosen_files(record):
    """For each attachment, pick one readable format: (local name, web address)."""
    picks, unreadable = [], 0
    for n, item in enumerate(record.get("included") or [], 1):
        formats = item.get("attributes", {}).get("fileFormats") or []
        by_type = {(f.get("format") or "").lower(): f.get("fileUrl") for f in formats}
        kind = next((k for k in READABLE if by_type.get(k)), None)
        if kind:
            picks.append((f"{record['data']['id']}_{n}.{kind}", by_type[kind]))
        else:
            unreadable += 1
    return picks, unreadable


def tidy(text):
    text = text.replace("\r", "")
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def plain(text):
    """Turn the site's HTML line breaks and codes into ordinary text."""
    text = re.sub(r"<br\s*/?>|</p>", "\n", text or "", flags=re.I)
    return tidy(html.unescape(re.sub(r"</?[a-zA-Z][^>]*>", "", text)))


def read_file(path):
    """Text of a saved letter, or '' if there is none (for example, a scan)."""
    try:
        if path.suffix == ".pdf":
            text = "\n\n".join(p.extract_text() or "" for p in PdfReader(path).pages)
        elif path.suffix == ".docx":  # a .docx is a zip file with XML inside
            xml = zipfile.ZipFile(path).read("word/document.xml").decode("utf-8")
            text = html.unescape(re.sub(r"<[^>]+>", "", xml.replace("</w:p>", "\n")))
        else:
            text = path.read_text(encoding="utf-8", errors="replace")
    except Exception as error:  # one damaged file should not stop the rest
        print(f"\nCould not read {path.name}: {error}")
        return ""
    # Drop broken characters that some PDFs contain and that cannot be saved.
    return tidy(text.encode("utf-8", "ignore").decode("utf-8"))


def build():
    """Combine typed comments and saved letters into comments.jsonl."""
    rows, missing, unreadable, no_text = [], 0, 0, []
    for path in sorted(RAW.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        picks, skipped = chosen_files(record)
        unreadable += skipped
        letters = []
        for name, _ in picks:
            if not (FILES / name).exists():
                missing += 1
                continue
            text = read_file(FILES / name)
            if len(text.split()) < 20:
                no_text.append(name)
            letters.append({"file": name, "text": text})
        info = record["data"]["attributes"]
        rows.append({"id": record["data"]["id"], "title": info.get("title") or "",
                     "organization": info.get("organization") or "",
                     "typed": plain(info.get("comment")), "letters": letters})
    if not rows:
        sys.exit("No saved comments found. Run fda_get_comments.py first.")
    lines = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    save(DATA / "comments.jsonl", lines.encode("utf-8"))

    counts = [len(r["typed"].split())
              + sum(len(x["text"].split()) for x in r["letters"]) for r in rows]
    print(f"\nComments:                      {len(rows)}")
    print(f"  with 50+ words to read:      {sum(c >= 50 for c in counts)}")
    print(f"  total words:                 {sum(counts):,}")
    print(f"Letters saved:                 {sum(len(r['letters']) for r in rows)}")
    print(f"Letters still to download:     {missing}")
    print(f"Letters with no readable text: {len(no_text)}")
    print(f"Attachments in other formats:  {unreadable}")
    for name in no_text:
        print(f"  no text: {name}")


def main():
    if not KEY or KEY == "paste_key_here":
        sys.exit("No key found. Put it in .env and save the file.")
    RAW.mkdir(parents=True, exist_ok=True)
    FILES.mkdir(parents=True, exist_ok=True)
    ids = list_comments()
    if not ids:
        sys.exit("No comments were listed.")
    print(f"Listed {len(ids)} comments")
    for n, i in enumerate(ids, 1):
        path = RAW / f"{i}.json"
        if not path.exists():
            record = get(f"comments/{i}", include="attachments")
            save(path, json.dumps(record).encode("utf-8"))
        print(f"\rSaved {n} of {len(ids)}", end="", flush=True)
    build()


if __name__ == "__main__":
    main()
