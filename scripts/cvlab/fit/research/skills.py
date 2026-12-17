"""A candidate signal for the fit score that reads no title: the skills a posting's text names, against the
skills a person's documents name, through ESCO's list of 13,479 skills and fields of knowledge, each with its
names in 28 languages (`out/fit/esco/skill.json`, fetched as `occupation.json` is). "Hegesztés" in a
Hungarian posting and "welding" in an English CV are then one skill, whatever either title says.

**A text's skills** (`tagged`): every ESCO skill one of whose names has all its words inside one clause of
the text, words compared as `esco.py` compares them. A clause that says they do not, names none.

**The signal** (`cover`): of the skills the posting names, the share the person names too, each skill worth
more the fewer postings ask for it (`rarity`, counted over the postings given). What a posting asks and they
have counts; what they have and it does not ask costs nothing, as a recruiter reads it.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from functools import cache

from libs.corpus.langfilter import detect_language
from libs.documents.read import fold
from libs.fit.text import NEGATION
from scripts.cvlab.fit.build import FIT
from scripts.cvlab.fit.research.esco import PREFIX, _alike, cut

DATA = FIT.parent / "out" / "fit" / "esco" / "skill.json"
# A name longer than this many words is a sentence about a skill, not a thing a text would say.
NAME_WORDS = 4
# A skill named by more than this share of the postings says nothing about one of them.
COMMON = 0.25
_CLAUSE = re.compile(r"(?<=[.!?;:])\s+|\n+|\s[-–—|·•]\s|,\s")  # noqa: RUF001 - the dashes people write with


class Skills:
    def __init__(self, rows: list[dict]):
        self.title = [row.get("title") or "" for row in rows]
        self.uri = {row["uri"]: at for at, row in enumerate(rows)}
        names: dict[str, dict[frozenset, set[int]]] = defaultdict(lambda: defaultdict(set))
        for at, row in enumerate(rows):
            for source in ("pref", "alt", "hidden"):
                for language, value in (row.get(source) or {}).items():
                    for label in [value] if isinstance(value, str) else value:
                        key = frozenset(cut(label))
                        if 0 < len(key) <= NAME_WORDS:
                            names[language.split("-")[0]][key].add(at)
        self.names = {language: dict(found) for language, found in names.items()}
        self.words = {language: {word for key in found for word in key}
                      for language, found in self.names.items()}
        self.by_word: dict[str, dict[str, list[frozenset]]] = {}
        self.by_prefix: dict[str, dict[str, set[str]]] = {}
        for language, found in self.names.items():
            df = Counter(word for key in found for word in key)
            index: dict[str, list[frozenset]] = defaultdict(list)
            prefixes: dict[str, set[str]] = defaultdict(set)
            for key in found:
                index[min(key, key=lambda word: (df[word], word))].append(key)
                for word in key:
                    if len(word) >= PREFIX:
                        prefixes[word[:PREFIX]].add(word)
            self.by_word[language] = dict(index)
            self.by_prefix[language] = dict(prefixes)

    def tagged(self, text: str, language: str | None) -> set[int]:
        """The skills this text names."""
        found: set[int] = set()
        tongues = [tongue for tongue in dict.fromkeys((language or "en", "en")) if tongue in self.names]
        for clause in _CLAUSE.split(text or ""):
            if not clause.strip() or NEGATION.search(fold(clause)):
                continue
            have = cut(clause)
            for tongue in tongues:
                held = {word for word in have if word in self.words[tongue]}
                if tongue != "en":
                    for word in have:
                        if len(word) >= PREFIX:
                            held.update(other for other in self.by_prefix[tongue].get(word[:PREFIX], ())
                                        if _alike(word, other))
                for word in held:
                    for key in self.by_word[tongue].get(word, ()):
                        if key <= held:
                            found |= self.names[tongue][key]
        return found


@cache
def skills() -> Skills:
    return Skills(json.loads(DATA.read_text(encoding="utf-8")))


def person_skills(documents: dict[str, list[str]], *, kinds: tuple[str, ...] | None = None) -> set[int]:
    """Every skill anything they gave names: the CV, the letter and About you alike."""
    table = skills()
    found: set[int] = set()
    for kind, texts in documents.items():
        if kinds is None or kind in kinds:
            for text in texts or ():
                found |= table.tagged(text, detect_language(text.lower()) or "en")
    return found


def rarity(jobs: dict[int, set[int]]) -> dict[int, float]:
    """What each skill is worth: more the fewer of these postings name it, nothing above `COMMON` of them."""
    count = Counter(skill for found in jobs.values() for skill in found)
    total = max(1, len(jobs))
    return {skill: math.log(total / seen) for skill, seen in count.items() if seen <= COMMON * total}


def cover(job: set[int], person: set[int], worth: dict[int, float]) -> float:
    """Of what the posting names, the share they name, by worth."""
    asked = sum(worth.get(skill, 0.0) for skill in job)
    return sum(worth.get(skill, 0.0) for skill in job & person) / asked if asked else 0.0
