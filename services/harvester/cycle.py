"""One harvest cycle, start to finish."""
from __future__ import annotations

import logging
import re
import threading
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from time import monotonic

from pymongo.database import Database
from pymongo.errors import PyMongoError

from libs.corpus.archive import DEFAULT_ARCHIVE_DIR, archive_expired
from libs.corpus.ats import AtsRepository
from libs.corpus.ats_urls import tokens_from_urls
from libs.corpus.freshness import candidate_since, platform_windows, read_since
from libs.corpus.keys import content_key
from libs.corpus.repository import MIN_DESCRIPTION, TYPED, CorpusRepository, DuplicateMatch
from libs.corpus.site_limits import ATS_LOOKUP_AT_ONCE
from libs.db import lease
from libs.db.models import CorpusJob, SweptPlace
from libs.obs import Timings, audit, report_timings, timed
from libs.ops import storage
from libs.settings import (
    ATS_DISCOVERY_LOOKBACK_HOURS,
    ATS_DISCOVERY_MAX_ROWS,
    BOARD_LOOKUP_BUDGET_SECONDS,
    BOARDS_SHARE_OF_RUN,
    HARVEST_CYCLE_BUDGET_SECONDS,
    HARVEST_CYCLE_WARN_FRACTION,
    read_everywhere,
)
from libs.tenant.repository import TenantRepository
from services.harvester.source_config import (
    ATS_SOURCES,
    DEFAULT_HARVEST_WINDOW_HOURS,
    kept_countries,
    union_locations,
    unread,
)
from services.harvester.sources import REGISTRY, JobLink, Source
from services.harvester.sources.ats import FETCHERS, spellings

logger = logging.getLogger(__name__)


@dataclass
class CycleReport:
    """What one cycle did. Returned rather than only logged, so a caller can assert on it."""

    links_found: int = 0
    duplicates: dict[str, int] = field(default_factory=dict)
    new_jobs: int = 0
    # Postings in a country nobody picked, not stored (owner, 2026-11-04).
    elsewhere: int = 0
    # Stored jobs their board said were withdrawn, closed (NAV's terms ask that they leave at once).
    closed: int = 0
    # Stored jobs put in the one country their company lists jobs in (`CorpusRepository.place_board`).
    placed: int = 0
    # Jobs given their whole text with their list: stored with it, or stored before without it.
    described: int = 0
    # Per source, so "the cycle found 200 links" cannot hide "and four of six sources found none".
    links_by_source: dict[str, int] = field(default_factory=dict)
    new_by_source: dict[str, int] = field(default_factory=dict)
    seconds_by_source: dict[str, float] = field(default_factory=dict)
    source_failures: dict[str, str] = field(default_factory=dict)
    # Company boards learned from posting URLs this cycle, not polled for.
    ats_tokens_found: int = 0
    # And from the companies postings name, looked for by name (`_boards_by_name`).
    ats_boards_by_name: int = 0
    # Postings written to the archive file and deleted from the corpus.
    archived: int = 0
    skipped_locked: bool = False
    # How long each stage took.
    timings: Timings = field(default_factory=Timings)

    @property
    def duplicates_total(self) -> int:
        return sum(self.duplicates.values())


def harvest_lock(db: Database):
    """Hold the cycle's lease, or yield False if another run already has it. As long as a cycle may
    run, so a cycle that died lets go before the next tick rather than holding the harvest forever."""
    return lease(db, "harvest", HARVEST_CYCLE_BUDGET_SECONDS)


def _run_source(source: Source, cfg: dict, repo: AtsRepository) -> Iterable[list[JobLink]]:
    """Invoke one adapter: the jobs it reads, a batch at a time."""
    kwargs = {"repo": repo} if source.needs_ats_repo else {}
    return source.adapter(cfg, logger, **kwargs)



