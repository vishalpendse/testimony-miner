"""Compare the reviewer's labels with Gemini's and Claude's on 50 passages.

    python src/fda_compare_labels.py

The reviewer's labels are the reference. Results are printed, saved to
data/fda/checks/results.json, and the disagreements open as a web page.
"""
import html
import json
import math
import sys
import webbrowser
from collections import Counter

from openpyxl import load_workbook

from fda_extract_passages import TOPICS
from fda_get_comments import DATA

CHECKS = DATA / "checks"
LITE = DATA / "extract" / "v2-lite"
NAMES = {t.casefold(): t for t in TOPICS}  # accept any capitals


def read_labels(name):
    """One person's or model's labels as {passage id: answer}."""
    path = CHECKS / name
    if not path.exists():
        sys.exit(f"{path} is missing.")
    try:
        sheet = load_workbook(path, data_only=True)["Label"]
    except PermissionError:
        sys.exit(f"Close {name} in Excel, then run this again.")
    labels, problems = {}, []
    for r in range(4, sheet.max_row + 1):
        number, text, opinion, main, second, unsure, note, _, pid = (
            sheet.cell(r, c).value for c in range(1, 10))
        if not pid:
            continue
        opinion = str(opinion or "").strip().lower()
        topics = [NAMES.get(str(t).strip().casefold(), str(t))
                  for t in (main, second) if t]
        if opinion not in ("yes", "no"):
            problems.append(f"row {number}: Opinion? is empty")
        elif opinion == "yes" and not main:
            problems.append(f"row {number}: Yes, but no main topic")
        elif opinion == "no" and topics:
            problems.append(f"row {number}: No, but a topic is filled in")
        problems += [f"row {number}: unknown topic '{t}'" for t in topics
                     if t not in TOPICS]
        labels[pid] = {"yes": opinion == "yes", "topics": topics, "text": text,
                       "unsure": str(unsure or "").strip().lower() == "yes",
                       "note": str(note or "").strip(), "number": number}
    if problems:
        sys.exit(f"Please fix these in {name}, save, and run again:\n  "
                 + "\n  ".join(problems))
    return labels


def read_lite(ids):
    """Gemini's answers. A passage counts as Yes if it has an accepted opinion."""
    found = {i: {"yes": False, "topics": [], "opinions": [], "lost": 0} for i in ids}
    for name in ("opinions", "rejected"):
        path = LITE / f"{name}.jsonl"
        if not path.exists():
            sys.exit(f"{path} is missing. Run the full extraction first.")
        with path.open(encoding="utf-8") as f:
            for row in map(json.loads, f):
                if row["passage"] not in found:
                    continue
                item = found[row["passage"]]
                if name == "rejected":
                    item["lost"] += 1
                else:
                    item["yes"] = True
                    item["opinions"].append(row)
                    if row["topic"] not in item["topics"]:
                        item["topics"].append(row["topic"])
    return found


def interval(hits, total):
    """95% Wilson interval: the range the true share probably lies in."""
    if not total:
        return 0.0, 1.0
    z, p = 1.96, hits / total
    middle = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) \
        / (1 + z * z / total)
    return max(0.0, middle - half), min(1.0, middle + half)


def share(hits, total):
    if not total:
        return "no cases"
    low, high = interval(hits, total)
    return f"{hits}/{total} = {hits / total:.0%}  (95% range {low:.0%} to {high:.0%})"


def kappa(pairs):
    """Cohen's kappa: agreement beyond what chance alone would give."""
    n = len(pairs)
    if not n:
        return None
    same = sum(a == b for a, b in pairs) / n
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    chance = sum(left[k] * right[k] for k in left) / (n * n)
    return None if chance == 1 else (same - chance) / (1 - chance)


def compare(title, ref, other, ids):
    """Print and return the scores of `other` against `ref`."""
    yes_no = [(ref[i]["yes"], other[i]["yes"]) for i in ids]
    both = [i for i in ids if ref[i]["yes"] and other[i]["yes"]]
    strict = sum(ref[i]["topics"][0] == other[i]["topics"][0] for i in both)
    loose = sum(ref[i]["topics"][0] in other[i]["topics"] for i in both)
    k1 = kappa(yes_no)
    k2 = kappa([(ref[i]["topics"][0], other[i]["topics"][0]) for i in both])
    same = sum(a == b for a, b in yes_no)
    say = lambda k: "not defined" if k is None else f"{k:.2f}"
    print(f"\n{title}")
    print(f"  Same Yes/No:          {share(same, len(ids))}")
    print(f"    kappa:              {say(k1)}")
    print(f"  Same main topic:      {share(strict, len(both))}")
    print(f"    kappa:              {say(k2)}")
    print(f"  Topic anywhere:       {share(loose, len(both))}")
    return {"n": len(ids), "same_yes_no": same, "kappa_yes_no": k1,
            "both_yes": len(both), "same_main_topic": strict,
            "kappa_topic": k2, "topic_anywhere": loose}


def detection(title, ref, other, ids):
    hit = sum(ref[i]["yes"] and other[i]["yes"] for i in ids)
    extra = sum(not ref[i]["yes"] and other[i]["yes"] for i in ids)
    missed = sum(ref[i]["yes"] and not other[i]["yes"] for i in ids)
    print(f"\n{title}")
    print(f"  Precision (its Yes is right):         {share(hit, hit + extra)}")
    print(f"  Recall (reviewer's Yes is found): {share(hit, hit + missed)}")
    print(f"  Found {hit}, extra {extra}, missed {missed}")
    return {"found": hit, "extra": extra, "missed": missed}


