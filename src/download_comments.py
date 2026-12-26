"""Download public comments from Regulations.gov docket CMS-2017-0004.

    python src/download_comments.py --check         test the key only
    python src/download_comments.py --sample 400    download 400 random comments

Safe to stop and rerun: comments already saved are skipped. Everything goes in
data/, which Git ignores.
"""
import argparse
import json
import os
import random
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = DATA / "raw"
INDEX = DATA / "index.json"
DOCKET = "CMS-2017-0004"
SEED = 42  # fixed, so the "random" sample is the same every time
PAUSE = 0.5  # seconds between requests, to be polite to the server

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


def find_documents():
    """The docket's documents. Comments are attached to these."""
    return get("documents", **{"filter[docketId]": DOCKET})["data"]


def build_index():
    """List every comment (ID and title only). Saved, so it runs once."""
    if INDEX.exists():
        return json.loads(INDEX.read_text(encoding="utf-8"))
    found = {}
    expected = 0
    for doc in find_documents():
        since, first_batch = None, True
        while True:  # each batch can hold at most 20 pages x 250 = 5,000
            before = len(found)
            for page in range(1, 21):
                params = {
                    "filter[commentOnId]": doc["attributes"]["objectId"],
                    "page[size]": 250,
                    "page[number]": page,
                    "sort": "lastModifiedDate,documentId",
                }
                if since:
                    params["filter[lastModifiedDate][ge]"] = since
                result = get("comments", **params)
                if first_batch and page == 1:
                    expected += result["meta"].get("totalElements", 0)
                for item in result["data"]:
                    found[item["id"]] = item["attributes"].get("title") or ""
                print(f"\rListed {len(found)} comments", end="", flush=True)
                if len(result["data"]) < 250:
                    break
            else:
                # 20 full pages: continue from the last date seen. The API wants
                # US Eastern time. Going back 5 hours is never too late, and any
                # overlap is harmless because IDs are stored once.
                last = result["data"][-1]["attributes"]["lastModifiedDate"]
                when = datetime.strptime(last[:19], "%Y-%m-%dT%H:%M:%S")
                since = str(when - timedelta(hours=5))
                first_batch = False
                if len(found) > before:
                    continue
            break
    print(f"\nListed {len(found)} of {expected} comments")
    if not found:
        sys.exit("No comments were listed, so nothing was saved.")
    INDEX.write_text(json.dumps(found, indent=1), encoding="utf-8")
    return found


def download(ids):
    """Save the full record of each comment as its own file."""
    todo = [i for i in ids if not (RAW / f"{i}.json").exists()]
    print(f"{len(ids) - len(todo)} already saved, {len(todo)} to download")
    for n, comment_id in enumerate(todo, 1):
        record = get(f"comments/{comment_id}", include="attachments")
        # Write to a temporary name first, so a stop never leaves half a file.
        part = RAW / f"{comment_id}.part"
        part.write_text(json.dumps(record), encoding="utf-8")
        part.replace(RAW / f"{comment_id}.json")
        print(f"\rDownloaded {n} of {len(todo)}", end="", flush=True)
    print()


def summarise(ids, index):
    typed = attached = only_attached = mass = 0
    for i in ids:
        record = json.loads((RAW / f"{i}.json").read_text(encoding="utf-8"))
        words = len((record["data"]["attributes"].get("comment") or "").split())
        has_file = bool(record.get("included"))
        typed += words >= 20
        attached += has_file
        only_attached += has_file and words < 20
        mass += "mass mailing" in index[i].lower()
    print(f"\nSample of {len(ids)} comments")
    print(f"  20+ typed words:                 {typed}")
    print(f"  has an attachment:               {attached}")
    print(f"  attachment, under 20 words typed:{only_attached:>4}")
    print(f"  titled 'Mass Mailing':           {mass}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--sample", type=int, default=400)
    args = parser.parse_args()
    if args.sample < 1:
        sys.exit("--sample must be 1 or more.")
    if not KEY or KEY == "paste_key_here":
        sys.exit("No key found. Put it in .env and save the file.")
    if args.check:
        print(f"Key works. Docket {DOCKET} has {len(find_documents())} documents.")
        return
    RAW.mkdir(parents=True, exist_ok=True)
    index = build_index()
    ids = sorted(index)
    random.Random(SEED).shuffle(ids)
    ids = ids[:args.sample]
    download(ids)
    summarise(ids, index)


if __name__ == "__main__":
    main()