def run_cycle(
    db: Database,
    *,
    source_configs: dict[str, dict] | None = None,
    run_source: Callable[[Source, dict, AtsRepository], Iterable[list[JobLink]]] = _run_source,
) -> CycleReport:
    """Run one shared harvest cycle: every enabled board read whole for its window, what is new stored, the
    thin texts read, company boards learned, old jobs archived. No board is asked for a word (owner,
    2026-11-04): people's words are matched on the stored jobs when they are read."""
    started = monotonic()
    report = CycleReport()
    corpus = CorpusRepository(db)
    tenant = TenantRepository(db)
    ats = AtsRepository(db)
    source_configs = source_configs or {}

    with harvest_lock(db) as acquired:
        if not acquired:
            logger.warning("harvest: another cycle holds the lock, skipping this tick")
            report.skipped_locked = True
            return report

        # 1. Every active account's config: which countries are kept.
        configs = tenant.active_configs()
        if not configs:
            # A cycle with no active accounts keeps nothing, and reads like a healthy quiet run.
            logger.warning("harvest: no active accounts — this cycle keeps nothing")

        # 2-5. Read every enabled board, all at once, and store what each reads as it arrives. LinkedIn is a
        # pass of its own beside this one. The company boards stop at their share of the run, the boards asked
        # longest ago first: the rest are the next run's first.
        with timed("gather", report.timings):
            _gather(db, corpus, source_configs, ats, run_source=run_source, report=report,
                    wanted=kept_countries(union_locations(configs), everywhere=read_everywhere(db)),
                    until=started + HARVEST_CYCLE_BUDGET_SECONDS * BOARDS_SHARE_OF_RUN)

        # 5d. Learn which company boards to poll, from the URLs already stored.
        with timed("ats_discovery", report.timings):
            report.ats_tokens_found = _discover_ats_tokens(db, ats)

        # 6. Retire what has aged out. On this tick rather than a timer of its own: the corpus is
        # the thing that grows and this is the pass that already touches it, and a second clock is
        # a second outage (CLAUDE.md §6). Bounded per pass, so it cannot become the slow stage.
        _archive_expired(db, report)

        # 7. Last, in what is left of its share of the run: the rest waits for the next one, and nothing
        # is behind it to be skipped.
        with timed("ats_by_name", report.timings):
            report.ats_boards_by_name = _boards_by_name(
                db, ats, source_configs,
                until=min(monotonic() + BOARD_LOOKUP_BUDGET_SECONDS, started + HARVEST_CYCLE_BUDGET_SECONDS))

    logger.info(
        "harvest: %d links, %d duplicates, %d in no country read, %d new, %d withdrawn and closed, "
        "%d put in their company's one country, %d described", report.links_found, report.duplicates_total,
        report.elsewhere, report.new_jobs, report.closed, report.placed, report.described)
    report_timings(report.timings, event="harvest.timing", log=logger,
                   links=report.links_found, new=report.new_jobs)

    _warn_if_near_budget(monotonic() - started, report)
    audit(logger, "harvest.cycle", links=report.links_found,
          new=report.new_jobs, elsewhere=report.elsewhere, closed=report.closed, described=report.described,
          ats_tokens_found=report.ats_tokens_found, ats_boards_by_name=report.ats_boards_by_name,
          archived=report.archived,
          failed_sources=len(report.source_failures),
          empty_sources=sum(1 for n in report.links_by_source.values() if n == 0))
    return report


def _said(exc: Exception) -> str:
    """Why a board's read stopped, in a line fit for the log and for Admin: the error's first line, without
    what an address was asked with. Adzuna's key goes in its address, and the whole error was logged."""
    first = (str(exc).splitlines() or [""])[0]
    return f"{type(exc).__name__}: {re.sub(r'[?][^\s\x27\x22]*', '', first)}"[:200]


def _archive_expired(db: Database, report: CycleReport) -> None:
    """Move aged-out postings to the archive file, and never let that stop a harvest.

    Retention failing is not a reason to lose a cycle's intake: nothing is deleted unless it was
    written first, so the rows stay where they are and the next tick tries again. Logged at ERROR
    because the corpus grows without this and nothing else would say so — the symptom of a silent
    failure here is a disk filling up in a month's time.
    """
    try:
        with timed("archive", report.timings):
            report.archived = archive_expired(db).jobs
    except (OSError, PyMongoError) as exc:
        logger.error("harvest: archiving aged-out postings failed, nothing was deleted "
                     "and the corpus keeps growing: %s", exc)
    # The room taken, once the pass has moved what it moves: Admin → Storage's day (`libs.ops.storage`).
    try:
        storage.record(db, DEFAULT_ARCHIVE_DIR)
    except (OSError, PyMongoError) as exc:
        logger.warning("harvest: the room taken was not measured this run, Storage misses it: %s", exc)


