"""Which jobs a person sees: their green words pick them, their red words veto them. Nothing learns.

The one definition behind the jobs page and the alerts (CLAUDE.md §1): both read `_read`, the alerts through
`matching_jobs` and the Jobs page through `page`. Red words, language, place, the way of working and the
freshness window are `libs.tenant.filters`; this module adds the green words, the minimum salary and the
order; all of it is asked of the database.
"""
from __future__ import annotations

import logging
import re
import uuid as _uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from pymongo.database import Database

from libs.contracts.config import migrate_config
from libs.corpus import pay
from libs.corpus.freshness import PlatformWindows, platform_windows
from libs.corpus.geo import continent_of, countries_in
from libs.corpus.texts import JOINED
from libs.corpus.words import norm
from libs.db import find
from libs.db.models import CorpusJob, User, UserConfig, UserJobState, Word
from libs.db.models.corpus import EARLY_INDEX, WORDS_INDEX
from libs.db.models.user import LIGHT
from libs.fit import JOINED as FEATURES
from libs.membership import FREE, MEMBER, PLANS, STARTER, Arrival, arrival, arrival_of, members, starters
from libs.tenant.filters import UserFilters, candidate_conditions, filters_for
from libs.tenant.repository import TenantRepository

logger = logging.getLogger(__name__)

# How many of a person's newest jobs one read takes in where the caller does not say (`_read`): an alert's, of
# the jobs read since its last pass. A Jobs list reads the operator's `list_most` (`libs.settings`).
SCAN = 2_000
# PCRE's `\w` is ASCII unless told otherwise; this makes a word boundary mean what Python's does.
_UNICODE = "(*UCP)"


@dataclass(frozen=True)
class Match:
    job: CorpusJob
    # The green words found, in the title or anywhere in the text: why the job is on the page.
    words: tuple[str, ...]
    # Those of them in the title, which says more than the text does.
    in_title: tuple[str, ...]
    # How well it fits them, 1 to 10 with a fraction (`libs.fit.scored`); None where it was not asked for.
    fit: float | None = None
    # When it reached their list, as their plan shows it (`libs.membership.Arrival.when`); None where the job
    # was not read from their list.
    reached: datetime | None = None

    @property
    def rank(self) -> tuple[int, int]:
        """The more of their words a job has, the better it probably is; a title that names one
        breaks a tie (owner, 2026-11-02). Nothing is weighted or learned."""
        return len(self.words), len(self.in_title)


def green_words(config: dict | None) -> list[str]:
    """Every green word across the config's sections, once each."""
    sections = (migrate_config(config) if config else {}).get("sections") or []
    return sorted({norm(word) for section in sections
                   for word in section.get("keywords") or [] if word.strip()})


def pattern(words: list[str]) -> re.Pattern | None:
    """One regex for every word: whole words only, a space and a hyphen treated alike."""
    parts = [r"[\s-]+".join(map(re.escape, word.split())) for word in words]
    return re.compile(rf"(?<!\w)(?:{'|'.join(parts)})(?!\w)", re.I) if parts else None


def found(regex: re.Pattern, text: str | None) -> set[str]:
    """The words of `regex` that `text` has, each as words are compared."""
    return {norm(hit) for hit in regex.findall(text or "")}


def text_has_any(words: list[str]) -> dict:
    """A query condition: the description has one of these words, judged in the database, over a posting's
    text where it is kept (`libs.corpus.texts`) or brought in (`texts.JOINED`)."""
    return {"$expr": {"$regexMatch": {"input": {"$ifNull": ["$description", ""]},
                                      "regex": _UNICODE + pattern(words).pattern, "options": "i"}}}


def has_any(words: list[str]) -> dict:
    """A query condition: the title or the description has one of these words, judged in the database."""
    return {"$or": [{"title": {"$regex": _UNICODE + pattern(words).pattern, "$options": "i"}},
                    text_has_any(words)]}


class Matches(list):
    """A person's matches, and whether the read stopped at its budget (`scan`) with more left unread: then
    they are the newest of their matches, not all of them, and a page says so."""

    cut = False


