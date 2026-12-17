"""A candidate reading for the fit score: a word read by the rules of its own language. No model and no call.

**What it answers.** The score cuts every word's ending by English rules (`libs.documents.read.stem`: "-ing",
"-ers", "-s"), whatever language the word is in, and reads a compound as one word. So a Hungarian
"villanyszerelőként" is not a "villanyszerelő", a German "Lagermitarbeiter" has nothing of a "Lagerist" and a
"Pflegefachassistenz" nothing of a "Pflegehelferin". On the 63 seen people the score orders jobs far worse for
the 22 whose documents are not in English (rank agreement 0.52 against 0.73, 2026-12-16).

**The readings measured** (`SCHEMES`). Retrieval research has long found that outside English how a word is
cut decides much more: over eighteen languages, runs of letters beat whole words by more than a quarter in
half of them, most in the heavily inflected ones (McNamee, Nicholas and Mayfield, SIGIR 2009, "Addressing
morphological variation in alphabetic languages"; McNamee and Mayfield 2004, "Character n-gram tokenization
for European language text retrieval"). Which cut is best here was measured, not taken from a paper:

- `p5`, `p6`: a word outside English as its first five or six letters; an English word as today.
- `split5`, `split6`: the same, and a compound also read as its parts, where the language builds them (German,
  Dutch, Swedish, Danish, Norwegian, Finnish, Hungarian). A word is split where its parts are words of the
  corpus more common than the whole (Koehn and Knight 2003, "Empirical methods for compound splitting"); the
  whole word is kept beside its parts.
- `g5`: every run of five letters in a word outside English.
- `s5`, `s6`, `ssplit5`...: **one rule for every language, English too**: today's ending cut, then the first
  five or six letters, and with `ssplit` a compound's parts beside it. Measured because the twins showed what
  a rule per language costs: a German CV's "Logistik" and "Salesforce" were no longer an English posting's
  (a twin's good fits shown 7+ fell from 58 to 38 of 113 under `split6`).

**What was found (2026-12-16, late night; CHANGELOG).** `s5` is the one to keep: on the 63, beside the
rules-only profile, rank agreement 0.652 to 0.689 (+0.037 [+0.017, +0.059]), for the 22 people not writing in
English 0.512 to 0.598 (19 of 22 better), English unchanged; a twin's good fits 58 to 68 of 113. Splitting
compounds adds nothing to it, four letters is worse for English, six and seven give less.

How rare a unit is comes from the same postings read the same way (`tables`), so a reading is measured with
its own counts.

**Three rules beside a reading** (`+alts`, `+levels`, `+cap` after a reading's name), all measured worth
nothing and kept here as what was tried:

- `alts`: a title that names jobs side by side, "Versandmitarbeiter / Lagermitarbeiter / Kommissionierer", is
  each of them, and the title signal is the best of them. Today the title is cut at the first " / ", so an
  electrician has nothing of "Elektromos Karbantartó / Villanyszerelő".
- `levels`: a compound that ends in a word for who leads ("Schichtleiter", "műszakvezető", "teamleider") says
  the level that word says; and a person whose CV the CV reader finds no jobs in (every CV not in English) is
  given the level of the first role lines the score finds.
- `cap`: a job a level above them shows at most 7, two or more at most 5: the rubric's own words for a step up
  ("7: a step up they are nearly ready for", "5: two levels away"), as `fit.CEILING` is its word for a
  blocker.

    PYTHONPATH=. MONGODB_URI=... python -m scripts.cvlab.fit.research.lang corpus   # the local copy, once
    PYTHONPATH=. MONGODB_URI=... python -m scripts.cvlab.fit.research.lang seen live,mine+other stem split6
    PYTHONPATH=. MONGODB_URI=... python -m scripts.cvlab.fit.research.lang twins|held mine+other stem split6
"""

from __future__ import annotations

import math
import pickle
import re
import sys
from array import array
from collections import Counter, defaultdict
from contextlib import contextmanager
from functools import cache

from libs import fit
from libs.documents.read import PLACES, fold, stem
from libs.fit import text as reading
from libs.fit.text import _POSTCODE_ANYWHERE, NOISE, STOP, WORD, working_text
from scripts.cvlab.fit.build import FIT, read_jsonl

