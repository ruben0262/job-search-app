"""One-shot harvest entrypoint."""
from __future__ import annotations

import argparse
import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from time import monotonic

from libs import fit
from libs.corpus.mapcount import recount
from libs.corpus.terms import catch_up
from libs.db import database, ensure_schema
from libs.obs import configure
from libs.secrets import install
from libs.settings import (
    HARVEST_SOURCES,
    TERMS_BUDGET_SECONDS,
    freshness_hours,
    queries_per_cycle,
    read_everywhere,
    results_per_query,
    snapshot,
)
from libs.tenant.repository import TenantRepository
from services.harvester.cycle import harvest_lock, run_cycle
from services.harvester.linkedin import run_pass as run_linkedin
from services.harvester.source_config import build_source_configs

logger = logging.getLogger("harvester")


def _configure_logging(verbose: bool) -> None:
    """One rotating file plus the console (`libs.obs`)."""
    configure("harvester", level="DEBUG" if verbose else "INFO")


def source_configs_for(db) -> dict[str, dict]:
    """What every board is asked this cycle, from the union of active users' configs (never from one
    person's) and the operator's per-board settings. Also what `check_sources.py` asks them."""
    # Read once and asked of that: each of these asked the database for itself, a board at a time, about
    # 115 questions a run for what one answers (as `/admin/sources` found on 2026-11-03).
    stored = snapshot(db)
    return build_source_configs(
        TenantRepository(db).active_configs(),
        freshness={name: freshness_hours(stored, name) for name in HARVEST_SOURCES},
        results={name: results_per_query(stored, name) for name in HARVEST_SOURCES
                 if results_per_query(stored, name)},
        # Adzuna's calls a run, the one source metered by the call.
        queries={name: calls for name in HARVEST_SOURCES if (calls := queries_per_cycle(stored, name))},
        everywhere=read_everywhere(stored))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one shared harvest cycle.")
    parser.add_argument("--linkedin", action="store_true",
                        help="run the LinkedIn pass alone, then stop")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    _configure_logging(args.verbose)
    # Every path, the cycle's own LinkedIn pass included: the site proxy's address carries a password.
    install()
    ensure_schema()

    if args.linkedin:
        _run_linkedin_pass()
        _find_words()
        return 0

    with ThreadPoolExecutor(max_workers=1) as beside:
        # LinkedIn beside the boards, not after them: it goes out through the site proxy and they go direct,
        # so neither waits on the other and each has the tick's whole budget. The words come after both.
        beside.submit(_run_linkedin_pass)
        code = _run_shared()
    _find_words()
    _count_map()
    return code


def _run_shared() -> int:
    """The shared cycle: every board but LinkedIn."""
    try:
        db = database()
        source_configs = source_configs_for(db)
        logger.info("harvest: %d sources enabled", len(source_configs))
        report = run_cycle(db, source_configs=source_configs)
    except Exception:
        logger.exception("harvest cycle failed")
        return 1

    if report.skipped_locked:
        # Not a failure: a 15-minute timer meeting an occasionally slower cycle is the design.
        logger.info("skipped — another cycle holds the lock")
        return 0

    # Each failure was said as it happened (`cycle._gather`).
    logger.info("cycle complete: %d links, %d duplicates, %d new, %d source failures",
                report.links_found, report.duplicates_total, report.new_jobs, len(report.source_failures))
    return 0


def _run_linkedin_pass() -> None:
    """The LinkedIn pass: every country somebody picked, every job in it stored. Their texts are read by
    `services.harvester.describer`, all the time."""
    try:
        report = run_linkedin(database())
        logger.info("linkedin: %d place(s), %d request(s), %d job(s) listed, %d new",
                    report.swept_places, report.sweep_requests, report.swept, report.new_jobs)
    except Exception:
        logger.exception("the LinkedIn pass failed; the shared harvest was unaffected")


def _find_words() -> None:
    """Each account's new words into the vocabulary, and looked for in the postings already stored
    (`libs.corpus.terms`), under the harvest's lock so one pass at a time writes them. A new posting's words
    are found as its text is stored. A failure costs speed, not jobs: matching reads a word not looked for
    yet with a regex. Then, in what is left of the same budget, the fit score's features for postings stored
    without them (`libs.fit.catch_up`): one clock for the step, not two."""
    try:
        db = database()
        with harvest_lock(db) as acquired:
            if acquired:
                deadline = monotonic() + TERMS_BUDGET_SECONDS
                catch_up(db)
                fit.catch_up(db, deadline=deadline)
            else:
                logger.info("terms: another harvest holds the lock; its own pass will find the words")
    except Exception:
        logger.exception("finding the words in the postings failed; matching reads them the slow way")


def _count_map() -> None:
    """The world map's count of every job it shows, once a run (`libs.corpus.mapcount`). A failure leaves the
    map showing the last one."""
    try:
        clock = monotonic()
        kept = recount(database())
        logger.info("map: %d jobs counted in %d countries in %.1f s", sum(kept.countries.values()),
                    len(kept.countries), monotonic() - clock)
    except Exception:
        logger.exception("counting the map failed; it shows the last count")


if __name__ == "__main__":
    sys.exit(main())
