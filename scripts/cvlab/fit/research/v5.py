"""Candidates for the next fit score, measured against the one the site runs (owner, 2026-12-16: jobs written
in another language than a person's documents, and jobs their skills fit under another title, score low).

    PYTHONPATH=. python -m scripts.cvlab.fit.research.v5 seen       # the 63 read before, one left out
    PYTHONPATH=. python -m scripts.cvlab.fit.research.v5 twins      # the same people, documents translated
    PYTHONPATH=. python -m scripts.cvlab.fit.research.v5 fresh4     # fitted on those, read on the new 12
    PYTHONPATH=. python -m scripts.cvlab.fit.research.v5 documents  # what a letter and About you add

A second word names the candidates to run, with commas, where not all of them are wanted.

**The candidates** (`WORLDS`), each a switch on how a person or a posting is read, the rest as the site reads
them, so a difference measured is the switch's alone:

- `tables`: the word tables counted again from today's corpus (`out/fit/work/.../common_new.json`), a table
  for every language with 500 postings; the languages the local copy holds too few of keep the table they had.
- `lower`: a document's language read from its text in lower case: a CV typed in capitals was read as German
  for a Hungarian, which marked every Hungarian posting as needing a language he does not speak.
- `search`: the languages ticked in My search count as spoken, beside those their documents name.
- `esco`: a fifth signal, the occupation the job's title names against those their documents name (`esco.py`).
- `expand`: the table used on the person's side alone (`esco.role_names`): the names ESCO gives their
  occupations, in the languages they search in, read into their profile; nothing about a posting changes,
  and the score is the live one's four signals. `pref`, `other` and `near` are that function's.
- `written`: what a reader would search for on their behalf (`searched_for`), read into their profile as
  `expand` reads ESCO's names; `listed`: a signal of its own, a title of theirs found whole in the job's.
- `kin`: what the postings themselves say goes with which title (`research/kin.py`), three signals: `akin`,
  `near` and `like`. Read on the person's side; nothing about a posting changes.
- `skills`: a signal that reads no title, the skills the posting's text names that their documents name too
  (`skills.py`).
- `embed`: signals from a small multilingual sentence model run on this machine (`embedder.py`): the title
  against their role lines (`etitle`), each line of the posting against the closest line of theirs (`ecover`),
  and the plain cosine of the two as whole texts (`edoc`); `z...` are the same read against the person's own
  usual for postings of that language. `esco+...` are these with the occupation signal, the capitals fix and
  My search's languages.

**Twins** (`scripts/cvlab/fit/twins/<person>.<language>`): a person's documents translated into another
language, every fact kept, with a line saying they speak both. A reader marks the same posting the same for
them, so the twin carries the person's labels for the postings written in the language their documents were
in, less any pair a language was the blocker of. What the score gives the twin against what it gives the
person is what a document's language alone does to it.
"""

from __future__ import annotations

import json
import re
import statistics
import sys
from contextlib import contextmanager
from functools import cache

from libs import fit
from scripts.cvlab.fit.build import FIT, PANEL, people, read_jsonl
from scripts.cvlab.fit.evaluate import SPLIT, labels
from scripts.cvlab.fit.research import harness as h

TWINS = FIT / "twins"
WORK = FIT.parent / "out" / "fit" / "work" / "2026-12-16-complaint"
SEEN = [name for key in ("dev", "test", "fresh", "fresh2", "fresh3") for name in SPLIT[key]]
FRESH4 = list(SPLIT.get("fresh4", ()))
FRESH5 = list(SPLIT.get("fresh5", ()))
FRESH6 = list(SPLIT.get("fresh6", ()))
_LANGUAGE_BLOCK = re.compile(
    r"(?i)language|speak|english|german|polish|hungarian|dutch|italian|spanish|fluen")


# ── who and what ───────────────────────────────────────────────────────────────────────────────────

def folder_of(name: str):
    return (TWINS if "." in name else PANEL) / name


def kinds_of(name: str, only: tuple[str, ...] | None = None) -> dict[str, list[str]]:
    kinds: dict[str, list[str]] = {}
    for path in sorted(folder_of(name).glob("*.txt")):
        kind = re.sub(r"-\d+$", "", path.stem)
        if only is None or kind in only:
            kinds.setdefault(kind, []).append(path.read_text(encoding="utf-8").strip())
    return kinds


def name_of(name: str) -> str | None:
    return json.loads((folder_of(name) / "candidate.json").read_text(encoding="utf-8")).get("name")


