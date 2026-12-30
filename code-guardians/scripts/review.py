#!/usr/bin/env python3
"""The mechanical part of a Code Guardians review.

For the lead:
  review.py start    <report> <code>    check that all agents are ready; writes plan.json and a snapshot of the code
  review.py coverage <report>           every agent is called, or left out because the user said so; writes coverage.md
  review.py workflow <report> <stage>   writes run/<stage>.js, which calls the agents still needed (find, deep, join, verify, prove)
  review.py status   <report>           what is still missing in every stage
  review.py check    <report>           quotes and code are real; writes findings.json
  review.py merge    <report>           puts the joiners' answers together in joins.json; lists what is left
  review.py replay   <report>           runs every proof again, before and after its fix; writes replay.json
  review.py finish   <report>           the counts add up; writes the PDFs, FIX-PROMPTS.md and verdicts.json
  review.py recheck  <report>           runs the proofs on the code as it is now: which problems are solved?
For the agents:
  review.py validate <report> <agent>   form, quotes, code and chapter sections of one report
  review.py titles   <report>           every problem reported so far
  review.py lab      <report> <name>    a fresh copy of the code to run things in
  review.py patch    <report> <finding> saves the change made in the -after copy
"""
import difflib, functools, hashlib, html, json, os, re, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
BOOKS = SKILL.parent / "book-experts"
LEVELS = ["Critical", "High", "Medium", "Low"]
VERDICTS = ["CONFIRMED", "REJECTED", "UNPROVEN", "JOINED"]
RESULTS = {"FOLLOWED", "BROKEN", "DOES NOT APPLY", "COULD NOT CHECK"}
LAST = 3  # most rounds of looking for what is still missing
SPECIAL = {
    "night-intruder": ("Night Intruder", "Tries to get in, see other people's data or get something for free"),
    "rush-hour": ("Rush Hour", "Looks at what happens when things happen at the same moment or stop halfway"),
    "odd-customer": ("Odd Customer", "Gives the code strange, empty, huge or wrong input and checks the calculations"),
    "ten-years-on": ("Ten Years On", "Looks at what breaks when users, data and time grow"),
    "truth-teller": ("Truth Teller", "Compares what the software promises with what it really does"),
}
SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", "bower_components", "dist", "build", "out", "target", "vendor", "Pods", "coverage", "DerivedData",
             "__pycache__", ".venv", "venv", ".tox", ".next", ".nuxt", ".turbo", ".expo", ".gradle", ".dart_tool", ".idea", ".cache", ".pytest_cache", ".mypy_cache", ".parcel-cache"}
CODE_EXT = set(""".py .js .jsx .ts .tsx .mjs .cjs .vue .svelte .html .css .scss .java .kt .kts .swift .m .mm .h .c .cc .cpp .hpp .cs .go .rs .rb .php .pl .lua .scala .dart
    .ex .exs .erl .clj .r .jl .sql .prisma .graphql .proto .sh .bash .zsh .ps1 .yml .yaml .toml .ini .cfg .conf .json .xml .gradle .tf .ipynb .md .mdx .txt""".split())
CODE_NAMES = {"Dockerfile", "Makefile", "Procfile", "Gemfile", "Rakefile", "Caddyfile", "Jenkinsfile"}
GENERATED = re.compile(r"\.min\.|(^|[-.])lock(\.|$)|package-lock|npm-shrinkwrap")
PRIVATE = re.compile(r"^\.env(?!.*\.(example|sample|template)$)|\.(pem|p12|pfx|key|keystore|jks|p8|mobileprovision)$|^id_(rsa|ed25519|ecdsa)|^google-services\.json$|^GoogleService-Info\.plist$|^credentials\.json$|service[-_]?account.*\.json$|^\.(npmrc|pgpass|netrc)$")
FINDING_KEYS = ["title", "file", "code", "what_goes_wrong", "level", "explain", "fix", "fix_steps", "how_to_confirm"]


def stop(lines):
    print("NOT READY:")
    for l in lines:
        print("  -", l)
    sys.exit(1)


