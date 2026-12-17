"""A candidate signal for the fit score: the occupation a job's title names, against the occupations a
person's documents name, through ESCO, the EU's list of occupations with their names in 28 languages and the
skills each one needs. Two different words for one job, in one language or two, are then one thing: "Sales
Assistant", "commessa" and "Verkäuferin"; "gépészmérnök" and "mechanical engineer". No model and no call: a
table read once (`out/fit/esco/occupation.json`, fetched by `out/fit/esco/fetch.py` from the EU's public
service; ESCO is the European Commission's, free to reuse with its source named).

**A text's occupations** (`named`): every ESCO name, preferred or alternative, in the text's language or in
English, whose words are all in it. The name worth most among those found (rare words are worth more than
"assistant") weighs 1, a shorter name inside it less: "Erősáramú villanyszerelő" is an electrician whole,
whatever else the title says. Two things keep it honest, both seen on the first version's misses:

- **Words are compared as written**, less a plural's "s": the score's own stems cut "worker" to "work" and
  "presenter" to "present", so a CV's "WORK EXPERIENCE" named a road worker and "2019 - present" a
  presenter. In the languages that bend a word's end (all but English) two words are one when they share
  their first `PREFIX` letters and differ in at most `TAIL` at the end: "Pflegefachassistenz" and
  "Pflegefachassistent", "karbantartási" and "karbantartó".
- **A one-word name that is in more than `GENERIC` of the language's names names no job**: "manager",
  "Mitarbeiter", "technikus". "Dear Hiring Manager" named five kinds of manager.

**A person's** (`person_occupations`): the role lines of their CVs as the score reads them
(`libs.fit.roles.role_phrases`), whole; and every line and sentence of everything they gave, the letter and
About you as the CV, at `PROSE`: a job named in passing is not yet a job held. A sentence that says they are
not one, or do not want it, names nothing.

**How near two occupations are** (`near`): the same one, 1; otherwise how alike the skills ESCO gives them are
(essential ones whole, optional ones half, a skill half the occupations need counting for little), and never
less than a floor for two in the same ISCO unit group.

**The signal** (`signal`): the best pairing of one of the job's occupations with one of theirs, each by its
weight.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from functools import cache

from libs.corpus.langfilter import detect_language
from libs.documents.read import fold, stem
from libs.fit.roles import role_phrases
from libs.fit.text import NEGATION, NOISE, STOP
from scripts.cvlab.fit.build import FIT

DATA = FIT.parent / "out" / "fit" / "esco" / "occupation.json"
# An optional skill beside an essential one.
OPTIONAL = 0.5
# Two occupations of one ISCO unit group (four digits) are at least this near.
SAME_GROUP = 0.5
# A name found in a text weighs at least this share of the best name found there, or it is not kept.
COVER = 0.34
# How many occupations a text keeps.
KEEP = 5
# A one-word name whose word is in more than this share of its language's names names no job.
GENERIC = 0.005
# A job named outside a CV's role lines, beside one named in them.
PROSE = 0.6
# Outside English, two words are one when they share this many first letters and each has at most `TAIL` more.
PREFIX, TAIL = 6, 3
_CV_KINDS = ("cv", "linkedin")
_WORD = re.compile(r"[^\W\d_]{2,}")


def cut(text: str) -> list[str]:
    """A text's words as written, folded, a plural's "s" off, without the words that name no job."""
    out = []
    for token in _WORD.findall(fold(text)):
        if token in STOP or stem(token) in NOISE:
            continue
        plural = len(token) > 3 and token.endswith("s") and not token.endswith("ss")
        out.append(token[:-1] if plural else token)
    return out


def forms(label: str) -> list[str]:
    """The names one label holds. ESCO writes a job's two genders, or two jobs, with a slash, and where they
    share words writes those once: "rukovatelj/rukovateljica strojem" (a seventh of the Croatian, Slovak and
    Slovenian names), "Sachbearbeiter/in für Agrarpolitik", "media planner / buyer". Cut at the slash alone
    the first is "rukovatelj", which names every operator. A shorter first part takes the rest of the next; a
    shorter later part takes the place of the last words of the one before. An ending by itself ("/in",
    "/-τρια", "/n") is no name."""
    parts = [part.split() for part in re.split(r"\s*/\s*", label) if part.strip()]
    ending = [part[0].endswith("-") or (at > 0 and (part[0].startswith("-") or (
        len(part[0].strip("()")) < 3 and part[0].islower()))) for at, part in enumerate(parts)]
    for at in range(len(parts) - 2, -1, -1):
        if len(parts[at]) < len(parts[at + 1]):
            parts[at] = [*parts[at], *parts[at + 1][len(parts[at]):]]
    for at in range(1, len(parts)):
        if len(parts[at]) < len(parts[at - 1]):
            parts[at] = [*parts[at - 1][:len(parts[at - 1]) - len(parts[at])], *parts[at]]
    return list(dict.fromkeys(" ".join(part) for part, no in zip(parts, ending, strict=True) if not no))


def _alike(one: str, other: str) -> bool:
    if one == other:
        return True
    shared = 0
    for a, b in zip(one, other, strict=False):
        if a != b:
            break
        shared += 1
    return shared >= PREFIX and len(one) - shared <= TAIL and len(other) - shared <= TAIL


class Esco:
    def __init__(self, rows: list[dict]):
        self.rows = rows
        self.code = [row.get("code") or "" for row in rows]
        self.title = [row.get("title") or "" for row in rows]
        # name words -> the occupations it names, per language
        names: dict[str, dict[frozenset, set[int]]] = defaultdict(lambda: defaultdict(set))
        for at, row in enumerate(rows):
            labels = defaultdict(list)
            for source in ("pref", "alt", "hidden"):
                for language, value in (row.get(source) or {}).items():
                    labels[language.split("-")[0]] += [value] if isinstance(value, str) else list(value)
            for language, each in labels.items():
                for label in each:
                    for part in forms(label):
                        key = frozenset(cut(part))
                        if key:
                            names[language][key].add(at)
        # how many names of a language hold a word: what a word is worth
        self.df = {language: Counter(word for key in found for word in key)
                   for language, found in names.items()}
        self.count = {language: len(found) for language, found in names.items()}
        self.names = {
            language: {key: ats for key, ats in found.items()
                       if len(key) > 1 or self.df[language][next(iter(key))] <= GENERIC * len(found)}
            for language, found in names.items()}
        self.by_word: dict[str, dict[str, list[frozenset]]] = {}
        self.by_prefix: dict[str, dict[str, set[str]]] = {}
        for language, found in self.names.items():
            index: dict[str, list[frozenset]] = defaultdict(list)
            prefixes: dict[str, set[str]] = defaultdict(set)
            for key in found:
                # under its rarest word: a text has to hold every word of a name, so it holds that one
                index[min(key, key=lambda word: (self.df[language][word], word))].append(key)
                for word in key:
                    if len(word) >= PREFIX:
                        prefixes[word[:PREFIX]].add(word)
            self.by_word[language] = dict(index)
            self.by_prefix[language] = dict(prefixes)
        # skills, weighted
        needed = Counter(skill for row in rows
                         for skill in {*row.get("essential", []), *row.get("optional", [])})
        total = len(rows)
        self.skills: list[dict[str, float]] = []
        for row in rows:
            vector = {skill: OPTIONAL * math.log(total / needed[skill]) for skill in row.get("optional", [])}
            vector |= {skill: math.log(total / needed[skill]) for skill in row.get("essential", [])}
            norm = math.sqrt(sum(value * value for value in vector.values())) or 1.0
            self.skills.append({skill: value / norm for skill, value in vector.items()})
        self._near: dict[tuple[int, int], float] = {}

    def labels(self, at: int, language: str) -> list[str]:
        """An occupation's names in a language, the ones that name a job by themselves (`GENERIC`)."""
        row, out = self.rows[at], []
        for source in ("pref", "alt"):
            for tongue, value in (row.get(source) or {}).items():
                if tongue.split("-")[0] == language:
                    for label in [value] if isinstance(value, str) else value:
                        out += [part for part in forms(label)
                                if frozenset(cut(part)) in self.names.get(language, {})]
        return list(dict.fromkeys(out))

    def worth(self, word: str, language: str) -> float:
        return math.log((self.count[language] + 1) / (self.df[language].get(word, 0) + 1))

    def held(self, have: list[str], language: str) -> set[str]:
        """The words of the language's names this text holds: its own, and outside English the names' words
        that are one of its own with another ending."""
        found = {word for word in have if word in self.df[language]}
        if language != "en":
            for word in have:
                if len(word) >= PREFIX:
                    found.update(other for other in self.by_prefix[language].get(word[:PREFIX], ())
                                 if _alike(word, other))
        return found

    def named(self, text: str, language: str | None) -> dict[int, float]:
        """The occupations this short text names, each with its weight, the heaviest `KEEP`."""
        have = list(dict.fromkeys(cut(text)))
        if not have:
            return {}
        keys: dict[tuple[str, frozenset], float] = {}
        for tongue in dict.fromkeys((language or "en", "en")):
            if tongue not in self.names:
                continue
            held = self.held(have, tongue)
            for word in held:
                for key in self.by_word[tongue].get(word, ()):
                    if key <= held:
                        keys[tongue, key] = sum(self.worth(each, tongue) for each in key)
        if not keys:
            return {}
        best = max(keys.values())
        found: dict[int, float] = {}
        for (tongue, key), value in keys.items():
            if value >= COVER * best:
                for at in self.names[tongue][key]:
                    found[at] = max(found.get(at, 0.0), value / best)
        return dict(sorted(found.items(), key=lambda item: (-item[1], item[0]))[:KEEP])

    def near(self, a: int, b: int) -> float:
        if a == b:
            return 1.0
        key = (a, b) if a < b else (b, a)
        if key not in self._near:
            one, other = self.skills[key[0]], self.skills[key[1]]
            if len(other) < len(one):
                one, other = other, one
            alike = sum(value * other.get(skill, 0.0) for skill, value in one.items())
            same = self.code[a][:4] == self.code[b][:4] and len(self.code[a]) >= 4
            self._near[key] = max(alike, SAME_GROUP if same else 0.0)
        return self._near[key]

    def signal(self, job: dict[int, float], person: dict[int, float]) -> float:
        return max((mine * theirs * self.near(a, b)
                    for a, mine in job.items() for b, theirs in person.items()), default=0.0)


