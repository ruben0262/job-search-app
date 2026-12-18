"""The names of jobs in thirty languages, read on a person's side only: ESCO's 2,938 occupations with every
name it gives each (the European Commission's classification, v1.2, with v1.2.1's Ukrainian; reused with its
source named, as its licence asks) and Wikidata's Russian and Belarusian names for them (CC0). A table, one
language at a time (`occupations.zip`, made by `python -m libs.fit occupations`). No model and no call.

**What it is for** (measured in `scripts/cvlab/fit/research`; CHANGELOG 2026-12-16 and 2026-12-17):

- `elsewhere`: the names of the jobs a person's documents name, in the languages they search in and do not
  write in. Read into their profile as words of theirs, a title's "villanyszerelő" is found for a CV that
  says "electrician". Nothing about a posting changes.
- `begins_with_a_job`: a part of a CV's short line that begins with a job name is a role, in any of the
  languages; the reader's own job nouns (`roles.HEADS`) are of eight.

**A text's occupations** (`named`): every name, in the text's language or in English, whose words are all in
it. The name worth most among those found (rare words are worth more than "assistant") weighs 1, a shorter
name inside it less. Two things keep it honest, both seen on the first version's misses:

- **Words are compared as written**, less a plural's "s": the score's own stems cut "worker" to "work" and
  "presenter" to "present", so a CV's "WORK EXPERIENCE" named a road worker and "2019 - present" a presenter.
  Outside English two words are one when they share their first `PREFIX` letters and differ in at most
  `TAIL` at the end: "Pflegefachassistenz" and "Pflegefachassistent".
- **A one-word name that is in more than `GENERIC` of the language's names names no job**: "manager",
  "Mitarbeiter", "technikus". "Dear Hiring Manager" named five kinds of manager.
"""
from __future__ import annotations

import json
import math
import pathlib
import re
import sys
import zipfile
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from functools import cache, cached_property, lru_cache

from libs.documents.read import fold, stem
from libs.fit import tongue
from libs.fit.roles import CV_KINDS, role_phrases
from libs.fit.text import NEGATION, NOISE, STOP

_DATA = pathlib.Path(__file__).parent / "occupations.zip"
# ESCO's words for each occupation, a file a language: its description and the names of its essential skills
# (`described`, made by `python -m libs.fit described`).
_DESCRIBED = _DATA.with_name("described.zip")
# A name found in a text weighs at least this share of the best name found there, or it is not kept.
COVER = 0.34
# How many occupations a text keeps.
KEEP = 5
# A one-word name whose word is in more than this share of its language's names names no job.
GENERIC = 0.005
# A job named outside a CV's role lines, beside one named in them: named in passing is not yet held.
PROSE = 0.6
# Outside English, two words are one when they share this many first letters and each has at most `TAIL` more.
PREFIX, TAIL = 6, 3
# How many words may follow a job name at the start of a part for the part still to be a role: "Comptable
# générale", "Řidič VZV", "Buchhalterin Kreditoren".
AFTER = 2
# A person's line or clause longer than this many words names no job by itself: it is read in windows.
_LINE_WORDS = 12
# How many languages' names are held at once: a language's are about 12 MB and are read in 0.2 s, and a
# profile is made when somebody's documents or search change, not on every page.
_HELD = 4
_NAME_WORD = re.compile(r"[^\W\d_]{2,}")
_SENTENCE = re.compile(r"(?<=[.!?;:])\s+|\s[-–—|·•]\s|,\s")  # noqa: RUF001 - the dashes people write with


def cut(text: str) -> list[str]:
    """A text's words as written, folded, a plural's "s" off, without the words that name no job."""
    out = []
    for token in _NAME_WORD.findall(fold(text)):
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