def load(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        stop([f"{path} does not exist"])
    except ValueError as e:
        stop([f"{path} is not valid JSON: {e}"])


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")


def code_files(root):
    """({relative path: lines} of the code a person wrote, folders that were left out)."""
    files, left = {}, set()
    for d, dirs, names in os.walk(root):
        rel = os.path.relpath(d, root)
        left |= {os.path.normpath(os.path.join(rel, n)) for n in dirs if n in SKIP_DIRS}
        dirs[:] = sorted(n for n in dirs if n not in SKIP_DIRS)
        for n in sorted(names):
            p = Path(d) / n
            if (p.suffix.lower() in CODE_EXT or n in CODE_NAMES) and not GENERATED.search(n) and not PRIVATE.search(n) and not p.is_symlink() and p.stat().st_size < 400_000:
                files[os.path.normpath(os.path.join(rel, n))] = p.read_bytes().count(b"\n") + 1
    return files, sorted(left)


def snapshot(root):
    return {f: hashlib.sha1((root / f).read_bytes()).hexdigest() for f in code_files(root)[0]}


@functools.lru_cache(maxsize=None)
def chapters():
    if not (BOOKS / "agents").is_dir():
        stop([f"the book-experts skill was not found at {BOOKS}; it comes with this one and belongs next to it"])
    return sorted(f"{p.parent.name}/{p.stem}" for p in (BOOKS / "agents").glob("*/*.md") if p.name != "CATALOG.md")


def report_file(rep, ch):
    return rep / "chapters" / (ch.replace("/", "--") + ".json")


def start(rep, code):
    every, bad = chapters(), []
    for c in every:
        text = (BOOKS / "agents" / f"{c}.md").read_text()
        files = re.findall(r"`(\.\./\.\./references/[^`]+)`", text)
        here = BOOKS / "agents" / c.split("/")[0]
        if not files or not all((here / f).is_file() and (here / f).stat().st_size for f in files):
            bad.append(f"chapter text missing: {c}")
        if c not in roster():
            bad.append(f"no code name in ROSTER.txt: {c}")
    if any(b.startswith("chapter text") for b in bad):
        bad = bad[:3] + [f"{len(bad)} chapter texts are missing in all. They come from the seven books, which each user downloads once. Ask the user, then run: python3 \"{BOOKS}/scripts/get_books.py\""]
    code = Path(code).expanduser().resolve()
    if not code.is_dir():
        bad.append(f"not a folder: {code}")
    if rep == code or code in rep.parents:
        bad.append("the report folder must not be inside the code folder")
    if (rep / "plan.json").exists():
        bad.append("this review was already started; run status to see what is left")
    if bad:
        stop(bad)
    (rep / "chapters").mkdir(parents=True, exist_ok=True)
    save(rep / "plan.json", {"code": str(code), "scope": "all", "agents": {c: {"job": "Looks for: " + roster()[c][2][0].lower() + roster()[c][2][1:], "files": ["."]} for c in every}, "left_out": {}, "extras": {}})
    save(rep / "snapshot.json", snapshot(code))
    files, left = code_files(code)
    print(f"{len(every)} of {len(every)} agents are ready. Wrote plan.json with all of them.")
    print(f"{len(files)} code files, {sum(files.values())} lines. Folders left out: {', '.join(left[:20]) or 'none'}{' and more' if len(left) > 20 else ''}")


def decisions(rep):
    """Return the plan and {chapter: (called, reason, files)}; stop if any agent is unaccounted for."""
    plan, every = load(rep / "plan.json"), chapters()
    yes, no, bad, out = plan.get("agents", {}), plan.get("left_out", {}), [], {}
    if not Path(plan.get("code", "")).is_dir() or not plan.get("code"):
        bad.append('"code" in plan.json is not a folder')
    if no and plan.get("scope", "all") == "all":
        bad.append('the scope is "all", so no agent may be left out; only the user can choose fewer, and then "scope" holds their words')
    names = set(every)
    books = {c.split("/")[0] for c in every}
    for key in list(yes) + list(no):
        if key not in names and not (key in no and key.endswith("/*") and key[:-2] in books):
            bad.append(f"unknown chapter: {key}")
    for c in every:
        wide = c.split("/")[0] + "/*"
        if c in yes and c in no:
            bad.append(f"listed as both called and left out: {c}")
        elif c in yes:
            e = yes[c]
            if not isinstance(e, dict) or not all(e.get(k) for k in ("job", "files")):
                bad.append(f'needs "job" and "files": {c}')
                continue
            for f in e["files"]:
                if plan.get("code") and not (Path(plan["code"]) / f).exists():
                    bad.append(f"{c}: file not found: {f}")
            out[c] = (True, e["job"], e["files"])
        elif no.get(c) or no.get(wide):
            out[c] = (False, no.get(c) or no[wide], [])
        else:
            bad.append(f"not in the plan: {c}")
    if bad:
        stop(bad[:40] + ([f"and {len(bad) - 40} more"] if len(bad) > 40 else []))
    return plan, out


def coverage(rep):
    plan, dec = decisions(rep)
    lines = ["# Coverage", "", "| Chapter agent | Called | Job, or reason it was left out | Start files |", "|---|---|---|---|"]
    count = {}
    for c, (a, why, files) in dec.items():
        cell = lambda s: str(s).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {c} | {'YES' if a else 'NO'} | {cell(why)} | {cell(', '.join(files))} |")
        n = count.setdefault(c.split("/")[0], [0, 0])
        n[0] += a
        n[1] += 1
    (rep / "coverage.md").write_text("\n".join(lines) + "\n")
    for b, (a, t) in count.items():
        print(f"{b}: {a} of {t} agents")
    print(f"Total: {sum(a for a, _ in count.values())} of {len(dec)} agents will be called. Wrote coverage.md.")


def thin(f):
    """What is too short or in the wrong form for the report."""
    bad = []
    if len(str(f["explain"]).split()) < 40:
        bad.append("explain needs a full paragraph (40 words or more)")
    if len(str(f["fix"]).split()) < 20:
        bad.append("fix needs at least 20 words")
    if not isinstance(f["fix_steps"], list) or not all(isinstance(t, str) for t in f["fix_steps"]):
        bad.append("fix_steps must be a list of sentences")
    return bad


def words(e, v):
    """A finding's texts: the agent's own, unless the lead corrected them in verdicts.json."""
    keys = {"title": "problem", "explain": "explain", "fix": "fix", "fix_steps": "fix_steps", "how_to_confirm": "confirm"}
    return {name: v.get(k) or v.get(name) or e[k] for k, name in keys.items()}


def problems(path, ch):
    """What is wrong with one chapter report, or an empty list."""
    try:
        d = json.loads(path.read_text())
    except FileNotFoundError:
        return ["missing"]
    except ValueError as e:
        return [f"not valid JSON: {e}"]
    if not isinstance(d, dict):
        return ["not a JSON object"]
    bad = []
    if d.get("chapter") != ch:
        bad.append(f'"chapter" should be {ch}')
    if len(str(d.get("summary", "")).split()) < 40:
        bad.append('"summary" needs a full paragraph (40 words or more)')
    ids = set()
    extra = ch.startswith("extra/")
    if not d.get("principles") and not extra:
        bad.append("no principles")
    for p in d.get("principles", []):
        ids.add(p.get("id"))
        if p.get("result") not in RESULTS:
            bad.append(f"{p.get('id')}: unknown result {p.get('result')!r}")
        if not isinstance(p.get("page"), int) or not p.get("quote"):
            bad.append(f"{p.get('id')}: needs a page number and a quote")
    for kind in ("findings", "outside"):
        for i, f in enumerate(d.get(kind, []), 1):
            miss = [k for k in FINDING_KEYS if not f.get(k)]
            if miss:
                bad.append(f"{kind} {i}: missing {', '.join(miss)}")
            elif f["level"] not in LEVELS:
                bad.append(f"{kind} {i}: unknown level {f['level']!r}")
            else:
                bad += [f"{kind} {i}: {t}" for t in thin(f)]
            q = f.get("principle")
            if extra:
                if q and (not isinstance(q, dict) or q.get("chapter") not in chapters() or not isinstance(q.get("page"), int) or not q.get("quote") or not q.get("principle")):
                    bad.append(f'finding {i}: "principle" needs a chapter that exists, principle, page and quote, or must be left out')
            elif kind == "findings" and q not in ids:
                bad.append(f"finding {i}: principle {f.get('principle')!r} is not in the list")
    return bad


def state(rep):
    plan, dec = decisions(rep)
    done, failed, todo = [], [], []
    for c, (a, *_ ) in dec.items():
        if not a:
            continue
        bad = problems(report_file(rep, c), c)
        if not bad:
            done.append(c)
        elif plan["agents"][c].get("failed"):
            failed.append(c)
        else:
            todo.append((c, bad))
    for c, e in plan.get("extras", {}).items():
        bad = problems(report_file(rep, c), c)
        if not bad:
            done.append(c)
        elif e.get("failed"):
            failed.append(c)
        elif not (e.get("optional") and bad == ["missing"]):
            todo.append((c, bad))
    return plan, dec, done, failed, todo


def read_by(rep, done):
    """{file: agents that read all of it}"""
    plan, out = load(rep / "plan.json"), {}
    for c in done:
        for f in json.loads(report_file(rep, c).read_text()).get("files_read", []):
            f = os.path.normpath(str(f))
            if os.path.isabs(f):
                f = os.path.relpath(f, plan["code"])
            out.setdefault(f, []).append(c)
    return out


def unread(rep, done):
    files = code_files(Path(load(rep / "plan.json")["code"]))[0]
    seen = read_by(rep, done)
    return {f: n for f, n in files.items() if f not in seen}


def status(rep):
    _, _, done, failed, todo = state(rep)
    print(f"Agents: {len(done)} done, {len(failed)} failed, {len(todo)} to do")
    for c, bad in todo[:60]:
        print(f"  {c}: {'; '.join(bad[:4])}")
    left = unread(rep, done)
    print(f"Files nobody has read in full: {len(left)}")
    if (rep / "findings.json").exists() and (rep / "joins.json").exists():
        _, need, bad = verdicts(rep)
        for k, ids in need.items():
            print(f"{k}: {', '.join(ids) or 'none'}")
        for b in bad:
            print("  -", b)


def sections(ch):
    """[(title, first page, last page)] of a chapter, from its agent file."""
    out = []
    for line in re.findall(r"Covers: (.+)", (BOOKS / "agents" / f"{ch}.md").read_text()):
        for t in line.split("; "):
            m = re.match(r"(.+) \(p(\d+)\)\.?$", t.strip())
            if m:
                out.append((m[1], int(m[2])))
    return [(t, a, out[n + 1][1] if n + 1 < len(out) else 10**6) for n, (t, a) in enumerate(out)]


def validate(rep, ch):
    path, root = report_file(rep, ch), Path(load(rep / "plan.json")["code"])
    bad = problems(path, ch)
    if bad:
        stop(bad)
    d, pages = json.loads(path.read_text()), {} if ch.startswith("extra/") else pages_of(ch)
    for p in d.get("principles", []):
        real, page = check_quote(pages, p["page"], p["quote"])
        if not real:
            bad.append(f"{p['id']}: these words are not in the chapter: {p['quote']}")
        elif page != p["page"]:
            bad.append(f"{p['id']}: the quote is on page {page}, not {p['page']}")
    for kind in ("findings", "outside"):
        for i, f in enumerate(d.get(kind, []), 1):
            why = check_code(root, f)[0]
            if why:
                bad.append(f"{kind} {i}: {why}")
            q = f.get("principle")
            if isinstance(q, dict) and not check_quote(pages_of(q["chapter"]), q["page"], q["quote"])[0]:
                bad.append(f"{kind} {i}: these words are not in {q['chapter']}: {q['quote']}")
    for f in d.get("files_read", []):
        if not (root / f).is_file():
            bad.append(f"files_read: no such file: {f}")
    skipped = [squash(str(t)) for t in d.get("sections_skipped", [])]
    used = [p["page"] for p in d.get("principles", [])]
    silent = [t for t, a, b in ([] if ch.startswith("extra/") else sections(ch))
              if not any(a <= n <= b for n in used) and not any(squash(t) in k or k in squash(t) for k in skipped if k)]
    if silent:
        bad.append("no principle from these sections, and they are not in sections_skipped. Read them, then add their principles or list the titles there: "
                   + "; ".join(silent[:25]) + (f"; and {len(silent) - 25} more" if len(silent) > 25 else ""))
    if bad:
        stop(bad)
    print("VALID")


def titles(rep):
    for p in sorted((rep / "chapters").glob("*.json")):
        try:
            d = json.loads(p.read_text())
            for f in d.get("findings", []) + d.get("outside", []):
                print(f"[{f['level']}] {f['file']}:{f['start_line']} {f['title']} ({d['chapter']})")
        except (ValueError, KeyError, TypeError, AttributeError):
            continue


def workflow(rep, stage, lanes=4):
    """Write run/<stage>.js with a prompt for every agent this stage still needs."""
    plan, dec, done, failed, todo = state(rep)
    me = f'python3 "{Path(__file__).resolve()}"'
    data = {}
    ground = f"Code folder: {plan['code']}\nReport folder: {rep}\nBooks folder: {BOOKS}\nSkill folder: {SKILL}\nCode map: {rep}/code-map.md\n"
    ending = lambda c: f"Write your report to: {report_file(rep, c)}\nValidate command: {me} validate \"{rep}\" {c}\n"
    if stage != "find" and any(not c.startswith("extra/") for c, _ in todo):
        stop(["the find stage is not finished; run status"])
    if stage == "find":
        data["items"] = []
        for c, _ in todo:
            if c.startswith("extra/"):
                continue
            name, lab, book, team = agent_info(c)
            known = SKILL / "checklists" / report_file(rep, c).name
            data["items"].append({"id": c, "name": name, "team": team, "prompt":
                f"You are {name}, the agent for {lab} of {book}, in a code review.\nRead {SKILL}/agents/chapter-reviewer.md and carry it out exactly.\n"
                f"Chapter: {c}\n{ground}" + (f"Checklist from earlier reviews: {known}\n" if known.exists() else "")
                + f"Your job: {dec[c][1]}\nStart with these files: {', '.join(dec[c][2])}\n" + ending(c)})
        size = len(data["items"])
    elif stage == "deep":
        if (rep / "findings.json").exists():
            stop(["findings.json already exists, so new reports would change the numbers of the findings"])
        extras = plan.setdefault("extras", {})
        for b in sorted({c.split("/")[0] for c in done if not c.startswith("extra/")}):
            extras.setdefault(f"extra/captain-{b}", {"job": "Looks for what the team missed, and for problems that need several chapters to see", "mission": f"Captain, of the team for the book `{b}`"})
        for k, (n, j) in SPECIAL.items():
            extras.setdefault(f"extra/special-{k}", {"job": j, "mission": n})
        if not any(c.startswith("extra/reader-") for c in extras):
            batch, lines, n = [], 0, 0
            left = list(unread(rep, done).items())
            for i, (f, size) in enumerate(left):
                batch.append(f)
                lines += size
                if lines > 1500 or len(batch) == 15 or i == len(left) - 1:
                    n += 1
                    extras[f"extra/reader-{n}"] = {"job": "Reads the files that no other agent had read in full", "mission": "File Reader", "files": batch}
                    batch, lines = [], 0
        for n in range(1, LAST + 1):
            extras.setdefault(f"extra/last-{n}", {"job": "Searches for anything that everyone else missed", "mission": "Last Look", "optional": True})
        save(rep / "plan.json", plan)
        data = {"items": [], "last": []}
        for c, e in extras.items():
            if c in done or e.get("failed"):
                continue
            name, kind = agent_info(c)[0], c[6:].split("-")[0]
            data["last" if kind == "last" else "items"].append({"id": c, "name": name, "phase": {"captain": "Captains", "reader": "File readers", "special": "Special agents", "last": "Last look"}[kind], "prompt":
                f"You are {name}, a special agent in a code review.\nRead {SKILL}/agents/special-agent.md and carry it out exactly.\nYour mission: {e['mission']}\nAgent id: {c}\n{ground}"
                + (f"Files to read in full:\n" + "\n".join("- " + f for f in e["files"]) + "\n" if e.get("files") else "")
                + f"Find command: python3 \"{BOOKS}/scripts/find.py\" \"words to look for\"\n" + (f"Titles command: {me} titles \"{rep}\"\n" if kind == "last" else "") + ending(c)})
        size = len(data["items"]) + len(data["last"])
    elif stage == "join":
        items = [e for e in load(rep / "findings.json") if "dropped" not in e]
        if any((rep / "votes").glob("*.json")):
            stop(["the findings already have votes"])
        by_file = {}
        for e in items:
            by_file.setdefault(e["file"], []).append(e["id"])
        groups = []  # whole files stay together, about 60 findings to an agent
        for f, ids in sorted(by_file.items()):
            if not groups or len(groups[-1][1]) + len(ids) > 60:
                groups.append(([], []))
            groups[-1][0].append(f)
            groups[-1][1].extend(ids)
        (rep / "joins").mkdir(exist_ok=True)
        data["items"] = [{"name": f"Joiner {n}", "prompt": f"You are Joiner {n} in a code review.\nRead {SKILL}/agents/joiner.md and carry it out exactly.\n{ground}Findings file: {rep}/findings.json\nYour findings: {', '.join(ids)}\nWrite your answer to: {rep}/joins/{n}.json\n"}
                         for n, (_, ids) in enumerate(groups, 1) if not (rep / "joins" / f"{n}.json").exists()]
        size = len(data["items"])
    elif stage in ("verify", "prove"):
        items = {e["id"]: e for e in load(rep / "findings.json")}
        ver, need, bad = verdicts(rep)
        if bad:
            stop(bad)
        role = lambda r, ids: f"You are the {r} in a code review.\nRead {SKILL}/agents/finding-checker.md and carry it out exactly.\nYour role: {r}\n{ground}Findings file: {rep}/to-check.json\nYour findings: {ids}\nWrite your votes in: {rep}/votes/\n"
        if stage == "verify":
            (rep / "votes").mkdir(exist_ok=True)
            # the checkers don't see who reported a finding or how serious that agent thought it was
            save(rep / "to-check.json", [{k: v for k, v in e.items() if k not in ("level", "chapter", "also")} for e in items.values() if "dropped" not in e])
            left = sorted(need["Need votes"], key=lambda i: (items[i]["file"], items[i]["start_line"]))
            groups = [left[n : n + 5] for n in range(0, len(left), 5)]
            data = {"judge": role("Judge", "{IDS}"), "batches": [{"ids": g, "tracer": role("Tracer", ", ".join(g)), "defender": role("Defender", ", ".join(g))} for g in groups]}
            size = 2 * len(groups)
        else:
            if need["Need votes"]:
                stop([f"these findings still need votes: {', '.join(need['Need votes'])}"])
            data = {"lanes": int(lanes), "items": []}
            for i in ranked(ver):
                if i not in need["Need a proof"] + need["Need a fix"]:
                    continue
                lab = lambda name: f"Lab command: {me} lab \"{rep}\" {name}\n"
                head = lambda r: f"You are the {r} for one finding in a code review.\nRead {SKILL}/agents/lab-agent.md and carry it out exactly.\nYour role: {r}\nFinding: {i}, in {rep}/findings.json\nVotes: {rep}/votes/{i}--*.json\n{ground}"
                data["items"].append({"id": i, "prove": head("Prover") + lab(f"{i}-before") + f"Then answer with the result.\n" if i in need["Need a proof"] else "",
                    "fix": head("Fixer") + lab(f"{i}-after") + f"Proof: {rep}/proofs/{i}.json and {rep}/proofs/{i}/run.sh\nPatch command: {me} patch \"{rep}\" {i}\nReview file, if there is one: {rep}/fixes/{i}--review.json\nThen answer with the exit code of the proof after your fix.\n",
                    "review": head("Fix reviewer") + f"Patch: {rep}/fixes/{i}.patch\nFixed copy: {rep}/lab/{i}-after\nProof: {rep}/proofs/{i}/run.sh\nThen answer with the same content.\n"})
                for d in ("proofs", "fixes"):
                    (rep / d).mkdir(exist_ok=True)
            size = len(data["items"])
    else:
        stop([f"unknown stage {stage!r}: use find, deep, join, verify or prove"])
    if not size:
        print(f"Nothing left to do in the {stage} stage.")
        return
    text = (SKILL / "workflows" / f"{stage}.js").read_text().replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("\u2028", " ").replace("\u2029", " "), 1)
    out = rep / "run" / f"{stage}.js"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text)
    # the same prompts as files, for tools that cannot run the script
    folder = rep / "run" / stage
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    for n, it in enumerate(data.get("items", []) + data.get("last", []) + data.get("batches", []), 1):
        for k in ("prompt", "tracer", "defender", "prove", "fix", "review"):
            if it.get(k):
                name = "-".join([f"{n:03d}", re.sub(r"\W+", "-", it.get("id") or it.get("name") or "-".join(it["ids"]))] + ([k] if k != "prompt" else []))
                (folder / f"{name}.txt").write_text(it[k])
    if "judge" in data:
        (folder / "judge.txt").write_text(data["judge"])
    print(f"Wrote {out}: {size} {'findings to prove and fix' if stage == 'prove' else 'agents'}.")


