"""Every European language through the score, on people and postings made from ESCO: the bench has readers'
marks in ten languages and the EU has twenty-four, so what the score does to a Greek, Bulgarian, Finnish or
Maltese posting was never run at all (owner, 2026-12-17: "as many languages working crossed as possible ...
at least if jobs are in those languages we should get a high match ... working properly between at least
those difficult languages and english").

**What is made.** For each language, 120 occupations that have a second name in it. A person holds one: a CV
whose role line is the occupation's first name and whose lines are seven in ten of the skills ESCO says it
needs, in the person's language. A posting is for one: its title is the occupation's *second* name, its text
ESCO's description of the occupation (running text, so the words every text of a language has are there),
then seven in ten of the needed skills and half the optional ones, in the posting's language. Three ways
round a language: an English CV against its postings, its CV against English postings, its CV against its
postings.

**What is asked.** Of a person's 120 postings, is their own shown first, what is it shown as, and what are the
other 119 shown as (scored by the weights and steps fitted on every marked pair of the bench).

**What keeps it honest.** The posting's title is a name the person's profile is never given: where ESCO's
names of their job are read into a profile, that one name is left out, so the rules have to meet a title they
have not seen. It is still ESCO's wording on both sides, and a real advert is not: this shows what works and
what breaks in a language, not how accurate the score is there.

    python -m scripts.cvlab.fit.research.tongues texts                # titles the title model must read
    python -m scripts.cvlab.fit.research.tongues judged <variant> [language ...]  # `VARIANTS`
    python -m scripts.cvlab.fit.research.tongues table <variant> ...   # what `judged` kept, by language
"""

from __future__ import annotations

import json
import math
import random
import sys
from collections import Counter
from contextlib import ExitStack, contextmanager
from functools import cache

import numpy as np

from libs import fit
from libs.documents.read import fold
from scripts.cvlab.fit.research import esco, lang, taught, v5
from scripts.cvlab.fit.research import harness as h

LANGUAGES = ("en", "bg", "cs", "da", "de", "el", "es", "et", "fi", "fr", "ga", "hr", "hu", "is", "it", "lt",
             "lv", "mt", "nl", "no", "pl", "pt", "ro", "sk", "sl", "sv")
# The three the site's language reader has no profile of (`libs.corpus.langfilter`).
HARD = ("is", "ga", "mt")
MANY, SEED = 120, 17
KEPT = taught.TITLES / "tongues"
# The share of an occupation's needed skills a CV and a posting each name, and of its optional ones a posting.
NEEDED, OPTIONAL = 0.7, 0.5
# The signals of every marked pair under the plan, kept by `out/fit/work/2026-12-17-languages/signals.py`.
MARKED = v5.WORK.parent / "2026-12-17-languages" / "signals.json"
# A language's sample kept to these occupations (their place in the table), where a run asks for it: the ones
# another source names too, or the ones another language's sample holds, so that two can be compared.
ONLY: dict[str, set[int]] = {}


@cache
def _skills() -> dict[str, dict[str, str]]:
    rows = json.loads((esco.DATA.parent / "skill.json").read_text(encoding="utf-8"))
    return {row["uri"]: dict(row["pref"]) for row in rows}


@cache
def _descriptions() -> dict[str, dict[str, str]]:
    """ESCO's description of each occupation, by language (`out/fit/esco/description.json`, cut from the
    saved pages by `out/fit/work/2026-12-17-languages/tongue.py descriptions`)."""
    return json.loads((esco.DATA.parent / "description.json").read_text(encoding="utf-8"))


@cache
def sample(many: int = MANY) -> dict[str, list[tuple]]:
    """A language's occupations: where it is in the table, its first name there, a second name there, its
    first and a second English name (None where ESCO has none)."""
    rows, out = esco.esco().rows, {}

    def second(row: dict, language: str) -> str | None:
        first = fold(esco.forms(row["pref"][language])[0])
        other = [name for label in (row.get("alt") or {}).get(language) or ()
                 for name in esco.forms(label)[:1]]
        return next((name for name in other if fold(name) != first and len(name) > 2), None)

    for language in LANGUAGES:
        have = [(at, esco.forms(row["pref"][language])[0], second(row, language),
                 esco.forms(row["pref"]["en"])[0], second(row, "en"))
                for at, row in enumerate(rows)
                if row["pref"].get(language) and esco.forms(row["pref"][language])]
        have = [each for each in have if each[2] and (language not in ONLY or each[0] in ONLY[language])]
        random.Random(SEED).shuffle(have)  # noqa: S311 - a sample to measure on, not a secret
        out[language] = have[:many]
    return out