def searches() -> dict[str, dict]:
    """What each person ticked in My search; a twin's is the person's, with the language it was written in."""
    from scripts.cvlab.fit.research.pool import specs  # noqa: PLC0415

    found = {**people(), **specs()}
    for folder in sorted(TWINS.glob("*.*")) if TWINS.exists() else ():
        person, language = folder.name.rsplit(".", 1)
        found[folder.name] = {**found[person], "languages": sorted({*found[person]["languages"], language})}
    return found


def twin_truth(truth: dict, rows: dict, postings: dict) -> dict:
    """A twin's labels: the person's, for the postings written in the language their own documents are in,
    less the pairs a reader named a language as the blocker of."""
    from libs.corpus.langfilter import detect_language  # noqa: PLC0415

    out = {}
    for folder in sorted(TWINS.glob("*.*")) if TWINS.exists() else ():
        person, _ = folder.name.rsplit(".", 1)
        written = detect_language(next(iter(kinds_of(person).get("cv", [""]))).lower())
        for (name, job), label in truth.items():
            row = rows[name, job]
            blocked = any(_LANGUAGE_BLOCK.search(row.get(key) or "") for key in ("blocker_a", "blocker_b"))
            if name == person and postings[job].get("language") == written and not blocked:
                out[folder.name, job] = label
    return out


# ── the switches ───────────────────────────────────────────────────────────────────────────────────

def new_tables() -> tuple[dict, dict]:
    """Today's tables, and the shipped table of any language the local copy holds too few postings of."""
    counts, tables = fit._common()
    new = json.loads((WORK / "common_new.json").read_text(encoding="utf-8"))
    return {**counts, **new["n"]}, {**tables, **new["df"]}


@contextmanager
def reading(*, tables: bool = False, lower: bool = False):
    """`libs.fit` reading with these switches on, and back as it was after."""
    common, detect = fit._common, fit.detect_language
    if tables:
        merged = new_tables()
        fit._common = lambda: merged
    if lower:
        fit.detect_language = lambda text: detect(text.lower())
    try:
        yield
    finally:
        fit._common, fit.detect_language = common, detect


def world(names: list[str], postings: dict, *, tables: bool = False, lower: bool = False,
          search: bool = False, esco: bool = False, skills: bool = False, embed: tuple[str, ...] = (),
          expand: str = "", kin: tuple[str, ...] = (), written: str = "", listed: bool = False,
          gate: float | None = None, extra: tuple[str, ...] = (),
          only: tuple[str, ...] | None = None) -> tuple[dict, dict, dict]:
    """The profiles of `names`, every posting's features, and what the added signals read: each person's
    occupations (with `esco`); each person's and each posting's skills and what a skill is worth
    (`skills`); each person's and each posting's vectors and which signals of theirs are read (`embed`)."""
    asked = searches() if search or expand else {}
    with reading(tables=tables, lower=lower):
        made = {}
        for name in names:
            profile = fit.person(kinds_of(name, only), name_of(name))
            if profile and search:
                profile = {**profile, "spoken": sorted({*profile["spoken"], *asked[name]["languages"]})}
            theirs: dict[str, list] = {}
            more: dict[str, list] = {}
            if profile and expand:
                from scripts.cvlab.fit.research import esco as table  # noqa: PLC0415

                theirs = table.role_names(kinds_of(name, only), asked[name]["languages"], name=name_of(name),
                                          how=expand)
            if profile and written:
                titles, more = searched_for(name, kinds_of(name, only), written)
                theirs = {language: [*theirs.get(language, ()), *titles.get(language, ())]
                          for language in {*theirs, *titles}}
            if theirs or more:
                profile = expanded(profile, kinds_of(name, only), name_of(name), theirs, more)
            made[name] = profile
        feats = h.jobs_features(postings)
    mine = {"gate": gate} if gate else {}
    if esco:
        from scripts.cvlab.fit.research import esco as table  # noqa: PLC0415

        mine["esco"] = {name: table.person_occupations(kinds_of(name, only), name=name_of(name))
                        for name in names}
    if skills:
        from scripts.cvlab.fit.research import skills as read  # noqa: PLC0415

        asked = {job: read.skills().tagged(f"{row['title']}\n{row.get('description') or ''}",
                                           row.get("language"))
                 for job, row in postings.items()}
        mine["skills"] = ({name: read.person_skills(kinds_of(name, only)) for name in names}, asked,
                          read.rarity(asked))
    if embed:
        from scripts.cvlab.fit.research import embedder as model  # noqa: PLC0415

        mine["embed"] = (embed, model.standing(
            {name: model.read(model.person_units(kinds_of(name, only), name_of(name))) for name in names},
            {job: model.read(model.job_units(row)) for job, row in postings.items()},
            {job: row.get("language") for job, row in postings.items()}))
    if kin:
        from scripts.cvlab.fit.research import kin as learned  # noqa: PLC0415

        mine["kin"] = (kin, {name: learned.reading(profile) for name, profile in made.items() if profile},
                       {job: learned.said(row.get("description"), row.get("language"))
                        for job, row in postings.items()})
    if listed or extra:
        how = "mine+all" if extra else "all"
        mine["listed"] = {name: [(frozenset(head(title)), weight)
                                 for found in searched_for(name, kinds_of(name, only), how)[0].values()
                                 for title, weight in found] for name in names}
    if extra:
        from libs.documents.read import read  # noqa: PLC0415

        mine["more"] = (extra, {name: read(kinds_of(name, only)).years for name in names})
    return made, feats, mine