class _Names:
    """One language's job names: which occupations each names, and what a word of them is worth."""

    def __init__(self, language: str, rows: list[list[list[list]]]):
        # `rows`: for each occupation its preferred names, its other names and its hidden ones, each name with
        # its words as `cut` cuts them, done when the file was made (`python -m libs.fit occupations`):
        # cutting 20,000 names took 0.2 to 0.5 s of the first Jobs page after a CV in a language, reading
        # them cut 0.05 s. The names are kept as written: folded, two that differ by a capital became one
        # and counted once, which is not the reading that was measured.
        self.language = language
        found: dict[frozenset, set[int]] = defaultdict(set)
        for at, sources in enumerate(rows):
            for names_ in sources:
                for _, words in names_:
                    if words:
                        # One string a word, not one for each name it is in: half the memory of a language.
                        found[frozenset(map(sys.intern, words))].add(at)
        # How many names hold a word: what a word is worth.
        self.df = Counter(word for key in found for word in key)
        self.count = len(found)
        self.names = {key: ats for key, ats in found.items()
                      if len(key) > 1 or self.df[next(iter(key))] <= GENERIC * len(found)}
        by_word: dict[str, list[frozenset]] = defaultdict(list)
        by_prefix: dict[str, set[str]] = defaultdict(set)
        for key in self.names:
            # Under its rarest word: a text has to hold every word of a name, so it holds that one.
            by_word[min(key, key=lambda word: (self.df[word], word))].append(key)
            for word in key:
                if len(word) >= PREFIX:
                    by_prefix[word[:PREFIX]].add(word)
        self.by_word, self.by_prefix = dict(by_word), dict(by_prefix)
        # An occupation's names, the ones that name a job by themselves (`GENERIC`), its preferred first.
        self._labels = [tuple(dict.fromkeys(name for names_ in sources[:2] for name, words in names_
                                            if frozenset(words) in self.names)) for sources in rows]

    def labels(self, at: int) -> list[str]:
        return list(self._labels[at])

    def worth(self, word: str) -> float:
        return math.log((self.count + 1) / (self.df.get(word, 0) + 1))

    def held(self, have: list[str]) -> set[str]:
        """The words of the language's names a text holds: its own, and outside English the names' words that
        are one of its own with another ending."""
        found = {word for word in have if word in self.df}
        if self.language != "en":
            for word in have:
                if len(word) >= PREFIX:
                    found.update(other for other in self.by_prefix.get(word[:PREFIX], ())
                                 if _alike(word, other))
        return found

    @cached_property
    def whole(self) -> dict[tuple[int, str], set[tuple[str, ...]]]:
        """Every name as its words in their order, nothing left out, by how many they are and how the first
        begins."""
        out: dict[tuple[int, str], set[tuple[str, ...]]] = {}
        for at in range(len(self._labels)):
            for label in self.labels(at):
                if words := tuple(_NAME_WORD.findall(fold(label))):
                    out.setdefault((len(words), words[0][:PREFIX]), set()).add(words)
        return out


@cache
def languages() -> frozenset[str]:
    """The languages the table has names in."""
    with zipfile.ZipFile(_DATA) as kept:
        return frozenset(name.removesuffix(".json") for name in kept.namelist())


@lru_cache(maxsize=_HELD)
def names(language: str | None) -> _Names | None:
    if language not in languages():
        return None
    with zipfile.ZipFile(_DATA) as kept:
        return _Names(language, json.loads(kept.read(f"{language}.json")))


def named(text: str, language: str | None) -> dict[int, float]:
    """The occupations this short text names, each with its weight, the heaviest `KEEP`."""
    have = list(dict.fromkeys(cut(text)))
    if not have:
        return {}
    keys: dict[tuple[str, frozenset], float] = {}
    for spoken in dict.fromkeys((language or "en", "en")):
        if (table := names(spoken)) is None:
            continue
        held = table.held(have)
        for word in held:
            for key in table.by_word.get(word, ()):
                if key <= held:
                    keys[spoken, key] = sum(table.worth(each) for each in key)
    if not keys:
        return {}
    best = max(keys.values())
    found: dict[int, float] = {}
    for (spoken, key), value in keys.items():
        if value >= COVER * best:
            for at in names(spoken).names[key]:
                found[at] = max(found.get(at, 0.0), value / best)
    return dict(sorted(found.items(), key=lambda item: (-item[1], item[0]))[:KEEP])


