"""How well a job fits a person, 1 to 10, from their documents alone. Rules and a fitted calibration; no AI
call (owner, 2026-11-15 and 2026-11-16; CLAUDE.md §0). Not the learned model under the tag
`model-on-postgres` (CLAUDE.md §3): nothing here learns per person.

**What it compares.** A job's title, read for the job it names, against the words of a person's own roles,
the phrases of their CVs that name a job (`roles`); and the job's text, less what it says about the company
and the package, against everything they wrote, as two vectors of words weighted by how rare each is in the
corpus, in its own language. A title that matches while the text does not counts less. A job a level or two
above them, or one that needs a language they do not speak, counts less. Those four signals, weighted and
mapped to 1 to 10 by `model.json`, which `scripts/cvlab/fit/model.py` fits to readings of real postings
against made-up people of every trade. A job they cannot take, one requiring a credential they hold no part
of or open only to its own staff or to students, shows at most `CEILING` (`requirements`). On 12 people
nothing was fitted to, it orders a list better than the Jobs page's own order for 10 of 12 (CHANGELOG
2026-11-16, evening); on 24, the number is 0.12 nearer the readers' than without the last two (2026-11-16,
night).

**Across languages** (`VERSION` 5; CHANGELOG 2026-12-16 and 2026-12-17). People complained that a job in
another country scored low, and it did: the score read every word by English rules and knew eight languages.
Now a word is its first five letters (`text.words`); what a person typed in My search is read with their
documents (`Search`): its words are titles of their own and its languages are spoken; the jobs their
documents name are read into their profile under the names those jobs have in the languages they search in
and do not write in (`occupations`); a CV's role lines are found in thirty languages, not eight; every
language has a table of its everyday words (`common.json`); and the four languages the site's reader takes
for another are told by rule (`tongue`). Nothing about it reads a person and a posting together: a posting is
still read once, whoever reads the list. On 27 people nothing was fitted to, writing in sixteen languages,
the order went from 0.42 to 0.67 of the readers', their good fits shown as one from 94 of 194 to 134 and
their poor fits shown as good ones from 50 of 211 to 16 (`scripts/cvlab/fit/model.py held`).

**Where it runs.** A job's features are worked out once, with its text (`job`), and kept beside the posting
(`CorpusFit`), brought to it only where a score is worked out (`JOINED`); a person's profile once after
their documents change (`profile`); the score is the database comparing the two (`expression`), so the site
runs what the bench measures. A page's cards are scored with the page (`scored`). A filter over a whole list
reads the scores kept for their profile (`fit_scores`, `kept`), and works out the rest there and then
(`at_least`), so a kept score only ever makes it quicker; `fill` keeps them after a page that needed them.

**The title model (2026-12-17, night).** A fifth signal where it is there: how like the posting's title the
job titles they gave are, the role lines of their CVs and the words of their search, by a model made for job
titles that reads many languages and that the describer alone runs (`libs.titlemodel`). It reads titles,
never a person and a posting together, and nothing of it is worked out when a page is asked for: a posting
keeps the place of the reference title its own is most like, a person one byte for each reference title
(`liken`), and a score looks one byte up (`signals`). A posting or a person the model has not reached is
scored by the four signals, each with the weights fitted for it (`model`).
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import pathlib
import re
import uuid as _uuid
import zlib
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from functools import cache
from threading import Lock
from time import monotonic
from typing import NamedTuple

from pymongo import UpdateOne
from pymongo.database import Database

from libs.contracts.config import migrate_config
from libs.corpus.texts import texts
from libs.db import now
from libs.db.models import CorpusFit, CorpusJob, FitLike, FitScore, User
from libs.documents.read import fold, read
from libs.fit import occupations, requirements, tongue
from libs.fit.roles import CV_KINDS
from libs.fit.text import (
    IDENTITY,
    MIDDLE,
    NEGATION,
    NOISE,
    core_title,
    languages_required,
    languages_spoken,
    title_level,
    words,
    working_text,
)

logger = logging.getLogger(__name__)

# What a job's features and a person's profile are made by: a change to how either is read moves it, and every
# posting is read again (`catch_up`) and every profile on its next use (`profile`). 2: roles read from role
# phrases, and what a posting requires (2026-11-16, night). 3: a pharmacist's registration apart from a
# technician's, and the credentials the third held-out set found missing (2026-11-17). 4: kept beside the
# posting (`CorpusFit`) rather than in it, read the same (2026-11-28). 5: a word as its first five letters, a
# table of everyday words for every language, My search and the names of jobs in a profile (2026-12-17).
VERSION = 5
# What a person's profile is made by, apart from what reads a posting (`VERSION`): moved, every profile is
# made again on its next use (`profile`), and no posting is read again. 2: the job titles they give, for the
# title model, and ESCO's words for their own occupations in the languages they speak and do not write
# (2026-12-18).
PROFILE_VERSION = 2
# Postings written per round trip by `catch_up`.
_BATCH = 500
# The positions a word can take in the arrays a request sends: 8,192 measured the same as exact words (0.673
# against 0.677 on the evaluation set) and 2,048 lost 0.04 (2026-11-16).
POSITIONS = 8192
# How many of a job's words it keeps: a hundred measured the same as all of them, forty lost 0.03.
WORDS = 100
# Rarity counts up to here: a word in fewer than about 3% of postings weighs what any rarer word does.
# Measured no worse than 6, and it means only common words need a count (`common.json`).
CAP = 3.5
# A title word they have but not in a role of theirs counts this much of one they have held; a word they said
# they have not got (About you: "I have never used Spark") counts against them, this much.
ELSEWHERE, NEGATED = 0.4, 0.5
# How much ESCO's words for their own occupations, in the languages they speak and do not write, weigh in
# their word profile against their own words (`person`): 0.5 measured better than 1.0, which let poor fits
# in, on the 75 people and on the 27 held out (2026-12-18).
BRIDGE = 0.5
# A title that matches counts fully only when their texts are at least this alike.
GATE = 0.02
# The most a job scores that they cannot take: one requiring a credential they hold no part of, one open only
# to its own staff, or only to students when they are not one (`requirements`). The rubric's own rule for a
# blocker; measured flat from 3.5 to 4.5 (2026-11-16, night).
CEILING = 4.0
# A language with fewer postings than this, in the corpus `common.json` was counted on, has no table of its
# own from it (`python -m libs.fit common`). 150 is what was measured, on the laptop's copy of the corpus
# (80,000 postings); it was 500 when eight languages had a table.
_OWN_COUNT = 150
_HERE = pathlib.Path(__file__).parent


@cache
def references() -> str:
    """Which reference titles the title model's numbers are of (`references.json`): a posting's number and a
    person's table are places in that list, and mean nothing in another. So each is kept with this, and one
    kept with another is not read (`JOINED`, `_likened`) and is made again (`liken`)."""
    return hashlib.sha256((_HERE / "references.json").read_bytes()).hexdigest()[:12]


@cache
def _common() -> tuple[dict[str, int], dict[str, dict[str, int]]]:
    data = json.loads((_HERE / "common.json").read_text(encoding="utf-8"))
    return data["n"], data["df"]


def rarity(word: str, language: str | None) -> float:
    """How rare a word is among postings in their language, capped at `CAP`: `common.json` holds only the
    words under the cap, so a word not in it is a rare one."""
    counts, tables = _common()
    table = language if language in tables else "*"
    found = tables[table].get(word)
    return CAP if found is None else min(CAP, math.log((counts[table] + 1) / (found + 1)))


def position(word: str) -> int:
    return zlib.crc32(word.encode()) % POSITIONS


# ── a job ──────────────────────────────────────────────────────────────────────────────────────

def _head(title: str) -> list[str]:
    """The words of a title that name the job."""
    return [word for word in dict.fromkeys(words(core_title(title))) if word not in NOISE]


def job(title: str, description: str | None, language: str | None) -> dict:
    """What the score reads of a posting, stored beside it with its text (`store`). Positions and weights in
    arrays of their own, so the database reads one weight by index rather than one word by name. `language`
    is what the corpus read it as, unless it is in one of the four languages that reader takes for another
    (`tongue.told`)."""
    language = tongue.told(description) or language
    head = _head(title)
    counts = Counter(words(working_text(description)))
    for word in words(title):
        counts[word] += 3
    vector = {word: (1 + math.log(count)) * rarity(word, language) for word, count in counts.items()
              if word not in NOISE}
    norm = math.sqrt(sum(value * value for value in vector.values())) or 1.0
    top = sorted(vector.items(), key=lambda item: (-item[1], item[0]))[:WORDS]
    total = sum(rarity(word, language) for word in head) or 1.0
    needs = set(languages_required(description))
    return {"th": [position(word) for word in head],
            "tw": [round(rarity(word, language) / total, 4) for word in head],
            "vh": [position(word) for word, _ in top], "vw": [round(value / norm, 4) for _, value in top],
            "level": title_level(title), "needs": sorted(needs | ({language} if language else set())),
            **requirements.posting(title, description)}


def catch_up(db: Database, *, deadline: float) -> int:
    """Features for the postings whose text was stored without them, or by an older `VERSION`, newest first,
    until `deadline` (`time.monotonic`): a column nothing writes is the feature missing (CLAUDE.md §6). Run
    after each harvest pass, beside `libs.corpus.terms.catch_up`."""
    corpus, given, asked = db[CorpusJob.COLLECTION], 0, Counter()
    # Each batch from where the last one stopped, and not from the newest again: the database walks the
    # postings newest first, and from the top it stepped over every one already read again before it found
    # the next. Measured on the dev copy, 70% read again: 43,130 postings for a batch of 500 (2026-12-18).
    after: dict = {}
    while monotonic() < deadline:
        rows = list(corpus.find({"described_at": {"$ne": None}, "fit_version": {"$ne": VERSION}, **after},
                                {"title": 1, "language": 1, "first_seen_at": 1},
                                sort=[("first_seen_at", -1)]).limit(_BATCH))
        if not rows:
            break
        # At or before it: those of its moment already read are no longer asked for, and the rest still are.
        after = {"first_seen_at": {"$lte": rows[-1].get("first_seen_at")}}
        text = texts(db, (row["_id"] for row in rows))
        made = {row["_id"]: job(row["title"], text.get(row["_id"]), row.get("language")) for row in rows}
        # The features first, then the version that says they are there. One written inside the posting by a
        # `VERSION` 3 still running during a deploy leaves with it.
        # Its title's number stays (`liken`): the title is the same, and making 2 million again is a day.
        db[CorpusFit.COLLECTION].bulk_write([UpdateOne({"_id": key}, {"$set": {"fit": features}}, upsert=True)
                                             for key, features in made.items()], ordered=False)
        corpus.bulk_write([UpdateOne({"_id": key}, {"$set": {"fit_version": VERSION}, "$unset": {"fit": ""}})
                           for key in made], ordered=False)
        given += len(rows)
        asked.update(name for features in made.values() for group in features["req"] for name in group)
    if given:
        # Which credentials the postings require, so one the list never finds shows by its absence: a
        # credential it does not know never caps a score (CLAUDE.md §5).
        logger.info("fit: %d posting(s) given their features; credentials required %s", given,
                    dict(asked.most_common()))
    return given


# Stages that bring a posting's features into an aggregation over postings, as `fit`, where a score is worked
# out (`scored`, `fill`, a filter by score in `libs.matching.page`): one lookup by id a posting, on those it
# reaches. A posting with none has no `fit`, and no score (`expression`); nor has one whose features an older
# `VERSION` wrote, until `catch_up` reads it again: `VERSION` 5 cuts every word another way, and a card
# scored from the old ones against a new profile would show a low number for a good fit. With them comes the
# number the title model gave its title, as `fit.tn`, where it is one of these reference titles' (`liken`).
JOINED: list[dict] = [
    {"$lookup": {"from": CorpusFit.COLLECTION, "localField": "_id", "foreignField": "_id", "as": "_fit"}},
    {"$set": {"fit": {"$let": {"vars": {"kept": {"$first": "$_fit"}}, "in": {"$cond": [
        {"$and": [{"$eq": ["$fit_version", VERSION]}, {"$eq": [{"$type": "$$kept.fit"}, "object"]}]},
        {"$mergeObjects": ["$$kept.fit", {"tn": {"$cond": [{"$eq": ["$$kept.tv", references()]},
                                                           "$$kept.tn", None]}}]},
        "$$REMOVE"]}}}}},
    {"$unset": "_fit"},
]


def features(db: Database, ids: Iterable[int]) -> dict[int, dict]:
    """The features of each of these postings that has them, by id."""
    if not (ids := list(dict.fromkeys(ids))):
        return {}
    return {row["_id"]: row["fit"] for row in db[CorpusFit.COLLECTION].find({"_id": {"$in": ids}})}


def store(db: Database, job_id: int, features: dict) -> None:
    """A posting's features, replacing what it had. Its number from the title model stays (`liken`): it is
    its title's, and nothing changes a stored posting's title."""
    db[CorpusFit.COLLECTION].update_one({"_id": job_id}, {"$set": {"fit": features}}, upsert=True)


def forget(db: Database, ids: Iterable[int]) -> None:
    """The features of postings that are gone (`libs.corpus.archive`)."""
    if ids := list(ids):
        db[CorpusFit.COLLECTION].delete_many({"_id": {"$in": ids}})


# ── a person ───────────────────────────────────────────────────────────────────────────────────

class Search(NamedTuple):
    """What a person typed in My search that the score reads beside their documents: the words they look for,
    which are titles of their own, and the languages they ticked, which they speak."""

    words: tuple[str, ...] = ()
    languages: tuple[str, ...] = ()

    @classmethod
    def of(cls, config: Mapping | None) -> Search:
        """From a stored `user_config.config`."""
        config = migrate_config(dict(config)) if config else {}
        return cls(tuple(word.strip() for section in config.get("sections") or []
                         for word in section.get("keywords") or [] if word and word.strip()),
                   tuple(str(code).lower() for code in config.get("languages") or []))


def _theirs(documents: Mapping[str, Sequence[str]], mine: Mapping[int, float], written: set[str],
            search: Search) -> dict[str, list[tuple[str, float]]]:
    """The job titles read into a profile beside their documents, by language, each with its weight: the
    names of the jobs their documents name, in the languages they search in and do not write in
    (`occupations.elsewhere`); and the words of their search, whole, in the first language they ticked (their
    documents' own with none ticked). Their own words last: a word is weighed as a word of the first language
    it is read in, a name's language is known and a typed word's is a guess."""
    found = occupations.elsewhere(mine, written, search.languages)
    if typed := [(word, 1.0) for word in search.words if _head(word)]:
        first = search.languages[0] if search.languages else next(
            (tongue.of(text) for kind in documents for text in documents[kind] or () if text), None) or "en"
        found[first] = [*found.get(first, ()), *typed]
    return found


def person(documents: Mapping[str, Sequence[str]], name: str | None = None,
           search: Search | None = None) -> dict | None:
    """What the score reads of a person, from every document they have switched on, by kind, and from their
    search. None with no text.

    `title`: the weight each of their words carries when a job's title has it, 1 for the words of their own
    roles and of their search, an occupation's weight for the names it has in another language. `vector`:
    their words weighted by count and rarity, as a unit vector. `level`: 0 (a trainee) to 4 (a head), from
    their years and the titles they held. `spoken`: the languages their documents are in or name, and those
    they ticked. `titles`: the job titles they gave, whole, for the title model (`liken`): the role lines
    of their CVs, then the words of their search.

    Their words are only theirs, so an advert in another language shares few of them however well it fits:
    the texts' likeness of a good fit read half as much across languages (2026-12-18). So ESCO's words for
    the occupations their documents name, in each language they speak and do not write, join their word
    profile at `BRIDGE` (`occupations.described`); never their titles."""
    texts = [text for kind in documents for text in (documents[kind] or ()) if text]
    if not texts:
        return None
    search = search or Search()
    facts = read(documents)
    identity = set(words(name)) | set(words(facts.name))
    read_ = _Read(identity, fold(facts.name) if facts.name else None)
    for kind, kept in documents.items():
        for text in kept or ():
            read_.document(kind, text, tongue.of(text) or "en")
    spoken = set(facts.languages) | languages_spoken(texts) | read_.spoken | set(search.languages)
    # Read after their documents, as words of theirs: each name a line of a text in its language.
    mine, own = occupations.held(documents, name or facts.name), occupations.written(documents)
    theirs = _theirs(documents, mine, own, search)
    for language, found in theirs.items():
        read_.document("search", "\n".join(label for label, _ in found), language)
    counts = read_.counts
    for held in facts.jobs:
        for word in set(words(held.title)) - NOISE - identity:
            counts[word] += 2
    for skill in facts.skills:
        for word in set(words(skill)) - identity:
            counts[word] += 1
    # Their roles: the phrases of their CVs that name a job (`occupations.role_lines`), not a CV's first
    # lines, which gave "Leeds" and an address as roles (2026-11-16, night).
    lines = [phrase for kind in CV_KINDS for text in documents.get(kind) or ()
             for phrase in occupations.role_lines(text, facts.name or name)]
    roles = {word for phrase in lines for word in words(phrase) if word not in NOISE and word not in identity}
    title = {word: 1.0 if word in roles else round(ELSEWHERE * min(1.0, count / 2), 4)
             for word, count in counts.items()}
    title.update(dict.fromkeys(roles - set(title), 1.0))
    title.update(dict.fromkeys(read_.negated - set(counts) - roles, -ELSEWHERE * NEGATED))
    for label, weight in (each for found in theirs.values() for each in found):
        title.update({word: max(title.get(word, 0.0), weight) for word in words(label) if word not in NOISE})
    vector = {word: (1 + math.log(count)) * rarity(word, read_.language_of.get(word))
              for word, count in counts.items() if word not in NOISE}
    norm = math.sqrt(sum(value * value for value in vector.values())) or 1.0
    vector = {word: value / norm for word, value in vector.items()}
    if bridge := _bridge(occupations.described(mine, sorted((spoken | set(theirs)) - own))):
        vector = {word: vector.get(word, 0.0) + BRIDGE * bridge.get(word, 0.0) for word in vector | bridge}
        norm = math.sqrt(sum(value * value for value in vector.values())) or 1.0
        vector = {word: value / norm for word, value in vector.items()}
    # The CV reader's years, the one answer to how long they have worked: a reader of nine languages beside it
    # measured +0.011, inside the noise, and was a second answer to one question (2026-11-16).
    years = facts.years
    level = MIDDLE if years is None else 1 if years < 2 else 2 if years < 5 else 3
    held_levels = [level_ for each in facts.jobs[:2] if (level_ := title_level(each.title)) is not None]
    if held_levels and max(held_levels) >= 3:
        level = max(level, *held_levels)
    return {"title": title, "vector": {word: round(value, 5) for word, value in vector.items()},
            "level": level, "spoken": sorted(spoken | set(theirs)), **requirements.person(documents),
            "titles": list(dict.fromkeys([*lines, *search.words]))}


def _bridge(found: Mapping[str, Counter]) -> dict[str, float]:
    """ESCO's words for their occupations (`occupations.described`) as a unit vector, weighed as their own
    words are, by count and by rarity in the language each is in."""
    values: Counter = Counter()
    for language, tally in found.items():
        for word, count in tally.items():
            values[word] += (1 + math.log(1 + count)) * rarity(word, language)
    norm = math.sqrt(sum(value * value for value in values.values())) or 1.0
    return {word: value / norm for word, value in values.items()}


class _Read:
    """One person's documents read a line at a time: how often each word comes, in which language, and which
    words they said they lack. A CV's first four lines count twice."""

    def __init__(self, identity: set[str], name: str | None):
        self.identity, self.name = identity, name
        self.counts: Counter = Counter()
        self.language_of: dict[str, str] = {}
        self.negated: set[str] = set()
        self.spoken: set[str] = set()

    def document(self, kind: str, text: str, language: str) -> None:
        self.spoken.add(language)
        lines = [line for line in text.splitlines() if line.strip()]
        for at, line in enumerate(lines):
            if not (IDENTITY.search(fold(line)) or (self.name and self.name in fold(line))):
                self._line(line, language, kind in CV_KINDS, head=kind in CV_KINDS and at < 4)

    def _line(self, line: str, language: str, cv: bool, *, head: bool) -> None:
        for sentence in re.split(r"(?<=[.!?;])\s+", line):
            found = [word for word in words(sentence) if word not in self.identity]
            if not cv and NEGATION.search(fold(sentence)):
                self.negated.update(found)
                continue
            for word in found:
                self.counts[word] += 2 if head else 1
                self.language_of.setdefault(word, language)


def profile(db: Database, user: User) -> dict | None:
    """Their profile as stored, made again first when their documents changed since (`documents_changed_at`,
    which every upload, switch, deletion and About you stamps), when the words or languages of their search
    are not the ones it was made with, or when `VERSION` or `PROFILE_VERSION` moved; a new name or link
    changes no score and makes none again (owner, 2026-11-16). The one writer of `users.fit_profile`, so it
    cannot be stale. None with no documents. With it comes what the title model made of their titles, `like`,
    once it has (`_likened`)."""
    from libs.tenant.repository import TenantRepository  # noqa: PLC0415 - tenant reads matching's filters

    search = Search.of(TenantRepository(db).get_config(user.id))
    asked = [list(search.words), list(search.languages)]
    stored = user.fit_profile or {}
    changed = user.documents_changed_at or datetime.min.replace(tzinfo=UTC)
    current = (stored.get("version") == VERSION and stored.get("profile_version") == PROFILE_VERSION
               and stored.get("search") == asked and user.fit_profile_at is not None)
    if current and user.fit_profile_at >= changed:
        return _likened(db, user.id, stored.get("profile"))
    from libs.suggestions import documents_of  # noqa: PLC0415 - suggestions imports matching, which imports this
    made = person(documents_of(db, user.id), user.full_name, search)
    at = now()
    kept = {"version": VERSION, "profile_version": PROFILE_VERSION, "search": asked, "profile": made}
    db[User.COLLECTION].update_one({"_id": user.id}, {"$set": {"fit_profile": kept, "fit_profile_at": at}})
    user.fit_profile, user.fit_profile_at = kept, at
    logger.info("fit: profile of %s made from their documents (%s)", user.id,
                "no text" if made is None else f"{len(made['vector'])} words")
    if made is None:
        db[FitLike.COLLECTION].delete_one({"user_id": user.id})  # their titles go with their documents
    return _likened(db, user.id, made)


def _likened(db: Database, user_id: _uuid.UUID, made: dict | None) -> dict | None:
    """Their profile with how like each reference title their titles are, `like`, where the describer has
    worked it out (`liken`), and asked of it here where it has not been for these titles and these reference
    titles. Until it is there their scores are the four signals': a page never waits for the model."""
    if made is None:
        return None
    asked = hashlib.sha256(json.dumps([made["titles"], references()]).encode()).hexdigest()[:16]
    kept = db[FitLike.COLLECTION].find_one({"user_id": user_id}, {"key": 1, "table": 1})
    if kept is None or kept.get("key") != asked:
        waiting = FitLike(user_id=user_id, key=asked, titles=made["titles"])
        db[FitLike.COLLECTION].replace_one({"user_id": user_id}, waiting.to_doc(), upsert=True)
        return made
    return made if kept.get("table") is None else {**made, "like": list(kept["table"])}


def liken(db: Database, titles, *, deadline: float) -> int:
    """What the title model gives a score, made for whoever waits for theirs: for each person asked about
    (`_likened`), how like each reference title their titles are; then, newest first until `deadline`
    (`time.monotonic`), for each posting without one, the place of the reference title its own is most like.
    `titles` is the model (`libs.titlemodel.Model`), which the describer alone holds, so it alone runs this.
    A number made with other reference titles is let go first, and made again. How many it made."""
    mine = references()
    likes, kept, corpus = db[FitLike.COLLECTION], db[CorpusFit.COLLECTION], db[CorpusJob.COLLECTION]
    kept.update_many({"tv": {"$nin": [None, mine]}}, {"$unset": {"tn": "", "tv": ""}})
    # Their titles are kept until they are read, and no longer: the table is all a score needs, and the key
    # says which titles it is of (owner, 2026-12-10: no personal data stored where it can be avoided).
    people = sum(likes.update_one({"_id": asked["_id"], "key": asked["key"]}, {
        "$set": {"table": titles.table(asked["titles"]), "made_at": now()},
        "$unset": {"titles": ""}}).modified_count for asked in list(likes.find({"made_at": None})))
    numbered = 0
    while monotonic() < deadline:
        ids = [row["_id"] for row in kept.find({"tv": None}, {"_id": 1}, sort=[("_id", -1)], limit=_BATCH)]
        if not ids:
            break
        named = {row["_id"]: row["title"] for row in corpus.find({"_id": {"$in": ids}}, {"title": 1})}
        distinct = list(dict.fromkeys(named.values()))
        place = dict(zip(distinct, titles.numbers(distinct), strict=True))
        # One whose posting is gone gets no number, and is not asked about again.
        kept.bulk_write([UpdateOne({"_id": job}, {"$set": {"tn": place.get(named.get(job)), "tv": mine}})
                         for job in ids], ordered=False)
        numbered += len(ids)
    if people or numbered:
        logger.info("fit: the title model read the titles of %d person(s), %d posting(s)", people, numbered)
    return people + numbered


# ── their list's scores, kept to filter by ─────────────────────────────────────────────────────

def key(made: dict) -> str:
    """What a kept score was worked out with: their profile, the model and `VERSION`. A score kept with
    another key is not theirs any more and is read as missing, so nothing has to find and delete it."""
    return hashlib.sha256(json.dumps([VERSION, model(), made], sort_keys=True).encode()).hexdigest()[:16]


def kept(db: Database, user_id: _uuid.UUID, made: dict) -> dict[int, float]:
    """The scores kept for this person's profile as it is now, by job: 29 ms for 5,139, most of it reading
    them into Python; an index holding all four fields measured the same (2026-11-16)."""
    return {row["job_id"]: row["fit"] for row in db[FitScore.COLLECTION].find(
        {"user_id": user_id, "key": key(made)}, {"_id": 0, "job_id": 1, "fit": 1})}


def any_kept(db: Database, user_id: _uuid.UUID, made: dict) -> bool:
    """Whether anything is kept for this person's profile as it is now: no, once their documents change."""
    return db[FitScore.COLLECTION].count_documents({"user_id": user_id, "key": key(made)}, limit=1) > 0


def scored(made: dict) -> list[dict]:
    """Stages that give the postings of a page their score for this person, `fit_score`, worked out there and
    then: 25 jobs, about 11 ms, whatever the list holds (2026-11-16). Their features are brought to them
    (`JOINED`) and leave with them."""
    return [*JOINED, {"$addFields": {"fit_score": expression(made)}}, {"$unset": "fit"}]


def at_least(made: dict, kept_: dict[int, float], shown_: int) -> dict:
    """A condition on a posting: its score for this person shows as `shown_` or more. Read from `kept_`
    (`kept`) where it holds one, as a list of jobs the database looks up by their number; worked out there and
    then for the rest, from the features the list is given for it (`libs.matching.page`, with `unkept`). Kept
    or not, the answer is the same; keeping makes it quick over a whole list."""
    return {"$or": [{"_id": {"$in": kept_at_least(kept_, shown_)}},
                    {"_id": {"$nin": sorted(kept_)}, "$expr": {"$gte": [expression(made), shown_ - 0.5]}}]}


def kept_at_least(kept_: dict[int, float], shown_: int) -> list[int]:
    """The jobs whose kept score (`kept`) shows as `shown_` or more (`shown`): a list's jobs alone have one,
    which is what the map asks for (`services.api.map_routes`), where working a score out for every open job
    is not affordable."""
    return sorted(job for job, score in kept_.items() if score >= shown_ - 0.5)


def unkept(kept_: dict[int, float]) -> dict:
    """A condition on a posting: it has no score kept for this person (`kept`) and could have one."""
    return {"_id": {"$nin": sorted(kept_)}, "fit_version": VERSION}


# Whose scores this process is keeping now, so a page that asks while a run is under way adds no second one.
# Held in this process alone and let go however a run ends: nothing is left claimed by a run that failed or a
# process that stopped, and no clock decides when a run is over (owner, 2026-11-16: "no background stuck
# timeouts"). Two processes keeping one person's scores at once write the same rows.
_keeping: set[_uuid.UUID] = set()
_keeping_lock = Lock()


def fill(db: Database, user_id: _uuid.UUID) -> None:
    """A score kept for every job of their list that has none for their profile as it is: the whole list after
    their documents change, the new jobs after that, all in the database. Each kept while its job is on their
    list, and at most until it is archived. Run after a page that found nothing kept, or had to work a score
    out (`unkept`)."""
    from libs.matching import _read, marks  # noqa: PLC0415 - matching imports this module
    from libs.settings import corpus_retention_days, list_most  # noqa: PLC0415

    with _keeping_lock:
        if user_id in _keeping:
            return
        _keeping.add(user_id)
    clock = monotonic()
    try:
        user = User.from_doc(db[User.COLLECTION].find_one({"_id": user_id}))
        made = None if user is None else profile(db, user)
        skipped, applied = marks(db, user_id)
        read = None if made is None else _read(db, user, scan=list_most(db), skip=skipped | set(applied))
        if read is None:
            return
        stages, how = read
        # Their list's, and no other: newer jobs push older ones off it, and a page reads every score kept
        # into its question. Kept until archived, they grew with three weeks of a broad list: 50,055 for a
        # list of 5,000, a page filtered by score in 1.19 s against 0.84 s with the list's alone (2026-12-12).
        listed = [row["_id"] for row in db[CorpusJob.COLLECTION].aggregate(
            [*stages, {"$project": {"_id": 1}}], **how)]
        gone = db[FitScore.COLLECTION].delete_many(
            {"user_id": user_id, "job_id": {"$nin": listed}}).deleted_count
        have = kept(db, user_id, made)
        kept_for = corpus_retention_days(db) * 86_400_000  # in milliseconds, as dates are added
        db[CorpusJob.COLLECTION].aggregate([
            # A posting whose features are older than `VERSION` is kept once `catch_up` has read it again.
            {"$match": {"_id": {"$in": [job for job in listed if job not in have]}, "fit_version": VERSION}},
            *JOINED,
            # With the title model's table, a posting it has not numbered yet is scored without it, and with
            # it once it has: kept then, so a card and the filter never show two scores for one job.
            *([{"$match": {"fit.tn": {"$ne": None}}}] if made.get("like") else []),
            {"$project": {"_id": 0, "user_id": {"$literal": user_id}, "job_id": "$_id",
                          "fit": expression(made), "key": {"$literal": key(made)},
                          # Archived when it was found that long ago (`libs.corpus.archive._due`).
                          "expires_at": {"$add": ["$first_seen_at", kept_for]}}},
            {"$match": {"fit": {"$ne": None}}},
            {"$merge": {"into": FitScore.COLLECTION, "on": ["user_id", "job_id"], "whenNotMatched": "insert",
                        "whenMatched": [{"$set": {"fit": "$$new.fit", "key": "$$new.key",
                                                  "expires_at": "$$new.expires_at"}}]}}])
        logger.info("fit: the list of %s kept in %d ms (%d of %d had a score; %d off it let go)", user_id,
                    (monotonic() - clock) * 1000, len(have), len(listed), gone)
    except Exception:
        logger.exception("fit: keeping the scores of %s failed; its pages work them out meanwhile", user_id)
    finally:
        with _keeping_lock:
            _keeping.discard(user_id)


def shown(score: float) -> int:
    """A score as a page shows it, 1 to 10: rounded half up, which is what `at_least` filters by."""
    return max(1, min(10, math.floor(score + 0.5)))


# ── the score ──────────────────────────────────────────────────────────────────────────────────

@cache
def model() -> dict:
    """The weights of the four signals and the steps from their sum to 1-10, and under `titled` those of
    the five, for a pair the title model has read (`TITLED`): each fitted by `scripts/cvlab/fit/model.py`."""
    return json.loads((_HERE / "model.json").read_text(encoding="utf-8"))


def _arrays(made: dict) -> tuple[list[float], list[float]]:
    """The person's two weights for each position. Two of their words in one position: the stronger title
    weight, and the sum of their vector weights, as the evaluation measured them."""
    title, vector = [0.0] * POSITIONS, [0.0] * POSITIONS
    for word, value in made["title"].items():
        at = position(word)
        title[at] = value if title[at] == 0 else max(title[at], value)
    for word, value in made["vector"].items():
        vector[position(word)] += value
    return title, vector


def _weighted(positions: str, weights: str, values: list[float]) -> dict:
    """Σ weight × the person's value at the job's position, over a job's array."""
    indexes = {"$range": [0, {"$size": {"$ifNull": [positions, []]}}]}
    return {"$sum": {"$map": {"input": indexes, "as": "i", "in": {
        "$multiply": [{"$arrayElemAt": [weights, "$$i"]},
                      {"$arrayElemAt": [{"$literal": values}, {"$arrayElemAt": [positions, "$$i"]}]}]}}}}


SIGNALS = ("title", "cos", "up", "blocked")
# With the title model's, for a person it has made a table for and a posting it has numbered.
TITLED = (*SIGNALS, "like")


def signals(made: dict) -> dict:
    """The four signals, as expressions over a posting's `fit`, for `$let`: how much of the job's title is
    their role (counting less while the texts are unalike), how alike the texts are, how many levels above
    them the job is, and whether it needs a language they do not speak. And `like`, where the title model has
    read their titles: how like the posting's title they are, 0 to 1, their byte at the posting's number
    (`liken`); None for a posting it has not numbered. `expression` weighs them;
    `scripts/cvlab/fit/model.py` fits the weights from these same expressions, so what is measured is what
    the site runs."""
    title, vector = _arrays(made)
    like = {"$divide": [{"$arrayElemAt": [{"$literal": made.get("like")}, "$fit.tn"]}, 255]}
    return {"cos": _weighted("$fit.vh", "$fit.vw", vector),
            "title": _weighted("$fit.th", "$fit.tw", title),
            "up": {"$max": [0, {"$subtract": [{"$ifNull": ["$fit.level", made["level"]]}, made["level"]]}]},
            "blocked": {"$cond": [{"$setIsSubset": [{"$ifNull": ["$fit.needs", []]}, made["spoken"]]}, 0, 1]},
            **({"like": like} if made.get("like") else {})}


def gated(title: str, cos: str) -> dict:
    """A title that matches counts fully only when the texts are alike too: "Data Warehouse Engineer" is not a
    warehouse job however much of its title a warehouse operative has."""
    return {"$multiply": [title, {"$min": [1, {"$divide": [cos, GATE]}]}]}


def expression(made: dict, fitted: dict | None = None) -> dict:
    """How well each posting fits this person, 1 to 10 with a fraction that orders the ones that round alike,
    worked out by the database from the posting's `fit` (`job`); None for a posting not read yet. Pages show
    it rounded. A job they cannot take shows at most `CEILING`. By the five signals where the title model has
    read both their titles and the posting's, by the four where it has not. `fitted` is a model other than
    `model.json`, for the evaluation that judges one before it is written."""
    fitted = fitted or model()
    score = _stepped(fitted, SIGNALS)
    if made.get("like") and "titled" in fitted:
        score = {"$cond": [{"$eq": ["$$like", None]}, score, _stepped(fitted["titled"], TITLED)]}
    return {"$cond": [{"$eq": [{"$ifNull": ["$fit", None]}, None]}, None,
                      {"$let": {"vars": {**signals(made), "barred": barred(made)}, "in": score}}]}


def _stepped(fitted: dict, names: tuple[str, ...]) -> dict:
    """These signals weighed, their sum stepped to 1-10 and held to `CEILING` for a job they cannot take:
    over the variables `expression` sets."""
    weights, steps = fitted["weights"], fitted["steps"]
    raw = {"$add": [weights["const"], {"$multiply": [weights["title"], gated("$$title", "$$cos")]},
                    *({"$multiply": [weights[name], f"$${name}"]} for name in names[1:])]}
    calibrated = {"$switch": {"branches": [{"case": {"$lt": ["$$raw", upper]}, "then": value}
                                           for upper, value in steps[:-1]], "default": steps[-1][1]}}
    shown = {"$cond": ["$$barred", {"$min": [calibrated, CEILING]}, calibrated]}
    return {"$let": {"vars": {"raw": raw}, "in": {"$add": [shown, {"$multiply": [1e-3, "$$raw"]}]}}}


def barred(made: dict) -> dict:
    """Whether a posting is one they cannot take, as an expression over its `fit`: it requires a credential of
    which they hold none of the alternatives, half held counting as held; it is open only to its own staff; or
    only to students, and they are not one (`requirements`)."""
    lacking = {"$anyElementTrue": [{"$map": {"input": {"$ifNull": ["$fit.req", []]}, "as": "group", "in": {
        "$eq": [{"$size": {"$setIntersection": ["$$group", {"$literal": made["has"]}]}}, 0]}}}]}
    return {"$or": [lacking, {"$eq": ["$fit.staff", True]},
                    {"$and": [{"$eq": ["$fit.student", True]}, {"$literal": not made["student"]}]}]}