def _warn_if_near_budget(elapsed: float, report: CycleReport) -> None:
    """Say so while there is still margin left to say it in.

    Past the budget `harvester.service`'s `TimeoutStartSec` kills the cycle, and the stages behind
    the overrun are skipped rather than retried — nothing raises, so the only symptom is a corpus
    that quietly stops growing. That is how the 8.4-minute peak of 2026-08-10 was found (6az).
    """
    if elapsed <= HARVEST_CYCLE_BUDGET_SECONDS * HARVEST_CYCLE_WARN_FRACTION:
        return
    slowest = report.timings.slowest()
    logger.warning(
        "harvest: cycle took %.1f min of its %.1f-min budget (%.0f%%), slowest stage %s at %.1f "
        "min — past the budget the cycle is killed and the stages behind the overrun are skipped, "
        "not retried",
        elapsed / 60, HARVEST_CYCLE_BUDGET_SECONDS / 60,
        100 * elapsed / HARVEST_CYCLE_BUDGET_SECONDS,
        slowest[0] if slowest else "none", (slowest[1] / 60_000) if slowest else 0.0)


def _gather(db: Database, corpus: CorpusRepository, source_configs: dict[str, dict], ats: AtsRepository, *,
            run_source: Callable[..., Iterable[list[JobLink]]], report: CycleReport,
            wanted: frozenset[str] | None, until: float) -> None:
    """Read every enabled board at once, each in a thread of its own, and store each batch it reads the moment
    it is read, one writer at a time so a job two boards list is kept once (`_store`), each job's text written
    after by its board's own thread (`_give_texts`). Eight were read at a time until 2026-12-01, the company
    boards first in line, and nothing was stored before the slowest board was done.

    A board's list is read back to its last full read (`freshness.read_since`, as LinkedIn's places are), and
    kept by its window, widened to that read when the last one was longer ago. One read to its end is noted as
    the next run's start; one that failed is not, so the next run reads back past it. The company boards are
    read whole each time they changed, by their own window: they are not marked.

    Why a board's read stopped, or why it is not read (`unread`), is kept beside its mark until it is read to
    its end again (`SweptPlace.stopped`): Admin's sources say it, where a board that found nothing gave no
    reason."""
    notes = db[SweptPlace.COLLECTION]
    for key, why in unread(wanted).items():
        notes.update_one({"_id": key}, {"$set": {"stopped": f"not read: {why}"}}, upsert=True)
    shared = [s for s in REGISTRY.values() if source_configs.get(s.key, {}).get("enabled")]
    if not shared:
        # Every source disabled looks exactly like every source finding nothing.
        logger.warning("harvest: no shared sources are enabled — nothing will be fetched")
        return
    now = datetime.now(UTC)
    windows = platform_windows(db)
    oldest = candidate_since(windows.max_age_hours, now=now)
    marks = {row["_id"]: row.get("swept_at") for row in notes.find({"_id": {"$in": [s.key for s in shared]}})}
    storing = threading.Lock()

    def place(address: str, country: str, name: str) -> None:
        moved = corpus.place_board(address, country, name)
        with storing:
            report.placed += moved

    def read(source: Source) -> None:
        # A board's own validators for the files it reads, the company boards' store by its name: Czechia's
        # day files, Croatia's county feeds, each asked with the ETag of the copy last read. Of a list's
        # addresses, the ones not stored with their whole text (`untexted`): Workday's, whose texts are read
        # with its lists (`ats.fetch_workday`). A job another board gave already (`held`), told before its
        # details are read.
        cfg = {**source_configs[source.key], "until": until, "stored": corpus.stored_urls,
               "held": partial(_held, corpus),
               "untexted": lambda urls: set(urls) - corpus.stored_urls(urls) | set(corpus.textless(urls)),
               "countries": wanted, "place": place,
               "validators": (partial(ats.etags, source.key), partial(ats.record_polls, source.key))}
        marked = source.key not in ATS_SOURCES
        if marked:
            most = float(cfg.get("max_age_hours") or DEFAULT_HARVEST_WINDOW_HOURS)
            since = read_since(marks.get(source.key), now=now, most=most, oldest=oldest)
            cfg.update(since=since, max_age_hours=max(most, (now - since).total_seconds() / 3600))
        begun, listed, new, elsewhere, described = monotonic(), 0, 0, 0, 0
        try:
            for batch in run_source(source, cfg, ats):
                listed += len(batch)
                with storing:
                    before = report.elsewhere
                    kept = _store(corpus, batch, report, wanted=wanted)
                    elsewhere += report.elsewhere - before
                described += _give_texts(corpus, kept)
                new += sum(fresh for _, _, fresh in kept)
        except Exception as exc:                                    # noqa: BLE001
            why = _said(exc)
            logger.warning("source %s stopped after %d listed, %d new, and is read back past this run next "
                           "time: %s", source.key, listed, new, why)
            report.source_failures[source.key] = why
            notes.update_one({"_id": source.key}, {"$set": {"stopped": why, "last_read": {
                "listed": listed, "new": new, "elsewhere": elsewhere}}}, upsert=True)
        else:
            notes.update_one({"_id": source.key}, {"$unset": {"stopped": ""}, "$set": {
                "last_read": {"listed": listed, "new": new, "elsewhere": elsewhere},
                **({"swept_at": now} if marked else {})}}, upsert=marked)
            if not listed:
                logger.warning("source %s returned nothing: down, or nothing in its window", source.key)
        with storing:
            report.links_by_source[source.key] = listed
            report.new_by_source[source.key] = new
            report.seconds_by_source[source.key] = round(monotonic() - begun, 1)
            report.links_found += listed
            report.new_jobs += new
            report.described += described

    with ThreadPoolExecutor(max_workers=len(shared)) as pool:
        list(pool.map(read, shared))
    logger.info("harvest: by source, listed/new in seconds: %s", {
        key: f"{report.links_by_source[key]}/{report.new_by_source[key]} in {report.seconds_by_source[key]}s"
        for key in sorted(report.links_by_source)})