# How many ranges of the words index, a word in a country each (`open_terms_newest`), the database still reads
# newest first and merged, and stops at a list's end: MongoDB's `internalQueryMaxScansToExplode`. Past it, it
# reads every match and sorts them.
_IN_ORDER = 200
# A posting whose words have not been looked for yet (`libs.corpus.terms`): its text is read instead.
_UNSEARCHED = {"$eq": [{"$ifNull": ["$terms_at", None]}, None]}
# The orders a list comes in, as the database sorts it: the most of their words first, then those in the
# title, then the newest found (owner, 2026-11-02); the newest posted first, the same way after that; or the
# last to reach the list first.
ORDERS = {
    "best": {"nwords": -1, "ntitle": -1, "first_seen_at": -1, "_id": -1},
    "newest": {"when": -1, "nwords": -1, "ntitle": -1, "first_seen_at": -1, "_id": -1},
    "arrived": {"reached": -1, "_id": -1},
}
# What the read adds to a posting, taken off again before it is a `CorpusJob`.
_ADDED = ("words", "in_title", "nwords", "ntitle", "when", "reached", "_visible", "fit_score")


def indexed(db: Database, words: list[str]) -> list[str]:
    """Those of these words every posting that can be shown has been searched for (`libs.corpus.terms`)."""
    return sorted(db[Word.COLLECTION].distinct("_id", {"_id": {"$in": words}, "indexed_at": {"$ne": None}}))


def with_words(db: Database, words: list[str]) -> dict:
    """A query condition: a posting has one of a person's words, as `_read` finds one, where it was searched
    for (`indexed`): from the words stored on it. A word not searched for yet is looked for in titles alone
    until it is, as a posting's text is not on it: `_read` brings the text in for it, which a list of one
    person's jobs can afford and a count over every open job (the map's) cannot. No words, no posting."""
    stored = indexed(db, words)
    pending = [word for word in words if word not in stored]
    titled = {"$regex": _UNICODE + pattern(pending).pattern, "$options": "i"} if pending else None
    either = [*([{"terms": {"$in": stored}}] if stored else []), *([{"title": titled}] if titled else [])]
    return {"$or": either} if either else {"_id": {"$in": []}}


