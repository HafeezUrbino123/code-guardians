#!/usr/bin/env python3
"""Install Code Guardians for Claude Code, Codex or both.

  python3 install.py --for claude     installs into ~/.claude/skills
  python3 install.py --for codex      installs into ~/.agents/skills
  python3 install.py --for both
  add --from FOLDER to use book PDFs you already have

It copies the two skill folders, then downloads the seven books (about 65 MB) from their official
pages and splits them into chapters. Running it again updates the skill and keeps the books and the
rules learned in earlier reviews. To remove it, delete the folders code-guardians and book-experts.
"""
import argparse, os, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLACES = {"claude": Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "skills", "codex": Path.home() / ".agents" / "skills"}
MARK = {"code-guardians": "scripts/review.py", "book-experts": "agents/ROSTER.txt"}  # tells our folder from someone else's


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--for", dest="app", choices=[*PLACES, "both"], required=True)
    ap.add_argument("--from", dest="mine", type=Path, help="a folder with book PDFs you already have")
    a = ap.parse_args()
    if sys.version_info < (3, 9):
        sys.exit("Python 3.9 or newer is needed.")
    apps, mine, failed = list(PLACES) if a.app == "both" else [a.app], a.mine and a.mine.resolve(), []
    for app in apps:
        for name, mark in MARK.items():
            to = PLACES[app] / name
            if to.exists() and not (to / mark).is_file():
                sys.exit(f"Stopped: {to} already exists and is something else. Move it away first; nothing was changed.")
    for app in apps:
        for name in MARK:
            to = PLACES[app] / name
            for f in sorted((HERE / name).rglob("*")):
                rel = f.relative_to(HERE / name)
                if f.is_dir() or "__pycache__" in rel.parts or rel.parts[0] in ("books", "references"):
                    continue
                if rel.parts[0] == "checklists" and (to / rel).exists():
                    continue  # holds what this user's own reviews have learned
                (to / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, to / rel)
            print(f"Copied {name} to {to}", flush=True)
        books = PLACES[app] / "book-experts"
        if subprocess.run([sys.executable, str(books / "scripts" / "get_books.py"), *(["--from", str(mine)] if mine else [])]).returncode:
            failed.append(app)
        else:
            mine = mine or books / "books"  # the second app doesn't download them again
    if failed:
        sys.exit("The skill is installed, but it will not start until every book is there.")
    print("\nInstalled. Start a new session, then type " + " or ".join({"claude": "/code-guardians in Claude Code", "codex": "$code-guardians in Codex"}[x] for x in apps) + ", followed by the code folder.")


if __name__ == "__main__":
    main()