def _ingest(corpus: CorpusRepository, links: Iterable[JobLink], report: CycleReport, *,
            wanted: frozenset[str] | None = None) -> int:
    """Each candidate deduped against the corpus, the survivors stored and given their texts; how many were
    new."""
    kept = _store(corpus, links, report, wanted=wanted)
    report.described += _give_texts(corpus, kept)
    return sum(fresh for _, _, fresh in kept)


def _store(corpus: CorpusRepository, links: Iterable[JobLink], report: CycleReport, *,
           wanted: frozenset[str] | None = None) -> list[tuple[int, JobLink, bool]]:
    """Each candidate deduped against the corpus and the survivors inserted; the jobs whose text is to be
    written (`_give_texts`), each with whether it is new. A posting in a country nobody picked (`wanted`,
    everybody's countries) is not stored: nobody's search would show it (`JobLink.picked`)."""
    kept: list[tuple[int, JobLink, bool]] = []
    links = list(links)
    stored = corpus.stored_urls(link.url for link in links)
    textless = corpus.textless(link.url for link in links
                               if link.url in stored and len(link.snippet) >= MIN_DESCRIPTION)
    for link in links:
        if not link.url:
            continue
        if link.closed:
            if link.url in stored and (found := corpus.find_duplicate(link.url)) is not None:
                corpus.mark_closed(found.job_id)
                report.closed += 1
            continue
        if not link.picked(wanted):
            report.elsewhere += 1
            continue
        if link.url in stored:
            # What `find_duplicate` would answer first, without asking again for each.
            report.duplicates["url"] = report.duplicates.get("url", 0) + 1
            if link.url in textless:
                kept.append((textless[link.url], link, False))
            continue
        duplicate = _held(corpus, link)
        if duplicate is not None:
            report.duplicates[duplicate.matched_on] = \
                report.duplicates.get(duplicate.matched_on, 0) + 1
            continue

        job_id = corpus.add(**link.as_corpus_row())
        if job_id is None:
            # Inserted by a concurrent path between the check and the insert. Not an error.
            report.duplicates["race"] = report.duplicates.get("race", 0) + 1
            continue
        kept.append((job_id, link, True))
    return kept


def _held(corpus: CorpusRepository, link: JobLink) -> DuplicateMatch | None:
    """The stored job a posting is, under its own address or another board's."""
    return corpus.find_duplicate(link.url, link.title, link.company, link.location,
                                 application_url=link.application_url)