KEPT = FIT.parent / "out" / "fit" / "lang"
CORPUS = KEPT / "corpus.pickle"
SCHEMES = ("stem", "p5", "p6", "split5", "split6", "g5", "s6", "ssplit6")
# The languages that write a compound as one word.
COMPOUNDING = frozenset({"de", "nl", "sv", "da", "nb", "no", "fi", "hu"})
# What may stand between two parts of a compound ("Arbeit-s-platz", "Kunde-n-service").
LINKS = ("", "s", "es", "n", "en", "e")
# A part is at least this long, a word worth splitting at least `LONG`, and a part is a word seen in at least
# `KNOWN` postings of its language.
PART, LONG, KNOWN = 4, 9, 5
# A language with at least this many postings in the local copy is counted on its own (`fit._OWN_COUNT` is 500
# for production's millions; the local copy holds a few hundred postings of some languages).
OWN = 150

# `fit.text._TITLE_CUT` less the slash: where a title stops being the job's name.
_NAME_ENDS = re.compile(r"\s[-–—|]\s|\s\||\|\s|,|\(|\[")  # noqa: RUF001 - the dashes titles are written with
# A compound that ends in one of these is at the level the word says (`fit.text._LEVELS`).
_LEVEL_ENDS = {3: ("leiter", "leiterin", "leitung", "manager", "managerin", "meister", "meisterin", "leider",
                   "leidster", "ledare", "vezeto", "kierownik", "chef", "chefin"),
               0: ("azubi", "lehrling", "praktikant", "praktikantin", "gyakornok", "tanulo", "stagiair",
                   "larling")}
# The most a job shows that is one level above them, and two or more (`scripts/cvlab/fit/rubric.md`).
LEVEL_CAPS = {1: 7.0, 2: 5.0}

_at = ["en"]


@contextmanager
def at(language: str | None):
    """The language the words read inside are in."""
    was = _at[0]
    _at[0] = language or "en"
    try:
        yield
    finally:
        _at[0] = was


def tokens(text: str | None) -> list[str]:
    """A text's words as `libs.fit.text.words` takes them, before any ending is cut."""
    plain = PLACES.sub(" ", _POSTCODE_ANYWHERE.sub(" ", fold(text or "")))
    return [token for token in WORD.findall(plain) if len(token) >= 2 and token not in STOP]


# ── the local copy, read once ─────────────────────────────────────────────────────────────────────

def read_corpus() -> None:
    """Every posting of the local copy that has a text, and the bench's own: its language and its words."""
    from libs.corpus.texts import texts  # noqa: PLC0415
    from libs.db import database  # noqa: PLC0415
    from libs.db.models import CorpusJob  # noqa: PLC0415

    db = database()
    ids: dict[str, int] = {}
    docs: list[tuple[str | None, array]] = []

    def keep(language, title, body):
        found = {*tokens(title), *tokens(working_text(body))}
        docs.append((language, array("I", sorted(ids.setdefault(token, len(ids)) for token in found))))

    rows = list(db[CorpusJob.COLLECTION].find({"described_at": {"$ne": None}}, {"title": 1, "language": 1}))
    seen = set()
    for start in range(0, len(rows), 1000):
        batch = rows[start:start + 1000]
        wanted = [row["_id"] for row in batch]
        body = {row["_id"]: row["description"] for row in db[CorpusJob.COLLECTION].find(
            {"_id": {"$in": wanted}, "description": {"$type": "string"}}, {"description": 1})}
        body |= texts(db, wanted)
        for row in batch:
            if body.get(row["_id"]):
                seen.add(row["_id"])
                keep(row.get("language"), row.get("title"), body[row["_id"]])
    for row in read_jsonl(FIT / "postings.jsonl"):
        if row["id"] not in seen:
            keep(row.get("language"), row["title"], row.get("description"))
    KEPT.mkdir(parents=True, exist_ok=True)
    CORPUS.write_bytes(pickle.dumps((sorted(ids, key=ids.get), docs)))
    print(f"{len(docs)} postings, {len(ids)} different words;",
          dict(Counter(language for language, _ in docs).most_common()))


@cache
def corpus() -> tuple[list[str], list]:
    return pickle.loads(CORPUS.read_bytes())  # noqa: S301 - our own file, written by `read_corpus`