# What a title written for them weighs in a profile: their own job under another name, a job near theirs, a
# step up.
WRITTEN = {"own": 1.0, "near": 0.7, "up": 0.5}
ROLES = WORK / "roles" / "out"


def head(title: str) -> list[str]:
    """A title's words as the score reads them (`fit.job`'s `th`)."""
    from libs.fit.text import NOISE, core_title, words  # noqa: PLC0415

    return [word for word in dict.fromkeys(words(core_title(title))) if word not in NOISE]


def searched_for(name: str, documents: dict, how: str) -> tuple[dict, dict]:
    """What a reader wrote they would search for on a person's behalf (`work/.../roles`: one reading of their
    documents, by a small model, blind to every posting and label): the titles by language with their weights,
    and the words adverts for those jobs use. `how`: `all`; `other`, the languages their documents are not
    written in; `+words`, the adverts' words too; `mine`, no reader at all: the words the person typed in My
    search, as titles of their own; `mine+all`, both."""
    from libs.corpus.langfilter import detect_language  # noqa: PLC0415

    spec = searches()[name]
    typed = {spec["languages"][0]: [(word, WRITTEN["own"]) for word in spec["words"] if head(word)]}
    if how == "mine":
        return typed, {}
    both = how.startswith("mine+")
    path = ROLES / f"{name}.json"
    if not path.exists():
        return {}, {}
    given = json.loads(path.read_text(encoding="utf-8")).get("languages") or {}
    how = how.removeprefix("mine+")
    if how.startswith("other"):
        own = {detect_language(text.lower()) or "en" for texts in documents.values() for text in texts or ()}
        given = {language: found for language, found in given.items() if language not in own}
    titles = {language: [(title, weight) for kind, weight in WRITTEN.items()
                         for title in found.get(kind) or () if isinstance(title, str) and head(title)]
              for language, found in given.items() if isinstance(found, dict)}
    more = {language: [word for word in found.get("words") or () if isinstance(word, str)]
            for language, found in given.items() if isinstance(found, dict)} if how.endswith("+words") else {}
    if both:
        for language, found in typed.items():
            titles[language] = [*found, *titles.get(language, ())]
    return titles, more


def expanded(profile: dict, documents: dict, name: str | None, names: dict, more: dict | None = None) -> dict:
    """A profile with job names read into it (`names`: by language, each with a weight): each name a line of a
    text in its language, counted as their words are, and its words weighed in a title as the name is. `more`:
    words read into the text and no title. What they hold, their level and what they are barred from stay as
    their own documents say."""
    from libs.fit.text import NOISE, words  # noqa: PLC0415

    texts = {"\n".join([*(label for label, _ in names.get(language) or ()),
                        *((more or {}).get(language) or ())]): language
             for language in {*names, *(more or {})}}
    texts.pop("", None)
    if not texts:
        return profile
    detect = fit.detect_language
    fit.detect_language = lambda text: texts.get(text) or detect(text)
    try:
        wider = fit.person({**documents, "occupations": list(texts)}, name)
    finally:
        fit.detect_language = detect
    from scripts.cvlab.fit.research.lang import at  # noqa: PLC0415

    title = dict(wider["title"])
    for language, found in names.items():
        with at(language):  # a candidate reading cuts a word by its language (`research/lang.py`)
            for label, weight in found:
                for word in words(label):
                    if word not in NOISE:
                        title[word] = max(title.get(word, 0.0), weight)
    return {**profile, "title": title, "vector": wider["vector"],
            "spoken": sorted({*profile["spoken"], *texts.values()})}


@cache
def shares(title: str, language: str | None) -> dict[str, float]:
    """Each title word's share of the title's rarity (`fit.job`'s `tw`)."""
    names = head(title)
    total = sum(fit.rarity(name, language) for name in names) or 1.0
    return {name: fit.rarity(name, language) / total for name in names}