def _give_texts(corpus: CorpusRepository, kept: Iterable[tuple[int, JobLink, bool]]) -> int:
    """The jobs `_store` kept given their texts and what else their boards said of them; how many were given
    their whole text. Written in `_store`, one board at a time, a job's text was 85% of storing it (13.5 of
    15.9 ms on a laptop) and every board waited for every other's: in production a job took 110 to 240 ms,
    Arbeitsagentur's pages 7.5 s where its site answers in 1.3, and its read never reached the end of a run's
    share (2026-12-16). A job is its own row once inserted: nothing of another board's is written to it."""
    described = 0
    for job_id, link, new in kept:
        if not new:
            # Stored before without its text, which its board now sends with its list: Workable's, stored
            # with their titles alone until its list was asked for their texts (2026-12-13).
            corpus.set_description(job_id, link.snippet)
            corpus.set_posting_metadata(job_id, employment_stated=link.employment or None,
                                        country=link.page_country)
            described += 1
            continue
        if link.snippet:
            # Sources supplying a usable snippet save a whole fetch per job, and proxy bandwidth with it.
            corpus.set_description(job_id, link.snippet)
            described += len(link.snippet) >= MIN_DESCRIPTION
        if link.page_country:
            corpus.set_posting_metadata(job_id, country=link.page_country)
        if link.application_url:
            corpus.set_application_url(job_id, link.application_url)
    return described


def _discover_ats_tokens(db, ats: AtsRepository) -> int:
    """Enrol company boards named by postings the corpus already holds. Returns how many are new.

    **The company list was a closed loop.** Tokens came only from hiring.cafe's `board_token`
    field, and hiring.cafe is queried with our users' keywords — so the boards we polled were the
    boards our existing users had already surfaced, and the ATS tier stayed as narrow as the corpus
    that seeded it. Sampled 2026-08-09: all 336 live tokens were software startups, on a platform
    where nine of seventeen enabled sources are ATS boards polling that list.

    Every other source carries the same signal in the posting URL and it was being discarded. A
    LinkedIn or Adzuna listing for an automotive company links to its Greenhouse board, and the
    token is in the link. Measured 2026-08-10 against the live corpus: 592 companies with an
    ATS-shaped URL, 171 of them boards nobody was polling — a 52% increase on the list, from rows
    already fetched and stored, with no request made.

    It runs over recent rows rather than the whole corpus because it is idempotent and the corpus
    only grows: a token found last week is already enrolled, and `add_tokens` ignores duplicates.

    Both of a posting's links, its own and where it is applied to (2026-11-06): a board's posting often
    sends its applicants to another company's board, and that link was never read. On the laptop's corpus
    the apply links named 29 boards not polled, a tenth more than the 291 that were. A LinkedIn posting
    is read only with an apply link: its own is LinkedIn's, and its guest page gives none (1 of 18,965
    had one). The ~40,000 a day it lists otherwise filled the row cap before any board's posting was read.
    """
    since = datetime.now(UTC) - timedelta(hours=ATS_DISCOVERY_LOOKBACK_HOURS)
    urls = [link for row in db[CorpusJob.COLLECTION].find(
        # A job somebody wrote in names whatever address they typed: not a board to enrol for everyone.
        {"first_seen_at": {"$gte": since}, "source": {"$ne": TYPED},
         "$or": [{"source": {"$ne": "linkedin"}}, {"application_url": {"$ne": None}}]},
        {"url": 1, "application_url": 1}, limit=ATS_DISCOVERY_MAX_ROWS)
        for link in (row.get("url"), row.get("application_url")) if link]

    pairs = tokens_from_urls(urls)
    if not pairs:
        return 0
    added = ats.add_tokens(pairs)
    if added:
        by_ats: dict[str, int] = {}
        for name, _token in pairs:
            by_ats[name] = by_ats.get(name, 0) + 1
        logger.info("harvest: %d new company board(s) from %d posting URLs %s",
                    added, len(urls), by_ats)
    return added