def merge(rep):
    """Put the joiners' answers together. The lead then joins what is the same in different files."""
    if any((rep / "votes").glob("*.json")):
        stop(["the findings already have votes"])
    items, out, seen, bad = {e["id"]: e for e in load(rep / "findings.json") if "dropped" not in e}, {}, set(), []
    for p in sorted((rep / "joins").glob("*.json")):
        for to, dup in load(p).items():
            for i in [to, *dup]:
                if i not in items or i in seen:
                    bad.append(f"joins/{p.name}: {i} is unknown or used twice")
                seen.add(i)
            out[to] = dup
    if bad:
        stop(bad)
    save(rep / "joins.json", out)
    gone = {i for dup in out.values() for i in dup}
    left = [e for i, e in items.items() if i not in gone]
    print(f"{len(items)} findings, {len(left)} left after joining. Wrote joins.json.")
    for e in sorted(left, key=lambda e: (e["file"], e["start_line"])):
        print(f"  {e['id']} [{e['level']}] {e['file']}:{e['start_line']} {e['title']}" + (f" (+{len(out[e['id']])})" if out.get(e["id"]) else ""))


def lab(rep, name):
    """A fresh copy of the code without password files, and without links that lead out of it."""
    root, to = Path(load(rep / "plan.json")["code"]), rep / "lab" / name
    if not re.fullmatch(r"[\w-]+", name):
        stop(["the name may only have letters, digits and -"])
    if to.exists():
        print(f"{to}\n(this copy already existed and was left as it is)")
        return to
    to.mkdir(parents=True)
    fast = ["-cR"] if sys.platform == "darwin" else ["-R", "--reflink=auto"]
    if subprocess.run(["cp", *fast, f"{root}/.", str(to)], capture_output=True).returncode:
        subprocess.run(["cp", "-R", f"{root}/.", str(to)], check=True)
    shutil.rmtree(to / ".git", ignore_errors=True)
    inside, gone = to.resolve(), 0
    for d, dirs, names in os.walk(to):
        for n in dirs + names:
            p = Path(d) / n
            if p.is_symlink():
                t = Path(os.path.realpath(p))
                if inside != t and inside not in t.parents:
                    p.unlink()
            elif PRIVATE.search(n) and p.is_file():
                p.unlink()
                gone += 1
    print(f"{to}\n({gone} password files left out)")
    return to


