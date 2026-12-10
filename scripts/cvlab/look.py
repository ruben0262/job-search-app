"""A look: the documents one wording wrote for a few people, printed whole for a reader, with what code can
count of each. How a wording is judged since 2026-11-27 (owner: "evaluation falls on you only with a couple of
profile examples"): the session reads every document against the targets written down for it, and the counts
say which to read first. `CLAUDE.md` §3c; the method is the `prompt-lab` skill.

    scripts/cvlab/look.sh cover live haiku                    # write the look with one writer, then read it
    scripts/cvlab/look.sh cv-quick live,v15 haiku             # a CV look: six people, to screen a wording
    python scripts/cvlab/look.py jobs cover <folder>          # the look's postings, as the bench's --jobs-dir
    python scripts/cvlab/look.py read cover <results.json> <variant> --out <the bench's --out> [--quiet]
    python scripts/cvlab/look.py blind <sets.md> <key.json> live=<version> v42=<version> --out <bench --out>
    python scripts/cvlab/look.py unblind <answers.json> <key.json>
    python scripts/cvlab/look.py ats <results.json> [<results.json> ...]   # the site's ATS figure

`blind` sets two or more wordings' documents for the same person and posting side by side, in an order
shuffled set by set and with nothing that says which wording wrote which, for a fresh reader to rank (the
skill's `references/blind-read.md` is what that reader is asked); `unblind` says how each wording was ranked.
A wording is read beside the one it would replace, never alone: v41 passed every target read alone and read
worse than v37 beside it (the owner, 2026-11-28).

A look is `looks/<name>.json`: its pairs of a panel person and a posting fixture (`jobs/`, or
`looks/postings/` for one that is in no other set), and its counts: a pattern, where it is looked for (the
first paragraph, the last two, all of it) and whether a good document has some, none or any. A count is a
reading aid, never a mark. A CV's first part is its profile and each part after it a section (`cv_parts`), so
"first" is the introduction a recruiter reads in their six seconds; its line also says the order of its
sections and what the ATS checks made of it.
"""
from __future__ import annotations

import argparse
import collections
import itertools
import json
import pathlib
import random
import re
import statistics
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1]))
from scripts.cvlab import run  # noqa: E402 - after the path

LOOKS = ROOT / "looks"
PANEL = ROOT / "panel"
# The owner's anti-AI-language skill, where this machine has it. Not in the repository: without it the column
# says "not run", which is not "pass" (`CLAUDE.md` §3b).
CHECKER = pathlib.Path.home() / ".claude/skills/no-ai-language/scripts/check.py"
_SUFFIX = {"cover": ".cover.html", "cv": ".html"}