_YEARS = re.compile(r"(?i)\b(\d{1,2})\s*\+?\s*(?:-\s*\d{1,2}\s*)?"
                    r"(?:years?|yrs?|jahren?|ev|eves|lat|lata|jaar|anni|anos|ar|godin\w*|let)\b")
# Two title words are one where they share this many first letters and differ in at most `TAIL` at the end,
# or one of at least `PART` letters starts or ends the other ("lager" in "lagermitarbeiter").
PREFIX, TAIL, PART = 6, 3, 5


def alike(one: str, other: str) -> bool:
    if one == other:
        return True
    same = 0
    for a, b in zip(one, other, strict=False):
        if a != b:
            break
        same += 1
    if same >= PREFIX and max(len(one), len(other)) - same <= TAIL:
        return True
    short, long = sorted((one, other), key=len)
    return len(short) >= PART and len(long) > len(short) and (long.startswith(short) or long.endswith(short))


def further(profile: dict, features: dict, row: dict, theirs: list, years: float | None) -> dict:
    """Signals tried beside the list, each from what a posting already keeps or its title and text:

    - `whole`: the heaviest of their titles found whole in the job's, whatever else the job's title says (the
      title signal shares a title's weight among all its words, so "Kundenservice für Krankenkassen" is
      half theirs).
    - `soft`: the same, a word found where one alike is there (`alike`): endings and compounds.
    - `down`: how many levels the job is below theirs (the score reads only above).
    - `years`: the years the text asks for beyond theirs, in fives."""
    from libs.documents.read import fold  # noqa: PLC0415

    parts = shares(row["title"], row.get("language"))
    whole = max((weight for title, weight in theirs if title <= parts.keys()), default=0.0)
    soft = max((weight for title, weight in theirs
                if all(any(alike(word, other) for other in parts) for word in title)), default=0.0)
    level = features["level"] if features["level"] is not None else profile["level"]
    asked = [int(found) for found in _YEARS.findall(fold(row.get("description") or ""))
             if 0 < int(found) <= 15]
    short = max(0.0, (min(asked) if asked else 0) - (years or 0)) / 5 if years is not None else 0.0
    return {"whole": whole, "soft": soft, "down": max(0, profile["level"] - level), "years": min(short, 2.0)}


def signals(made: dict, feats: dict, mine: dict, postings: dict, keys) -> dict:
    """Every pair's signals: the site's four, then the occupation signal and the skills signal where `mine`
    holds what they read."""
    arrays = {name: fit._arrays(profile) for name, profile in made.items() if profile}
    out = {}
    if "esco" in mine:
        from scripts.cvlab.fit.research import esco as table  # noqa: PLC0415
    if "skills" in mine:
        from scripts.cvlab.fit.research import skills as read  # noqa: PLC0415

        theirs, asked, worth = mine["skills"]
    for name, job in keys:
        if made.get(name) is None:
            continue
        xs = h.py_signals(made[name], feats[job], arrays[name])
        if "gate" in mine:  # `fit.GATE`, wider: the title counts as much as the texts agree, up to here
            title, cos = (xs[0] / min(1.0, xs[1] / fit.GATE) if xs[1] > 0 else 0.0), xs[1]
            xs = [title * min(1.0, max(cos, 0.0) / mine["gate"]), *xs[1:]]
        if "esco" in mine:
            row = postings[job]
            xs = [*xs, table.esco().signal(table.job_occupations(row["title"], row.get("language")),
                                           mine["esco"][name])]
        if "skills" in mine:
            xs = [*xs, read.cover(asked[job], theirs[name], worth)]
        if "embed" in mine:
            which, found = mine["embed"]
            xs = [*xs, *(found[name, job][each] for each in which)]
        if "listed" in mine and "more" not in mine:
            row = postings[job]
            parts = shares(row["title"], row.get("language"))
            xs = [*xs, max((weight * sum(parts[word] for word in title)
                            for title, weight in mine["listed"][name] if title <= parts.keys()), default=0.0)]
        if "more" in mine:
            which, years = mine["more"]
            row = postings[job]
            got = further(made[name], feats[job], row, mine["listed"][name], years[name])
            xs = [*xs, *(got[each] for each in which)]
        if "kin" in mine:
            from scripts.cvlab.fit.research import kin as learned  # noqa: PLC0415

            which, read, says = mine["kin"]
            row = postings[job]
            found = learned.signals(read[name], row["title"], row.get("language"), says[job])
            xs = [*xs, *(found[each] for each in which)]
        out[name, job] = xs
    return out