def text_of(p):
    try:
        return p.read_bytes().decode()
    except FileNotFoundError:
        return ""
    except UnicodeDecodeError:
        return None


def patch(rep, i):
    """Write fixes/<finding>.patch: the difference between the original and the -after copy."""
    root, new = Path(load(rep / "plan.json")["code"]), rep / "lab" / f"{i}-after"
    if not new.is_dir():
        stop([f"{new} does not exist"])
    out, names = [], []
    for f in sorted(set(code_files(root)[0]) | set(code_files(new)[0])):
        a, b = text_of(root / f), text_of(new / f)
        if a == b:
            continue
        if a is None or b is None:
            print(f"NOT in the patch, because it is not a text file: {f}")
            continue
        cut = lambda t: [l + "\n" for l in t.split("\n")[:-1]] + ([t.split("\n")[-1]] if t.split("\n")[-1] else [])
        names.append(f)
        end = "\t" if " " in f else ""  # patch needs the tab after a name with spaces
        for l in difflib.unified_diff(cut(a), cut(b), f"a/{f}{end}" if (root / f).exists() else "/dev/null", f"b/{f}{end}" if (new / f).exists() else "/dev/null"):
            out.append(l if l.endswith("\n") else l + "\n\\ No newline at end of file\n")
    if not out:
        stop(["the -after copy is the same as the original"])
    (rep / "fixes").mkdir(exist_ok=True)
    (rep / "fixes" / f"{i}.patch").write_text("".join(out))
    print(f"Wrote {rep}/fixes/{i}.patch, which changes: {', '.join(names)}")
    if not applies(root, [rep / "fixes" / f"{i}.patch"])[0]:
        stop(["the patch does not apply to the original"])


def applies(root, patches):
    """Try patches one after another on a temporary copy of the files they touch; return [True or False]."""
    out = []
    with tempfile.TemporaryDirectory() as d:
        for p in patches:
            for f in re.findall(r"^(?:---|\+\+\+) [ab]/(.+?)\t?$", p.read_text(), re.M):
                t = Path(d) / f
                if not t.exists() and (root / f).is_file():
                    t.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(root / f, t)
            run = lambda *a: subprocess.run(["patch", "-p1", "-E", "-s", "-f", *a, "-i", str(p)], cwd=d, capture_output=True).returncode == 0
            out.append(run("--dry-run") and run())
    return out


def run_proof(rep, i, code):
    """The exit code of a proof on a copy of the code: 10 = the problem is there, 0 = it is not."""
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SHELL", "USER")}
    try:
        return subprocess.run(["sh", "run.sh"], cwd=rep / "proofs" / i, env=dict(env, CODE=str(code)), capture_output=True, timeout=180).returncode
    except subprocess.TimeoutExpired:
        return "too slow"


def replay(rep):
    """Don't take the agents' word for it: run each proof on a fresh copy and on the fixed copy."""
    ids = sorted((p.stem for p in (rep / "proofs").glob("F*.json") if json.loads(p.read_text()).get("result") == "SHOWN"), key=lambda i: int(i[1:]))

    def one(i):
        name = f"{i}-replay"
        shutil.rmtree(rep / "lab" / name, ignore_errors=True)
        with open(os.devnull, "w") as quiet:
            before = run_proof(rep, i, make(name, quiet)) if (rep / "proofs" / i / "run.sh").exists() else "no run.sh"
        fixed = rep / "fixes" / f"{i}.patch"
        after = None
        if fixed.exists():
            shutil.rmtree(rep / "lab" / name)
            with open(os.devnull, "w") as quiet:
                to = make(name, quiet)
            ok = subprocess.run(["patch", "-p1", "-E", "-s", "-f", "-i", str(fixed)], cwd=to, capture_output=True).returncode == 0
            after = run_proof(rep, i, to) if ok else "patch does not apply"
        shutil.rmtree(rep / "lab" / name, ignore_errors=True)
        return i, {"before": before, "after": after}

    def make(name, quiet):
        r = subprocess.run([sys.executable, "-B", __file__, "lab", str(rep), name], stdout=quiet, stderr=subprocess.PIPE)
        if r.returncode:
            stop([f"could not make a copy: {r.stderr.decode()[-300:]}"])
        return rep / "lab" / name

    with ThreadPoolExecutor(3) as pool:
        got = dict(pool.map(one, ids))
    save(rep / "replay.json", got)
    good = [i for i in ids if got[i] == {"before": 10, "after": 0}]
    print(f"{len(ids)} proofs run again. Problem shown before and gone after the fix: {len(good)}")
    for i in ids:
        if i not in good:
            print(f"  {i}: before {got[i]['before']}, after {got[i]['after']} (10 = problem is there, 0 = it is not)")


def recheck(rep):
    """Run the proofs of confirmed problems on the code as it is now."""
    ver = load(rep / "verdicts.json")
    items = {e["id"]: e for e in load(rep / "findings.json")}
    ids = [i for i in ranked(ver) if ver[i].get("shown")]
    shutil.rmtree(rep / "lab" / "now", ignore_errors=True)
    now = lab(rep, "now")
    for i in ids:
        code = run_proof(rep, i, now)
        print(f"{i} {'STILL THERE' if code == 10 else 'SOLVED' if code == 0 else f'the test could not run ({code}); check by reading'}: {words(items[i], ver[i])['problem']}")
    rest = [i for i in ranked(ver) if i not in ids]
    if rest:
        print(f"No proof to run for {', '.join(rest)}: check these by reading.")
    shutil.rmtree(rep / "lab", ignore_errors=True)


def verdicts(rep):
    """Put together what is known about each finding: (verdicts, what is still needed, what is wrong)."""
    items, joins = load(rep / "findings.json"), load(rep / "joins.json")
    opt = lambda p: load(p) if p.exists() else {}
    lead, again = opt(rep / "lead.json"), opt(rep / "replay.json")
    ids, into, out, bad = {e["id"] for e in items if "dropped" not in e}, {}, {}, []
    need = {"Need votes": [], "Need a proof": [], "Need a fix": []}
    for to, dup in joins.items():
        for i in dup:
            if i not in ids or to not in ids or i == to:
                bad.append(f"joins.json: {i} into {to}: unknown or dropped finding")
            elif i in into:
                bad.append(f"joins.json: {i} is joined twice")
            into[i] = to
    for i in list(into):  # a finding that others went into may itself go into a third
        way = [i]
        while way[-1] in into and into[way[-1]] not in way:
            way.append(into[way[-1]])
        if way[-1] in into:
            bad.append(f"joins.json: {' and '.join(way)} are joined in a circle")
        into[i] = way[-1]
    bad += [f"lead.json: unknown finding {i}" for i in lead if i not in ids]
    for e in items:
        i = e["id"]
        if "dropped" in e:
            continue
        if i in into:
            out[i] = {"verdict": "JOINED", "into": into[i]}
            continue
        mine = lead.get(i, {})
        t, d, j = (opt(rep / "votes" / f"{i}--{r}.json") for r in ("tracer", "defender", "judge"))
        for r, v in (("tracer", t), ("defender", d), ("judge", j)):
            if v and (v.get("verdict") not in VERDICTS[:3] or v.get("level") not in LEVELS or not v.get("evidence")):
                bad.append(f"votes/{i}--{r}.json needs verdict, level and evidence")
        same = t and d and t.get("verdict") == d.get("verdict") and (t["verdict"] != "CONFIRMED" or t.get("level") == d.get("level"))
        if j or same:
            v = {"verdict": (j or t).get("verdict"), "level": (j or t).get("level"), "evidence": j["evidence"] if j else f"{t['evidence']} {d['evidence']}", "by": "a judge, after two checkers disagreed" if j else "two checkers"}
        elif mine.get("verdict"):
            v = {"by": "the lead of the review"}
        else:
            need["Need votes"].append(i)
            continue
        proof, fix, review = opt(rep / "proofs" / f"{i}.json"), opt(rep / "fixes" / f"{i}.json"), opt(rep / "fixes" / f"{i}--review.json")
        ran = again.get(i, {})
        if proof and proof.get("result") not in ("SHOWN", "NOT SHOWN", "CANNOT RUN") or proof and not proof.get("how"):
            bad.append(f"proofs/{i}.json needs result and how")
        if v.get("verdict") == "CONFIRMED" and proof.get("result") == "NOT SHOWN":
            v.update(verdict="UNPROVEN", evidence=f"When it was tried in a copy of the code, the problem did not appear. {proof['how']}")
        v.update({k: mine[k] for k in mine if k != "why"})
        if v["verdict"] == "CONFIRMED":
            wanted = v["level"] in load(rep / "plan.json").get("prove", LEVELS)
            if not proof and wanted:
                need["Need a proof"].append(i)
            v["shown"] = proof.get("result") == "SHOWN" and ran.get("before", 10) == 10
            v["proof"] = proof.get("how", "") if v["shown"] or proof.get("result") == "CANNOT RUN" else ""
            has = (rep / "fixes" / f"{i}.patch").exists()
            if not fix or not has or not review:
                if wanted:
                    need["Need a fix"].append(i)
            elif len(str(fix.get("fix", "")).split()) < 20 or not fix.get("fix_steps") or not fix.get("tests"):
                bad.append(f"fixes/{i}.json needs fix (20 words or more), fix_steps and tests")
            else:
                for k in ("fix", "fix_steps"):
                    v.setdefault(k, fix[k])
                v["accepted"] = bool(review.get("ok"))
                v["works"] = v["accepted"] and v["shown"] and ran.get("after") == 0
                v["tests"], v["note"], v["points"] = fix["tests"], fix.get("note", ""), [] if v["accepted"] else review.get("points", [])
        out[i] = v
    return out, need, bad


