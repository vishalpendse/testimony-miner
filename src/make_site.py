"""Copy what the online version needs into a separate, PRIVATE folder.

    python src/make_site.py

The folder testimony-miner-site is made next to this project. It holds the comment
text, so its repository must stay private. API keys are never copied.
"""
import json
import shutil
import sys

import fda_ask
from fda_get_comments import DATA, ROOT
from fda_test_questions import ANSWERABLE, saved
from web_app import OPINIONS, SAVED, for_page, same

SITE = ROOT.parent / "testimony-miner-site"
CODE = ["fda_ask", "fda_extract", "fda_extract_passages", "fda_get_comments",
        "fda_meaning_search", "fda_search", "web_app"]
FILES = [DATA / "passages.jsonl", DATA / "embeddings.jsonl", OPINIONS]


def saved_answers():
    """The tested answers, with their final summaries. Nothing new is asked."""
    answers = saved("test_answers_a2_both")
    summaries = saved(f"test_summaries_{fda_ask.VERSION}")
    missing = [q for q in ANSWERABLE if q not in answers or q not in summaries]
    if missing:
        sys.exit(f"No tested answer for: {missing[0]}\nRun fda_test_summaries.py first.")
    rows = []
    for q in ANSWERABLE:
        answer = for_page({**answers[q], "summary": summaries[q]["summary"]})
        rows.append({"version": fda_ask.VERSION, "key": same(q), "answer": answer})
    return rows


def main():
    for path in FILES:
        if not path.exists():
            sys.exit(f"{path} is missing.")
    rows = saved_answers()
    SAVED.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                     encoding="utf-8")
    (SITE / "src").mkdir(parents=True, exist_ok=True)
    for name in CODE:
        shutil.copy2(ROOT / "src" / f"{name}.py", SITE / "src")
    shutil.copytree(ROOT / "web", SITE / "web", dirs_exist_ok=True)
    for path in FILES + [SAVED]:
        target = SITE / path.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    (SITE / "requirements.txt").write_text(
        "requests\npython-dotenv\npypdf\nfastapi==0.169.0\nuvicorn==0.58.0\n"
        "geoip2fast==1.2.2\n", encoding="utf-8")
    (SITE / ".python-version").write_text("3.14\n", encoding="utf-8")
    (SITE / ".gitignore").write_text(".env\n__pycache__/\n", encoding="utf-8")
    size = sum(f.stat().st_size for f in SITE.rglob("*")
               if f.is_file() and ".git" not in f.parts)
    print(f"Made {SITE}\n{len(rows)} saved answers, {size / 1e6:.0f} MB in total")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
