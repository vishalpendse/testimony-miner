"""Cut the cleaned comments into short passages: data/fda/passages.jsonl.

    python src/fda_passages.py

A passage is a run of whole sentences, about 120 words. The same passages are
used for the AI step, for your own labelling and later for search, so results
can be compared. Rerun only if dataset.jsonl changes.
"""
import json
import re
import sys

from fda_get_comments import DATA

TARGET = 120  # words; a passage closes once it reaches this
LONGEST = 200  # a single "sentence" longer than this (tables, lists) is cut

# A sentence ends at . ! or ? followed by a space and a capital, digit or bullet,
# unless the dot belongs to a common abbreviation.
END = re.compile(r"(?<=[.!?])[\"”’)\]]*\s+(?=[\"“‘(\[]?[A-Z0-9•▪●–])")
SHORT_FORM = re.compile(
    r"(?:\b(?:e\.g|i\.e|etc|vs|Dr|Mr|Ms|Mrs|Prof|Inc|Ltd|Co|No|Fig|Sec|St|al|U\.S|"
    r"D\.C|Ph\.D|M\.D)|\b[A-Z]|^\s*\d{1,2})\.$")


def sentences(text):
    pieces, start = [], 0
    for m in END.finditer(text):
        so_far = text[start:m.start()]
        if SHORT_FORM.search(so_far):
            continue
        pieces.append(text[start:m.end()].strip())
        start = m.end()
    pieces.append(text[start:].strip())
    for piece in pieces:
        words = piece.split()
        for i in range(0, len(words), LONGEST):
            yield " ".join(words[i:i + LONGEST])


def split(text):
    """Group whole sentences until each passage reaches the target length."""
    passages, current = [], []
    for sentence in sentences(re.sub(r"\s+", " ", text).strip()):
        if not sentence:
            continue
        size = len(sentence.split())
        have = sum(len(s.split()) for s in current)
        if current and have + size > LONGEST:
            passages.append(" ".join(current))
            current, have = [], 0
        current.append(sentence)
        if have + size >= TARGET:
            passages.append(" ".join(current))
            current = []
    if current:
        last = " ".join(current)
        # A short leftover joins the passage before it, if there is room.
        if (passages and len(last.split()) < 40
                and len(passages[-1].split()) + len(last.split()) <= LONGEST + 40):
            passages[-1] += " " + last
        else:
            passages.append(last)
    return passages


def main():
    source = DATA / "dataset.jsonl"
    if not source.exists():
        sys.exit("dataset.jsonl is missing. Run fda_build_dataset.py first.")
    with source.open(encoding="utf-8") as f:
        comments = [json.loads(line) for line in f]
    rows, before = [], 0
    for c in comments:
        number = 0
        for part in c["parts"]:
            text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[email]", part["text"])
            before += len(text.split())
            for passage in split(text):
                number += 1
                rows.append({"id": f"{c['id']}-p{number:03d}", "comment": c["id"],
                             "commenter": c["commenter"], "source": part["source"],
                             "text": passage})
    sizes = sorted(len(r["text"].split()) for r in rows)
    if sum(sizes) != before:
        sys.exit(f"Words were lost in splitting ({before} to {sum(sizes)}). Stopped.")
    (DATA / "passages.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
        encoding="utf-8")
    print(f"{len(comments)} comments became {len(rows):,} passages")
    print(f"Middle (median) length: {sizes[len(sizes) // 2]} words, "
          f"shortest {sizes[0]}, longest {sizes[-1]}")


if __name__ == "__main__":
    main()