def capped(made: dict, feats: dict):
    """`libs.fit.barred`, as a rule applied after the fit: at most `CEILING` for a job they cannot take."""
    def post(key, value, xs):  # the harness's signature
        me, job = made[key[0]], feats[key[1]]
        barred = (any(not set(alt) & set(me["has"]) for alt in job["req"]) or job["staff"]
                  or (job["student"] and not me["student"]))
        return min(value, fit.CEILING) if barred else value
    return post


WORLDS = {
    "live": {},
    "tables": {"tables": True},
    "lower": {"lower": True},
    "search": {"search": True},
    "lower+search": {"lower": True, "search": True},
    "esco": {"esco": True},
    "tables+lower+search": {"tables": True, "lower": True, "search": True},
    "all four": {"tables": True, "lower": True, "search": True, "esco": True},
    "skills": {"skills": True},
    "esco+skills": {"esco": True, "skills": True},
    "lower+search+esco": {"lower": True, "search": True, "esco": True},
    "expand": {"lower": True, "search": True, "expand": "all"},
    "expand pref": {"lower": True, "search": True, "expand": "pref"},
    "expand other": {"lower": True, "search": True, "expand": "other"},
    "expand near": {"lower": True, "search": True, "expand": "near"},
    "expand+esco": {"lower": True, "search": True, "expand": "all", "esco": True},
    "written": {"lower": True, "search": True, "written": "all"},
    "written other": {"lower": True, "search": True, "written": "other"},
    "written+words": {"lower": True, "search": True, "written": "all+words"},
    "mine": {"lower": True, "search": True, "written": "mine"},
    "mine+written": {"lower": True, "search": True, "written": "mine+all"},
    "mine+other": {"lower": True, "search": True, "written": "mine", "expand": "other"},
    # The same with a list of job titles read into the profile from `ROLES` (`taught.py akin` writes one with
    # a job-title model and points `ROLES` at it).
    "mine+other+list": {"lower": True, "search": True, "written": "mine+all", "expand": "other"},
    "mine+other+embed": {"lower": True, "search": True, "written": "mine", "expand": "other",
                         "embed": ("zetitle", "zecover")},
    "gate .05": {"gate": 0.05},
    "gate .10": {"gate": 0.10},
    "gate .15": {"gate": 0.15},
    "mw gate .05": {"lower": True, "search": True, "written": "mine+all+words", "gate": 0.05},
    "mw gate .10": {"lower": True, "search": True, "written": "mine+all+words", "gate": 0.10},
    "mw gate .15": {"lower": True, "search": True, "written": "mine+all+words", "gate": 0.15},
    "mw gate .20": {"lower": True, "search": True, "written": "mine+all+words", "gate": 0.20},
    "mine+written+words": {"lower": True, "search": True, "written": "mine+all+words"},
    "mww+whole": {"lower": True, "search": True, "written": "mine+all+words", "extra": ("whole",)},
    "mww+soft": {"lower": True, "search": True, "written": "mine+all+words", "extra": ("soft",)},
    "mww+down": {"lower": True, "search": True, "written": "mine+all+words", "extra": ("down",)},
    "mww+years": {"lower": True, "search": True, "written": "mine+all+words", "extra": ("years",)},
    "mww+soft+down+years": {"lower": True, "search": True, "written": "mine+all+words",
                            "extra": ("soft", "down", "years")},
    "mww+embed": {"lower": True, "search": True, "written": "mine+all+words",
                  "embed": ("zetitle", "zecover")},
    "listed": {"lower": True, "search": True, "listed": True},
    "written+listed": {"lower": True, "search": True, "written": "all", "listed": True},
    "written+words+listed": {"lower": True, "search": True, "written": "all+words", "listed": True},
    "akin": {"kin": ("akin",)},
    "near": {"kin": ("near",)},
    "like": {"kin": ("like",)},
    "near+like": {"kin": ("near", "like")},
    "kin": {"kin": ("akin", "near", "like")},
    "other+near+like": {"lower": True, "search": True, "expand": "other", "kin": ("near", "like")},
    "other+kin": {"lower": True, "search": True, "expand": "other", "kin": ("akin", "near", "like")},
    "etitle": {"embed": ("etitle",)},
    "ecover": {"embed": ("ecover",)},
    "edoc": {"embed": ("edoc",)},
    "embed": {"embed": ("etitle", "ecover", "edoc")},
    "etitle+ecover": {"embed": ("etitle", "ecover")},
    "esco+etitle+ecover": {"lower": True, "search": True, "esco": True, "embed": ("etitle", "ecover")},
    "esco+embed": {"lower": True, "search": True, "esco": True, "embed": ("etitle", "ecover", "edoc")},
    "esco+etitle": {"lower": True, "search": True, "esco": True, "embed": ("etitle",)},
    "esco+zetitle": {"lower": True, "search": True, "esco": True, "embed": ("zetitle",)},
    "zembed": {"embed": ("zetitle", "zecover", "zedoc")},
    "zetitle+zecover": {"embed": ("zetitle", "zecover")},
    "esco+zembed": {"lower": True, "search": True, "esco": True, "embed": ("zetitle", "zecover", "zedoc")},
    "esco+zetitle+zecover": {"lower": True, "search": True, "esco": True, "embed": ("zetitle", "zecover")},
}