def texts() -> None:
    """Every title of the sample the title model has not read."""
    have = set()
    for folder in (KEPT, *sorted(KEPT.glob("more*"))):
        if (folder / "ids.json").exists():
            have |= set(json.loads((folder / "ids.json").read_text()))
    every = {name for some in sample().values() for _, first, second, en, en2 in some
             for name in (first, second, en, en2) if name}
    every = sorted(every | {esco.forms(row["pref"]["en"])[0] for row in esco.esco().rows})  # for `pivot`
    new = [name for name in every if name not in have]
    folder = KEPT if not have else KEPT / f"more{len(list(KEPT.glob('more*')))}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "texts.jsonl").write_text(
        "".join(json.dumps({"id": name, "text": name}, ensure_ascii=False) + "\n" for name in new),
        encoding="utf-8")
    print(f"{len(every)} titles, {len(new)} to read, in {folder}")


@cache
def vectors() -> tuple[dict[str, int], np.ndarray]:
    ids, tables = [], []
    for folder in (KEPT, *sorted(KEPT.glob("more*"))):
        if (folder / "vectors.npy").exists():
            ids += json.loads((folder / "ids.json").read_text())
            tables.append(np.load(folder / "vectors.npy"))
    return {name: place for place, name in enumerate(ids)}, np.concatenate(tables)


def lines(at: int, language: str, kind: str) -> list[str]:
    """The skills a CV or a posting of this occupation names, in a language."""
    row, labels = esco.esco().rows[at], _skills()
    draw = random.Random(f"{at}:{kind}")  # noqa: S311 - the same lines every run
    needed = sorted(row.get("essential") or ())
    some = draw.sample(needed, math.ceil(NEEDED * len(needed)))
    if kind == "job":
        optional = sorted(row.get("optional") or ())
        some += draw.sample(optional, math.ceil(OPTIONAL * len(optional)))
    return [labels[skill][language] for skill in some if language in labels.get(skill, {})]


def cv(at: int, role: str, language: str) -> str:
    return "\n".join([role, *(f"- {line}" for line in lines(at, language, "cv"))])


def posting(at: int, title: str, language: str) -> dict:
    about = _descriptions().get(esco.esco().rows[at]["uri"], {}).get(language) or ""
    return {"title": title, "description": "\n".join([about, *lines(at, language, "job")]),
            "language": language}


@contextmanager
def known(said: dict[str, str], which: tuple[str, ...] = LANGUAGES):
    """The texts made here in the languages of `which` read as the language they were written in, where the
    language reader would be asked (the lower-cased text too: `esco.person_occupations` asks with it)."""
    saved = (fit.detect_language, esco.detect_language)
    said = {text: language for text, language in said.items() if language in which}
    by_text = {**said, **{text.lower(): language for text, language in said.items()}}

    def detect(text: str) -> str | None:
        return by_text.get(text) or saved[0](text)

    fit.detect_language = esco.detect_language = detect
    try:
        yield
    finally:
        fit.detect_language, esco.detect_language = saved


@cache
def fitted() -> h.Fitted:
    """The plan's weights and steps, from every marked pair of the bench (`MARKED`)."""
    rows = [row for row in json.loads(MARKED.read_text())["rows"] if row["mark"] is not None]
    x = {place: [*row["x"], row["like"]] for place, row in enumerate(rows)}
    return h.fit_linear(x, {place: row["mark"] for place, row in enumerate(rows)}, list(x))


def today(xs: list[float]) -> float:
    """What the site shows for these four signals: the shipped weights and steps."""
    model = fit.model()
    weights = [model["weights"][key] for key in fit.SIGNALS] + [model["weights"]["const"]]
    return h.stepped(model["steps"], h.raw_of(weights, xs))


