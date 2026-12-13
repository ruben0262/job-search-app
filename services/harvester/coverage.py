"""Is every job each board lists reaching us? Each board's own list read further back than a run reads it,
and how many of the jobs it listed from a moment on are held (owner, 2026-12-01: "measure all the sources
and that we are fetching all the newest jobs confirmed from all the sources").
`deploy/scripts/check_sources.py --complete HOURS` runs it, here or on the server: it reads the boards and
the database, and writes nothing.

A board's jobs are read as a run reads them, by its own adapter, an hour further back than the window, so
a list kept newest first only roughly is read past the window's edge; Profession's from its sitemaps,
every ad listed, and Reed's from its site's list. A job is held when it is stored under its address, its
number, or as another board's (`find_duplicate`). A job listed in the last half hour is left out: a run
may not have come since.

A sitemap lists addresses, not jobs: one not held is read as a run reads it (`_sitemap_job`) before it is
called missing. Of 69 Profession addresses not held, 57 were ads held under the number they had before their
employer listed them again (2026-12-12): 94.3% by address, 99.0% by job.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from time import monotonic

from libs.corpus.ats import AtsRepository
from libs.corpus.filters import parse_date
from libs.corpus.geo import allows, posting_country
from libs.corpus.repository import CorpusRepository
from libs.settings import read_everywhere
from libs.tenant.repository import TenantRepository
from services.harvester.fetch import make_shared_client
from services.harvester.source_config import ATS_SOURCES, kept_countries, union_locations
from services.harvester.sources import REGISTRY, JobLink, Source, http_apis

logger = logging.getLogger(__name__)

# How long after a job goes up a run has surely stored it: a run every 15 minutes, and its reading.
TOO_RECENT = timedelta(minutes=30)
# How much further back than the window a list is read, past the edge of one kept newest first only roughly.
MARGIN = timedelta(hours=1)


@dataclass
class Coverage:
    """One board's jobs listed inside the window, in a country somebody picked, against what is held."""

    source: str
    listed: int = 0
    held: int = 0
    missing: list[str] = field(default_factory=list)
    failed: str = ""


class _ReadOnlyBoards:
    """The company boards' list, read without noting a poll: a check must not move what a run asks first."""

    def __init__(self, repo: AtsRepository):
        self._repo = repo

    def live_tokens(self, ats: str) -> list[str]:
        return self._repo.live_tokens(ats)

    def names(self, ats: str) -> dict[str, str]:
        return self._repo.names(ats)

    def etags(self, _ats: str) -> dict:
        return {}

    def record_asked(self, *_args) -> None:
        pass

    def record_polls(self, *_args) -> None:
        pass


def coverage(db, source_configs: dict[str, dict], *, hours: float, budget_seconds: float = 900,
             read: Callable[[Source, dict, AtsRepository], list[JobLink]] | None = None,
             only: set[str] | None = None) -> list[Coverage]:
    """Each enabled board's jobs listed between `hours` ago and half an hour ago, and how many are held (those
    named in `only`, where it is given)."""
    now = datetime.now(UTC)
    start, end = now - timedelta(hours=hours), now - TOO_RECENT
    corpus, boards = CorpusRepository(db), _ReadOnlyBoards(AtsRepository(db))
    wanted = kept_countries(union_locations(TenantRepository(db).active_configs()),
                            everywhere=read_everywhere(db))
    until = monotonic() + budget_seconds
    read = read or _listed

    def one(source: Source) -> Coverage:
        out = Coverage(source.key)
        # Kept back past midnight: a board dating jobs by day keeps today's, which `_between` counts by day.
        window = hours + MARGIN.total_seconds() / 3600 + 24
        cfg = {**source_configs[source.key], "since": start - MARGIN, "max_age_hours": window,
               "posted_within_hours": window, "conditional": False, "until": until, "countries": wanted}
        try:
            links = read(source, cfg, boards)
        except Exception as exc:                                    # noqa: BLE001
            out.failed = f"{type(exc).__name__}: {exc}"[:150]
            return out
        inside = list({link.url: link for link in links
                       if link.url and not link.closed and _between(link.date_posted, start, end)
                       and allows(posting_country(link.location, title=link.title), wanted)}.values())
        stored = corpus.stored_urls(link.url for link in inside)
        for link in inside:
            if link.url in stored or corpus.find_duplicate(link.url, link.title, link.company, link.location,
                                                           application_url=link.application_url):
                out.held += 1
            else:
                out.missing.append(link.url)
        out.listed = len(inside)
        sitemapped = source.key in SITEMAP_BOARDS
        for link in [link for link in inside if link.url in out.missing] if sitemapped else []:
            job = _sitemap_job(source.key, link)
            if job is None:
                # A sitemap still lists a job for a while after it is gone: such a one is no job to miss.
                out.missing.remove(link.url)
                out.listed -= 1
            elif corpus.find_duplicate(job.url, job.title, job.company, job.location):
                # Listed again under a new address by its employer: the same job, held.
                out.missing.remove(link.url)
                out.held += 1
        return out

    enabled = [source for source in REGISTRY.values() if source_configs.get(source.key, {}).get("enabled")
               and (only is None or source.key in only)]
    with ThreadPoolExecutor(max(1, len(enabled))) as pool:
        return list(pool.map(one, enabled))


# The boards read from their sitemaps: what each lists is read from them, without a page each, where its jobs
# are, which its sitemaps do not say, and a missing one's page read as a run reads it.
SITEMAP_BOARDS = http_apis.SITEMAP_BOARDS


def _listed(source: Source, cfg: dict, boards) -> list[JobLink]:
    """Every job a board lists from `cfg["since"]` on, without its text."""
    if source.key in SITEMAP_BOARDS:
        board = SITEMAP_BOARDS[source.key]
        with make_shared_client() as client:
            listed, _tags = http_apis.sitemap_listed(client, board, cfg["since"])
        return [JobLink(url=url, location=board.country, source=source.key, date_posted=at or None)
                for url, at in listed.items()]
    if source.key == "reed":
        with make_shared_client() as client:
            return [job for batch in http_apis.reed_search(client, cfg, logger) for job in batch]
    kwargs = {"repo": boards} if source.key in ATS_SOURCES else {}
    return [job for batch in source.adapter(cfg, logger, **kwargs) for job in batch]


def _sitemap_job(source: str, link: JobLink) -> JobLink | None:
    """A sitemap's address read as a run reads it: the job on its page, with its title, company and place.
    `None` where it answers with a redirect to a search page, or not at all: gone. A page with no job read
    stays the address it was."""
    board = SITEMAP_BOARDS[source]
    with make_shared_client() as client:
        answered = list(http_apis.job_pages(client, [link.url], at_once=1, logger=logger, read=board.read,
                                            pause=board.pause))
    posting = answered[0][1] if answered else None
    if posting == {}:
        return None
    return board.job(link.url, posting, link.date_posted) if posting else link


def _between(date: str | None, start: datetime, end: datetime) -> bool:
    """Inside the window by the board's own date; a date with no time by its day; none at all, inside."""
    moment = parse_date(date)
    if moment is None:
        return True
    if (moment.hour, moment.minute, moment.second, moment.microsecond) == (0, 0, 0, 0):
        return start.date() <= moment.date() <= end.date()
    return start <= moment <= end