# ── the measurements ──────────────────────────────────────────────────────────────────────────────

class Bench:
    def __init__(self):
        self.truth = labels()
        self.rows = {(row["person"], row["job"]): row for row in read_jsonl(FIT / "labels.jsonl")}
        self.postings = {row["id"]: row for row in read_jsonl(FIT / "postings.jsonl")}
        self.copy = h._copies(self.postings)
        self.twin = twin_truth(self.truth, self.rows, self.postings)
        self.data = h.Data({**self.truth, **self.twin}, self.rows, self.postings, {}, {}, self.copy)

    def of(self, names: list[str], which: str, **more) -> tuple[dict, dict, dict]:
        made, feats, mine = world(names, self.postings, **WORLDS[which], **more)
        keys = [key for key in self.data.truth if key[0] in names]
        return signals(made, feats, mine, self.postings, keys), made, feats


def shipped(x: dict, made: dict, feats: dict, keys) -> dict:
    """The score the site shows today for these signals: the shipped weights and steps, then the ceiling."""
    model, post = fit.model(), capped(made, feats)
    weights = [model["weights"][key] for key in fit.SIGNALS] + [model["weights"]["const"]]
    raws = {key: h.raw_of(weights, x[key]) for key in keys}
    return {key: post(key, h.stepped(model["steps"], raws[key]) + 1e-3 * raws[key], x[key]) for key in keys}


def profile_only(x: dict) -> bool:
    """Whether a candidate changed nothing but the profile: its signals are the site's own."""
    return len(next(iter(x.values()))) == len(fit.SIGNALS)


def seen(bench: Bench) -> None:
    """Each candidate against the live reading, both fitted the same way, one person left out at a time; and
    where a candidate changes only the profile, the shipped score with it against the shipped score without
    (weights fitted on some of these people as the site reads them, which favours the site)."""
    base_x, made, feats = bench.of(SEEN, "live")
    base = h.lopo(base_x, bench.data, SEEN, post=capped(made, feats))
    h.absolute("live", base, bench.truth, SEEN)
    site = shipped(base_x, made, feats, list(base_x))
    h.absolute("the site today", site, bench.truth, SEEN)
    for which in list(WORLDS)[1:]:
        x, made, feats = bench.of(SEEN, which)
        h.show(which, h.lopo(x, bench.data, SEEN, post=capped(made, feats)), base, bench.truth, SEEN)
        if profile_only(x):
            h.show(f"{which}, shipped - site today", shipped(x, made, feats, list(x)), site, bench.truth,
                   SEEN)


def twins(bench: Bench) -> None:
    """What a document's language alone does: each twin against its person, on the postings they share. A
    candidate is fitted on every other person and every other person's twin, the person and their twins left
    out together."""
    names = sorted({name for name, _ in bench.twin})
    if not names:
        raise SystemExit("no twins yet")
    owner = {name: name.rsplit(".", 1)[0] for name in names}
    everyone = [*SEEN, *names]
    x, made, feats = bench.of(everyone, "live")
    twin_keys = list(bench.twin)
    person_keys = [(owner[name], job) for name, job in twin_keys]
    as_person, as_twin = shipped(x, made, feats, person_keys), shipped(x, made, feats, twin_keys)
    _twin_line("the site today, the person", [round(as_person[key]) for key in person_keys], bench, twin_keys)
    _twin_line("the site today, their twin", [round(as_twin[key]) for key in twin_keys], bench, twin_keys)
    for which in WORLDS:
        # `live` here is the site's reading fitted again as each candidate is, twins among the people it is
        # fitted on: what the weights alone can learn from them, with no new signal.
        x, made, feats = bench.of(everyone, which)
        post = capped(made, feats)
        if which != "live" and profile_only(x):
            now = shipped(x, made, feats, [*person_keys, *twin_keys])
            _twin_line(f"{which}, shipped, the person", [round(now[key]) for key in person_keys], bench,
                       twin_keys)
            _twin_line(f"{which}, shipped, their twin", [round(now[key]) for key in twin_keys], bench,
                       twin_keys)
        judged = {}
        for person in sorted(set(owner.values())):
            held = {person, *(name for name in names if owner[name] == person)}
            classes = {bench.copy[job] for name, job in x if name in held}
            train = [key for key in x if key[0] not in held and bench.copy[key[1]] not in classes]
            model = h.fit_linear(x, bench.data.truth, train)
            for key in x:
                if key[0] in held:
                    judged[key] = post(key, model.score(x[key]), x[key])
        title = "live, fitted again" if which == "live" else which
        _twin_line(f"{title}, the person", [round(judged[key]) for key in person_keys], bench, twin_keys)
        _twin_line(f"{title}, their twin", [round(judged[key]) for key in twin_keys], bench, twin_keys)