def look(name: str) -> dict:
    path = LOOKS / f"{name}.json"
    if not path.exists():
        raise SystemExit(f"no look {name!r} at {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def fixture(slug: str) -> dict:
    for root in (ROOT / "jobs", LOOKS / "postings"):
        if (path := root / f"{slug}.json").exists():
            return json.loads(path.read_text(encoding="utf-8"))
    raise SystemExit(f"no posting fixture {slug!r} under jobs/ or looks/postings/")


def jobs(name: str, folder: pathlib.Path) -> list[pathlib.Path]:
    """The look's postings written as a `--jobs-dir`: each for the person the look pairs it with, under a slug
    of its own where that is not the person its fixture was made for, so one posting can be read for two."""
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for person, slug in look(name)["pairs"]:
        posting = fixture(slug)
        if posting.get("candidate") != person:
            posting |= {"candidate": person, "slug": f"{slug}--{person}", "group": f"{slug}--{person}"}
        path = folder / f"{posting['slug']}.json"
        path.write_text(json.dumps(posting, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written.append(path)
    # A posting the look named before and names no longer is not read for it: left in the folder, it was
    # (the CV look's Polish posting stayed in a round of six, 2026-12-02).
    for stale in set(folder.glob("*.json")) - set(written):
        stale.unlink()
    return written


def paragraphs(page: str) -> list[str]:
    """A written letter's paragraphs between the greeting and the sign-off, a bold run as `**…**`."""
    marked = re.sub(r"(?s)<strong>(.*?)</strong>", r"**\1**", page)
    return run.letter_text(marked).split("\n\n")[1:-1]


_CV_PROFILE = re.compile(r'(?is)<p class="profile">(.*?)</p>')
_CV_SECTION = re.compile(r'(?is)<div class="section-title">(.*?)</div>(.*?)(?=<div class="section-title">|$)')
_CV_LINE = re.compile(r'(?is)<span class="entry-title">(.*?)</span>|<span class="entry-date">(.*?)</span>'
                      r'|<li\b[^>]*>(.*?)</li>|<p class="entry-desc">(.*?)</p>')


# A title line: the profile's first line in bold, then a line break (the CV wordings from v26, 2026-12-02).
_CV_TITLE = re.compile(r"(?is)^\s*<strong>(.*?)</strong>\s*(?:<br\s*/?>\s*)+(.*)$")


def cv_parts(page: str) -> list[str]:
    """A written CV as its reader meets it, below the header: the profile, then each section under its
    heading, with a job's title and dates on a line and a bullet a line. The order is the CV's own. A
    profile that opens on a title line shows it in `**…**` on a line of its own."""
    body, plain = run.body_of(page), run.build.checks.text
    profile = _CV_PROFILE.search(body)
    titled = _CV_TITLE.match(profile.group(1)) if profile else None
    parts = [f"**{plain(titled.group(1))}**\n{plain(titled.group(2))}" if titled
             else plain(profile.group(1)) if profile else ""]
    for heading, inside in _CV_SECTION.findall(body):
        lines = [plain(heading).upper()]
        for title, dates, bullet, note in _CV_LINE.findall(inside):
            if title:
                lines.append(plain(title))
            elif dates:
                lines[-1] += f"  [{plain(dates)}]"
            else:
                lines.append(f"- {plain(bullet)}" if bullet else plain(note))
        parts.append("\n".join(lines))
    return parts


# A bullet this short names a duty and says nothing of it ("Keep the warehouse clean and tidy."), a blind
# reader's second commonest fault in the CVs it ranked first (10 of 17, 2026-12-02). Counted, not judged.
BARE_BULLET_WORDS = 7
_WORK_HEADING = re.compile(r"(?i)experience|employment|work|career|projects")


# A sentence of the profile that opens on a bare verb is in a bullet's form ("Cut food cost from 34% to
# 29%.", "Trains the two commis."). A label and then two of them running is the introduction the owner called
# "3 random bullet points or facts about the user" (2026-12-09). Counted by how an English verb ends, so a
# reading aid and no more: a plural noun that opens a sentence is counted too, and a verb in its plain form
# ("Provide") is not.
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
_OPENS_ON_VERB = re.compile(r"(?:[A-Z][a-z]+(?:ed|[^s]s)|Has|Is|Led|Ran|Cut|Built|Took|Brought|Wrote|Kept|"
                            r"Made|Won|Set|Held|Taught|Saw|Drove|Grew|Sold|Got|Did|Spent|Gave|Met|Put|Came|"
                            r"Went)\b")
_NO_VERB = frozenset({"This", "Its", "Others", "Besides", "Always", "Sometimes", "Perhaps", "Afterwards",
                      "Towards", "Previous", "Various", "Outdoors", "Indoors", "Overseas"})


def as_bullets(profile: str) -> tuple[int, bool]:
    """How many sentences of a profile open on a bare verb, and whether two of them come one after the
    other. Its first sentence opens on what they are called and is not looked at: "Sales Assistant" and
    "Accounts Clerk" end as a verb does."""
    bare = [bool(_OPENS_ON_VERB.match(sentence)) and sentence.split()[0] not in _NO_VERB
            for sentence in _SENTENCE.split(profile.strip())[1:]]
    return sum(bare), any(a and b for a, b in itertools.pairwise(bare))


def cv_line(row: dict, parts: list[str], posting: str) -> dict[str, str]:
    """What a CV's line says beside the look's counts: the order of its sections, the language it is in (and
    its posting's, where that is another), the words of its title
    line and of the profile under it, how many of the profile's sentences open as a bullet does (with a `!`
    where two of them run), its bullets and how many of them are a bare duty, what is said twice in the same
    words, what the ATS checks failed (in the look it was
    written for, and in every look where the run drew them), the numbers found in no document of theirs, and
    its hits on the AI-language list, which production holds a letter to and the bench a CV too."""
    said = run.build.checks.ai_language(" ".join(parts).replace("**", ""), but=posting)
    failed = json.dumps(row["looks_failed"]) if row.get("looks_failed") else ""
    title, _, summary = parts[0].rpartition("**\n")
    # Under the jobs and projects alone: a line of a list of certificates is not a bullet of work.
    bullets = [line for part in parts[1:] if _WORK_HEADING.search(part.split("\n", 1)[0])
               for line in part.split("\n")[1:] if line.startswith("- ")]
    bare = sum(1 for line in bullets if len(line.split()) <= BARE_BULLET_WORDS)
    # A CV is in its posting's language, whatever the person's documents are in (owner, 2026-12-03).
    written, asked = (run.build.checks.language(text) for text in (" ".join(parts), posting))
    bare_verbs, running = as_bullets(summary)
    return {"order": " > ".join(part.split("\n", 1)[0].title() for part in parts[1:]),
            "language": written if written == asked else f"{written} ! the posting is {asked}",
            "title words": str(len(title.split())), "profile words": str(len(summary.split())),
            "opens as a bullet": f"{bare_verbs}{' !' if running else ''}",
            "bullets": str(row.get("bullets")), "bare bullets": str(bare),
            "said twice": str(row.get("said_twice")),
            "ATS": f"{row.get('ats_score')} {' '.join(row.get('ats_failed') or [])}".strip(),
            "ATS every look": f"{row.get('ats_every_look', 'not run')} {failed}".strip(),
            "invented": " ".join(row.get("invented_numbers") or []) or "0",
            "AI list": f"{len(said)} {'; '.join(said)}".strip()}


def counted(parts: list[str], counts: list[dict]) -> dict[str, tuple[int, bool]]:
    """Each count of the look over one document: how many, and whether that is what a good one has."""
    where = {"first": parts[:1], "last": parts[-2:], "all": parts}
    found = {}
    for count in counts:
        hits = len(re.findall(count["pattern"], "\n".join(where[count["in"]])))
        found[count["name"]] = (hits, {"some": hits > 0, "none": hits == 0, "any": True}[count["good"]])
    return found


def reads_as_ai(text: str, own_words: str) -> str:
    """The skill's checker on one document: "pass", its hard hits, or "not run". The words of the posting and
    of the person's own record are theirs to use ("unmatched items" is a payments developer's work), and so
    is a phrase their record has word for word (a teacher's "deep dive" is Ofsted's name for it)."""
    if not CHECKER.exists():
        return "not run"
    allow = ",".join(sorted(set(re.findall(r"[A-Za-z][\w'-]{3,}", own_words))))
    argv = [sys.executable, str(CHECKER), "--json", "--allow", allow, "-"]
    done = subprocess.run(argv, input=text, capture_output=True, text=True,  # noqa: S603 - the owner's script
                          check=False)
    try:
        found = next(iter(json.loads(done.stdout).values()))
    except (ValueError, StopIteration):
        return "not run"
    theirs = " ".join(own_words.casefold().split())
    hard = [hit["text"] for hit in found["hits"]
            if hit["severity"] == "HARD" and hit["text"].casefold() not in theirs]
    if hard:
        return f"FAIL {hard}"
    return "pass" if found["watch"] <= found["watch_allowance"] else f"WATCH {found['watch']}"


def cv_prose(parts: list[str]) -> str:
    """What of a CV is prose, for the checker: its profile, its bullets and its notes. A title line and its
    dates are not: "Mar 2021 \N{EN DASH} Present" is the form a parser takes, and its dash is not a habit."""
    lines = [line.removeprefix("- ") for part in parts[1:] for line in part.split("\n")[1:]
             if "  [" not in line and " \N{MIDDLE DOT} " not in line]
    return "\n".join([parts[0].replace("**", ""), *lines])


def read(name: str, results: pathlib.Path, variant: str, out: pathlib.Path, *, quiet: bool = False) -> int:
    """Print the look: a line a document, then each document whole. Returns how many it found."""
    spec = look(name)
    rows = [row for row in json.loads(results.read_text(encoding="utf-8")) if row["variant"] == variant]
    rows.sort(key=lambda row: (row["candidate"], row["job"]))
    documents = []
    for row in rows:
        kept = f"{row['candidate']}__{variant}__{row['job']}__{row['sample']}{_SUFFIX[spec['kind']]}"
        pages = list(out.glob(f"{row['model']}*/{row['prompt_version']}/{kept}"))
        if len(pages) != 1:
            raise SystemExit(f"{len(pages)} kept documents named {kept} by {row['model']} under {out}")
        page = pages[0].read_text(encoding="utf-8")
        letter = spec["kind"] == "cover"
        parts = paragraphs(page) if letter else cv_parts(page)
        slug = row["job"].removesuffix(f"--{row['candidate']}")
        posting = fixture(slug)
        own = " ".join([json.dumps(posting), *(path.read_text(encoding="utf-8")
                                               for path in (PANEL / row["candidate"]).glob("*.txt"))])
        more = ({"AI list": str(row.get("ai_language"))} if letter
                else cv_line(row, parts, posting.get("description") or ""))
        prose = "\n\n".join(parts) if letter else cv_prose(parts)
        documents.append((row, parts, counted(parts, spec["counts"]), reads_as_ai(prose, own), more))
    names = [count["name"] for count in spec["counts"]]
    extra = list(documents[0][4]) if documents else []
    print(" | ".join(["person", "posting", "words", *names, "sent back", *extra, "pages", "reads as AI",
                      "tokens out", "seconds"]))
    for row, parts, found, checker, more in documents:
        faults = row.get("fault_list") or []
        print(" | ".join([row["candidate"], row["job"][:28], str(len(" ".join(parts).split())),
                          *(f"{hits}{'' if good else ' !'}" for hits, good in (found[n] for n in names)),
                          f"{len(faults)} {'; '.join(fault[:60] for fault in faults)}".strip(),
                          *more.values(), str(row.get("pages")), checker,
                          str(row.get("tokens_out")), str(row.get("seconds"))]))
    for row, parts, *_ in () if quiet else documents:
        print(f"\n===== {row['candidate']} | {row['job']}")
        for part in parts:
            print("  ¶", part.replace("\n", "\n    "))
    return len(documents)


# How much of a posting a CV's blind reader is shown: its median here is 3,678 characters (`build`).
POSTING_SHOWN = 4_000
# And how much where only the introductions are read: enough to know the job and what it asks first.
POSTING_SHOWN_INTRO = 1_200


def posting_of(job: str, person: str, shown: int = POSTING_SHOWN) -> str:
    """The posting a set of CVs was written for, as its reader is shown it: the title, the employer, the
    place, and its text cut to `shown`."""
    posting = fixture(job.removesuffix(f"--{person}"))
    text = " ".join((posting.get("description") or "").split())
    cut = text if len(text) <= shown else f"{text[:shown]} [cut]"
    return (f"**The job:** {posting.get('title', '')}, {posting.get('company', '')}, "
            f"{posting.get('location', '')}\n\n> {cut}")


def blind(out: pathlib.Path, versions: dict[str, str], sets: pathlib.Path, key: pathlib.Path, *,
          seed: int = 0, people: tuple[str, ...] = (), kind: str = "cover",
          without: tuple[str, ...] = (), intro: bool = False) -> int:
    """Write the sets and their key: every document of `kind` kept under `out` for the same writer, person,
    posting and sample by each of `versions` (a name to the prompt version its documents are kept under), as
    plain text under letters A, B, … in an order of its own; `people` keeps it to those, and a posting whose
    slug begins with one of `without` is left out (one in a language the reader is not asked to judge). A CV
    is set out below its header, as `cv_parts` reads it; with `intro`, its introduction alone, for the read
    that asks one thing, whether it is a summary or notes (owner, 2026-12-09: "The rest of the cv is fine, its
    only the summary"). Returns how many sets."""
    suffix, noun = _SUFFIX[kind], {"cover": "Letter", "cv": "Introduction" if intro else "CV"}[kind]
    shuffled, lines, coded = random.Random(seed), [], {}  # noqa: S311 - an order, not a secret
    for writer in sorted(folder for folder in out.iterdir() if folder.is_dir()):
        kept: dict[tuple[str, ...], dict[str, str]] = {}
        for name, version in versions.items():
            for page in sorted((writer / version).glob(f"*{suffix}")):
                # A CV's ".html" is the end of a letter's ".cover.html" too.
                if kind == "cv" and page.name.endswith(_SUFFIX["cover"]):
                    continue
                person, _, job, sample = page.name.removesuffix(suffix).split("__")
                written = page.read_text(encoding="utf-8")
                text = (run.letter_text(written) if kind == "cover"
                        else "\n\n".join(cv_parts(written)[:1 if intro else None]))
                kept.setdefault((person, job, sample), {})[name] = text
        for (person, job, sample), written in sorted(kept.items()):
            if (len(written) < len(versions) or (people and person not in people)
                    or job.startswith(without or "\0")):
                continue
            order = shuffled.sample(sorted(written), len(written))
            number = len(coded) + 1
            coded[str(number)] = {"writer": writer.name, "person": person, "job": job, "sample": sample,
                                  **dict(zip("ABCDEF", order, strict=False))}
            lines.append(f"\n\n## Set {number} ({len(order)} {noun.lower() if kind == 'cover' else noun}s)\n")
            if kind == "cv":
                # A letter names the job it is for. A CV does not, and cannot be read for a job unseen.
                shown = POSTING_SHOWN_INTRO if intro else POSTING_SHOWN
                lines.append(f"\n{posting_of(job, person, shown)}\n")
            for label, name in zip("ABCDEF", order, strict=False):
                # The signature is the person's name, which says nothing of the wording and is theirs to keep.
                lines.append(f"\n### {noun} {number}{label}\n\n{written[name]}\n")
    sets.write_text("".join(lines), encoding="utf-8")
    key.write_text(json.dumps(coded, indent=1), encoding="utf-8")
    return len(coded)


# What a reader marks each letter for: flow, the first and last paragraphs, and the sentences it would
# rewrite. A CV's reader is asked for other marks (the skill's `references/cv.md`); whatever a reader marked
# every document of a set for is averaged, these first.
PARTS = ("flow", "opening", "close", "rewrite")


def unblind(answers: pathlib.Path, key: pathlib.Path) -> dict[str, dict[str, dict[str, float]]]:
    """What a reader's rankings say of each wording, by writer: how many sets it was ranked first in, its mean
    place and its mean mark for flow, and for the opening and the close where the reader marked them (the two
    paragraphs a skimming reader reads, owner 2026-11-28), and the sentences the reader would change before
    sending it, where it counted them (owner, 2026-11-30: "we should also not be needed to rewrite anything").
    Printed with a line a set; returned for the caller."""
    coded = json.loads(key.read_text(encoding="utf-8"))
    places: dict[str, dict[str, list[int]]] = {}
    marked: dict[tuple[str, str, str], list[float]] = {}
    for answer in json.loads(answers.read_text(encoding="utf-8")):
        case = coded[str(answer["set"])]
        ranked = [case[label] for label in answer["ranking"]]
        for place, name in enumerate(ranked, start=1):
            places.setdefault(case["writer"], {}).setdefault(name, []).append(place)
        for part, marks in answer.items():
            if isinstance(marks, dict) and marks and all(label in case for label in marks):
                for label, mark in marks.items():
                    marked.setdefault((case["writer"], case[label], part), []).append(mark)
        gap = "clear" if answer.get("clear") else "close"
        print(f"{answer['set']:>3} | {case['writer']} | {case['person']} | {case['job'][:28]} | "
              f"{' > '.join(ranked)} | {gap} | {answer.get('why', '')}")
    found: dict[str, dict[str, dict[str, float]]] = {}
    for writer, by_name in sorted(places.items()):
        for name, got in sorted(by_name.items()):
            parts = sorted({part for at, who, part in marked if (at, who) == (writer, name)},
                           key=lambda part: (PARTS.index(part) if part in PARTS else len(PARTS), part))
            means = {part: round(statistics.mean(marked[writer, name, part]), 2) for part in parts}
            found.setdefault(writer, {})[name] = {"first": got.count(1), "of": len(got),
                                                  "place": round(statistics.mean(got), 2), **means}
            print(f"{writer} | {name} | first in {got.count(1)} of {len(got)} | mean place "
                  f"{statistics.mean(got):.2f} | "
                  + " | ".join(f"{part} {mean:.2f}" for part, mean in means.items()))
    return found


def ats(results: list[pathlib.Path]) -> dict:
    """The site's ATS figure (`services/api/dashboard_routes.py`, `ATS_MEASURED`), off runs made with
    `--every-look`: of every CV drawn in every look, how many passed every check but the one that depends on
    the person (`run.ATS_BESIDE`), which checks failed and how often, and on how many of the CVs the
    posting's title is, which is said beside the figure and not in it."""
    rows = [row for path in results for row in json.loads(path.read_text(encoding="utf-8"))]
    if unread := [row["candidate"] for row in rows if "looks_failed" not in row]:
        raise SystemExit(f"not read in every look (run it with --every-look): {', '.join(unread)}")
    looks = [each.id for each in run.templates.of_kind("cv")]
    failed = [[name for name in row["looks_failed"].get(each, ()) if name != run.ATS_BESIDE]
              for row in rows for each in looks]
    return {"passed": sum(not names for names in failed), "of": len(failed), "cvs": len(rows),
            "failed": dict(collections.Counter(name for names in failed for name in names)),
            "titled": sum(bool(row["ats_title"]) for row in rows)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("action", choices=("jobs", "people", "read", "blind", "unblind", "ats"))
    parser.add_argument("look", help="the look's name; for blind, unblind and ats, the first of their files")
    parser.add_argument("rest", nargs="*", help="jobs: <folder>; read: <results.json> <variant>; "
                                                "blind: <key.json> name=version ...; unblind: <key.json>")
    parser.add_argument("--out", default=str(ROOT / "out" / "look"), help="the bench's --out")
    parser.add_argument("--quiet", action="store_true", help="the lines only, no documents")
    parser.add_argument("--people", default="", help="blind: only these people, comma-separated")
    parser.add_argument("--kind", default="cover", choices=sorted(_SUFFIX), help="blind: letters or CVs")
    parser.add_argument("--without", default="", help="blind: leave out postings whose slug begins so")
    parser.add_argument("--intro", action="store_true", help="blind, CVs: the introductions alone")
    parser.add_argument("--seed", type=int, default=0, help="blind: another order of the sets' documents")
    args = parser.parse_args()
    if args.action == "blind":
        versions = dict(each.split("=", 1) for each in args.rest[1:])
        made = blind(pathlib.Path(args.out), versions, pathlib.Path(args.look), pathlib.Path(args.rest[0]),
                     people=tuple(filter(None, args.people.split(","))), kind=args.kind,
                     without=tuple(filter(None, args.without.split(","))), intro=args.intro,
                     seed=args.seed)
        print(f"{made} set(s) of {len(versions)} in {args.look}")
        return
    if args.action == "unblind":
        unblind(pathlib.Path(args.look), pathlib.Path(args.rest[0]))
        return
    if args.action == "ats":
        found = ats([pathlib.Path(each) for each in (args.look, *args.rest)])
        print(f"{found['passed']} of {found['of']} passed every ATS check but the {run.ATS_BESIDE}'s "
              f"({found['cvs']} CVs, each drawn in every look); failed: {found['failed'] or 'nothing'}; "
              f"the posting's title on the page: {found['titled']} of {found['cvs']} CVs")
        return
    if args.action == "people":
        print(",".join(dict.fromkeys(person for person, _ in look(args.look)["pairs"])))
        return
    if args.action == "jobs":
        print(f"{len(jobs(args.look, pathlib.Path(args.rest[0])))} posting(s) in {args.rest[0]}")
        return
    results, variant = args.rest
    if not read(args.look, pathlib.Path(results), variant, pathlib.Path(args.out), quiet=args.quiet):
        raise SystemExit(f"no document of {variant} in {results}")


if __name__ == "__main__":
    main()
