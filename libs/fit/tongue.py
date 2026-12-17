"""Which language a text is in, as the fit score reads it: the site's language reader
(`libs.corpus.langfilter`) with two things before it, both measured (CHANGELOG 2026-12-16 and 2026-12-17).

- **In lower case.** A CV typed in capitals was read as German for a Hungarian, which marked every Hungarian
  posting as needing a language they do not speak.
- **The four languages the reader has no profile of**, told by rule (`told`): Belarusian by its letter ў,
  which Russian, Ukrainian and Bulgarian do not write (84 of 93 texts, none of 6,272 in those three);
  Icelandic, Irish and Maltese by their own letters and by the words ESCO's skill names use in that language
  and in no other of 26 (`tongues.json`, made by `python -m libs.fit tongues`): 144 to 149 of 150 texts each,
  none of 7,089 other texts taken for one. The reader itself read all of them as something else.

Kept to the score: what the corpus stores as a posting's language, and what a CV is written in for a posting,
are still the reader's alone (`langfilter.READ_AS` says what it takes these four for).
"""
from __future__ import annotations

import json
import pathlib
import re
from functools import cache

from libs.corpus.langfilter import detect_language

_SPELT = re.compile(r"[^\W\d_]+")
# A text is in one of the three when at least this many of its words are that language's, and this share.
FEW, SHARE = 3, 0.08
# The letters only one of them writes, of the languages a European posting comes in.
_LETTERS = {"is": "þð", "mt": "ħġċ", "ga": ""}
# Belarusian's own letter, at least this often.
_BELARUSIAN, _TWICE = re.compile("[ўЎ]"), 2


@cache
def _marks() -> dict[str, frozenset[str]]:
    kept = json.loads((pathlib.Path(__file__).parent / "tongues.json").read_text(encoding="utf-8"))
    return {language: frozenset(words) for language, words in kept.items()}


def told(text: str | None) -> str | None:
    """Belarusian, Icelandic, Irish or Maltese, where the text is in one of them; None for any other."""
    text = text or ""
    if len(_BELARUSIAN.findall(text)) >= _TWICE:
        return "be"
    words = _SPELT.findall(text.lower())
    if not words:
        return None
    hits = {language: sum(word in marks or any(letter in word for letter in _LETTERS[language])
                          for word in words) for language, marks in _marks().items()}
    best = max(hits, key=hits.get)
    return best if hits[best] >= FEW and hits[best] >= SHARE * len(words) else None


def of(text: str | None) -> str | None:
    """The language a text is in, or None where it cannot be told."""
    return told(text) or detect_language((text or "").lower())