def _twin_line(title: str, shown: list[int], bench: Bench, keys: list) -> None:
    truth = [bench.twin[key] for key in keys]
    good = [(a, b) for a, b in zip(shown, truth, strict=True) if b >= 7]
    print(f"{title:38s} n={len(keys)}  shown {statistics.fmean(shown):.2f} "
          f"(readers {statistics.fmean(truth):.2f})  "
          f"off by {statistics.fmean(abs(a - b) for a, b in zip(shown, truth, strict=True)):.2f}  "
          f"readers' 7+ shown 7+: {sum(a >= 7 for a, _ in good)} of {len(good)}, shown 4 or less: "
          f"{sum(a <= 4 for a, _ in good)}")


def fresh4(bench: Bench) -> None:
    """Read once: each candidate fitted on everyone read before and their twins, judged on the new people; the
    site's own number beside them, as shipped."""
    if not FRESH4 or not any(key[0] in FRESH4 for key in bench.truth):
        raise SystemExit("the fourth set has no labels yet")
    twins_ = sorted({name for name, _ in bench.twin})
    everyone = [*SEEN, *twins_, *FRESH4]
    x, made, feats = bench.of(everyone, "live")
    keys = [key for key in x if key[0] in FRESH4]
    site = shipped(x, made, feats, keys)
    h.absolute("the site today", site, bench.truth, FRESH4)
    _groups("the site today", site, bench, keys)
    again = None
    for which in WORLDS:
        x, made, feats = bench.of(everyone, which)
        if which != "live" and profile_only(x):
            now = shipped(x, made, feats, keys)
            h.show(f"{which}, shipped - site today", now, site, bench.truth, FRESH4)
            _groups(f"{which}, shipped", now, bench, keys)
        judged = h.holdout(x, bench.data, [*SEEN, *twins_], FRESH4, post=capped(made, feats))
        title = "live, fitted again" if which == "live" else which
        h.show(f"{title} - site today", judged, site, bench.truth, FRESH4)
        if again is None:
            again = judged
        else:
            h.show(f"{title} - live fitted again", judged, again, bench.truth, FRESH4)
        _groups(title, judged, bench, keys)


# The candidate every later one is set beside: the written list, the adverts' words and My search's words.
LIST = "mine+written+words"
REREAD = WORK / "reread" / "out"