def learn(rep, done):
    """Keep the rules whose quotes are real, so that the next review starts with them."""
    new = 0
    for c in done:
        if c.startswith("extra/"):
            continue
        path, pages = SKILL / "checklists" / report_file(rep, c).name, pages_of(c)
        old = json.loads(path.read_text()) if path.exists() else []
        have = {squash(p["quote"]) for p in old}
        for p in json.loads(report_file(rep, c).read_text())["principles"]:
            real, page = check_quote(pages, p["page"], p["quote"])
            k = squash(p["quote"])
            if real and not any(k in h or h in k for h in have):
                old.append({"principle": p["principle"], "page": page, "quote": p["quote"]})
                have.add(k)
                new += 1
        save(path, sorted(old, key=lambda p: p["page"]))
    return new


def squash(s):
    return re.sub(r"[\W_]+", "", s.lower())


@functools.lru_cache(maxsize=None)
def pages_of(ch):
    book, stem = ch.split("/")
    pages = {}
    for f in (BOOKS / "references" / book).glob(stem + "*.md"):
        if re.fullmatch(re.escape(stem) + r"(-part\d+)?", f.stem):
            parts = re.split(r"\[PDF page (\d+)\]", f.read_text())
            pages.update({int(n): squash(t) for n, t in zip(parts[1::2], parts[2::2])})
    return pages


def check_quote(pages, page, quote):
    """Return (real, page)."""
    # an ellipsis joins two real pieces; each must be on the page
    bits = [squash(b) for b in re.split(r"\.\.\.|…", quote) if squash(b)]
    if not bits or sum(map(len, bits)) < 8:
        return False, page
    on = lambda n: all(b in pages.get(n, "") for b in bits)
    if on(page):
        return True, page
    for n in sorted(pages, key=lambda n: abs(n - page)):
        if on(n) or all(b in pages[n] + pages.get(n + 1, "") for b in bits):
            return True, n
    return False, page


def check_code(root, f):
    """Return (problem, start, end). [hidden] in the copied code matches anything."""
    path = (root / f["file"]).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        return "file not found", None, None
    src = [re.sub(r"\s+", "", l) for l in path.read_text(errors="replace").splitlines()]
    want = [re.sub(r"\s+", "", l) for l in f["code"].splitlines()]
    want = [w for w in want if w]
    if not want:
        return "no code", None, None
    rx = [re.compile(".*".join(re.escape(x) for x in w.split("[hidden]"))) for w in want]
    rows = [(i, s) for i, s in enumerate(src, 1) if s]
    hits = []
    for k in range(len(rows) - len(rx) + 1):
        window = rows[k : k + len(rx)]
        # one-line snippets may be part of a longer line
        ok = rx[0].search(window[0][1]) if len(rx) == 1 else all(r.fullmatch(s) for r, (_, s) in zip(rx, window))
        if ok:
            hits.append((window[0][0], window[-1][0]))
    if not hits:
        return "this code is not in the file", None, None
    near = f.get("start_line") if isinstance(f.get("start_line"), int) else 0
    return None, *min(hits, key=lambda h: abs(h[0] - near))


def check(rep):
    plan, _, done, failed, todo = state(rep)
    if any((rep / "votes").glob("*.json")):
        stop(["the findings already have votes; running check again would change their numbers"])
    if todo:
        stop([f"{c}: {'; '.join(b[:2])}" for c, b in todo])
    root, out, notes, quotes, wrong = Path(plan["code"]), [], [], 0, 0
    for c in done:
        d, extra, prin = json.loads(report_file(rep, c).read_text()), c.startswith("extra/"), {}
        pages = {} if extra else pages_of(c)
        for p in d.get("principles", []) if not extra else []:
            quotes += 1
            real, page = check_quote(pages, p["page"], p["quote"])
            wrong += not real
            if not real:
                notes.append(f"{c} {p['id']}: quote is not in the chapter")
            prin[p["id"]] = dict(p, page=page, real=real)
        for kind in ("findings", "outside"):
            for f in d.get(kind, []):
                e = {"id": f"F{len(out) + 1}", "chapter": c, "outside": kind == "outside", **f}
                why, a, b = check_code(root, f)
                if why:
                    e["dropped"] = why
                else:
                    if (a, b) != (f.get("start_line"), f.get("end_line")):
                        notes.append(f"{e['id']}: lines corrected to {a}-{b}")
                    e["start_line"], e["end_line"] = a, b
                if extra:
                    q = f.get("principle")
                    e["principle"] = "no book principle"
                    if q:
                        quotes += 1
                        real, page = check_quote(pages_of(q["chapter"]), q["page"], q["quote"])
                        wrong += not real
                        if real:
                            e["principle"] = {"chapter": q["chapter"], "principle": q["principle"], "page": page, "quote": q["quote"]}
                        else:
                            notes.append(f"{e['id']}: quote is not in {q['chapter']}, so the book reference was removed")
                elif kind == "findings":
                    p = prin[f["principle"]]
                    e["principle"] = {"chapter": c, **{k: p[k] for k in ("principle", "page", "quote")}}
                    if not p["real"]:
                        e["dropped"] = "the quote is not in the chapter"
                else:
                    e["principle"] = "no book principle"
                out.append(e)
    save(rep / "findings.json", out)
    print(f"{quotes} quotes checked, {wrong} not found. {len(out)} findings, {sum('dropped' in e for e in out)} dropped.")
    for n in notes:
        print("  note:", n)
    for e in out:
        tag = " DROPPED: " + e["dropped"] if "dropped" in e else (" outside" if e["outside"] else "")
        print(f"  {e['id']} [{e['level']}] {e['file']}:{e['start_line'] if 'dropped' not in e else '?'} {e['title']} ({e['chapter']}){tag}")
    # findings on overlapping lines are often the same problem, but not always
    groups, last = [], None
    for e in sorted((e for e in out if "dropped" not in e), key=lambda e: (e["file"], e["start_line"])):
        if last and last[0] == e["file"] and e["start_line"] <= last[1]:
            groups[-1].append(e["id"])
            last = (e["file"], max(last[1], e["end_line"]))
        else:
            groups.append([e["id"]])
            last = (e["file"], e["end_line"])
    groups = [g for g in groups if len(g) > 1]
    if groups:
        print("Same place in the code, so compare these before joining:")
        for g in groups:
            print("  " + ", ".join(g))


SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY|\bAKIA[0-9A-Z]{16}\b|\bAIza[\w-]{35}|\bgh[pousr]_\w{30,}|\bsk[-_](?:live|test|ant|proj)?[-_]?[\w-]{20,}"
    r"|\bxox[abprs]-[\w-]{10,}|\beyJ[\w-]{10,}\.eyJ[\w-]{10,}|://[^\s:/@]+:(?!\[hidden\])[^\s:/@]{3,}@"
    r"|(?i:password|passwd|secret|api_?key|token)[\"']?\s*[:=]\s*[\"'](?!\[hidden\])[^\s\"']{8,}[\"']")


