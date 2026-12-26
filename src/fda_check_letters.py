"""List comments with several attachments, to spot files that are not opinions.

    python src/fda_check_letters.py

People sometimes attach published papers or guidelines next to their own letter.
This prints each file's title, length and opening words so they can be sorted.
"""
import json
import sys

from fda_get_comments import DATA, RAW


def main():
    source = DATA / "comments.jsonl"
    if not source.exists():
        sys.exit("No comments found. Run fda_letters.py first.")
    with source.open(encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]

    seen, shown = {}, 0
    for row in rows:
        record = json.loads((RAW / f"{row['id']}.json").read_text(encoding="utf-8"))
        titles = {n: item.get("attributes", {}).get("title") or "no title"
                  for n, item in enumerate(record.get("included") or [], 1)}
        several = len(row["letters"]) > 1
        if several:
            shown += 1
            print(f"\n{row['id']} | {row['title']} | typed: {len(row['typed'].split())} words")
        for letter in row["letters"]:
            number = int(letter["file"].rsplit("_", 1)[1].split(".")[0])
            words = letter["text"].split()
            key = " ".join(words)
            copy = f" | SAME TEXT AS {seen[key]}" if words and key in seen else ""
            seen.setdefault(key, letter["file"])
            if several or copy:
                print(f"  {letter['file']} | {len(words):,} words | "
                      f"{titles.get(number, 'no title')}{copy}")
                print(f"      {' '.join(words[:25])}")

    print(f"\nComments with several letters: {shown}")
    print("Longest single letters:")
    sizes = [(len(x["text"].split()), x["file"], r["title"])
             for r in rows for x in r["letters"]]
    for size, name, title in sorted(sizes, reverse=True)[:8]:
        print(f"  {size:>7,} words | {name} | {title}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
