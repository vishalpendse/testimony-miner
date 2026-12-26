"""Make the final, cleaned set of comments: data/fda/dataset.jsonl.

    python src/fda_build_dataset.py

Rules, applied in this order:
  1. leave out attachments that are not the commenter's own statement
  2. inside one comment, drop text that repeats another part of it
  3. if the same commenter sent nearly the same comment twice, keep the latest
  4. leave out comments with fewer than 50 words left
"Nearly the same" means at least 80% of the shorter text's five-word runs also
appear in the longer text. Every removal is printed.
"""
import json
import sys
from functools import lru_cache

from fda_get_comments import DATA

NOT_OWN_STATEMENT = {
    "FDA-2025-N-4203-0066_1": "journal article; the typed comment says so",
}
SAME = 0.8
MIN_WORDS = 50


@lru_cache(maxsize=None)
def runs(text):
    words = "".join(c if c.isalnum() else " " for c in text.lower()).split()
    return {tuple(words[i:i + 5]) for i in range(len(words) - 4)}


def overlap(a, b):
    """Share of the shorter text found in the longer one, from 0 to 1."""
    a, b = runs(a), runs(b)
    return len(a & b) / min(len(a), len(b)) if a and b else 0.0


def same_name(a, b):
    return a["commenter"].casefold().strip() == b["commenter"].casefold().strip()


def main():
    source = DATA / "comments.jsonl"
    if not source.exists():
        sys.exit("No comments found. Run fda_letters.py first.")
    with source.open(encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]

    comments = []
    print("Removed parts of comments:")
    for row in rows:
        parts = [("typed", row["typed"])]
        for letter in row["letters"]:
            reason = NOT_OWN_STATEMENT.get(letter["file"].rsplit(".", 1)[0])
            if reason:
                print(f"  {letter['file']}: {reason}")
            else:
                parts.append((letter["file"], letter["text"]))
        kept = []
        # Longest first, so a summary or repeat is dropped, not the full version.
        for name, text in sorted(parts, key=lambda p: -len(p[1].split())):
            twin = next((k for k, t in kept if overlap(text, t) >= SAME), None)
            if twin:
                print(f"  {row['id']} {name}: repeats {twin}")
            elif text:
                kept.append((name, text))
        order = [name for name, _ in parts]
        kept.sort(key=lambda p: order.index(p[0]))
        comments.append({"id": row["id"], "commenter": row["title"],
                         "parts": [{"source": n, "text": t} for n, t in kept]})

    print("\nRemoved comments:")
    final, other_pairs = [], []
    for c in reversed(comments):  # newest first, so the latest version is kept
        text = "\n\n".join(p["text"] for p in c["parts"])
        c["words"] = len(text.split())
        if c["words"] < MIN_WORDS:
            print(f"  {c['id']} {c['commenter']}: only {c['words']} words")
            continue
        copy, similar = None, []
        for other, other_text in final:
            share = overlap(text, other_text)
            if share >= SAME and same_name(c, other):
                copy = other["id"]
                break
            if share >= 0.3:
                similar.append((share, c, other))
        if copy:
            print(f"  {c['id']} {c['commenter']}: same as {copy}")
        else:
            final.append((c, text))
            other_pairs += similar
    final = [c for c, _ in reversed(final)]

    if other_pairs:
        print("\nKept, but partly the same text (please look at these):")
        for share, a, b in sorted(other_pairs, key=lambda p: -p[0]):
            print(f"  {share:.0%}: {a['id']} {a['commenter']} / {b['id']} {b['commenter']}")

    out = "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in final)
    (DATA / "dataset.jsonl").write_text(out, encoding="utf-8")
    sizes = sorted(c["words"] for c in final)
    print(f"\nFinal dataset: {len(final)} comments")
    if sizes:
        print(f"  different commenter names: {len({c['commenter'].casefold().strip() for c in final})}")
        print(f"  total words:               {sum(sizes):,}")
        print(f"  middle (median) length:    {sizes[len(sizes) // 2]:,} words")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