def finish(rep):
    plan, dec, done, failed, todo = state(rep)
    bad = [f"agent report: {c}: {b[0]}" for c, b in todo]
    if not any(c.startswith("extra/") for c in done):
        bad.append("the deep stage has not run")
    items = load(rep / "findings.json")
    ver, need, wrong = verdicts(rep)
    bad += wrong + [f"{k.lower()}: {', '.join(i)}" for k, i in need.items() if i]
    if any(v.get("shown") for v in ver.values()) and not (rep / "replay.json").exists():
        bad.append("the proofs have not been run again; run replay")
    summ = load(rep / "summary.json")
    tally, levels = dict.fromkeys(["DROPPED"] + VERDICTS, 0), dict.fromkeys(LEVELS, 0)
    for e in items:
        i, v = e["id"], ver.get(e["id"], {})
        if "dropped" in e:
            tally["DROPPED"] += 1
            continue
        if not v:
            continue
        tally[v["verdict"]] += 1
        if v["verdict"] != "JOINED" and not v.get("evidence"):
            bad.append(f"{i} has no evidence")
        if v["verdict"] == "CONFIRMED":
            levels[v["level"]] += 1
            bad += [f"{i}: {t}" for t in thin(words(e, v))]
    sure = {i for i, v in ver.items() if v.get("verdict") == "CONFIRMED"}
    if not summ.get("overall"):
        bad.append('summary.json has no "overall"')
    first = summ.get("fix_first", [])
    if len(first) != min(3, len(sure)) or any(x.get("id") not in sure or not x.get("why") for x in first):
        bad.append(f'"fix_first" in summary.json must list {min(3, len(sure))} confirmed findings, each with "id" and "why"')
    if not summ.get("not_checked"):
        bad.append('"not_checked" in summary.json is empty: name what nobody read or could not be checked')
    for f in sorted(p for d in (".", "chapters", "votes", "proofs", "fixes") for p in ((rep / d).glob("*") if d != "proofs" else (rep / d).rglob("*"))):
        if f.is_file() and f.suffix not in (".pdf", ".db", ".pyc"):
            for n, l in enumerate(f.read_text(errors="replace").splitlines(), 1):
                if SECRET.search(l):
                    bad.append(f"possible password or key in {f.relative_to(rep)} line {n}")
    own = lambda l: [c for c in l if not c.startswith("extra/")]
    sure_ = [v for v in ver.values() if v["verdict"] == "CONFIRMED"]
    files, seen = code_files(Path(plan["code"]))[0], read_by(rep, done)
    left = [f for f in files if f not in seen]
    counts = [
        ("Chapter agents", f"{len(dec)} in the library, {len(own(done + failed))} called, {len(own(done))} reported, {len(own(failed))} failed"),
        ("Special agents", f"{len(done) - len(own(done))} reported, {len(failed) - len(own(failed))} failed"),
        ("Code files", f"{len(files) - len(left)} of {len(files)} read in full by at least one agent"),
        ("Findings", f"{len(items)} reported = " + " + ".join(f"{n} {k.lower()}" for k, n in tally.items())),
        ("Confirmed", ", ".join(f"{n} {k}" for k, n in levels.items())),
        ("Proof", f"{sum(v['shown'] for v in sure_)} of {len(sure_)} confirmed problems shown by running the code, the others by reading it" if sure_ else "nothing to prove"),
        ("Fixes", f"{sum(v.get('works', False) for v in sure_)} of {len(sure_)} tested in a copy, with the problem gone afterwards" if sure_ else "nothing to fix"),
    ]
    for k, v in counts:
        print(f"{k}: {v}")
    if bad:
        stop(bad)
    then, now = load(rep / "snapshot.json"), snapshot(Path(plan["code"]))
    moved = sorted(f for f in {**then, **now} if then.get(f) != now.get(f))
    if moved:
        print(f"WARNING: {len(moved)} files changed since the review started: {', '.join(moved[:10])}")
        summ["not_checked"].append(f"These files changed while the review was running, so what is said about them may be out of date: {', '.join(moved[:30])}.")
    if left:
        summ["not_checked"].append(f"No agent read these files from beginning to end: {', '.join(left[:60])}{' and others' if len(left) > 60 else ''}.")
    order = ranked(ver, [f["id"] for f in summ["fix_first"]])
    have = [i for i in order if ver[i].get("works")]
    fits = dict(zip(have, applies(Path(plan["code"]), [rep / "fixes" / f"{i}.patch" for i in have])))
    for i in have:
        ver[i]["fits"] = fits[i]
    if have:
        counts.append(("Fixes together", f"{sum(fits.values())} of {len(have)} tested fixes can be applied one after the other without a conflict"))
        print(f"{counts[-1][0]}: {counts[-1][1]}")
    save(rep / "verdicts.json", ver)
    prompts = fix_prompts(rep, plan, items, ver, order)
    first_page, second_page = pages_html(rep, plan, dec, done, failed, items, ver, summ, counts, prompts)
    made = ["1-PROBLEMS.pdf"]
    make_pdf(first_page, rep / made[0])
    for old in ("2-HOW-TO-FIX.pdf", "FIX-PROMPTS.md"):
        (rep / old).unlink() if (rep / old).exists() else None
    if prompts:
        made += ["2-HOW-TO-FIX.pdf", "FIX-PROMPTS.md"]
        make_pdf(second_page, rep / made[1])
        (rep / made[2]).write_text("# Fix prompts\n\nCopy one prompt at a time into a new session, in this order, and check the result before the next one.\n\n"
            + "\n\n".join(f"## {i}: {t}\n\n~~~~text\n{body}\n~~~~" for i, t, body in prompts) + "\n")
    new = learn(rep, done)
    shutil.rmtree(rep / "lab", ignore_errors=True)
    print(f"READY: everything adds up. Wrote {', '.join(made)} in {rep}")
    print(f"Saved {new} new rules for the next review, and removed the lab copies.")


def ranked(ver, first=()):
    """Confirmed findings by level; those the lead wants fixed first go before the others."""
    return sorted((i for i, v in ver.items() if v["verdict"] == "CONFIRMED"), key=lambda i: (first.index(i) if i in first else len(first), LEVELS.index(ver[i]["level"]), int(i[1:])))


def agent_info(ch):
    """Return (code name, chapter title and number, book title, team name)."""
    if ch.startswith("extra/"):
        kind, _, rest = ch[6:].partition("-")
        name, label = {
            "captain": lambda: ("Captain of " + next(t for c, (_, t, _) in roster().items() if c.startswith(rest + "/")).replace("The ", "the "), "Leads one team"),
            "special": lambda: (SPECIAL[rest][0], "Looks across all the books"),
            "reader": lambda: (f"File Reader {rest}", "Looks across all the books"),
            "last": lambda: (f"Last Look {rest}", "Looks across all the books"),
        }[kind]()
        return name, label, "looks across all the books", "The Special Unit"
    lines = (BOOKS / "agents" / f"{ch}.md").read_text().splitlines()
    m = re.search(r"\((.+?) of \*(.+?)\*", "\n".join(lines[:4]))
    code, team, _ = roster()[ch]
    return code, f'{lines[0].lstrip("# ")}, {m[1]}', m[2], team


@functools.lru_cache(maxsize=None)
def roster():
    """{chapter: (code name, team name, what it looks for)} from the list of agents in the books folder."""
    out, book, team = {}, "", ""
    for line in (BOOKS / "agents" / "ROSTER.txt").read_text().splitlines():
        p = [t.strip() for t in line.lstrip("= ").split("|")]
        if line.startswith("=="):
            book, team = p[:2]
        elif len(p) == 4 and not line.startswith("#"):
            out[f"{book}/{p[0]}"] = (p[1], team, p[3])
    return out