@cache
def esco() -> Esco:
    return Esco(json.loads(DATA.read_text(encoding="utf-8")))


_SENTENCE = re.compile(r"(?<=[.!?;:])\s+|\s[-–—|·•]\s|,\s")  # noqa: RUF001 - the dashes people write with
# A person's line or clause longer than this many words names no job by itself: it is read in windows.
_LINE_WORDS = 12


def person_occupations(documents: dict[str, list[str]], *, kinds: tuple[str, ...] | None = None,
                       name: str | None = None) -> dict[int, float]:
    """The occupations a person's documents name: their CVs' role lines whole, and every line of every
    document, cut at its commas, dashes and sentence ends, at `PROSE`. A part of a sentence that says they are
    not one, or do not want it, names nothing. `kinds`: these kinds of document only (an ablation)."""
    table = esco()
    found: dict[int, float] = {}

    def keep(text: str, language: str, weight: float) -> None:
        for at, value in table.named(text, language).items():
            found[at] = max(found.get(at, 0.0), weight * value)

    for kind, texts in documents.items():
        if kinds is not None and kind not in kinds:
            continue
        for text in texts or ():
            # In lower case: a CV typed in capitals is read as another language (a Hungarian's as German).
            language = detect_language(text.lower()) or "en"
            if kind in _CV_KINDS:
                for phrase in role_phrases(text, name):
                    keep(phrase, language, 1.0)
            for line in text.splitlines():
                for part in _SENTENCE.split(line):
                    if not part.strip() or NEGATION.search(fold(part)):
                        continue
                    tokens = part.split()
                    spans = [part] if len(tokens) <= _LINE_WORDS else [
                        " ".join(tokens[start:start + _LINE_WORDS])
                        for start in range(0, len(tokens), _LINE_WORDS // 2)]
                    for span in spans:
                        keep(span, language, PROSE)
    return found


@cache
def _title(title: str, language: str | None) -> tuple[tuple[int, float], ...]:
    return tuple(esco().named(title, language).items())


def job_occupations(title: str, language: str | None) -> dict[int, float]:
    return dict(_title(title, language))


# An occupation near one of theirs is read into their profile at this much of its nearness, where it is at
# least `NEAR_FROM` alike and among the `NEAR_KEEP` nearest.
NEAR_SHARE, NEAR_FROM, NEAR_KEEP = 0.6, 0.35, 6


def role_names(documents: dict[str, list[str]], languages: list[str], *, name: str | None = None,
               kinds: tuple[str, ...] | None = None, how: str = "all") -> dict[str, list[tuple[str, float]]]:
    """The other way to use the table, on the person's side alone: the names ESCO gives the occupations their
    documents name, in each language they search in, with the occupation's weight. Read into a profile as
    words of theirs, today's score finds "villanyszerelő" in a title for a CV that says "electrician", and no
    posting is read again.

    `how`: `all` names; `pref` the first name of each only; `other` the languages their documents are not
    written in; `near` the occupations near theirs too, at less."""
    table = esco()
    mine = person_occupations(documents, kinds=kinds, name=name)
    if how == "near":
        for at in list(mine):
            close = sorted(((table.near(at, other), other) for other in range(len(table.rows))
                            if other != at), reverse=True)[:NEAR_KEEP]
            for alike, other in close:
                if alike >= NEAR_FROM:
                    mine[other] = max(mine.get(other, 0.0), round(NEAR_SHARE * alike * mine[at], 3))
    if how == "other":
        written = {detect_language(text.lower()) or "en"
                   for texts in documents.values() for text in texts or ()}
        languages = [language for language in languages if language not in written]
    out: dict[str, list[tuple[str, float]]] = {}
    for language in languages:
        best: dict[str, float] = {}
        for at, weight in mine.items():
            for label in table.labels(at, language)[:1 if how == "pref" else None]:
                if not NEGATION.search(fold(label)):
                    best[label] = max(best.get(label, 0.0), weight)
        out[language] = sorted(best.items(), key=lambda item: (-item[1], item[0]))
    return out


def rank(name: str, spec: dict, rows: list[dict], text: dict[int, str]) -> dict[int, float]:
    """For `pool.draw`: every candidate posting's signal for this person."""
    from scripts.cvlab.fit.research.v5 import kinds_of, name_of  # noqa: PLC0415

    table = esco()
    mine = person_occupations(kinds_of(name), name=name_of(name))
    return {row["_id"]: table.signal(job_occupations(row["title"], row.get("language")), mine)
            for row in rows}
