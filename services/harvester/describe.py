"""Fill in the descriptions the listing APIs did not give us."""
from __future__ import annotations

import logging
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass, field
from itertools import zip_longest
from time import monotonic
from urllib.parse import urlsplit

from libs.corpus.freshness import PlatformWindows
from libs.corpus.postings import Posting, ProxyUnusable, fetch_job
from libs.corpus.repository import DESCRIBE_MAX_FAILURES, UNANSWERED_FOR, CorpusRepository
from libs.db import now
from libs.db.models import CorpusJob
from libs.obs import audit

logger = logging.getLogger(__name__)

# How many rows one pass will fetch.
SHARED_LIMIT = 200


@dataclass
class DescribeReport:
    """What one pass did, and why it failed where it did."""

    attempted: int = 0
    described: int = 0
    still_thin: int = 0
    metadata_written: int = 0
    outcomes: dict[str, int] = field(default_factory=dict)
    # Set when the pass stopped because the proxy refused: out of traffic, bad credentials, down.
    proxy_error: str | None = None
    # Postings that answered "no longer accepting applications".
    closed: int = 0
    # Postings given up on after DESCRIBE_MAX_FAILURES consecutive unreadable fetches. The number
    # worth watching: it is proxy spend the platform will never make again.
    abandoned: int = 0
    # Postings the board would not answer for, every try. Asked again next pass, never abandoned.
    throttled: int = 0

    @property
    def hit_rate(self) -> float:
        return self.described / self.attempted if self.attempted else 0.0


def describe_pending(corpus: CorpusRepository, client, *, linkedin: bool | None = None,
                     in_session: bool | None = None,
                     limit: int | None = SHARED_LIMIT,
                     budget_seconds: float | None = None,
                     windows: PlatformWindows | None = None,
                     workers: int = 1, quiet: bool = False,
                     refusing: set[str] | None = None) -> DescribeReport:
    """Fetch and store descriptions for corpus rows that are still thin, `workers` pages at a time, one page
    of a site at a time and the sites taking turns. LinkedIn's come from the proxy's addresses, one each.

    `limit` of `None` is every row waiting; `budget_seconds` is then what bounds the pass.
    `windows` is the operator's delivery window (`freshness.platform_windows`). A posting past it cannot
    reach anybody, so fetching its text is bandwidth spent on a row no Jobs page will show.

    Pages are fetched in parallel and written one at a time, here: the fetch is the slow part (a
    second or more each through the site proxy, measured 2026-11-02), and the writes stay in order.
    `quiet` leaves the summary to the caller, which runs this every half minute (`describer`); what went
    wrong is said all the same. `refusing` is the sites that refused us, which this adds to: a caller that
    passes the same set again leaves their jobs alone, asked again only once it empties the set.
    """
    report = DescribeReport()
    # A site that refused a page refuses the next, behind its one wall: its other jobs wait for the next
    # pass, not each asked and refused in turn, which kept the wall up (2026-12-07: every waiting Workday job
    # asked every run, each refused in 0.1 s; 325 of 709 in two days read more than an hour late). One a day
    # unanswered counts as refused with it, so it still leaves the queue (`UNANSWERED_FOR`). The site that
    # answers, never its family: every Workday company has a site and a wall of its own, and taken as one
    # board the first to refuse ended the pass for every other, the ones answering among them (server_db,
    # 2026-12-09: 44 of the 692 found in a day read and 458 given up, where 371 of 390 were read before).
    refusing = set() if refusing is None else refusing
    jobs = _sites_in_turn([job for job in corpus.awaiting_description(
        limit=limit or 0, linkedin=linkedin, in_session=in_session, windows=windows)
        if site(job) not in refusing])
    deadline = None if budget_seconds is None else monotonic() + budget_seconds
    refused = threading.Event()
    # As many pages in a row as there are readers, each refused on every try and every address: LinkedIn
    # is out of allowance for now, and asking on would spend what the next pass needs (measured
    # 2026-11-02: past it, 880 of 991 tries were refused; 25 minutes later, 10 of 12 were read).
    busy, lock, in_a_row = threading.Event(), threading.Lock(), [0]
    # A site's one reader: several sites are read at once, never one site by several.
    turns: dict[str, threading.Lock] = {}

    def fetch(job: CorpusJob) -> tuple[Posting | ProxyUnusable, dict[str, int]] | None:
        with nullcontext() if job.source == "linkedin" else turns.setdefault(site(job), threading.Lock()):
            return read(job)

    def read(job: CorpusJob) -> tuple[Posting | ProxyUnusable, dict[str, int]] | None:
        """The page and how it went, or `None` when the pass is out of time, the proxy refused, or the
        job's site is refusing everything."""
        if (refused.is_set() or busy.is_set() or site(job) in refusing
                or (deadline is not None and monotonic() >= deadline)):
            return None
        outcomes: dict[str, int] = {}
        try:
            posting = fetch_job(job.url, client=client, snippet=job.description or "",
                                title=job.title or "", stats=outcomes)
        except ProxyUnusable as exc:
            # The credential is the problem, not this job, and no other job will fare better.
            refused.set()
            return exc, outcomes
        with lock:
            in_a_row[0] = in_a_row[0] + 1 if posting.get("throttled") else 0
            # LinkedIn's allowance spent: no LinkedIn page will fare better. A board's refusal says nothing
            # of the next page, another board's, and stopped every board's text after one Workday refusal
            # (2026-12-01).
            if linkedin is not False and in_a_row[0] >= max(workers, 1):
                busy.set()
            if posting.get("throttled") and job.source != "linkedin":
                refusing.add(site(job))
        return posting, outcomes

    skipped = 0
    with ThreadPoolExecutor(max_workers=max(workers, 1)) as pool:
        for job, fetched in zip(jobs, pool.map(_alone(fetch), jobs), strict=True):
            if fetched is None:
                if site(job) in refusing and job.first_seen_at < now() - UNANSWERED_FOR:
                    _store(corpus, job, Posting(throttled=True), report)
                else:
                    skipped += 1
                continue
            posting, outcomes = fetched
            for key, count in outcomes.items():
                report.outcomes[key] = report.outcomes.get(key, 0) + count
            if isinstance(posting, ProxyUnusable):
                report.proxy_error = str(posting)
                logger.warning("describe: stopping, the proxy refused: %s", posting)
                continue
            report.attempted += 1
            _store(corpus, job, posting, report)

    if skipped and busy.is_set():
        logger.warning("describe: stopping at %d of %d, every try refused for %d page(s) in a row — "
                       "the rest are first in line next run", report.attempted, len(jobs), in_a_row[0])
    elif skipped and refusing and not quiet:
        logger.info("describe: %d of %d left for the next run: %d site(s) refused us, %s", skipped, len(jobs),
                    len(refusing), ", ".join(sorted(refusing)[:5]))
    elif skipped and not report.proxy_error and not quiet:
        logger.info("describe: stopping at %d of %d, the pass is out of time — the rest are "
                    "first in line next run", report.attempted, len(jobs))
    if quiet:
        return report
    logger.info("describe: %d attempted, %d described, %d still thin, %d throttled — %s",
                report.attempted, report.described, report.still_thin, report.throttled,
                report.outcomes)
    audit(logger, "harvest.describe", attempted=report.attempted, described=report.described,
          still_thin=report.still_thin, abandoned=report.abandoned, throttled=report.throttled,
          linkedin=linkedin, outcomes=report.outcomes)
    return report