def fix_prompts(rep, plan, items, ver, order):
    """One self-contained prompt for each confirmed finding, in the order in which they should be fixed."""
    by, out = {e["id"]: e for e in items}, []
    for i in order:
        e, v = by[i], ver[i]
        w = words(e, v)
        # a duplicate may have come from the chapter that teaches the rule
        rule = next((f for f in [e] + [f for f in items if ver.get(f["id"], {}).get("into") == i] if isinstance(f["principle"], dict) and "dropped" not in f), None)
        if rule:
            q = rule["principle"]
            _, lab, book, _ = agent_info(q["chapter"])
            why = f'{q["principle"]}\nThe book says: "{q["quote"]}" ({book}, {lab}, PDF page {q["page"]})'
        else:
            why = "This one does not come from the books. It was found by looking at the code as a whole, and confirmed by other agents."
        steps = "\n".join(f"{n}. {t}" for n, t in enumerate(w["fix_steps"], 1))
        tested = ready = ""
        if v.get("works"):
            diff = (rep / "fixes" / f"{i}.patch").read_text().rstrip("\n")
            long_ = diff.count("\n") > 250
            tested = ("\nA CHANGE THAT WORKED\nThis change was made in a copy of the code. The problem was there before it and gone after it, and a reviewer accepted it. " + v["tests"]
                      + "\nUse it if the code is still the same. If other fixes were made first, fit it in by hand." + ("" if v["fits"] else " It touches the same lines as an earlier fix in this list.")
                      + (f"\nThe change is in this file: {rep}/fixes/{i}.patch\n" if long_ else f"\n\n{diff}\n"))
        elif v.get("points"):
            tested = "\nTAKE CARE\nA first attempt at this fix was refused by a reviewer, for these reasons:\n" + "\n".join("- " + p for p in v["points"]) + "\n"
        if v.get("note"):
            tested += f"\nGOOD TO KNOW\n{v['note']}\n"
        if v.get("shown"):
            ready = f"\n- A ready test is in {rep}/proofs/{i}. Run it on a copy of the code without real passwords: CODE=<the copy> sh run.sh. It ends with exit code 10 if the problem is there, and 0 if it is gone."
        out.append((i, w["problem"], f"""Fix one confirmed problem in my code. Fix only this problem.

CODE FOLDER: {plan['code']}
PROBLEM {i} ({v['level']}): {w['problem']}
WHERE: {e['file']}, lines {e['start_line']} to {e['end_line']}

WHAT IS WRONG
{w['explain']}

HOW IT GOES WRONG, STEP BY STEP
{e['what_goes_wrong']}

THE CODE AS IT WAS REVIEWED
{e['code'].strip(chr(10))}

THE RULE IT BREAKS
{why}

BEFORE YOU CHANGE ANYTHING
- Read the whole function, everything that calls it, and any database rules or tests that belong to it.
- Make sure the code still matches the code above and the problem still exists. If not, stop and tell me what is different.
- Search the rest of the code for the same mistake. List any other places for me, but do not change them yet.

WHAT TO CHANGE
{w['fix']}
{steps}
{tested}
LIMITS
- Make the smallest change that solves the problem. Do not rename, reformat or improve anything else.
- Keep the same behaviour for everyone who uses this code correctly.
- If the database structure must change, write it as a separate migration and do not run it on live data.
- Do not commit, push, deploy or install anything unless I ask.
- If the steps above turn out to be wrong for this code, stop and explain why instead of forcing them.

PROVE THAT IT WORKS
- First write a test that fails because of this problem: {w['confirm']}{ready}
- Make the change, then show that the same test passes.
- Run the tests that already exist and show the result. If something could not be tested, say so.

WHEN YOU ARE DONE
Tell me in plain language what was wrong, what you changed and in which files, what the tests showed, and what I should check myself."""))
    return out