def page(ids, mine, lite, claude):
    e = html.escape

    def answer(a):
        return "Yes: " + ", ".join(a["topics"]) if a["yes"] else "No"

    groups = {"Gemini missed an opinion the reviewer saw": [],
              "Gemini saw an opinion the reviewer did not": [],
              "Both said Yes, but chose different main topics": []}
    names = list(groups)
    for i in ids:
        if mine[i]["yes"] and not lite[i]["yes"]:
            groups[names[0]].append(i)
        elif lite[i]["yes"] and not mine[i]["yes"]:
            groups[names[1]].append(i)
        elif mine[i]["yes"] and mine[i]["topics"][0] != lite[i]["topics"][0]:
            groups[names[2]].append(i)
    out = ["<h1>Where the reviewer and Gemini disagree</h1>"
           "<p>The original labels stay unchanged. "
           "This page is for understanding why.</p>"]
    for name, members in groups.items():
        out.append(f"<h2>{name}: {len(members)}</h2>")
        for i in members:
            m, g, c = mine[i], lite[i], claude[i]
            out.append(
                f"<article><p class=info>Row {m['number']} | {i}</p>"
                f"<blockquote>{e(str(m['text']))}</blockquote><table>"
                f"<tr><th>Reviewer<td>{e(answer(m))}{' (unsure)' if m['unsure'] else ''}"
                f"<td>{e(m['note'])}"
                f"<tr><th>Gemini<td>{e(answer(g))}<td>"
                + "<br>".join(e(o["position"]) for o in g["opinions"])
                + (f"{g['lost']} opinion(s) dropped by the quote check"
                   if g["lost"] else "")
                + f"<tr><th>Claude<td>{e(answer(c))}<td>{e(c['note'])}"
                "</table></article>")
    style = ("body{font:16px/1.55 Georgia,serif;max-width:860px;margin:32px auto;"
             "padding:0 16px;color:#222;background:#fff}blockquote{margin:8px 0;"
             "padding:4px 16px;border-left:3px solid #888}.info{color:#555}"
             "article{border-top:1px solid #bbb;padding:12px 0}table{width:100%;"
             "border-collapse:collapse}th,td{text-align:left;vertical-align:top;"
             "padding:6px;border-top:1px solid #ddd}th{width:70px}")
    path = CHECKS / "disagreements.html"
    path.write_text("<!doctype html><html lang=en><meta charset=utf-8><title>"
                    f"Disagreements</title><style>{style}</style>" + "".join(out)
                    + "</html>", encoding="utf-8")
    print("\nDISAGREEMENTS WITH GEMINI")
    for name, members in groups.items():
        rows = ", ".join(str(mine[i]["number"]) for i in members) or "none"
        print(f"  {name}: {len(members)} (rows {rows})")
    return path


def main():
    mine, claude = read_labels("my_labels.xlsx"), read_labels("claude_labels.xlsx")
    if set(mine) != set(claude):
        sys.exit("The two Excel files do not hold the same passages.")
    ids = list(mine)
    lite = read_lite(ids)

    print(f"{len(ids)} passages")
    for name, who in (("Reviewer", mine), ("Gemini", lite), ("Claude", claude)):
        print(f"  {name:<7} said Yes to {sum(a['yes'] for a in who.values())}")
    lost = sum(lite[i]["lost"] > 0 and not lite[i]["yes"] for i in ids)
    print(f"  Gemini passages turned to No by the quote check: {lost}")

    print("\nAGREEMENT")
    results = {
        "reviewer_gemini": compare("Reviewer and Gemini Flash-Lite", mine, lite, ids),
        "reviewer_claude": compare("Reviewer and Claude", mine, claude, ids),
        "claude_gemini": compare("Claude and Gemini Flash-Lite", claude, lite, ids)}
    print("\nFINDING OPINIONS, judged against the reviewer's labels")
    results["gemini_detection"] = detection("Gemini Flash-Lite", mine, lite, ids)
    results["claude_detection"] = detection("Claude", mine, claude, ids)

    print("\nWERE THE UNSURE CASES HARDER? (same Yes/No as Gemini)")
    for name, flag in (("Sure", False), ("Unsure", True)):
        group = [i for i in ids if mine[i]["unsure"] == flag]
        same = sum(mine[i]["yes"] == lite[i]["yes"] for i in group)
        print(f"  {name:<7} {share(same, len(group))}")

    mixed = Counter((mine[i]["topics"][0], lite[i]["topics"][0]) for i in ids
                    if mine[i]["yes"] and lite[i]["yes"]
                    and mine[i]["topics"][0] != lite[i]["topics"][0])
    if mixed:
        print("\nTOPIC MIX-UPS (reviewer's -> Gemini's)")
        for (a, b), n in mixed.most_common(8):
            print(f"  {n}  {a} -> {b}")
    path = page(ids, mine, lite, claude)
    (CHECKS / "results.json").write_text(json.dumps(results, indent=1),
                                         encoding="utf-8")
    print(f"\nSaved {path}")
    webbrowser.open(path.as_uri())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