def _newest(db: Database, where: list[dict], searched: list[str], scan: int, index: str) -> list[int]:
    """The newest `scan` postings with these words, under `where`, newest first: read from `index`, which is
    in the words index's order, a few words at a time, each newest first and stopped, so never more ranges of
    it at once than the database reads in order (`_IN_ORDER`)."""
    places = next((len(each["country"]["$in"]) for each in where if "country" in each), 1)
    per = max(1, _IN_ORDER // places)
    found: dict[int, datetime] = {}
    for start in range(0, len(searched), per):
        some = {"$and": [*where, {"terms": {"$in": searched[start:start + per]}}]}
        rows = db[CorpusJob.COLLECTION].find(some, {"first_seen_at": 1}).hint(index)
        found |= {row["_id"]: row["first_seen_at"] for row in rows.sort([("first_seen_at", -1), ("_id", -1)])
                  .limit(scan)}
    return sorted(found, key=lambda job: (found[job], job), reverse=True)[:scan]


def _in_order(db: Database, where: list[dict], searched: list[str], scan: int) -> dict | None:
    """The newest `scan` postings with these words, under `where`, as a condition on which they are, where the
    words in the countries asked are more ranges of the words index than the database reads in order
    (`_IN_ORDER`): read a few words at a time (`_newest`). None where one question reads in order. One
    account's 8 words in 31 countries, 248 ranges, read every match in production, 632,335 of them in 7.5 s;
    10 in 29 on the copy, 6.5 s, and 0.8 s asked this way (2026-12-12)."""
    places = next((len(each["country"]["$in"]) for each in where if "country" in each), None)
    if places is None or len(searched) * places <= _IN_ORDER:
        return None
    return {"_id": {"$in": _newest(db, where, searched, scan, WORDS_INDEX)}}


def _has(word: str, stored: str, fields: tuple[str, ...], by_text: bool) -> dict:
    """An expression: whether a posting has one of a person's words, as the words index finds a word
    (`libs.corpus.words.words_in`), each on its own: from the words stored on the posting where it was
    searched for that word, else read in `fields` with the word's own pattern."""
    read = {"$or": [{"$regexMatch": {"input": {"$ifNull": [field, ""]}, "options": "i",
                                     "regex": _UNICODE + pattern([word]).pattern}} for field in fields]}
    return read if by_text else {"$cond": [_UNSEARCHED, read, {"$in": [word, {"$ifNull": [stored, []]}]}]}


def _words(mine: list[str], pending: set[str]) -> dict:
    """A stage: each posting's `words`, the person's words it has anywhere, and `in_title`, those in its
    title, said as the person's own words. A word not searched for yet (`pending`) is read in the text."""
    def which(stored: str, fields: tuple[str, ...]) -> dict:
        return {"$concatArrays": [{"$cond": [_has(word, stored, fields, word in pending), [word], []]}
                                  for word in mine]}
    return {"$addFields": {"words": which("$terms", ("$title", "$description")),
                           "in_title": which("$title_terms", ("$title",))}}


def _asked(config: dict | None, filters: UserFilters, plan: Arrival,
           words: list[str] | None = None) -> tuple[list[str], list[dict]] | None:
    """What one person's list asks of a posting: their green words, one of which it must have, and every other
    condition (`candidate_conditions`, that it has reached their plan's list, a minimum salary). None when
    they have no words. The one definition behind `_read` and `on_lists`. `words` stands in for their green
    words, for an alert with words of its own (`libs.alerts`): none of them is no word asked for, and every
    other condition still is."""
    mine = green_words(config) if words is None else words
    if words is None and not mine:
        return None
    where = [*candidate_conditions(filters), *plan.reached()]
    if (floor := pay.floor_eur(config)) is not None:
        where.append({"$or": [{"salary_top_eur": None}, {"salary_top_eur": {"$gte": floor}}]})
    return mine, where


def _read(db: Database, user: User, *, reached_since: datetime | None = None,
          since: datetime | None = None, scan: int = SCAN, fit: bool = False,
          skip: set[int] | frozenset[int] = frozenset(), only: int | None = None,
          plan: Arrival | None = None, windows: PlatformWindows | None = None
          ) -> tuple[list[dict], dict] | None:
    """The stages that read this person's matches, the newest `scan` of them, each with `words`, `in_title`
    and `reached`, when it reached their list: the one question behind the Jobs page and the alerts
    (CLAUDE.md §1). None when they have no words.

    A job is one once its whole text is read (`candidate_conditions`) and their plan's list has it
    (`libs.membership.Arrival`), so `reached_since` keeps those that reached their list since: what the daily
    email lists. `since` is the oldest the caller will show, so the budget is spent
    inside it: a posting found a day before it can still have been posted inside it, by a board whose clock
    runs ahead of ours. `skip` is jobs never to read: those they skipped or applied to. `only` is the one job
    to read, if it is a match of theirs: where an alert's link lands, asked of that job alone and not found
    among the newest `scan`, which read every match to show one and missed a job older than they reach.

    Each posting says which of everyone's words it has (`libs.corpus.terms`), so a match is an index lookup.
    A posting not yet searched, and a word nobody's postings have been searched for yet, are read with a
    regex over the text, so nothing waits on the index. They are separate questions, joined in the database
    (`$unionWith`), not one with an "or": asked as one, the database read every posting with a person's
    words and sorted them; asked apart, it reads the index newest first and stops at `scan`. At 1.5 million
    postings the busiest person's match read 4,996 postings in 1.2 s against 160,000 in over two minutes
    (2026-11-04).

    An account on a plan that waits has its plan's share of the new jobs as a member has them, and every
    other job its plan's wait later (`libs.membership.Arrival`), until it leaves everybody's list. Its list
    is read in the two parts that makes (`Arrival.by_found`): its share of the jobs found inside the wait,
    the newest on the list, from the index of the jobs a plan that waits can have at once (`EARLY_INDEX`);
    then as many of those found before the wait as that left room for, from the words index. Asked as one
    question of the words index with the plan's rule in it, the database walked past every new job outside
    the share: the rule is an "or", which it asks of a posting it has opened and never of an index's keys,
    whatever they hold. At 2,100,000 jobs the busiest account's list took Free 271 ms and Starter 198 where
    a member's took 167, and read apart 208 and 187; eight of the commonest words across Europe 550 and 378
    where a member's took 310, and read apart 288 and 233 (2026-12-24).
    A minimum salary is the top of a posting's stated pay (`libs.corpus.pay`), stored with its text: unknown
    is never underpaid.

    With the stages comes how the database is to run them (`aggregate(stages, **how)`): the words question
    first, read from the words index by name. Left to choose, it chose between that index and the newest
    postings from one run to the next, and by the second read every open posting to find a person's: 42,192
    of them for 5,883 matches, where the index reads 13,870 (215 ms against 119, 2026-11-20). Not for one job
    or for the jobs read since a moment ago, which are found faster by what names them.

    `plan` and `windows` are how jobs reach their plan's list and the platform's windows, for a caller that
    has read them already (`libs.membership.arrival`, `platform_windows`): a page asked for the plan three
    times and the windows twice (2026-11-20)."""
    config = TenantRepository(db).get_config(user.id)
    plan = arrival_of(db, user.id) if plan is None else plan
    asked = _asked(config, filters_for(db, user, windows=windows, config=config), plan)
    if asked is None:
        return None
    mine, where = asked
    # The list by when its jobs were found, which is the order the words index is read in and stopped. With
    # none found inside the plan's wait, every question here is bounded by it; with a share of them, they are
    # read apart (below).
    early, older = plan.by_found()
    if early is None:
        where = [*where, *older]
    if reached_since is not None:
        where += plan.since(reached_since)
    if since is not None:
        where.append({"first_seen_at": {"$gte": since - timedelta(days=1)}})
    if skip:
        where.append({"_id": {"$nin": sorted(skip)}})
    if only is not None:
        where.append({"_id": only})
    searched = indexed(db, mine)
    pending = {word for word in mine if word not in searched}

    newest = [{"$sort": {"first_seen_at": -1, "_id": -1}}, {"$limit": scan}]
    # Its words found, and the text they were read in let go: a posting's text is kept beside it (`libs.corpus
    # .texts`) and brought in only where a word is read in it, a posting not searched yet or a word still
    # pending. What the fit score reads of a posting is kept beside it too (`libs.fit.JOINED`), and brought to
    # the list only for a caller that filters it by score (`fit`); one a deploy left inside a posting leaves.
    left = ["description", "fit"]
    found_there = [_words(mine, pending), {"$match": {"words.0": {"$exists": True}}}, {"$unset": left}]
    searches = [[{"$match": {"$and": [*where, {"terms_at": None}]}}, *JOINED, {"$match": has_any(mine)},
                 *newest, *found_there]]
    how: dict = {}
    if searched:
        # First: what the database is told about how to read applies to the question it begins with. The
        # newest straight after it, which the database then reads from the words index newest first and stops
        # at `scan`: with the text let go in between, it read every match and sorted them, at 2.1 million
        # postings 177,000 for a list of 60,000 in 31 s (2026-12-12). Let go after, where a posting still
        # carries its text: 25 ms of the dev copy's 425 (2026-12-12). With a word still pending, the text is
        # read for it, and leaves after.
        how = {} if only is not None or reached_since is not None else {"hint": WORDS_INDEX}
        # A plan's share of the jobs found inside its wait, the newest on its list, read first and from the
        # index that holds only such jobs: then the rest of the list is the jobs found before the wait, and
        # as many of them as the share left room for.
        head = _newest(db, [*where, *early], searched, scan, EARLY_INDEX) if how and early else None
        tail, room = (where, scan) if head is None else ([*where, *older], max(1, scan - len(head)))
        question = {"$and": [*tail, {"terms": {"$in": searched}}]}
        if how and (them := _in_order(db, tail, searched, room)) is not None:
            question, how = them, {}
        read = [{"$unset": left}, *(JOINED if pending else []), *found_there]
        searches.insert(0, [{"$match": question}, newest[0], {"$limit": room}, *read])
        if head:
            searches.append([{"$match": {"_id": {"$in": head}}}, *read])
    if pending:
        # A word not searched for yet, read in the newest candidates' text meanwhile. Only that word: when
        # every word was read this way, adding one cut a list from ~1,500 jobs to 458 (2026-11-04).
        searches.append([{"$match": {"$and": where}}, *newest, *JOINED, *found_there])
    first, *rest = searches
    joined = [{"$unionWith": {"coll": CorpusJob.COLLECTION, "pipeline": each}} for each in rest]
    # A posting two of the questions found is one posting.
    once = [{"$group": {"_id": "$_id", "row": {"$first": "$$ROOT"}}}, {"$replaceRoot": {"newRoot": "$row"}}]
    return [*first, *joined, *(once if rest else []), *newest, *(FEATURES if fit else []),
            {"$addFields": {"nwords": {"$size": "$words"}, "ntitle": {"$size": "$in_title"},
                            "when": {"$ifNull": ["$posted_at", "$first_seen_at"]},
                            "reached": plan.when()}}], how


def _match(row: dict) -> Match:
    words, in_title = tuple(sorted(row["words"])), tuple(sorted(row["in_title"]))
    job = CorpusJob.from_doc({key: value for key, value in row.items() if key not in _ADDED})
    return Match(job, words, in_title, row.get("fit_score"), row.get("reached"))


def matching_jobs(db: Database, user: User, *, reached_since: datetime | None = None,
                  since: datetime | None = None, scan: int = SCAN,
                  skip: set[int] | frozenset[int] = frozenset()) -> Matches:
    """This person's matches, the most of their words first, then newest first (`_read`). Only the words
    come back, never a posting's text."""
    read = _read(db, user, reached_since=reached_since, since=since, scan=scan, skip=skip)
    if read is None:
        return Matches()
    stages, how = read
    rows = list(db[CorpusJob.COLLECTION].aggregate([*stages, {"$sort": ORDERS["best"]}], **how))
    if reached_since and len(rows) == scan:
        # The caller's watermark will pass every older match this never reached.
        logger.warning("matching: %s has at least %d new matches; only the newest %d were read, so the "
                       "daily email lists none older (the jobs page still lists them)", user.id, scan, scan)
    matches = Matches(_match(row) for row in rows)
    # Cut short only if the budget ran out inside the time asked: spent in the day before it, it has read
    # all of it.
    matches.cut = len(rows) >= scan and (since is None or min(row["first_seen_at"] for row in rows) >= since)
    return matches


def offered(match: dict) -> dict:
    """The facets that count what a list's filters offer, over the jobs `match` keeps: each job site, country
    and town with how many of them have it, most first. A town is named with its country ("DE/Berlin"): two
    towns of one name are two places, and a town is picked inside its country (`places`)."""
    counted = [{"$sort": {"count": -1, "_id": 1}}]
    placed = {"country": {"$nin": [None, ""]}}
    return {"sources": [{"$match": match}, {"$sortByCount": "$source"}, *counted],
            "countries": [{"$match": {**match, **placed}}, {"$sortByCount": "$country"}, *counted],
            "cities": [{"$match": {**match, **placed, "city": {"$nin": [None, ""]}}},
                       {"$sortByCount": {"$concat": ["$country", "/", "$city"]}}, *counted]}


def offers(db: Database, ids: list[int]) -> dict[str, list[tuple[str, int]]]:
    """What the filters offer over these jobs (`offered`): a list somebody keeps (Bookmarks, Applied)."""
    [made] = db[CorpusJob.COLLECTION].aggregate([{"$match": {"_id": {"$in": ids}}}, {"$facet": offered({})}])
    return {name: [(row["_id"], row["count"]) for row in rows] for name, rows in made.items()}


def places(continents: list[str], countries: list[str], cities: list[str]) -> dict | None:
    """The condition a job meets to be in the places picked, or None when none is (owner, 2026-11-24: "narrow
    down continent, then country and then city ... choose multiple of each"): in a town picked ("DE/Berlin"),
    in a country picked none of whose towns is, or on a continent picked none of whose countries or towns is.
    A place picked inside another narrows it, and beside it adds to it: Germany and Berlin is Berlin; France
    and Berlin is all of France, and Berlin."""
    towns = [tuple(each.split("/", 1)) for each in cities]
    narrowed = {code for code, _ in towns}
    whole = {code for code in countries if code not in narrowed}
    inside = {continent_of(code) for code in {*countries, *narrowed}}
    whole |= set(countries_in([each for each in continents if each not in inside]))
    either = [*({"country": code, "city": town} for code, town in towns),
              *([{"country": {"$in": sorted(whole)}}] if whole else [])]
    return {"$or": either} if either else None


def narrowing(*, q: str | None = None, remote: bool | None = None, continent: Sequence[str] = (),
              country: Sequence[str] = (), city: Sequence[str] = (), source: Sequence[str] = (),
              company: Sequence[str] = ()) -> list[dict]:
    """What a list's own filters ask of a job, each a condition: the one definition behind Jobs, Bookmarks,
    Applied and every alert (owner, 2026-11-24: "filtering ... not just the jobs page, but the bookmarks, and
    applied"; 2026-12-08, alerts "configured the same way as the filters are on the jobs page"). The search
    reaches a job's title, company, place and link; remote only, or not remote; in the places picked
    (`places`); from one of the job sites picked; from one of the employers named, by whole words of their
    name ("LEGO" is "The LEGO Group" too)."""
    where = places(list(continent), list(country), list(city))
    employers = pattern(list(company))
    named = _UNICODE + employers.pattern if employers else ""
    return [condition for on, condition in (
        (bool(q), {"$expr": {"$regexMatch": {
            "input": {"$concat": ["$title", " ", {"$ifNull": ["$company", ""]}, " ",
                                  {"$ifNull": ["$location", ""]}, " ", "$url"]},
            "regex": re.escape(q or ""), "options": "i"}}}),
        (remote is not None, {"is_remote": True} if remote else {"is_remote": {"$ne": True}}),
        (where is not None, where),
        (bool(source), {"source": {"$in": list(source)}}),
        (bool(named), {"company": {"$regex": named, "$options": "i"}})) if on]


@dataclass
class Page:
    """One page of a person's Jobs list and what the page says around it, all made by the database."""
    matches: list[Match]
    # How many jobs the list holds with the filters on, and how many of them reached it after `found_after`.
    total: int
    arrived: int | None
    # What the filters offer, each with how many of the jobs shown in the time asked have it, most first
    # (`offered`): a town as "DE/Berlin".
    sources: list[tuple[str, int]]
    words: list[tuple[str, int]]
    countries: list[tuple[str, int]]
    cities: list[tuple[str, int]]
    cut: bool
    # How many jobs of the list `unkept` holds for (`libs.fit.unkept`).
    live: int = 0


def page(db: Database, user: User, *, since: datetime | None, scan: int, wanted: dict, order: str,
         offset: int, limit: int, found_after: datetime | None = None, fit: list[dict] | None = None,
         unkept: dict | None = None, only: int | None = None, counts: bool = False,
         plan: Arrival | None = None, windows: PlatformWindows | None = None) -> Page:
    """A page of this person's Jobs list, as the database makes it: their matches (`_read`, less a job they
    skipped or applied to), those shown in the time asked (`since`, by when a job was posted, else found),
    narrowed by the page's own filters (`wanted`, a condition on a match, its `words` and `nwords`
    included), in `order`, from `offset`; and the counts beside the filters, over the time asked alone. Only
    the page leaves the database, so the cost does not grow with what the list holds the way reading all
    of it did: 1,025 ms at 15,554 jobs (2026-11-15).

    `fit` scores the page's jobs for this person, after the page is cut (`libs.fit.scored`); `unkept` counts
    the jobs of the list with no score kept for them (`live`), and comes with a filter by score in `wanted`
    (`libs.fit.at_least`), which works out a score there and then for each of them: so with it, every job of
    the list is given its features (`libs.fit.JOINED`), and without it none is. `only` makes the list one
    job, if it is theirs (`_read`): 4 ms where finding it in the whole list took 380 (2026-11-20). `counts`
    asks for how many there are and nothing else: no page, and none of what the filters offer. `arrived` is
    of the jobs that reached the list since `found_after`, by their plan's own rule (`plan`, as `_read`
    takes it)."""
    skipped, applied = marks(db, user.id)
    read = _read(db, user, since=since, scan=scan, fit=unkept is not None, skip=skipped | set(applied),
                 only=only, plan=plan, windows=windows)
    if read is None:
        return Page([], 0, None if found_after is None else 0, [], [], [], [], cut=False)
    stages, how = read
    shown = {"_visible": True}
    facets = {
        "read": [{"$count": "n"}],
        "oldest": [{"$sort": {"first_seen_at": 1}}, {"$limit": 1}, {"$project": {"first_seen_at": 1}}],
        **offered(shown),
        "words": [{"$match": shown}, {"$unwind": "$words"}, {"$sortByCount": "$words"},
                  {"$sort": {"count": -1, "_id": 1}}],
        "total": [{"$match": {"$and": [shown, wanted]}}, {"$count": "n"}],
        "page": [{"$match": {"$and": [shown, wanted]}}, {"$sort": ORDERS[order]}, {"$skip": offset},
                 {"$limit": limit}, *(fit or [])],
    }
    if counts:
        facets = {name: facets[name] for name in ("read", "oldest", "total")}
    if unkept is not None:
        facets["live"] = [{"$match": unkept}, {"$count": "n"}]
    if found_after is not None:
        facets["arrived"] = [{"$match": {"$and": [shown, wanted, {"reached": {"$gte": found_after}}]}},
                             {"$count": "n"}]
    visible = True if since is None else {"$gte": ["$when", since]}
    [made] = db[CorpusJob.COLLECTION].aggregate([*stages, {"$addFields": {"_visible": visible}},
                                                 {"$facet": facets}], **how)
    count = {name: made[name][0]["n"] if made[name] else 0
             for name in ("read", "total", "arrived", "live") if name in made}
    oldest = made["oldest"][0]["first_seen_at"] if made["oldest"] else None
    return Page(
        matches=[_match(row) for row in made.get("page", [])], total=count["total"],
        arrived=count.get("arrived"),
        **{name: [(row["_id"], row["count"]) for row in made.get(name, [])]
           for name in ("sources", "words", "countries", "cities")},
        cut=count["read"] >= scan and oldest is not None and (since is None or oldest >= since),
        live=count.get("live", 0))


def marks(db: Database, user_id) -> tuple[set[int], dict[int, datetime]]:
    """The jobs this person skipped, and when they applied to which. A row an alert made has neither field
    until one is marked (`libs.alerts._pass`), so each is read as the database reads it: missing is none."""
    rows = list(db[UserJobState.COLLECTION].find(
        {"user_id": user_id, "$or": [{"dismissed_at": {"$ne": None}}, {"applied_at": {"$ne": None}}]},
        {"job_id": 1, "dismissed_at": 1, "applied_at": 1}))
    return ({row["job_id"] for row in rows if row.get("dismissed_at")},
            {row["job_id"]: row["applied_at"] for row in rows if row.get("applied_at")})


def their_jobs(db: Database, user: User, *, reached_since: datetime | None = None,
               since: datetime | None = None, scan: int = SCAN) -> Matches:
    """What this person's Jobs page lists: their matches, less a job they skipped or applied to, which is
    gone from it for good; on a plan that waits, only those that have reached its list (`_read`)."""
    skipped, applied = marks(db, user.id)
    return matching_jobs(db, user, reached_since=reached_since, since=since, scan=scan,
                         skip=skipped | set(applied))


@dataclass(frozen=True)
class Ask:
    """One question for `on_lists`: which of `jobs` this person's Jobs list has, with `words` in place of My
    search's (None: My search's own), narrowed as a list's filters narrow it (`narrowing`). `own_places`: the
    places in `narrow` stand in for My search's countries, which are then not asked, so it can reach beyond
    them (owner, 2026-12-08)."""
    user_id: _uuid.UUID
    jobs: list[int]
    words: list[str] | None = None
    narrow: tuple[dict, ...] = ()
    own_places: bool = False


def on_lists[K](db: Database, asks: dict[K, Ask]) -> dict[K, set[int]]:
    """Which of its jobs each person's Jobs list has (`their_jobs`), for each question (`Ask`), asked of the
    database once for everybody: what an alert catches (`libs.alerts`), an alert being a person's list with
    words of its own and a list's filters. Each question is `_asked`'s, as on their Jobs page, run as a facet
    over only its jobs; what they all read (configs, plans, skipped jobs, the words index) is read once rather
    than once a person. One query a pass, where a query a person cost 13.6 ms each for 428 people, 6.9 s,
    every minute (2026-11-17)."""
    if not asks:
        return {}
    people = sorted({ask.user_id for ask in asks.values()})
    configs = {row["user_id"]: row["config"] for row in db[UserConfig.COLLECTION].find(
        {"user_id": {"$in": people}}, {"user_id": 1, "config": 1})}
    paying = set(db[User.COLLECTION].distinct("_id", {"$and": [{"_id": {"$in": people}}, members()]}))
    waiting = set(db[User.COLLECTION].distinct("_id", {"$and": [{"_id": {"$in": people}}, starters()]}))
    reaches = {plan: arrival(db, plan) for plan in PLANS}
    windows = platform_windows(db)
    every = sorted({job for ask in asks.values() for job in ask.jobs})
    gone = {(row["user_id"], row["job_id"]) for row in db[UserJobState.COLLECTION].find(
        {"user_id": {"$in": people}, "job_id": {"$in": every},
         "$or": [{"dismissed_at": {"$ne": None}}, {"applied_at": {"$ne": None}}]},
        {"user_id": 1, "job_id": 1})}
    indexed = set(db[Word.COLLECTION].distinct("_id", {"indexed_at": {"$ne": None}}))
    # A posting not searched for words yet is read in its text, as a word still pending is (`_words`): the
    # text is kept beside the posting and brought in only then, as `_read` brings it.
    unsearched = set(db[CorpusJob.COLLECTION].distinct("_id", {"_id": {"$in": every}, "terms_at": None}))
    users = {user.id: user for user in find(db, User, {"_id": {"$in": people}}, projection=LIGHT)}
    lists = {}
    for user_id, user in users.items():
        plan = STARTER if user_id in waiting else MEMBER if user_id in paying else FREE
        config = configs.get(user_id)
        lists[user_id] = (config, filters_for(db, user, windows=windows, config=config), reaches[plan])
    keys, facets = {}, {}
    for key, ask in asks.items():
        if ask.user_id not in lists:
            continue
        config, filters, plan = lists[ask.user_id]
        if ask.own_places:
            filters = replace(filters, countries=None)
        asked = _asked(config, filters, plan, ask.words)
        jobs = [job for job in ask.jobs if (ask.user_id, job) not in gone]
        if asked is None or not jobs:
            continue
        mine, where = asked
        pending = {word for word in mine if word not in indexed}
        text = JOINED if pending or unsearched.intersection(jobs) else []
        worded = [*text, _words(mine, pending), {"$match": {"words.0": {"$exists": True}}}] if mine else []
        name = f"q{len(keys)}"
        keys[name] = key
        facets[name] = [{"$match": {"$and": [*where, *ask.narrow, {"_id": {"$in": jobs}}]}}, *worded,
                        {"$project": {"_id": 1}}]
    if not facets:
        return {}
    [made] = db[CorpusJob.COLLECTION].aggregate([{"$match": {"_id": {"$in": every}}}, {"$facet": facets}])
    return {keys[name]: {row["_id"] for row in rows} for name, rows in made.items()}