@cache
def known(language: str) -> dict[str, int]:
    """How many postings of a language hold each word as written: what a compound's parts are looked up in."""
    vocabulary, docs = corpus()
    counts: Counter = Counter()
    for written, found in docs:
        if written == language:
            counts.update(found)
    return {vocabulary[at_]: count for at_, count in counts.items() if count >= KNOWN}


# ── a word, by its language ───────────────────────────────────────────────────────────────────────

@cache
def parts(token: str, language: str) -> tuple[str, ...]:
    """A compound's parts: the split whose parts are the most common words (the geometric mean of their
    counts), the whole word competing as it is."""
    words = known(language)
    best, most = (token,), float(words.get(token, 0))
    if len(token) < LONG:
        return best
    for cut in range(PART, len(token) - PART + 1):
        first = token[:cut]
        if first not in words:
            continue
        for link in LINKS:
            if not token.startswith(link, cut) or len(token) - cut - len(link) < PART:
                continue
            rest = parts(token[cut + len(link):], language)
            if any(part not in words for part in rest):
                continue
            found = (first, *rest)
            mean = math.exp(sum(math.log(words[part]) for part in found) / len(found))
            if mean > most:
                best, most = found, mean
    return best


@cache
def unit(scheme: str, token: str, language: str) -> tuple[str, ...]:
    """What one word is read as."""
    cut = stem(token)
    if scheme == "stem" or cut in NOISE:
        return (cut,)
    # `s6`, `ssplit6`: one rule for every language, today's ending cut and then the first letters, so a word
    # two languages share ("Logistik", "logistics"; a tool's name) is still one word.
    everywhere = scheme.startswith("s") and not scheme.startswith("split")
    if language == "en" and not everywhere:
        return (cut,)
    if scheme == "g5":
        return tuple(dict.fromkeys(token[at_:at_ + 5] for at_ in range(max(1, len(token) - 4))))
    length = int(scheme[-1])
    out = [cut[:length] if everywhere else token[:length]]
    if "split" in scheme and language in COMPOUNDING:
        out += [(stem(part) if everywhere else part)[:length] for part in parts(token, language)
                if part != token]
    return tuple(dict.fromkeys(out))


@cache
def tables(scheme: str, own: int = OWN) -> tuple[dict, dict]:
    """`libs/fit/common.json` for a reading, counted over the local copy: how many postings of each language
    there are, and in how many each unit under `fit.CAP` comes."""
    vocabulary, docs = corpus()
    counts: Counter = Counter()
    found: dict = defaultdict(Counter)
    for language, held in docs:
        units = {each for at_ in held for each in unit(scheme, vocabulary[at_], language or "en")}
        for table in {language or "*", "*"}:
            counts[table] += 1
            found[table].update(units)
    kept = {table: n for table, n in counts.items() if table == "*" or n >= own}
    return kept, {table: {word: df for word, df in found[table].items()
                          if math.log((kept[table] + 1) / (df + 1)) < fit.CAP} for table in kept}


@contextmanager
def read_as(scheme: str, own: int = OWN):
    """`libs.fit` reading every word by `scheme`, with that reading's own counts, and back after."""
    saved = (fit.words, reading.words, fit._common, fit.job, fit.person, fit._Read.document, fit._OWN_COUNT)
    counted = tables(scheme, own)

    def words(text):
        language = _at[0]
        return [each for token in tokens(text) for each in unit(scheme, token, language)]

    def job(title, description, language):
        with at(language):
            return saved[3](title, description, language)

    def person(documents, name=None):
        first = next((text for kind in (*fit._CV_KINDS, *documents) for text in documents.get(kind) or ()
                      if text), "")
        with at(fit.detect_language(first)):
            return saved[4](documents, name)

    def document(self, kind, text):
        with at(fit.detect_language(text)):
            return saved[5](self, kind, text)

    fit.words = reading.words = words
    fit._common = lambda: counted
    fit.job, fit.person, fit._Read.document, fit._OWN_COUNT = job, person, document, own
    try:
        yield
    finally:
        (fit.words, reading.words, fit._common, fit.job, fit.person, fit._Read.document,
         fit._OWN_COUNT) = saved


# ── three rules beside a reading ──────────────────────────────────────────────────────────────────

