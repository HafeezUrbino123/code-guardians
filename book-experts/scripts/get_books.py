#!/usr/bin/env python3
"""Download the seven books from their official pages and split them into chapter texts.

  python3 get_books.py                 download what is missing (about 65 MB) and build the texts
  python3 get_books.py --from FOLDER   use PDFs you already have, download only the others

The books are not part of this project. Each file is checked against a known checksum before it is used.
Works with pdftotext (poppler) if it is installed; otherwise it uses pypdf, in a temporary environment.
"""
import argparse, bisect, hashlib, os, re, shutil, subprocess, sys, tempfile, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOOKS = [  # folder, file, title, official download, SHA-256, licence
    ("data-structures", "01-Open-Data-Structures.pdf", "Open Data Structures",
     "https://opendatastructures.org/ods-python.pdf", "2bdd7e8129fff83daf04cd594fce5236d72b1d8b8c72832fde22ea762a7e014f", "CC BY"),
    ("operating-systems", "02-Operating-System-Fundamentals.pdf", "Operating System Fundamentals",
     "https://cdn.alg.manifoldapp.org/store/actioncallout/3/d/4/3d40dd0f-2fbf-4869-8491-de5710e07e2b/attachment/6d91d1e3073af520afaca981b4967c60.pdf", "bfbeeff054019d736d775da81ce7daad68625ac3eebc0bcaad927988f3f14786", "CC BY 4.0"),
    ("database-design", "03-Database-Design.pdf", "Database Design (2nd edition)",
     "https://ecampusontario.pressbooks.pub/databasedesign02/open/download?type=print_pdf", "7f3106627b865ae2d15908421a87702dff6c66c591517c6c860feed5c7e47218", "CC BY 4.0"),
    ("postgresql", "03-PostgreSQL-16-Manual.pdf", "PostgreSQL 16 Documentation",
     "https://www.postgresql.org/files/documentation/pdf/16/postgresql-16-A4.pdf", "4cf9a4f56001191572e07959396120de0d61ca65d29072df66f9e656c24ae568", "PostgreSQL License"),
    ("computer-networks", "04-Introduction-to-Computer-Networks.pdf", "An Introduction to Computer Networks",
     "https://intronetworks.cs.luc.edu/current2/ComputerNetworks.pdf", "7802ff81caa07acf953681fc27de314ac872c7825dc552f066daf88538cb9310", "CC BY-NC-ND"),
    ("software-engineering", "05-SWEBOK.pdf", "SWEBOK Guide V4",
     "https://ieeecs-media.computer.org/media/education/swebok/swebok-v4.pdf", "0c9db4da0b2425c58cf778b99131eb31bb6c188e98b67163a549a1366d96e511", "copyright IEEE; personal and educational use"),
    ("deep-learning", "06-Dive-into-Deep-Learning.pdf", "Dive into Deep Learning",
     "https://github.com/d2l-ai/d2l-en/releases/download/v0.17.6/d2l-en-mxnet-full-0.17.6.pdf", "a105c22630dacae181d69ee2324ade0eada98413cf61f1f76850a1931f499b7b", "CC BY-SA 4.0"),
]
PART = re.compile(r"`\.\./\.\./references/([^`/]+)/([^`]+)` \(pages (\d+)-(\d+)\)")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(url, to):
    """curl first, because Python on a Mac often has no certificates."""
    agent = "code-guardians-installer"
    if shutil.which("curl"):
        r = subprocess.run(["curl", "-fsSL", "--retry", "3", "--connect-timeout", "30", "-A", agent, "-o", str(to), url], capture_output=True, text=True)
        if r.returncode:
            raise OSError(r.stderr.strip() or f"curl ended with {r.returncode}")
        return
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": agent}), timeout=60) as r, open(to, "wb") as f:
        shutil.copyfileobj(r, f)