def _boards_by_name(db, ats: AtsRepository, read: Iterable[str], *, until: float) -> int:
    """Enrol the boards of the companies recent postings name, each looked for under its own name on every
    company board this run reads by name (`sources.ats.FETCHERS`). Returns how many are new.

    **Links alone left the list where the seed put it.** A board's own postings link only to that board,
    and LinkedIn's give no link to apply, so on the laptop links named one new board in three days
    (2026-11-03 to -06) while about 5,000 new companies a day arrived, nearly all on LinkedIn. Of 150 of
    them looked for by name, 16 had a board, listing 1,515 jobs, 131 in the harvest's three-day window,
    beside the 290 boards there were (2026-11-06).

    **A name is not a company,** so a board counts only when it lists a job one of that company's postings
    here is (`content_key`, the platform's own "same job"): "Unique" found a land-use firm on Personio and
    "ABF" a pharmacy. Of the 17 boards found by name alone, that kept 11, with 126 of the 131 recent jobs
    (the same 11 an hour later, by `content_key` itself: 131 of 136).

    A company is looked for once, board or not (`CompanyLookup`); one whose look-up failed is tried
    again next run. A company with a board stored already is not looked for, and neither is one only a
    board names: its board is that one. Newest first, until `until`; the rest waits for the next run.
    Not Workable: 16 requests at once got 490 refusals of 555, then one at a time was refused for hours
    (2026-11-02), and a guess there would cost the polls of its boards already known.
    """
    boards = [board for board in FETCHERS if board in read and board != "workable"]
    if not boards:
        return 0
    since = datetime.now(UTC) - timedelta(hours=ATS_DISCOVERY_LOOKBACK_HOURS)
    # Each company once, case and spacing aside: its name as the newest posting writes it, and its jobs.
    companies: dict[str, tuple[str, set[str]]] = {}
    for row in db[CorpusJob.COLLECTION].aggregate([
            {"$match": {"first_seen_at": {"$gte": since}, "company": {"$nin": [None, ""]},
                        "source": {"$nin": [TYPED, *sorted(ATS_SOURCES)]}}},
            {"$sort": {"first_seen_at": -1}}, {"$limit": ATS_DISCOVERY_MAX_ROWS},
            {"$group": {"_id": "$company", "titles": {"$addToSet": "$title"},
                        "newest": {"$max": "$first_seen_at"}}},
            {"$sort": {"newest": -1, "_id": 1}}]):
        key = " ".join(row["_id"].split()).casefold()
        name, jobs = companies.setdefault(key, (row["_id"].strip(), set()))
        jobs.update(content_key(title, name) for title in row["titles"])
    known = ats.known_tokens()
    waiting = ats.not_looked_up(company for company in companies if known.isdisjoint(spellings(company)))

    def look(company: str) -> tuple[dict[tuple[str, str], str], list[str]] | None:
        """The boards listing one of this company's jobs, and what failed; `None` once time is up, so a
        company begun is asked again whole: a request goes past `until`, never a company's fourteen."""
        name, jobs = companies[company]
        named, failed = {}, []
        for board in boards:
            for token in spellings(company):
                if monotonic() >= until:
                    return None
                try:
                    listed = FETCHERS[board](token)[0] or []
                except Exception as exc:  # noqa: BLE001 - counted below, and asked again next run
                    # A board refusing this name ("HTTP 403") has answered: none we can read. A 429, a 5xx or
                    # no answer has not. Recruitee refused one company a 403 three runs running (2026-11-06).
                    if isinstance(exc, RuntimeError) and re.fullmatch(r"HTTP 4(?!29)\d\d", str(exc)):
                        continue
                    failed.append(f"{board} {exc if isinstance(exc, RuntimeError) else type(exc).__name__}")
                    continue
                if jobs & {content_key(job.title, name) for job in listed} - {None}:
                    named[(board, token)] = name
        return named, failed

    by_ats: Counter[str] = Counter()
    failed: Counter[str] = Counter()
    asked = added = 0
    with ThreadPoolExecutor(ATS_LOOKUP_AT_ONCE) as pool:
        for company, answer in zip(waiting, pool.map(look, waiting), strict=True):
            if answer is None:
                continue
            named, errors = answer
            # Stored as each is answered, so a run stopped short keeps what it found.
            added += ats.add_tokens(named, names=named)
            by_ats.update(board for board, _token in named)
            failed.update(errors)
            if not errors:
                ats.looked_up([company])
            asked += 1

    if failed:
        logger.warning("harvest: looking for company boards by name failed %d time(s) %s; those companies "
                       "are asked again next run", sum(failed.values()), dict(failed))
    logger.info("harvest: %d of %d companies looked for by name on %d ATS, %d new board(s) %s; %d wait "
                "for the next run", asked, len(waiting), len(boards), added, dict(by_ats),
                len(waiting) - asked)
    return added