def alternatives(title: str, language: str | None) -> list[dict[int, float]]:
    """The jobs a title names side by side, each as `fit.job`'s `th` and `tw`: where its words sit and what
    share of its rarity each is. Read inside `read_as`, by the reading at hand."""
    name = _NAME_ENDS.split(title)[0] or title
    out = []
    with at(language):
        for part in name.split("/"):
            head = [word for word in dict.fromkeys(fit.words(part)) if word not in NOISE]
            total = sum(fit.rarity(word, language) for word in head)
            if head and total:
                out.append({fit.position(word): fit.rarity(word, language) / total for word in head})
    return out


def best_title(x: dict, made: dict, named: dict) -> dict:
    """The signals with the title signal read as the best of a title's jobs."""
    arrays = {name: fit._arrays(profile)[0] for name, profile in made.items() if profile}
    out = {}
    for (name, job), xs in x.items():
        best = max((sum(share * arrays[name][where] for where, share in each.items()) for each in named[job]),
                   default=0.0)
        out[name, job] = [best * min(1.0, xs[1] / fit.GATE), *xs[1:]] if len(named[job]) > 1 else xs
    return out


def level_of(title: str) -> int | None:
    """`fit.text.title_level`, and a compound by what it ends in."""
    found = [reading._LEVEL[stem(token)] for token in WORD.findall(fold(title))
             if stem(token) in reading._LEVEL]
    for token in WORD.findall(fold(title)):
        found += [level for level, ends in _LEVEL_ENDS.items()
                  if any(token.endswith(end) and len(token) > len(end) for end in ends)]
    if not found:
        return None
    return min(found) if 0 in found else max(found)


@contextmanager
def levels_read():
    """`libs.fit` reading levels by `level_of`, and a person with no job read by the CV reader given the
    level of their first role lines."""
    from libs.documents.read import read  # noqa: PLC0415
    from libs.fit.roles import role_phrases  # noqa: PLC0415

    saved = (fit.title_level, reading.title_level, fit.person)

    def person(documents, name=None):
        made = saved[2](documents, name)
        if made and not read(documents).jobs:
            lines = [phrase for kind in fit._CV_KINDS for text in documents.get(kind) or ()
                     for phrase in role_phrases(text, name)][:2]
            held = [level for line in lines if (level := level_of(line)) is not None]
            if held and max(held) >= 3:
                made = {**made, "level": max(made["level"], *held)}
        return made

    fit.title_level = reading.title_level = level_of
    fit.person = person
    try:
        yield
    finally:
        fit.title_level, reading.title_level, fit.person = saved


def level_capped(post):
    """`post`, then at most `LEVEL_CAPS` for a job above them (`xs[2]` is how many levels)."""
    def capped(key, value, xs):
        value = post(key, value, xs)
        return min(value, LEVEL_CAPS[min(int(xs[2]), 2)]) if xs[2] >= 1 else value
    return capped


# ── the measurement ───────────────────────────────────────────────────────────────────────────────

def written_in(names: list[str]) -> dict[str, str]:
    """The language each person's CV is written in."""
    from scripts.cvlab.fit.research import v5  # noqa: PLC0415

    out = {}
    for name in names:
        kinds = v5.kinds_of(name)
        first = next((text for kind in (*fit._CV_KINDS, *kinds) for text in kinds.get(kind) or ()
                      if text), "")
        out[name] = fit.detect_language(first) or "en"
    return out


def judged_as(bench, names: list[str], world: str, variant: str):
    """One variant's scores for `names`, each person left out in turn: a reading, then `+alts`, `+levels`,
    `+cap` in any mix ("split6+alts+cap")."""
    from contextlib import ExitStack  # noqa: PLC0415

    from scripts.cvlab.fit.research import harness as h  # noqa: PLC0415
    from scripts.cvlab.fit.research import v5  # noqa: PLC0415

    scheme, *rules = variant.split("+")
    with ExitStack() as stack:
        if "levels" in rules:
            stack.enter_context(levels_read())
        if scheme != "shipped":
            stack.enter_context(read_as(scheme))
        x, made, feats = bench.of(names, world)
        if "alts" in rules:
            x = best_title(x, made, {job: alternatives(row["title"], row.get("language"))
                                     for job, row in bench.postings.items()})
    post = v5.capped(made, feats)
    return x, made, feats, level_capped(post) if "cap" in rules else post, h


