"""`python -m libs.fit <what>`: the tables the score reads. Each is written again only on purpose, with
`VERSION` moved: every score depends on them.

    common [descriptions.json]    common.json, counted over the corpus of MONGODB_DB
    occupations <table.json>      occupations.zip, the job names of `libs.fit.occupations`
    tongues <skill.json>          tongues.json, the words that tell Icelandic, Irish and Maltese
    described <table.json> <description.json> <skill.json>
                                  described.zip, ESCO's words for each job (`occupations.described`)

The three files they read are ESCO's (the European Commission's classification of occupations and skills,
v1.2, reused with its source named as its licence asks), fetched from its public service; the table of
occupations also has v1.2.1's Ukrainian names and Wikidata's Russian and Belarusian ones (CC0). The scripts
that fetched them are with the research's work files and not in the repository yet (CHANGELOG 2026-12-17,
the build).
"""
from __future__ import annotations

import json
import math
import sys
import zipfile
from collections import Counter, defaultdict
from itertools import batched
from pathlib import Path

from libs.corpus.texts import texts
from libs.db import database
from libs.db.models import CorpusJob
from libs.fit import _BATCH, _HERE, _OWN_COUNT, CAP
from libs.fit.occupations import cut, forms
from libs.fit.text import NOISE, words, working_text
from libs.fit.tongue import _SPELT

# A word tells one of the three languages when it is in at least this many of the language's skill names and
# in none of another language's.
OFTEN = 25
_TOLD = ("is", "ga", "mt")


def common(descriptions: str | None = None) -> None:
    """How many postings of each language have each word, the words under `CAP` only (a rarer word weighs
    `CAP`), read the way `job` reads a posting so that a word is counted as it is weighed. A language with
    fewer than `_OWN_COUNT` postings has no table of its own from the corpus; with ESCO's descriptions of its
    occupations (2,938 short texts a language) it is given one counted over those, so that the words every
    text of the language has ("og", "agus", "и") are not read as rare ones."""
    db = database()
    counts: Counter = Counter()
    found: dict[str, Counter] = defaultdict(Counter)
    rows = db[CorpusJob.COLLECTION].find({"described_at": {"$ne": None}}, {"title": 1, "language": 1})
    for batch in batched(rows, _BATCH):
        text = texts(db, [row["_id"] for row in batch])
        for row in batch:
            if not text.get(row["_id"]):
                continue
            seen = set(words(row["title"])) | set(words(working_text(text[row["_id"]])))
            for table in {row.get("language") or "*", "*"}:
                counts[table] += 1
                found[table].update(seen)
    kept = {table: n for table, n in counts.items() if table == "*" or n >= _OWN_COUNT}
    from_esco = []
    if descriptions:
        said: dict[str, list[str]] = defaultdict(list)
        for each in json.loads(Path(descriptions).read_text(encoding="utf-8")).values():
            for language, text in each.items():
                if text:
                    said[language.split("-")[0]].append(text)
        for language in sorted(set(said) - set(kept)):
            found[language] = Counter(word for text in said[language] for word in set(words(text)))
            kept[language] = len(said[language])
            from_esco.append(language)
    tables = {table: {word: df for word, df in sorted(found[table].items())
                      if math.log((kept[table] + 1) / (df + 1)) < CAP} for table in sorted(kept)}
    written = json.dumps({"n": dict(sorted(kept.items())), "df": tables}, ensure_ascii=False,
                         separators=(",", ":"))
    (_HERE / "common.json").write_text(written + "\n", encoding="utf-8")
    print(f"common.json: {sum(map(len, tables.values()))} words in {len(tables)} tables, from {counts['*']} "
          f"postings; from ESCO's descriptions: {' '.join(from_esco) or 'none'}")