# What a variant changes. `plan`: the rules-only profile (My search's word a title of theirs, ESCO's names of
# their jobs in the language they search in and do not write in, My search's languages spoken), five letters
# a word, and the title model. `known`: the texts of these languages read as the language they are in, as if
# the language reader knew it (`HARD`: Icelandic, Irish and Maltese, which a rule can tell; every language:
# what a perfect reader would give). `tables`: a language the local copy has no word table of is given one
# counted over ESCO's descriptions in it. `roles`: a CV's line that names an ESCO occupation is a role line,
# in any language. `pivot`: the title model is given the English name of the occupation a posting's title
# names as well, where the rules find one.
VARIANTS = {
    "today": {},
    "today ruled": {"known": HARD},
    "plan": {"plan": True},
    "plan ruled": {"plan": True, "known": HARD},
    "plan ruled tables": {"plan": True, "known": HARD, "tables": True},
    "plan ruled roles": {"plan": True, "known": HARD, "roles": True},
    "plan ruled pivot": {"plan": True, "known": HARD, "pivot": True},
    "plan ruled tables roles": {"plan": True, "known": HARD, "tables": True, "roles": True},
    "plan ruled tables roles pivot": {"plan": True, "known": HARD, "tables": True, "roles": True,
                                      "pivot": True},
    "plan known tables roles": {"plan": True, "known": LANGUAGES, "tables": True, "roles": True},
    "plan ruled tables roles second": {"plan": True, "known": HARD, "tables": True, "roles": True,
                                       "second": True},
    "plan ruled tables roles through second": {"plan": True, "known": HARD, "tables": True, "roles": True,
                                               "through": HARD, "second": True},
}


@contextmanager
def esco_tables():
    """`libs.fit` with a word table for every language that has none of its own, counted over ESCO's
    descriptions of the occupations in it (2,938 short texts a language): which words every text of the
    language has, so that "og", "agus" and "и" are not read as rare ones."""
    saved = fit._common
    counts, tables = saved()
    counts, tables = dict(counts), dict(tables)
    said = _descriptions()
    for language in LANGUAGES:
        if language in tables and counts.get(language, 0) >= fit._OWN_COUNT:
            continue
        found: Counter = Counter()
        with lang.at(language):
            texts_ = [each[language] for each in said.values() if each.get(language)]
            for text in texts_:
                found.update(set(fit.words(text)))
        counts[language] = len(texts_)
        tables[language] = {word: df for word, df in found.items()
                            if math.log((len(texts_) + 1) / (df + 1)) < fit.CAP}
    fit._common = lambda: (counts, tables)
    try:
        yield
    finally:
        fit._common = saved


@cache
def job_names(language: str) -> dict[tuple[int, str], set[tuple[str, ...]]]:
    """Every job name ESCO has in a language as its words, nothing left out, by how many they are and how the
    first begins."""
    table, out = esco.esco(), {}
    for at in range(len(table.rows)):
        for label in table.labels(at, language):
            words = tuple(esco._WORD.findall(fold(label)))
            if words:
                out.setdefault((len(words), words[0][:esco.PREFIX]), set()).add(words)
    return out


def names_a_job(part: str, language: str | None) -> bool:
    """Is this part of a CV's line, whole, one job name of ESCO's in the text's language or in English: the
    same words in the same order. Word for word, since a looser reading (any line that holds a name's words,
    or a word with another ending) takes headings, school subjects and surnames for jobs: "Employment",
    "Psychologia" beside "psycholog", "Julie Tanner"."""
    words = tuple(esco._WORD.findall(fold(part)))
    for tongue in dict.fromkeys((language or "en", "en")):
        if words and tongue in esco.esco().names and any(
                all(a == b or (tongue == "en" and a.rstrip("s") == b.rstrip("s"))
                    for a, b in zip(words, name, strict=True))
                for name in job_names(tongue).get((len(words), words[0][:esco.PREFIX]), ())):
            return True
    return False


# How many words may follow a job name at the start of a part for the part still to be a role: "Comptable
# générale", "Řidič VZV", "Buchhalterin Kreditoren".
AFTER = 2


def begins_with_a_job(part: str, language: str | None) -> bool:
    """Does this part of a CV's line begin with a job name of ESCO's, word for word, with at most `AFTER`
    words after it. `names_a_job` asks for the whole part, and people write their job with a word more than
    the list has: the French accountants of the fifth set are "comptable générale" and "comptable
    fournisseurs", and ESCO's name is "comptable"."""
    if names_a_job(part, language):
        return True
    # In the text's own language and not in English: the reader has English's job nouns already, and ESCO's
    # English names begin the headings of an English CV ("Professional experience", "Professional
    # development": four of the seven lines this gave the seen people's English CVs).
    if not language or language == "en" or language not in esco.esco().names:
        return False
    words = tuple(esco._WORD.findall(fold(part)))
    return any(words[:many] in job_names(language).get((many, words[0][:esco.PREFIX]), ())
               for many in range(max(1, len(words) - AFTER), min(len(words), 5) + 1))