def names_a_job(part: str, language: str | None) -> bool:
    """Is this part of a CV's line, whole, one job name in the text's language or in English: the same words
    in the same order. Word for word, since a looser reading (any line that holds a name's words, or a word
    with another ending) takes headings, school subjects and surnames for jobs: "Employment", "Psychologia"
    beside "psycholog", "Julie Tanner"."""
    words = tuple(_NAME_WORD.findall(fold(part)))
    if not words:
        return False
    for spoken in dict.fromkeys((language or "en", "en")):
        if (table := names(spoken)) is not None and any(
                all(a == b or (spoken == "en" and a.rstrip("s") == b.rstrip("s"))
                    for a, b in zip(words, name, strict=True))
                for name in table.whole.get((len(words), words[0][:PREFIX]), ())):
            return True
    return False


def begins_with_a_job(part: str, language: str | None) -> bool:
    """Does this part of a CV's line begin with a job name, word for word, with at most `AFTER` words after
    it. People write their job with a word more than the list has: French accountants are "comptable générale"
    and "comptable fournisseurs", and the name is "comptable". In the text's own language and not in English:
    the reader has English's job nouns already, and English job names begin the headings of an English CV
    ("Professional experience": four of the seven lines this gave English CVs)."""
    if names_a_job(part, language):
        return True
    if not language or language == "en" or (table := names(language)) is None:
        return False
    words = tuple(_NAME_WORD.findall(fold(part)))
    return any(words[:many] in table.whole.get((many, words[0][:PREFIX]), ())
               for many in range(max(1, len(words) - AFTER), min(len(words), 5) + 1))


def role_lines(text: str, name: str | None = None) -> list[str]:
    """A CV's role lines (`roles.role_phrases`), a part that begins with a job name among them."""
    language = tongue.of(text) or "en"
    return role_phrases(text, name, named=lambda part: begins_with_a_job(part, language))


def held(documents: Mapping[str, Sequence[str]], name: str | None = None) -> dict[int, float]:
    """The occupations a person's documents name: their CVs' role lines whole, and every line of every
    document, cut at its commas, dashes and sentence ends, at `PROSE`. A part of a sentence that says they
    are not one, or do not want it, names nothing."""
    found: dict[int, float] = {}

    def keep(text: str, language: str, weight: float) -> None:
        for at, value in named(text, language).items():
            found[at] = max(found.get(at, 0.0), weight * value)

    for kind, texts in documents.items():
        for text in texts or ():
            language = tongue.of(text) or "en"
            if kind in CV_KINDS:
                for phrase in role_lines(text, name):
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


def written(documents: Mapping[str, Sequence[str]]) -> set[str]:
    """The languages a person's documents are written in."""
    return {tongue.of(text) or "en" for texts in documents.values() for text in texts or ()}


def elsewhere(mine: Mapping[int, float], written: set[str],
              searched: Sequence[str]) -> dict[str, list[tuple[str, float]]]:
    """The names of the occupations a person's documents name (`held`), in each language they search in and
    do not write in (`written`), each with its occupation's weight."""
    out: dict[str, list[tuple[str, float]]] = {}
    for language in dict.fromkeys(searched):
        if language in written or (table := names(language)) is None:
            continue
        best: dict[str, float] = {}
        for at, weight in mine.items():
            for label in table.labels(at):
                if not NEGATION.search(fold(label)):
                    best[label] = max(best.get(label, 0.0), weight)
        if best:
            out[language] = sorted(best.items(), key=lambda item: (-item[1], item[0]))
    return out


@lru_cache(maxsize=_HELD)
def _described(language: str) -> list[str] | None:
    """Each occupation's words in this language, in the table's order, as one text: about a megabyte a
    language, held while it is one of the last `_HELD` asked for."""
    with zipfile.ZipFile(_DESCRIBED) as kept:
        if f"{language}.json" not in kept.namelist():
            return None
        return json.loads(kept.read(f"{language}.json"))


def described(mine: Mapping[int, float], languages: Sequence[str]) -> dict[str, Counter]:
    """ESCO's words for the occupations a person's documents name (`held`), in each of these languages: what
    its description says the job is and the names of the skills it cannot be done without. Each word counted
    as often as it comes, by its occupation's weight. A Hungarian advert for their job says these words, and
    their English CV does not (`libs.fit.person`)."""
    out: dict[str, Counter] = {}
    for language in languages:
        if not mine or (rows := _described(language)) is None:
            continue
        tally: Counter = Counter()
        for at, weight in mine.items():
            for word in rows[at].split():
                tally[word] += weight
        if tally:
            out[language] = tally
    return out