def occupations(table: str) -> None:
    """The names of each occupation, a file a language: for each occupation, in the table's order, its
    preferred names, its other names and its hidden ones, each name one a label holds (`forms`) with its
    words as a text's are cut (`cut`), so that the site reads them and cuts nothing. Nothing else of the
    table is kept."""
    rows = json.loads(Path(table).read_text(encoding="utf-8"))
    by_language: dict[str, list[list[list[list]]]] = defaultdict(lambda: [[[], [], []] for _ in rows])
    for at, row in enumerate(rows):
        for place, source in enumerate(("pref", "alt", "hidden")):
            for language, value in (row.get(source) or {}).items():
                by_language[language.split("-")[0]][at][place] += [
                    [name, cut(name)] for label in ([value] if isinstance(value, str) else value)
                    for name in forms(label)]
    with zipfile.ZipFile(_HERE / "occupations.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as kept:
        for language in sorted(by_language):
            # A fixed date, so that the same names make the same file.
            kept.writestr(zipfile.ZipInfo(f"{language}.json", (1980, 1, 1, 0, 0, 0)),
                          json.dumps(by_language[language], ensure_ascii=False, separators=(",", ":")),
                          zipfile.ZIP_DEFLATED, 9)
    print(f"occupations.zip: {len(rows)} occupations in {len(by_language)} languages, "
          f"{(_HERE / 'occupations.zip').stat().st_size // 1024} KB")


def described(table: str, descriptions: str, skills: str) -> None:
    """ESCO's words for each occupation, a file a language, in the order of the table `occupations.zip` was
    made from: its description and the preferred names of its essential skills, cut as a text's words are
    (`words`), the everyday ones left out (`NOISE`), each as often as it comes, so that the site cuts
    nothing. A language written with its country ("en-us") is left to its own ("en")."""
    rows = json.loads(Path(table).read_text(encoding="utf-8"))
    about = json.loads(Path(descriptions).read_text(encoding="utf-8"))
    named = {row["uri"]: row["pref"] for row in json.loads(Path(skills).read_text(encoding="utf-8"))}
    by_language: dict[str, list[str]] = defaultdict(lambda: [""] * len(rows))
    for at, row in enumerate(rows):
        found: dict[str, list[str]] = defaultdict(list)
        for language, text in about.get(row["uri"], {}).items():
            found[language].append(text)
        for uri in row.get("essential") or ():
            for language, label in named.get(uri, {}).items():
                found[language].append(label)
        for language, said in found.items():
            if "-" not in language:
                by_language[language][at] = " ".join(word for text in said for word in words(text)
                                                     if word not in NOISE)
    kept_in = _HERE / "described.zip"
    # LZMA: 8.6 MB against deflate's 12.6 MB (2026-12-18).
    with zipfile.ZipFile(kept_in, "w", zipfile.ZIP_LZMA) as kept:
        for language in sorted(by_language):
            kept.writestr(zipfile.ZipInfo(f"{language}.json", (1980, 1, 1, 0, 0, 0)),
                          json.dumps(by_language[language], ensure_ascii=False, separators=(",", ":")),
                          zipfile.ZIP_LZMA)
    print(f"described.zip: {len(rows)} occupations in {len(by_language)} languages, "
          f"{kept_in.stat().st_size // 1024} KB")


def tongues(skills: str) -> None:
    """The words that tell Icelandic, Irish and Maltese (`libs.fit.tongue`): those in at least `OFTEN` of
    the language's skill names and in no other language's."""
    counts: dict[str, Counter] = defaultdict(Counter)
    for row in json.loads(Path(skills).read_text(encoding="utf-8")):
        for language, label in row["pref"].items():
            counts[language].update(set(_SPELT.findall(label.lower())))
    marks = {}
    for language in _TOLD:
        others = {word for other, seen in counts.items() if other != language for word in seen}
        marks[language] = sorted(word for word, n in counts[language].items()
                                 if n >= OFTEN and word not in others)
    (_HERE / "tongues.json").write_text(json.dumps(marks, ensure_ascii=False, indent=0) + "\n",
                                        encoding="utf-8")
    print("tongues.json:", {language: len(some) for language, some in marks.items()},
          f"against {len(counts) - 1} other languages")


if __name__ == "__main__":
    {"common": common, "occupations": occupations, "tongues": tongues,
     "described": described}[sys.argv[1]](*sys.argv[2:])