def reread(bench: Bench) -> None:
    """A second reading of the top of a person's list: a small model judging the person against each posting
    (its text cut to 1,800 characters) with the readers' own rubric, one call a person
    (`work/.../reread/INSTRUCTIONS.md`). Set beside the site's score and the list's, and as it would run: only
    the postings the list's score shows at a number or above are read again, the rest keep the list's."""
    read: dict = {}
    for path in sorted(REREAD.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                read[row["person"], row["job"]] = float(row["fit"])
    twins_ = sorted({name for name, _ in bench.twin})
    for group, pool in (("the held-out 12", FRESH4), ("of the 63", SEEN)):
        some = [name for name in pool if any(key[0] == name for key in read)]
        if not some:
            continue
        keys = [key for key in bench.truth if key[0] in some]
        lost = [key for key in keys if key not in read]
        print(f"== {group}: {len(some)} people, {len(keys)} pairs, {len(lost)} not read again")
        everyone = [*SEEN, *twins_, *FRESH4] if pool is FRESH4 else SEEN
        x, made, feats = bench.of(everyone, "live")
        site = shipped(x, made, feats, keys)
        x, made, feats = bench.of(everyone, LIST)
        cheap = (h.holdout(x, bench.data, [*SEEN, *twins_], FRESH4, post=capped(made, feats))
                 if pool is FRESH4 else h.lopo(x, bench.data, SEEN, post=capped(made, feats)))
        again = {key: read.get(key, cheap[key]) for key in keys}
        h.absolute("the site today", site, bench.truth, some)
        h.show("the list - site today", cheap, site, bench.truth, some)
        h.show("read again - site today", again, site, bench.truth, some)
        h.show("read again - the list", again, cheap, bench.truth, some)
        good = [key for key in keys if bench.truth[key] >= 7]
        for least in (4, 5, 6):
            # A posting not read again keeps the list's score, and never one above those that were.
            both = {key: again[key] if round(cheap[key]) >= least else min(cheap[key], least - 0.5)
                    for key in keys}
            seen_again = [key for key in keys if round(cheap[key]) >= least]
            h.show(f"read again from {least} up - the list", both, cheap, bench.truth, some)
            print(f"    read again: {len(seen_again)} of {len(keys)} pairs; of the readers' 7+: "
                  f"{sum(key in set(seen_again) for key in good)} of {len(good)}")
        for title, scored in (("the site today", site), ("the list", cheap), ("read again", again)):
            miss = statistics.fmean(abs(round(scored[key]) - bench.truth[key]) for key in keys)
            within = sum(abs(round(scored[key]) - bench.truth[key]) <= 1 for key in keys)
            far = sum(abs(round(scored[key]) - bench.truth[key]) >= 3 for key in keys)
            found = sum(round(scored[key]) >= 7 for key in good)
            print(f"    {title:16s} off by {miss:.2f}; within a point {within} of {len(keys)}; three or more "
                  f"off {far}; readers' 7+ shown 7+ {found} of {len(good)}")
        gap = [abs(bench.rows[key]["a"] - bench.rows[key]["b"]) for key in keys]
        print(f"    the two readers apart: {statistics.fmean(gap):.2f}")


def _groups(title: str, scored: dict, bench: Bench, keys: list) -> None:
    """The two kinds of pair the set was drawn for, apart."""
    from libs.corpus.langfilter import detect_language  # noqa: PLC0415

    written = {name: detect_language(next(iter(kinds_of(name).get("cv", [""]))).lower()) for name in FRESH4}
    other = [key for key in keys if bench.postings[key[1]].get("language") not in (None, written[key[0]])]
    own = [key for key in keys if key not in other]
    for label, some in (("another language", other), ("their own language", own)):
        good = [key for key in some if bench.truth[key] >= 7]
        if some:
            print(f"    {title:26s} {label:20s} n={len(some):3d} off by "
                  f"{statistics.fmean(abs(round(scored[key]) - bench.truth[key]) for key in some):.2f}  "
                  f"readers' 7+ shown 7+: {sum(round(scored[key]) >= 7 for key in good)} of {len(good)}")


def documents(bench: Bench) -> None:
    """What a letter and About you add: every person who gave one, read with their CV alone and with all they
    gave, each fitted on the others read the same way."""
    names = [name for name in [*SEEN, *FRESH4] if any(key[0] == name for key in bench.truth)]
    more = [name for name in names if set(kinds_of(name)) - {"cv"}]
    print(f"{len(more)} of {len(names)} people gave more than a CV")
    for which in ("live", "lower+search+esco"):
        if which not in WORLDS:
            continue
        x_all, made, feats = bench.of(names, which)
        x_cv, made_cv, _ = bench.of(names, which, only=("cv", "linkedin"))
        whole = h.lopo(x_all, bench.data, names, post=capped(made, feats))
        alone = h.lopo(x_cv, bench.data, names, post=capped(made_cv, feats))
        h.show(f"{which}: all they gave, against the CV alone", whole, alone, bench.truth, more)


def _ready() -> None:
    """Leave out the candidates whose table is not on this machine yet, and say so."""
    from scripts.cvlab.fit.research.embedder import EMBED  # noqa: PLC0415
    from scripts.cvlab.fit.research.esco import DATA  # noqa: PLC0415
    from scripts.cvlab.fit.research.kin import CORPUS  # noqa: PLC0415
    from scripts.cvlab.fit.research.skills import DATA as SKILLS  # noqa: PLC0415

    for path, switch in ((DATA, "esco"), (SKILLS, "skills"), (EMBED / "vectors.npy", "embed"),
                         (CORPUS, "kin")):
        if path.exists():
            continue
        for which in [name for name, switches in WORLDS.items() if switches.get(switch)]:
            print(f"not run: {which} (no {path.name})")
            del WORLDS[which]


if __name__ == "__main__":
    _ready()
    if len(sys.argv) > 2:  # these candidates only, beside the live reading
        WORLDS = {which: WORLDS[which] for which in ("live", *sys.argv[2].split(","))}
    {"seen": seen, "twins": twins, "fresh4": fresh4, "documents": documents,
     "reread": reread}[sys.argv[1]](Bench())