@contextmanager
def roles_by_esco(begins: bool = False):
    """`libs.fit.roles.role_phrases` with one more way for a part of a short line to be a role: it is a job
    name of ESCO's (`names_a_job`; with `begins`, it begins with one: `begins_with_a_job`). The reader knows a
    role by a job noun, and its list of them (`roles.HEADS`) is of eight languages, so a CV in Swedish,
    Bulgarian or Finnish gives no role line."""
    from libs.fit import roles  # noqa: PLC0415
    from scripts.cvlab.fit.research import embedder  # noqa: PLC0415

    live, head = roles.role_phrases, roles.has_head
    saved = (roles.role_phrases, fit.role_phrases, esco.role_phrases, embedder.role_phrases)

    def phrases(text: str, name: str | None = None, **more) -> list[str]:
        language = fit.detect_language(text) or "en"
        named = begins_with_a_job if begins else names_a_job
        roles.has_head = lambda part: head(part) or named(part, language)
        try:
            return live(text, name, **more)
        finally:
            roles.has_head = head

    roles.role_phrases = fit.role_phrases = esco.role_phrases = embedder.role_phrases = phrases
    try:
        yield
    finally:
        roles.role_phrases, fit.role_phrases, esco.role_phrases, embedder.role_phrases = saved


def sides(language: str, mine: str, theirs: str, second: bool = False) -> tuple[list, list[str], list[str]]:
    """The language's occupations one way round: each with the person's role line and the posting's title.
    `second`: an English CV's role line is the occupation's second English name, so the title model read
    `through` English meets two names of a job and not one name twice."""
    some = sample()[language]
    role = [(each[4] if second else each[3]) if mine == "en" else each[1] for each in some]
    title = [each[2] if theirs == language else each[4] for each in some]
    keep = [place for place, name in enumerate(title) if name and role[place]]
    return [some[place] for place in keep], [role[place] for place in keep], [title[place] for place in keep]


def profile_of(text: str, role: str, title: str, *, mine: str, theirs: str, how: dict) -> tuple[dict, list]:
    """A person's profile under a variant, and ESCO's names of the jobs they held in the posting's language
    (less the posting's own title)."""
    documents = {"cv": [text]}
    profile = fit.person(documents, None)
    if not how.get("plan"):
        return profile, []
    profile = {**profile, "spoken": sorted({*profile["spoken"], mine, theirs})}
    left = frozenset(esco.cut(title))
    found = esco.role_names(documents, list(dict.fromkeys((theirs, mine))), how="other")
    names = {tongue: [(label, weight) for label, weight in labels if frozenset(esco.cut(label)) != left]
             for tongue, labels in found.items()}
    both = {**names, mine: [*names.get(mine, ()), (role, v5.WRITTEN["own"])]}
    held = [label for labels in names.values() for label, weight in labels if weight >= 1.0]
    return v5.expanded(profile, documents, None, both), held


def likeness(role: list[str], jobs: list[dict], how: dict, mine: str) -> np.ndarray:
    """The title model's likeness of every person's role to every posting's title; with `pivot`, to the
    English name of the occupation the title names as well, where the rules find one; with `through`, a role
    or a title in one of those languages is read as the English name of the occupation it names and not as
    written (the title model was never taught Icelandic, Irish or Maltese: any two titles of one of them are
    alike to it)."""
    at, table = vectors()
    if how.get("through"):
        def seen_as(text: str, language: str | None) -> np.ndarray:
            found = esco.esco().named(text, language) if language in how["through"] else None
            name = esco.forms(esco.esco().rows[max(found, key=found.get)]["pref"]["en"])[0] if found else text
            return table[at[name if name in at else text]]

        return (np.stack([seen_as(name, mine) for name in role])
                @ np.stack([seen_as(job["title"], job["language"]) for job in jobs]).T)
    mine = table[[at[name] for name in role]]
    like = mine @ table[[at[job["title"]] for job in jobs]].T
    if how.get("pivot"):
        for place, job in enumerate(jobs):
            found = esco.esco().named(job["title"], job["language"])
            name = esco.forms(esco.esco().rows[max(found, key=found.get)]["pref"]["en"])[0] if found else None
            if name in at:
                like[:, place] = np.maximum(like[:, place], mine @ table[at[name]])
    return like