def seen(worlds: list[str], variants: list[str]) -> None:
    """Each variant against the first, one person left out at a time: all 63, the people whose documents are
    in English, and the rest."""
    from scripts.cvlab.fit.research import v5  # noqa: PLC0415

    bench = v5.Bench()
    language = written_in(v5.SEEN)
    groups = {"all": v5.SEEN, "english": [name for name in v5.SEEN if language[name] == "en"],
              "other": [name for name in v5.SEEN if language[name] != "en"]}
    for world in worlds or ["live"]:
        base = None
        for variant in variants:
            x, _, _, post, h = judged_as(bench, v5.SEEN, world, variant)
            judged = h.lopo(x, bench.data, v5.SEEN, post=post)
            for label, names in groups.items():
                if base is None:
                    h.absolute(f"{world}, {variant}, {label} ({len(names)})", judged, bench.truth, names)
                else:
                    h.show(f"{world}, {variant}, {label}", judged, base, bench.truth, names)
            base = base or judged


def twins(world: str, variants: list[str]) -> None:
    """Each variant on the translated twins: the person and their twin on the postings they share, fitted on
    everyone else (`v5.twins`)."""
    from scripts.cvlab.fit.research import v5  # noqa: PLC0415

    bench = v5.Bench()
    names = sorted({name for name, _ in bench.twin})
    owner = {name: name.rsplit(".", 1)[0] for name in names}
    twin_keys = list(bench.twin)
    person_keys = [(owner[name], job) for name, job in twin_keys]
    for variant in variants:
        x, _, _, post, h = judged_as(bench, [*v5.SEEN, *names], world, variant)
        judged = {}
        for person in sorted(set(owner.values())):
            held = {person, *(name for name in names if owner[name] == person)}
            classes = {bench.copy[job] for name, job in x if name in held}
            train = [key for key in x if key[0] not in held and bench.copy[key[1]] not in classes]
            model = h.fit_linear(x, bench.data.truth, train)
            judged.update({key: post(key, model.score(x[key]), x[key]) for key in x if key[0] in held})
        v5._twin_line(f"{world}, {variant}, the person", [round(judged[key]) for key in person_keys], bench,
                      twin_keys)
        v5._twin_line(f"{world}, {variant}, their twin", [round(judged[key]) for key in twin_keys], bench,
                      twin_keys)


def held(world: str, variants: list[str]) -> None:
    """Each variant on the people nothing was chosen on (`v5.fresh4`): fitted on everyone read before and
    their twins, judged on the new people, against the first variant."""
    from scripts.cvlab.fit.research import v5  # noqa: PLC0415

    bench = v5.Bench()
    twins_ = sorted({name for name, _ in bench.twin})
    everyone = [*v5.SEEN, *twins_, *v5.FRESH4]
    language = written_in(v5.FRESH4)
    groups = {"all": v5.FRESH4, "english": [name for name in v5.FRESH4 if language[name] == "en"],
              "other": [name for name in v5.FRESH4 if language[name] != "en"]}
    base = None
    for variant in variants:
        x, _, _, post, h = judged_as(bench, everyone, world, variant)
        judged = h.holdout(x, bench.data, [*v5.SEEN, *twins_], v5.FRESH4, post=post)
        for label, names in groups.items():
            if base is None:
                h.absolute(f"{world}, {variant}, {label} ({len(names)})", judged, bench.truth, names)
            else:
                h.show(f"{world}, {variant}, {label}", judged, base, bench.truth, names)
        v5._groups(f"{world}, {variant}", judged, bench, [key for key in x if key[0] in v5.FRESH4])
        base = base or judged


if __name__ == "__main__":
    if sys.argv[1] == "corpus":
        read_corpus()
    elif sys.argv[1] == "seen":  # seen <world,world> <variant> <variant> ...: the first variant is the base
        seen(sys.argv[2].split(","), sys.argv[3:] or ["shipped", *SCHEMES])
    elif sys.argv[1] in ("twins", "held"):
        {"twins": twins, "held": held}[sys.argv[1]](sys.argv[2], sys.argv[3:])
