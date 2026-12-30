#!/usr/bin/env python3
"""Find which chapter agents cover some words.

  python3 find.py "serialization anomaly"
  python3 find.py --book postgresql autovacuum
"""
import argparse, re
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("words", nargs="+")
ap.add_argument("--book", help="only this book folder")
ap.add_argument("--top", type=int, default=10)
a = ap.parse_args()

root = Path(__file__).resolve().parent.parent
phrase = " ".join(a.words)
terms = phrase.lower().split()


def rx(text):
    # \s+ lets a phrase match across a line break; an ending like -s still matches
    return re.compile(r"(?<!\w)" + r"\s+".join(re.escape(t) for t in text.split()), re.I)


def scan(patterns):
    rows = []
    for agent in sorted((root / "agents").glob("*/*.md")):
        book = agent.parent.name
        if agent.name == "CATALOG.md" or (a.book and book != a.book):
            continue
        pages, size = {}, 0
        for f in sorted((root / "references" / book).glob(agent.stem + "*.md")):
            if not re.fullmatch(re.escape(agent.stem) + r"(-part\d+)?", f.stem):
                continue
            chunks = re.split(r"\[PDF page (\d+)\]", f.read_text())
            for n, body in zip(chunks[1::2], chunks[2::2]):
                if int(n) in pages:
                    continue  # parts share a boundary page
                size += len(body)
                hits = [len(p.findall(body)) for p in patterns]
                # when matching separate words, count only pages that have all of them
                pages[int(n)] = min(hits)
        total = sum(pages.values())
        if not total:
            continue
        in_title = all(t in agent.stem for t in terms)
        # hits per page favours a chapter about the topic over a long one that mentions it
        score = total / (size / 3000 + 5) + (5 if in_title else 0)
        best = sorted((p for p in pages if pages[p]), key=lambda p: -pages[p])[:4]
        rows.append((score, total, f"{book}/{agent.stem}", sorted(best)))
    return sorted(rows, reverse=True)


rows = scan([rx(phrase)])
note = ""
if not rows and len(terms) > 1:
    rows = scan([rx(t) for t in terms])
    note = " (no exact phrase; pages that use all the words)"
if not rows:
    print(f'No chapter contains "{phrase}". Try a simpler or different word.')
else:
    print(f'Chapters for "{phrase}"{note}:')
    for _, total, name, best in rows[: a.top]:
        print(f"  {name}: {total} hits, best pages {', '.join(map(str, best))}")