def site(job: CorpusJob) -> str:
    return urlsplit(job.url or "").netloc


def _sites_in_turn(jobs: list[CorpusJob]) -> list[CorpusJob]:
    """Each site's jobs in their order, the sites taking turns, so the readers are spread over the sites."""
    by_site: dict[str, list[CorpusJob]] = defaultdict(list)
    for job in jobs:
        by_site[site(job)].append(job)
    return [job for turn in zip_longest(*by_site.values()) for job in turn if job is not None]


def _alone(read):
    """`read`, a page it raises on handed back as that page's failure (`_unreadable`), not raised out of the
    pool: raised, it lost every page read after it in the pass, and LinkedIn's newest page, read first, would
    have failed every round after it (2026-12-14)."""
    def reading(job: CorpusJob):
        try:
            return read(job)
        except Exception as exc:  # noqa: BLE001 - one page's failure, said by `_unreadable`
            return Posting(unreadable=exc), {}
    return reading


def _store(corpus: CorpusRepository, job: CorpusJob, posting: Posting, report: DescribeReport) -> None:
    """What one page said, written to the shared corpus."""
    if (exc := posting.get("unreadable")) is not None:
        _unreadable(corpus, job, exc, report)
        return
    if posting.get("accepting") is False:
        # The one fetch we were always going to make is also the one that can tell us the
        # posting is dead — so this costs nothing and stops every later stage paying for it.
        corpus.mark_closed(job.id)
        report.closed += 1
        return

    if posting.get("throttled"):
        # Every try was refused or failed in transit: that says nothing about the posting, so it
        # is not counted against it. Counting it abandoned live jobs whenever LinkedIn was busy.
        # Until a day has gone by with none (`UNANSWERED_FOR`).
        report.throttled += 1
        if job.first_seen_at < now() - UNANSWERED_FOR:
            _failed(corpus, job, report)
        return

    # Metadata is worth keeping even when the description came back thin: the card and filter read it.
    if corpus.set_posting_metadata(
            job.id, applicants=posting["applicants"],
            applicants_caption=posting.get("applicants_caption"),
            reposted=posting["reposted"],
            workplace=posting["workplace"], posted_at=posting["posted_at"],
            employment_stated=posting.get("employment"), country=posting.get("country")):
        report.metadata_written += 1

    if posting["application_url"] and not job.application_url:
        # Both the link the user needs at apply time and the strongest cross-source dedup key there is.
        corpus.set_application_url(job.id, posting["application_url"])

    text = posting.description
    if len(text) > len(job.description or ""):
        corpus.set_description(job.id, text)
        corpus.clear_describe_failures(job.id)
        report.described += 1
        return
    # The page gave us nothing better than we already had. Counted on the row, because a
    # describer with no memory asks the same dead posting again every pass, forever.
    report.still_thin += 1
    _failed(corpus, job, report)


def _unreadable(corpus: CorpusRepository, job: CorpusJob, exc: Exception, report: DescribeReport) -> None:
    """A page this could not read: counted in the outcomes, the first of a pass said with its traceback, and
    counted against its job only a day after it was found, as no answer is. The fault is the reader's, not the
    posting's: counted at once, one fault in the reader would give up every job it met in two passes."""
    report.outcomes["unreadable"] = report.outcomes.get("unreadable", 0) + 1
    if report.outcomes["unreadable"] == 1:
        logger.warning("describe: %s could not be read, left for the next pass", job.url, exc_info=exc)
    if job.first_seen_at < now() - UNANSWERED_FOR:
        _failed(corpus, job, report)


def _failed(corpus: CorpusRepository, job: CorpusJob, report: DescribeReport) -> None:
    """One more failed read, and the job given up on at `DESCRIBE_MAX_FAILURES`."""
    failures = corpus.record_describe_failure(job.id)
    if failures >= DESCRIBE_MAX_FAILURES:
        report.abandoned += 1
        logger.warning("describe: giving up on %s after %d failed reads — it will not be "
                       "described again", job.url, failures)