def one_way(language: str, mine: str, theirs: str, how: dict) -> dict:
    """A variant for one language one way round."""
    some, role, title = sides(language, mine, theirs, bool(how.get("second")))
    docs = [cv(each[0], role[place], mine) for place, each in enumerate(some)]
    jobs = [posting(each[0], title[place], theirs) for place, each in enumerate(some)]
    said = {**dict.fromkeys(docs, mine), **{job["description"]: theirs for job in jobs}}
    with known(said, how.get("known") or ()):
        for job in jobs:
            job["language"] = fit.detect_language(job["description"])
        feats = [fit.job(job["title"], job["description"], job["language"]) for job in jobs]
        made = [profile_of(text, role[place], title[place], mine=mine, theirs=theirs, how=how)[0]
                for place, text in enumerate(docs)]
        found = float(np.mean([bool(fit.role_phrases(text, None)) for text in docs]))
    like = likeness(role, jobs, how, mine)
    shown = np.zeros((len(some), len(some)))
    read = np.zeros((len(some), len(some), 3))  # the title's words, the text's likeness, the title model
    for one, profile in enumerate(made):
        arrays = fit._arrays(profile)
        for two, feat in enumerate(feats):
            xs = h.py_signals(profile, feat, arrays)
            read[one, two] = (xs[0], xs[1], like[one, two])
            shown[one, two] = fitted().score([*xs, float(like[one, two])]) if how.get("plan") else today(xs)
    true, apart = np.arange(len(some)), ~np.eye(len(some), dtype=bool)
    own, rest = shown[true, true], shown[apart]
    return {"n": len(some), "first": float((shown.argmax(axis=1) == true).mean()), "own": float(own.mean()),
            "own7": float((np.round(own) >= 7).mean()), "own4": float((np.round(own) <= 4).mean()),
            "rest": float(rest.mean()), "rest7": float((np.round(rest) >= 7).mean()), "roles": found,
            "read": float(np.mean([job["language"] == theirs for job in jobs])),
            "own signals": read[true, true].mean(axis=0).round(4).tolist(),
            "rest signals": read[apart].mean(axis=0).round(4).tolist()}


def judge(variant: str, only: list[str] | None = None) -> None:
    """One variant over the languages asked for, three ways round each: how often a person's own posting is
    shown first of the 120, what it is shown as, and what the others are shown as. Kept a file a language."""
    how = VARIANTS[variant]
    folder = KEPT / "judged" / variant.replace(" ", "-")
    folder.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        if how.get("plan"):
            stack.enter_context(lang.read_as(taught.READING))
        if how.get("tables"):
            stack.enter_context(esco_tables())
        if how.get("roles"):
            stack.enter_context(roles_by_esco())
        for language in only or LANGUAGES:
            ways = ((("en", language), (language, "en"), (language, language)) if language != "en"
                    else (("en", "en"),))
            found = {f"{mine}>{theirs}": one_way(language, mine, theirs, how) for mine, theirs in ways}
            (folder / f"{language}.json").write_text(json.dumps(found), encoding="utf-8")
            print(f"   {variant}: {language} kept", flush=True)


def table_of(variant: str) -> None:
    """A variant by language: their own posting shown first, shown as, shown 7 or more; the other postings
    shown 7 or more: for an English CV, for English postings, and in the language alone."""
    folder = KEPT / "judged" / variant.replace(" ", "-")
    print(f"== {variant}: [own posting first, shown as, shown 7+; others shown 7+]: an English CV | English "
          "postings | the language alone | role line found, posting's language read")
    for language in LANGUAGES:
        path = folder / f"{language}.json"
        if not path.exists():
            continue
        found = json.loads(path.read_text())
        cells = []
        for key in (f"en>{language}", f"{language}>en", f"{language}>{language}"):
            each = found.get(key)
            cells.append(f"{each['first']:4.0%} {each['own']:4.1f} {each['own7']:4.0%} {each['rest7']:5.1%}"
                         if each else " " * 21)
        alone = found.get(f"{language}>{language}") or {}
        print(f"   {language}  {' | '.join(cells)} | {alone.get('roles', 0):4.0%} "
              f"{alone.get('read', 0):4.0%}")


if __name__ == "__main__":
    if sys.argv[1] == "texts":
        texts()
    elif sys.argv[1] == "table":
        for name in sys.argv[2:]:
            table_of(name)
    else:
        judge(sys.argv[2], sys.argv[3:] or None)
