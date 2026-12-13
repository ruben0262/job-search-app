"""A job's title as the map's search finds it (owner, 2026-12-12: "search for the jobs themselves in proper
language ... and the search for it should happen fast"). Its own module, needing nothing of the platform's,
so a posting can make its keys as it is written (`CorpusJob.title_keys`) and the map ask by them
(`services.api.map_routes`).

A title is kept as its words, case and accents aside, and its long words also backwards, with each ending
they have (`ENDINGS`) and without it (`keys`). A word typed finds a word that is it with a short ending,
typed with one or not: "nurse" and "nurses" each find "Nurse" and "Nurses", "entwickler" finds
"Entwicklerin", "vezető" "vezetők"; and a long word that ends so, which is where a compound names its job
("entwickler": "Softwareentwickler"; "vezető": "Áruházvezető"; "manager": "Projektmanager"). Not a word it
only starts: "nurse" is no "Nursery", "care" no "Career", "manager" no "Management". A word of one or two
letters is that word alone ("IT", "HR").

The text index it replaces found a word by its English stem and then by its letters as typed: "nurses"
found 101 of 5,615 nurses' jobs, and a compound none (2026-12-12). By its stem alone, "developer" found
"Development" and "manager" "Management". A compound's end can mislead in a language that does not make
them: "porter" finds "Supporter" and "Reporter" too."""
from __future__ import annotations

import re
import unicodedata

from bson.regex import Regex

# A word this long or longer is kept backwards too, so a search finds it by its end (`keys`): a compound.
LONG = 8
# What may follow a word and leave it the same word: a plural, a woman's form, Hungarian's plural.
ENDINGS = ("", "s", "es", "e", "n", "en", "in", "innen", "k", "ok", "ek")


def words(text: str | None) -> list[str]:
    """The words of a text, lower case and accents off: "Szoftverfejlesztő (m/w/d)" is "szoftverfejleszto",
    "m", "w", "d"."""
    decomposed = unicodedata.normalize("NFKD", (text or "").casefold())
    return re.findall(r"[^\W_]+", "".join(char for char in decomposed if not unicodedata.combining(char)))


def keys(title: str | None) -> list[str]:
    """What a title is found by: its words, and each long word backwards after a "~", whole and without each
    ending it has, so a search finds a compound by one pattern a word rather than one an ending (`_one`)."""
    found = set(words(title))
    ends = {word[:len(word) - len(ending)] for word in found if len(word) >= LONG
            for ending in ENDINGS if word.endswith(ending)}
    return sorted({*found, *("~" + end[::-1] for end in ends)})


def asked(text: str) -> dict:
    """A condition on a posting: every word of `text` in its title, as `keys` keeps it."""
    typed = list(dict.fromkeys(words(text)))
    return {"$and": [_one(word) for word in typed]} if typed else {"_id": {"$in": []}}


def _one(word: str) -> dict:
    if len(word) <= 2:
        return {"title_keys": word}
    bases = {word, *(word[:-len(ending)] for ending in ENDINGS
                     if ending and word.endswith(ending) and len(word) - len(ending) >= 4)}
    forms = sorted({base + ending for base in bases for ending in ENDINGS})
    # Unflagged: Python's own pattern is flagged Unicode, and the database cannot bound a flagged one by its
    # start. It read every key in the index for a word, 75 s and more at 2.1 million jobs (2026-12-12).
    ends = [Regex("^~" + base[::-1]) for base in sorted(bases)] if len(word) >= 5 else []
    return {"title_keys": {"$in": [*forms, *ends]}}
