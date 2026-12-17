"""A candidate signal for the fit score: which jobs are one kind of job, learned from the postings
themselves. Every posting is a text with a title over it, so the corpus is its own answer key: "Cafe Team
Member", "Cafe Assistant" and "Barista" are one kind of job because what is written under them is alike. No
model and no call: counted from postings once (`out/fit/kin/corpus.json`), read on the person's side of the
score; nothing kept about a posting changes.

**What a posting says** (`said`): its words weighted as the score weighs them (count and rarity, a unit
vector, its `WORDS` heaviest), less what every posting in its language says (`centre`): what is left is what
this one says that the others do not.

**What a title word says** (`Kin.says`): the average of that over the postings whose title carries the word,
their number plus `SHRINK` under it, so a word seen under four titles is not as sure as one seen under four
hundred. A company's same title counts `SAME` times at most: a chain's three hundred "Festive Colleague" are
one voice.

Three readings of a person come from it, each tried as a signal (`research/v5.py`):

- `akin`: the title words that are theirs by what their own documents say (the profile's vector: CV, letter
  and About you), as a share of the best of them; a job's title is theirs by its words' shares of its rarity
  (the score's own `tw`).
- `near`: the same, with what the postings under *their roles* say in place of their own words
  (`Kin.roles_say`: the postings whose title the score already calls theirs). A CV is one person's wording;
  three hundred postings for their job are the trade's.
- `like`: no title at all: how alike a posting's own text is to what the postings under their roles say.

Run `python -m scripts.cvlab.fit.research.kin learn` to read the local copy of the corpus (a local mongod; the
bench's own postings and their copies are left out), `... show <person>` for what it gives one of the panel.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from functools import cache

from libs import fit
from libs.fit.text import NOISE, core_title, words, working_text
from scripts.cvlab.fit.build import FIT, read_jsonl

CORPUS = FIT.parent / "out" / "fit" / "kin" / "corpus.json"
# A posting's heaviest words kept, and a title word's.
WORDS, KEPT = 60, 80
# A title word under fewer distinct postings than this says nothing; `SHRINK` postings of nothing are counted
# with every word's own.
FEWEST, SHRINK = 4, 4
# One company's postings under one title that count.
SAME = 2
# A title word is theirs from this share of their best one.
FLOOR = 0.35
# The postings under their roles: a title at least this much theirs, the `MOST` most theirs, and at least
# `FEWEST` of them.
THEIRS, MOST = 0.6, 100


def head(title: str) -> list[str]:
    """A title's words as the score reads them (`fit.job`'s `th`)."""
    return [word for word in dict.fromkeys(words(core_title(title))) if word not in NOISE]


def shares(title: str, language: str | None) -> dict[str, float]:
    """Each title word's share of the title's rarity (`fit.job`'s `tw`)."""
    names = head(title)
    total = sum(fit.rarity(name, language) for name in names) or 1.0
    return {name: fit.rarity(name, language) / total for name in names}


def said(description: str | None, language: str | None) -> dict[str, float]:
    """What a posting says under its title: its words by count and rarity, a unit vector, the heaviest."""
    counts = Counter(words(working_text(description)))
    vector = {word: (1 + math.log(count)) * fit.rarity(word, language) for word, count in counts.items()
              if word not in NOISE}
    norm = math.sqrt(sum(value * value for value in vector.values())) or 1.0
    top = sorted(vector.items(), key=lambda item: (-item[1], item[0]))[:WORDS]
    return {word: round(value / norm, 4) for word, value in top}


def read_corpus() -> list[dict]:
    """The local copy's postings that have a text, less the bench's own and any copy of one."""
    from libs.db import database  # noqa: PLC0415
    from libs.db.models import CorpusJob, CorpusText  # noqa: PLC0415

    db = database()
    bench = list(read_jsonl(FIT / "postings.jsonl"))
    mine = {row["id"] for row in bench} | {(row.get("company"), core_title(row["title"])) for row in bench}
    kept = {row["_id"]: row["description"] for row in db[CorpusText.COLLECTION].find({})}
    seen: Counter = Counter()
    out = []
    for row in db[CorpusJob.COLLECTION].find({}, {"title": 1, "language": 1, "company": 1, "description": 1}):
        text = kept.get(row["_id"]) or row.get("description")
        if not text or not row.get("title") or row["_id"] in mine:
            continue
        key = (row.get("company"), core_title(row["title"]))
        seen[key] += 1
        if key not in mine and seen[key] <= SAME and head(row["title"]):
            out.append({"title": row["title"], "language": row.get("language"),
                        "says": said(text, row.get("language"))})
    return out


def _unit(vector: dict[str, float], keep: int = KEPT) -> dict[str, float]:
    top = sorted(((word, value) for word, value in vector.items() if value > 0),
                 key=lambda item: (-item[1], item[0]))[:keep]
    norm = math.sqrt(sum(value * value for _, value in top)) or 1.0
    return {word: value / norm for word, value in top}


def _dot(one: dict[str, float], other: dict[str, float]) -> float:
    if len(other) < len(one):
        one, other = other, one
    return sum(value * other.get(word, 0.0) for word, value in one.items())


class Kin:
    def __init__(self, rows: list[dict]):
        self.rows = rows
        count: Counter = Counter(row["language"] for row in rows)
        common: dict[str | None, Counter] = defaultdict(Counter)
        for row in rows:
            common[row["language"]].update(row["says"])
        # What every posting in a language says, a posting's worth.
        self.common = {language: {word: value / count[language] for word, value in summed.items()}
                       for language, summed in common.items()}
        self.under: dict[str, list[int]] = defaultdict(list)
        for at, row in enumerate(rows):
            row["shares"] = shares(row["title"], row["language"])
            for name in row["shares"]:
                self.under[name].append(at)
        self.says: dict[str, dict[str, float]] = {}
        self.sure: dict[str, float] = {}
        for name, found in self.under.items():
            if len(found) >= FEWEST:
                self.says[name] = self.centre(found)
                self.sure[name] = len(found) / (len(found) + SHRINK)
        self.by_word: dict[str, dict[str, float]] = defaultdict(dict)
        for name, says in self.says.items():
            for word, value in says.items():
                self.by_word[word][name] = value * self.sure[name]

    def centre(self, found: list[int], weights: list[float] | None = None) -> dict[str, float]:
        """What these postings say that the postings of their languages do not, as a unit vector."""
        summed: dict[str, float] = defaultdict(float)
        written: dict[str | None, float] = defaultdict(float)
        for at, weight in zip(found, weights or [1.0] * len(found), strict=True):
            row = self.rows[at]
            written[row["language"]] += weight
            for word, value in row["says"].items():
                summed[word] += weight * value
        for word in summed:
            summed[word] -= sum(weight * self.common[language].get(word, 0.0)
                                for language, weight in written.items())
        return _unit(summed)

    def titles(self, vector: dict[str, float]) -> dict[str, float]:
        """The title words whose postings say what this vector says, each as a share of the best."""
        alike: dict[str, float] = defaultdict(float)
        for word, weight in vector.items():
            for name, value in self.by_word.get(word, {}).items():
                alike[name] += weight * value
        best = max(alike.values(), default=0.0)
        if best <= 0:
            return {}
        return {name: round(value / best, 4) for name, value in alike.items() if value >= FLOOR * best}

    def roles_say(self, profile: dict) -> dict[str, float]:
        """What the postings under their roles say: those whose title the score calls theirs (the profile's
        title weights), each counted by how alike its text is to their own words, so a "Team Lead" in a care
        home is not a barista's because one of their roles was a lead's. Empty with too few."""
        scored: dict[int, float] = defaultdict(float)
        for name, weight in profile["title"].items():
            if weight > 0:
                for at in self.under.get(name, ()):
                    scored[at] += weight * self.rows[at]["shares"][name]
        top = sorted(((_dot(self.rows[at]["says"], profile["vector"]), at)
                      for at, value in scored.items() if value >= THEIRS), reverse=True)[:MOST]
        top = [(value, at) for value, at in top if value >= fit.GATE]
        if len(top) < FEWEST:
            return {}
        return self.centre([at for _, at in top], [value for value, _ in top])


@cache
def kin() -> Kin:
    return Kin(json.loads(CORPUS.read_text(encoding="utf-8")))


def reading(profile: dict) -> dict:
    """A person's three readings: the title words theirs by their own words, by their roles' postings, and
    what those postings say."""
    table = kin()
    roles = table.roles_say(profile)
    return {"akin": table.titles(profile["vector"]), "near": table.titles(roles) if roles else {},
            "roles": roles}


def signals(read: dict, title: str, language: str | None, says: dict[str, float]) -> dict[str, float]:
    """A pair's signals: how much of the job's title is theirs each way, and how alike its text is to what
    the postings under their roles say."""
    parts = shares(title, language)
    return {"akin": sum(share * read["akin"].get(name, 0.0) for name, share in parts.items()),
            "near": sum(share * read["near"].get(name, 0.0) for name, share in parts.items()),
            "like": _dot(says, read["roles"])}


if __name__ == "__main__":
    if sys.argv[1] == "learn":
        made = read_corpus()
        CORPUS.parent.mkdir(parents=True, exist_ok=True)
        CORPUS.write_text(json.dumps(made, ensure_ascii=False), encoding="utf-8")
        print(f"{len(made)} postings kept, {CORPUS.stat().st_size / 1e6:.1f} MB; by language "
              f"{Counter(row['language'] for row in made).most_common(12)}")
    else:
        from scripts.cvlab.fit.research import v5

        mine = fit.person(v5.kinds_of(sys.argv[2]), v5.name_of(sys.argv[2]))
        got = reading(mine)
        print("roles:", sorted(word for word, weight in mine["title"].items() if weight >= 1.0))
        for which in ("akin", "near"):
            print(f"{which}:", sorted(got[which].items(), key=lambda item: -item[1])[:30])
        print("their roles' postings say:", sorted(got["roles"].items(), key=lambda item: -item[1])[:30])
