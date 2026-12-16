"""The shape every source adapter yields, and how a list kept newest first is read.

An adapter is a generator: it yields the jobs it reads a page (or a company board) at a time, and the run stores
each batch as it arrives (`cycle._gather`). Returning means its list was read to its end, so the next run reads
back to here and no further; raising means it was not, and the next run reaches back to the last read that was.
"""
from __future__ import annotations

import itertools
import math
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from libs.corpus.filters import parse_date
from libs.corpus.geo import allows, posting_place
from libs.corpus.workfilter import classify
from libs.settings import PLATFORM_TICK_MIN


class Unfinished(Exception):
    """A list not read to its end this run: out of time, or a page the board sent twice. `jobs`, the ones a
    company board gave before it stopped answering, which are kept (`ats.gather_ats`)."""

    def __init__(self, why: str, jobs: list | None = None):
        super().__init__(why)
        self.jobs = jobs or []


def since_of(cfg: dict) -> datetime:
    """From when a run reads a source's list: the run's own answer (`cycle`), else its window back from now."""
    return cfg.get("since") or datetime.now(UTC) - timedelta(hours=float(cfg.get("max_age_hours", 24)))


def is_since(date: str | None, since: datetime) -> bool:
    """Whether a posting went up at or after `since`. One without a date is taken as new, as the windows take it."""
    moment = parse_date(date)
    return moment is None or moment >= since


def newest_first(read_page: Callable[[int], list], posted: Callable[[Any], str | None], since: datetime, *,
                 size: int = 0, until: float | None = None) -> Iterator[list]:
    """The pages of a list kept newest first (`read_page(0)`, `read_page(1)`, ...), each as it is read, to the first
    page with nothing posted since `since`, an empty one, or one shorter than `size`: everything that went up since
    the last full read, however many pages that is. A page that repeats the one before (an offset the board ignores)
    or the run's time spent (`until`) leaves the list `Unfinished`, so nothing is taken for its end."""
    previous: list | None = None
    for number in itertools.count():
        if until is not None and time.monotonic() >= until:
            raise Unfinished(f"the run's time ran out at page {number + 1}")
        page = read_page(number)
        if page and page == previous:
            raise Unfinished(f"page {number + 1} came back the same as page {number}")
        yield page
        if not page or len(page) < size or not any(is_since(posted(item), since) for item in page):
            return
        previous = page


def each_at_once(read: Callable[[Any], Any], items: list, at_once: int) -> Iterator:
    """`read` of each item, `at_once` at a time, the answers in the items' order. The first to fail ends it, and
    the items not begun are never read: a pool closed by its `with` reads every one of them first, so a refusal
    went on being asked for, each in turn refused (Reed's API, from 2026-12-01 17:41 until past 19:25)."""
    pool = ThreadPoolExecutor(at_once)
    try:
        yield from pool.map(read, items)
    finally:
        pool.shutdown(cancel_futures=True)


def turn(count: int, per_run: int, *, now: float | None = None) -> range:
    """Which of `count` things (pages of a list in no date order, company boards) this run reads, when a
    run reads at most `per_run`: the next `per_run` of them, so each is read once every few runs. The run
    is counted on the platform's own clock (`PLATFORM_TICK_MIN`), so nothing is stored and no second clock
    is added; a run that did not happen leaves its share to the next round."""
    per_run = max(1, per_run)
    if count <= per_run:
        return range(count)
    run = int((now if now is not None else time.time()) // (PLATFORM_TICK_MIN * 60))
    start = (run % math.ceil(count / per_run)) * per_run
    return range(start, min(start + per_run, count))


@dataclass
class JobLink:
    """One posting as a source reported it, before dedup, filtering, or description fetch."""

    url: str
    title: str = ""
    company: str = ""
    location: str = ""
    source: str = ""
    date_posted: str | None = None      # ISO date string, or None if the source does not say
    snippet: str = ""
    is_remote: bool | None = None
    # LinkedIn only: True = 1-click on LinkedIn, False = an external apply link.
    easy_apply: bool | None = None
    application_url: str | None = None
    found_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    # The search term that returned this link. Not the posting's title: on LinkedIn the two
    # are often unrelated, and that difference is the thing nobody could see.
    found_via: str = ""
    # The board says the job was withdrawn (NAV's feed): closed if stored, and not stored if not.
    closed: bool = False
    # The country the board itself listed the job in, for a board read a country at a time (LinkedIn's sweep
    # of one): what decides between places of one name (`libs.corpus.geo.posting_place`).
    within: str | None = None
    # What the board says of its hours and term, in its own words or its codes made words ("Part-time",
    # "Teilzeit, befristet"): what `libs.corpus.employment` trusts first.
    employment: str = ""
    # The country the job's own page names where its list and address name none (Workday's details): put on it
    # once stored, so a job kept as one in no country is not then shown to everyone.
    page_country: str | None = None

    def picked(self, wanted: frozenset[str] | None) -> bool:
        """Whether it is in a country somebody picked (`wanted`, everybody's), its place read as storing reads
        it. One whose country cannot be told, "Remote" for one, is, as the jobs page keeps it (`geo.allows`)."""
        return allows(posting_place(self.location, title=self.title, within=self.within)[0], wanted)

    def as_corpus_row(self) -> dict[str, Any]:
        """Keyword arguments for `CorpusRepository.add()`."""
        return {
            "url": self.url,
            "source": self.source,
            "title": self.title,
            "company": self.company,
            "location": self.location,
            "is_remote": self.is_remote,
            # These two were collected and then dropped here.
            "posted_at": parse_date(self.date_posted),
            # Recorded when the adapter parsed this link, and thrown away at the corpus edge until now.
            "fetched_at": parse_date(self.found_at),
            "easy_apply": self.easy_apply,
            # Inferred from what the source gave us.
            "workplace": classify(self.title, self.location, self.snippet, self.is_remote),
            # A board's fields joined as it gave them, the ones it left empty out ("Contract, " is "Contract").
            "employment_stated": ", ".join(word for part in self.employment.split(",") if (word := part.strip()))
                                 or None,
            # How it was found, carried through to the row rather than dropped here.
            "discovered_via": self.found_via or None,
            "within": self.within,
        }