def make_pdf(text, out):
    """Print the page to PDF with an installed Chrome-type browser, in a throwaway profile."""
    names = ["Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium"]
    found = [f"{d}/{n}.app/Contents/MacOS/{n}" for d in ("/Applications", os.path.expanduser("~/Applications")) for n in names]
    found = [f for f in found if os.path.exists(f)] + [w for w in map(shutil.which, ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")) if w]
    if not found:
        stop(["no Chrome, Edge, Brave or Chromium was found, and one is needed to make the PDF"])
    if out.exists():
        out.unlink()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) if sys.version_info >= (3, 10) else tempfile.TemporaryDirectory() as d:
        src = Path(d) / "report.html"
        src.write_text(text)
        try:
            subprocess.run([found[0], "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions", f"--user-data-dir={d}/profile",
                            "--no-pdf-header-footer", f"--print-to-pdf={out}", src.as_uri()], capture_output=True, timeout=300)
        except subprocess.TimeoutExpired:
            pass
        if not out.exists() or out.read_bytes()[:5] != b"%PDF-":
            stop([f"{found[0]} did not make the PDF"])


PER_PAGE = 3  # agent columns side by side; more would be too narrow to read on paper

CSS = """
@page{size:A4 landscape;margin:12mm 11mm 14mm;@bottom-right{content:"Page " counter(page) " of " counter(pages);font:8pt Helvetica,Arial,sans-serif;color:#5c6370}}
body{margin:0;color:#1c1e21;font:9pt/1.42 Helvetica,Arial,sans-serif;-webkit-print-color-adjust:exact;print-color-adjust:exact}
h1{font-size:19pt;margin:0 0 2pt}h2{font-size:13pt;margin:18pt 0 6pt;break-after:avoid}p{max-width:200mm;margin:0 0 8pt}.dim{color:#5c6370}
table{border-collapse:collapse;width:calc(100% - 1.5pt)}
th,td{border:.6pt solid #c3c9d2;padding:5pt 6pt;text-align:left;vertical-align:top;overflow-wrap:anywhere}
thead{display:table-header-group}thead th{background:#e6eaf0}tbody th{background:#f3f5f8}
.plain tr{break-inside:avoid}.plain td,.plain th{overflow-wrap:break-word}.plain .lv,.plain .no{white-space:nowrap}
.agents td{box-decoration-break:clone;-webkit-box-decoration-break:clone}.agents{table-layout:fixed}.agents th:first-child{width:25mm}.agents .none{border:0;background:none}
.sheet{break-before:page}
.agents thead th{font-size:10.5pt}thead .job{font-weight:400;display:block;margin-top:2pt;font-size:9pt}
td p{margin:0 0 5pt}td p:last-child{margin:0}td p.t{font-weight:700;margin-top:7pt;break-after:avoid}td p.t:first-child{margin-top:0}
ol{margin:0 0 5pt;padding-left:14pt}li{margin:0 0 3pt}
.prompt{white-space:pre-wrap;margin-right:1.5pt;overflow-wrap:anywhere;font:8.5pt/1.45 Menlo,monospace;background:#f3f5f8;border:.6pt solid #c3c9d2;padding:8pt 10pt;box-decoration-break:clone;-webkit-box-decoration-break:clone}
.lv{font-weight:700}.Critical{color:#b42318}.High{color:#a34706}.Medium{color:#725600}.Low{color:#475467}
code{font:8pt Menlo,monospace}
"""


def pages_html(rep, plan, dec, done, failed, items, ver, summ, counts, prompts):
    """Two documents: the problems, and how to fix them. Every agent is one column, titled with its name and job."""
    x = lambda s: html.escape(str(s))
    para = lambda t: "".join(f"<p>{x(q.strip())}</p>" for q in re.split(r"\n\s*\n", str(t)) if q.strip())
    by = {e["id"]: e for e in items}
    main = lambda i: ver[i]["into"] if ver.get(i, {}).get("verdict") == "JOINED" else i
    lv = lambda l: f'<span class="lv {l}">{l}</span>'
    where = lambda i: f'<code>{x(by[i]["file"])}:{by[i]["start_line"]}</code>'
    sure = ranked(ver, [f["id"] for f in summ["fix_first"]])
    name_of = {i: words(by[i], ver[i])["problem"] for i in sure}
    finders = {}
    for e in items:
        if "dropped" not in e:
            names = finders.setdefault(main(e["id"]), [])
            if agent_info(e["chapter"])[0] not in names:
                names.append(agent_info(e["chapter"])[0])

    def who(i):
        """The agent whose text is used comes first; a long list would crowd out the table."""
        lead = agent_info(by[i]["chapter"])[0]
        names = [lead] + [n for n in finders[i] if n != lead]
        return ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")

    def plain(head, rows):
        return ('<table class="plain"><thead><tr>' + "".join(f"<th>{x(h)}</th>" for h in head) + "</tr></thead><tbody>"
                + "".join("<tr>" + "".join(f"<td{' class=no' if n == 0 and len(str(c)) < 12 else ''}>{c}</td>" for n, c in enumerate(r)) + "</tr>" for r in rows) + "</tbody></table>")

    def sureness(i):
        v = ver[i]
        return "Shown by running the code" if v.get("shown") else "Checked by reading the code"

    def tested(i):
        return "Tested in a copy: the problem is gone" if ver[i].get("works") else "Tried, but not shown to work" if "accepted" in ver[i] else "Not tested"

    o = [f"<h1>Code Guardians: the problems</h1><p class='dim'>{x(plan['code'])}</p>{para(summ['overall'])}"]
    if sure:
        o.append("<h2>Fix first</h2>" + plain(["No.", "Problem", "Level", "Why first"],
            [[f["id"], x(name_of[f["id"]]), lv(ver[f["id"]]["level"]), x(f["why"])] for f in summ["fix_first"]]))
        o.append("<h2>All confirmed problems</h2>" + plain(["No.", "Problem", "Level", "How we know", "Where", "Found by"],
            [[i, x(name_of[i]), lv(ver[i]["level"]), sureness(i), where(i), x(who(i))] for i in sure]))
    else:
        o.append("<p>No problem was confirmed in the parts that were checked.</p>")

    books = {}
    for c, (a, *_ ) in dec.items():
        if a:
            books.setdefault(c.split("/")[0], []).append(c)
    extras = [c for c in plan.get("extras", {}) if c in done or c in failed]
    if extras:
        books["extra"] = extras
    entry = lambda c: plan["extras"][c] if c.startswith("extra/") else plan["agents"][c]

    def mine_of(c):
        """This agent's own entry for each finding it reported or shares."""
        mine = {}
        for e in items:
            if e["chapter"] == c and "dropped" not in e:
                k = main(e["id"])
                if k not in mine or mine[k]["outside"] and not e["outside"]:
                    mine[k] = e
        return mine

    title = lambda i: f"<p class='t'>{i}. {x(name_of[i])} ({lv(ver[i]['level'])})</p>"

    def column(c):
        if c in failed:
            return {"What it checked": f"<p>This agent was called but did not finish: {x(entry(c)['failed'])}</p>"}
        d, mine = json.loads(report_file(rep, c).read_text()), mine_of(c)
        conf = [i for i in sure if i in mine]
        own, out = [i for i in conf if not mine[i]["outside"]], [i for i in conf if mine[i]["outside"]]
        full = lambda ids: "".join(title(i) + para(words(mine[i], ver[i])["explain"]) + f"<p class='dim'>Place in the code: {where(i)}</p>" for i in ids)
        proof = lambda i: f"<p><b>{i}.</b> {sureness(i)}. {x(ver[i]['proof'])}</p>" if ver[i].get("proof") else f"<p><b>{i}.</b> {sureness(i)}, by {x(ver[i].get('by', 'two checkers'))}.</p>"
        col = {"What it checked": para(d["summary"])}
        unrelated = d.get("principles") and all(p["result"] == "DOES NOT APPLY" for p in d["principles"])
        col["What it found"] = full(own) or ("<p>The subject of this chapter does not appear in this code, so there was nothing to judge.</p>" if unrelated
                                             else "<p>It found no confirmed problem" + (" that the others had missed" if c.startswith("extra/") else " with the rules of its chapter") + ".</p>")
        if conf:
            col["How we know"] = "".join(proof(i) for i in conf)
        own = [i for i in own if isinstance(mine[i]["principle"], dict)]
        if own:
            col["What the book says"] = "".join(
                f"<p><b>{i}.</b> {x(mine[i]['principle']['principle'].rstrip('.'))}. In the book&rsquo;s words: &ldquo;{x(mine[i]['principle']['quote'])}&rdquo; ({(x(agent_info(mine[i]['principle']['chapter'])[1]) + ', ') if c.startswith('extra/') else ''}PDF page {mine[i]['principle']['page']}).</p>" for i in own)
        if out:
            col["What else it noticed, outside its chapter"] = full(out)
        open_ = [i for i in mine if ver[i]["verdict"] == "UNPROVEN"]
        if open_:
            col["What could not be proven"] = "".join(title2(i, mine[i]) + para(mine[i]["explain"]) + f"<p>Why it is not proven: {x(ver[i]['evidence'])}</p>" for i in open_)
        limits = para(d.get("limits") or "")
        limits += "".join(f"<p>It could not check this rule: {x(p['principle'].rstrip('.'))}. {x(p['evidence'])}</p>" for p in d.get("principles", []) if p["result"] == "COULD NOT CHECK")
        if d.get("sections_skipped"):
            limits += f"<p>It skipped these parts of its chapter: {x(', '.join(map(str, d['sections_skipped'])).rstrip('.'))}.</p>"
        if limits:
            col["What it could not check"] = limits
        return col

    title2 = lambda i, e: f"<p class='t'>{i}. {x(e['title'])}</p>"

    def fix_column(c):
        mine = mine_of(c)
        conf, col = [i for i in sure if i in mine], {}
        # the tested solution stands with the agent whose finding was used; the others keep their own words
        w = {i: words(mine[i], ver[i] if mine[i]["id"] == i else {}) for i in conf}
        col["How to solve it"] = "".join(title(i) + para(w[i]["fix"]) for i in conf)
        own = [i for i in conf if mine[i]["id"] == i]
        rest = [i for i in conf if i not in own]
        col["Step by step"] = "".join(f"<p class='t'>{i}</p><ol>" + "".join(f"<li>{x(t)}</li>" for t in w[i]["fix_steps"]) + "</ol>" for i in own)
        if rest:
            col["Step by step"] += f"<p>{', '.join(rest)} {'were' if len(rest) > 1 else 'was'} explained best by another agent. The steps for {'these are' if len(rest) > 1 else 'it are'} in the {'prompts with the same numbers' if len(rest) > 1 else 'prompt with the same number'}.</p>"
        col["Was the solution tested"] = "".join(f"<p><b>{i}.</b> {tested(i)}. {x(ver[i].get('tests', ''))}</p>" + (f"<p>{x(ver[i]['note'])}</p>" if ver[i].get("note") else "") for i in conf if mine[i]["id"] == i)
        col["How to know it is fixed"] = "".join(f"<p><b>{i}.</b> {x(w[i]['confirm'])}</p>" for i in conf)
        return col

    def weight(c):  # agents with confirmed findings come first
        got = {main(e["id"]) for e in items if e["chapter"] == c and "dropped" not in e}
        return -len([i for i in sure if i in got])

    shelves = sorted(books.values(), key=lambda chs: min(map(weight, chs)))  # books with problems first

    def sheets(o, chs, make, labels):
        """Agent columns, a few to a page, with the name and job as the column title."""
        chs = sorted(chs, key=weight)
        for at in range(0, len(chs), PER_PAGE):
            part = chs[at : at + PER_PAGE]
            vals, pad = [make(c) for c in part], max(0, 2 - len(part))
            span = f"agent {at + 1}" if len(part) == 1 else f"agents {at + 1} to {at + len(part)}"
            o.append(f"<section class='sheet'><h2>{x(agent_info(chs[0])[3])} ({x(agent_info(chs[0])[2])}): {span} of {len(chs)}</h2><table class='agents'><thead><tr><th>Agent</th>")
            for c in part:
                name, lab, *_ = agent_info(c)
                o.append(f"<th>{x(name)}<span class='job'>{x(entry(c)['job'])}</span><span class='job dim'>{x(lab[0].upper() + lab[1:])}</span></th>")
            o.append("<th class='none'></th>" * pad + "</tr></thead><tbody>")
            for l in labels:
                if any(l in k for k in vals):
                    o.append(f"<tr><th>{l}</th>" + "".join(f"<td>{k.get(l, '<p class=dim>Nothing to add.</p>')}</td>" for k in vals) + "<td class='none'></td>" * pad + "</tr>")
            o.append("</tbody></table></section>")

    for chs in shelves:
        sheets(o, chs, column, ["What it checked", "What it found", "How we know", "What the book says", "What else it noticed, outside its chapter", "What could not be proven", "What it could not check"])

    fixes = ["<h1>Code Guardians: how to fix the problems</h1>"
             "<p>First, each agent explains in its own words how to solve the problems it found. After that comes one complete prompt for each problem. "
             "Copy one prompt at a time into a new session, in this order, and check the result before the next one. "
             "The file FIX-PROMPTS.md has the same prompts and is easier to copy from.</p>",
             plain(["Order", "Problem", "Level", "Solution tested", "Found by"], [[f"{n}. {i}", x(name_of[i]), lv(ver[i]["level"]), tested(i), x(who(i))] for n, i in enumerate(sure, 1)])]
    for chs in shelves:
        busy = [c for c in chs if c not in failed and any(i in sure for i in mine_of(c))]
        if busy:
            sheets(fixes, busy, fix_column, ["How to solve it", "Step by step", "Was the solution tested", "How to know it is fixed"])
    for i, t, body in prompts:
        fixes.append(f"<section class='sheet'><h2>Prompt for {i}: {x(t)} ({lv(ver[i]['level'])})</h2><p class='dim'>Found by {x(agent_info(by[i]['chapter'])[0])} ({x(agent_info(by[i]['chapter'])[1])}).</p><div class='prompt'>{x(body)}</div></section>")

    o.append("<section class='sheet'><h2>What was not checked</h2>" + "".join(para(t) for t in summ["not_checked"]))
    total = {}
    for c, (a, *_ ) in dec.items():
        t = total.setdefault(f'{agent_info(c)[3]} ({agent_info(c)[2]})', [0, 0, 0, 0])
        t[0] += 1; t[1] += a; t[2] += c in done; t[3] += c in failed
    o.append("<h2>Which agents were called</h2>" + plain(["Team and book", "Agents in the library", "Called", "Reported", "Failed"], [[x(b), *t] for b, t in total.items()])
             + "<p class='dim'>Every agent and its job is listed in coverage.md.</p>")
    o.append("<h2>How the checking went</h2>" + plain(["Check", "Count"], [[x(a), x(b)] for a, b in counts]) + "</section>")
    doc = lambda t, parts: f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>{t}</title><style>{CSS}</style></head><body>{''.join(parts)}</body></html>"
    return doc("Code Guardians: the problems", o), doc("Code Guardians: how to fix the problems", fixes)


if __name__ == "__main__":
    one = {"coverage": coverage, "status": status, "check": check, "finish": finish, "titles": titles, "replay": replay, "merge": merge, "recheck": recheck}
    two = {"start": start, "validate": validate, "workflow": workflow, "lab": lab, "patch": patch}
    cmd, *rest = sys.argv[1:] or [""]
    if cmd in one and len(rest) == 1 or cmd in two and len(rest) == 2 or cmd == "workflow" and len(rest) == 3:
        (one.get(cmd) or two[cmd])(Path(rest[0]).expanduser().resolve(), *rest[1:])
    else:
        sys.exit(__doc__)