def need_pypdf():
    """Import pypdf; if it is missing, start again in a temporary environment that has it."""
    try:
        import pypdf
        return pypdf
    except ImportError:
        if os.environ.get("CODE_GUARDIANS_ENV"):
            raise
    print("Preparing a PDF reader (pypdf) in a temporary folder ...", flush=True)
    with tempfile.TemporaryDirectory() as d:
        subprocess.run([sys.executable, "-m", "venv", d], check=True)
        py = next(p for p in (Path(d, "bin", "python"), Path(d, "Scripts", "python.exe")) if p.exists())
        subprocess.run([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check", "pypdf==6.12.1"], check=True)
        sys.exit(subprocess.run([str(py), __file__, *sys.argv[1:]], env=dict(os.environ, CODE_GUARDIANS_ENV="1")).returncode)


def tidy(page):
    lines = [l.rstrip().replace("\u00ad", "") for l in page.replace("\r", "").split("\n")]
    margin = min((len(l) - len(l.lstrip()) for l in lines if l.strip()), default=0)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(l[margin:] for l in lines)).strip("\n")


def read_pages(folder, pdf):
    if shutil.which("pdftotext"):
        # SWEBOK is printed in two columns, which -layout would mix
        cmd = ["pdftotext", *([] if folder == "software-engineering" else ["-layout"]), "-enc", "UTF-8", str(pdf), "-"]
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode == 0:
            return [tidy(p) for p in r.stdout.decode("utf8", "replace").split("\f")[:-1]]
    return [tidy(p.extract_text() or "") for p in need_pypdf().PdfReader(str(pdf)).pages]


def agent_files(folder):
    return [p for p in sorted((ROOT / "agents" / folder).glob("*.md")) if p.name != "CATALOG.md"]


def parts(folder):
    """[(agent file, text file, first page, last page)]"""
    return [(a, name, int(p), int(q)) for a in agent_files(folder) for _, name, p, q in PART.findall(a.read_text(encoding="utf8"))]


def move_pages(folder, pdf):
    """A newer edition has the same chapters on other pages: correct the page numbers in the agent files."""
    reader, found = need_pypdf().PdfReader(str(pdf)), {}
    squash = lambda t: re.sub(r"\W+", "", t).lower()

    def walk(items):
        for o in items:
            if isinstance(o, list):
                walk(o)
            else:
                found.setdefault(squash(str(o.title)), set()).add(reader.get_destination_page_number(o) + 1)
    walk(reader.outline)
    anchors, twice, missing = {}, [], []
    for a in agent_files(folder):
        text = a.read_text(encoding="utf8")
        name, label, first = re.search(r"\*\*(.+?)\*\* \((.+?) of \*.*?PDF pages (\d+)-", text).groups()
        titles = [(f"{label}. {name}" if label.split()[0] in ("chapter", "appendix") else name, int(first))]
        titles += [(m[1], int(m[2])) for line in re.findall(r"Covers: (.+)", text) for t in line.split("; ") for m in [re.match(r"(.+) \(p(\d+)\)", t.strip())] if m]
        for t, old in titles:
            at = found.get(squash(t), ())
            if len(at) == 1:
                anchors[old] = min(*at, anchors.get(old, 10**6))
            elif at:
                twice.append((old, at))
            else:
                missing.append(t)
    if len(missing) > 60 or not anchors:
        raise ValueError(f"this edition is too different: {len(missing)} chapter or section titles were not found in it")
    olds, last = sorted(anchors), len(reader.pages)

    def new(p):
        i = max(bisect.bisect_right(olds, p) - 1, 0)
        return max(1, min(last + 1, anchors[olds[i]] + p - olds[i]))
    # a title that occurs more than once: take the one closest to where it should be
    more = {}
    for old, at in twice:
        if old not in anchors:
            best = min(at, key=lambda n: abs(n - new(old)))
            more[old] = min(best, more.get(old, best))
    anchors.update(more)
    olds = sorted(anchors)
    span = lambda m: f"{m[1]}{new(int(m[2]))}-{max(new(int(m[2])), new(int(m[3]) + 1) - 1)}"
    for a in agent_files(folder):
        text = a.read_text(encoding="utf8")
        text = re.sub(r"(\bpages )(\d+)-(\d+)", span, text)
        a.write_text(re.sub(r"\(p(\d+)\)", lambda m: f"(p{new(int(m[1]))})", text), encoding="utf8")


def one_book(folder, file, title, url, known, mine):
    pdf, out = ROOT / "books" / file, ROOT / "references" / folder
    pdf.parent.mkdir(exist_ok=True)
    same = pdf.exists() and sha(pdf) == known
    if same and all((out / n).is_file() and (out / n).stat().st_size for _, n, _, _ in parts(folder)):
        return "already there"
    if not pdf.exists() or not (same or folder == "postgresql"):
        part = pdf.with_suffix(".part")
        own = next((p for p in mine if p.name == file or sha(p) == known), None)
        try:
            if own:
                shutil.copyfile(own, part)
            else:
                print(f"Downloading {title} ...", flush=True)
                download(url, part)
            with open(part, "rb") as f:
                if f.read(5) != b"%PDF-":
                    raise ValueError("what arrived is not a PDF")
            same = sha(part) == known
            if not same and folder != "postgresql":
                raise ValueError("this is not the edition that the chapter agents were written for")
            os.replace(part, pdf)
        finally:
            if part.exists():
                part.unlink()
    if not same:
        print("This PostgreSQL 16 manual is another edition; finding the chapters in it ...", flush=True)
        move_pages(folder, pdf)
    pages, todo = read_pages(folder, pdf), parts(folder)
    out.mkdir(parents=True, exist_ok=True)
    for agent, name, a, b in todo:
        if b > len(pages):
            raise ValueError(f"{name} should reach page {b}, but the book has {len(pages)} pages")
        n = [x for x in todo if x[0] == agent]
        heading = agent.read_text(encoding="utf8").split("\n", 1)[0] + (f" (part {[x[1] for x in n].index(name) + 1} of {len(n)})" if len(n) > 1 else "")
        body = "".join(f"\n\n[PDF page {i}]\n\n{pages[i - 1]}" for i in range(a, b + 1))
        if len(body) < 200:
            raise ValueError(f"no text could be read for {name}")
        (out / name).write_text(f"{heading}\n\nBook: {title}. PDF pages {a}-{b}.\n{body}\n", encoding="utf8")
    return f"{len(todo)} chapter texts"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="mine", type=Path, help="a folder with PDFs you already have")
    a = ap.parse_args()
    if a.mine and not a.mine.is_dir():
        sys.exit(f"Not a folder: {a.mine}")
    mine, bad = sorted(a.mine.glob("*.pdf")) if a.mine else [], []
    for folder, file, title, url, known, licence in BOOKS:
        try:
            print(f"{title}: {one_book(folder, file, title, url, known, mine)}", flush=True)
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            bad.append(title)
            print(f"{title}: FAILED, {e}\n  Download it yourself from {url}, save it as {file}, and run this again with --from <its folder>.", flush=True)
    if bad:
        sys.exit(f"\nNOT READY: {len(bad)} of {len(BOOKS)} books are missing. Run this again to try those once more.")
    print(f"READY: all {len(BOOKS)} books are in {ROOT}")


if __name__ == "__main__":
    main()
