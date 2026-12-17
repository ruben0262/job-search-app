"""Job texts, read all the time, beside the 15-minute run that lists the jobs: LinkedIn's (owner, 2026-11-05),
and every board's but Workday's (owner, 2026-12-13: "we should start it as soon as possible, without limits").

The run (`services.harvester.linkedin`) lists every picked country and stores what is new. This reads each
waiting job's text from then on, newest first, a round at a time, as many pages at once as the proxy has
addresses (`proxy_exits`). Read inside the run before, it had 11 minutes of every 15, after the lists, and
the first connection the proxy refused stopped it for the run: about four texts a run while 13,800 waited.

- Between rounds it looks again for newer jobs, which go first. It reads while a run lists too: it waited
  for each sweep until 2026-12-04, idle 140 of 480 daytime minutes, while the jobs waiting grew to 14,046.
- After a round that read nothing it rests `LINKEDIN_REST_SECONDS`: nothing waiting, LinkedIn refusing every
  try, or the proxy down. The last two are said.
- One line every `PLATFORM_TICK_MIN`, what was read and what was refused, rather than one a round.
- The boards' texts in a loop of their own (`read_boards`), straight to each site, `TEXT_SITES_AT_ONCE` sites
  at once and one page of each. Read by the run before, after its boards' half, half of Greenhouse's waited
  25 minutes and one in ten of SmartRecruiters' 56 (production, 2026-12-13). Workday's are read with its
  lists, in the session that opens its details (`IN_ITS_LISTS_SESSION`).

    python -m services.harvester.describer
"""
from __future__ import annotations

import logging
import os
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from time import monotonic

from libs import fit
from libs.corpus.freshness import platform_windows
from libs.corpus.repository import CorpusRepository
from libs.corpus.site_limits import LINKEDIN_REST_SECONDS, LINKEDIN_ROUND, TEXT_SITES_AT_ONCE
from libs.db import database
from libs.obs import configure
from libs.proxy import ENV as PROXY_ENV
from libs.proxy import site_proxy
from libs.secrets import install, redacting
from libs.settings import PLATFORM_TICK_MIN, proxy_exits
from libs.titlemodel import Model
from services.harvester.describe import DescribeReport, describe_pending
from services.harvester.fetch import make_shared_client, make_site_client
from services.harvester.governor import linkedin_enabled

logger = logging.getLogger(__name__)



@dataclass
class Tally:
    """What the rounds since the last line did."""

    rounds: int = 0
    attempted: int = 0
    described: int = 0
    outcomes: Counter = field(default_factory=Counter)
    since: float = field(default_factory=monotonic)

    def add(self, report: DescribeReport) -> None:
        self.rounds += 1
        self.attempted += report.attempted
        self.described += report.described
        self.outcomes.update(report.outcomes)


def run_round(db) -> DescribeReport | None:
    """Up to `LINKEDIN_ROUND` of the newest LinkedIn jobs waiting for their text, or `None` when none can be
    read now: LinkedIn switched off, or no proxy."""
    if not linkedin_enabled() or (proxy := site_proxy()) is None:
        return None
    with redacting(proxy), make_site_client(proxy) as client:
        report = describe_pending(CorpusRepository(db), client, linkedin=True, limit=LINKEDIN_ROUND,
                                  windows=platform_windows(db), workers=proxy_exits(db), quiet=True)
    if report.proxy_error:
        logger.error("describer: the site proxy refused every try, so the round stopped: %s",
                     report.proxy_error[:200])
    return report


def read_boards(db, refusing: set[str]) -> DescribeReport:
    """Every waiting text but LinkedIn's and Workday's, newest of each site first. A site that refused is
    left alone while it is in `refusing`, which `run` empties once a tick: asked once a run, as before."""
    with make_shared_client() as client:
        return describe_pending(CorpusRepository(db), client, linkedin=False, limit=None,
                                windows=platform_windows(db), workers=TEXT_SITES_AT_ONCE, quiet=True,
                                refusing=refusing)


def run(db, *, rounds: int | None = None, sleep=time.sleep, boards: bool = False) -> None:
    """Round after round, resting after one that read nothing: LinkedIn's (`run_round`), or the boards'
    (`read_boards`). `rounds` ends it, for a test."""
    tally, refusing = Tally(), set()
    while rounds is None or rounds > 0:
        try:
            report = read_boards(db, refusing) if boards else run_round(db)
        except Exception:
            logger.exception("describer: a round failed; resting, then going on")
            report = None
        if report is not None:
            tally.add(report)
        if report is None or not report.described:
            sleep(LINKEDIN_REST_SECONDS)
        if monotonic() - tally.since >= PLATFORM_TICK_MIN * 60:
            _say(db, tally, boards=boards)
            tally, refusing = Tally(), set()
        rounds = None if rounds is None else rounds - 1


def _say(db, tally: Tally, *, boards: bool = False) -> None:
    """The line a tick: what was read, why the rest was not, and how many still wait."""
    waiting = CorpusRepository(db).count_awaiting_description(
        linkedin=not boards, windows=platform_windows(db))
    logger.info("describer%s: %d text(s) read of %d tried in %d round(s), %d waiting — %s",
                " (boards)" if boards else "", tally.described, tally.attempted, tally.rounds, waiting,
                dict(tally.outcomes))


# Where the title model's files are: the image says (`deploy/docker/Dockerfile.harvester`). Not set on a
# machine without them, where scores go by their four signals.
TITLE_MODEL = "TITLE_MODEL"


def title_model() -> Model | None:
    """The title model, loaded, or None, said, where it is not here or does not load."""
    if not (folder := os.environ.get(TITLE_MODEL)):
        logger.warning("describer: no title model here (%s is not set), so scores go without it", TITLE_MODEL)
        return None
    try:
        model = Model(folder)
    except Exception:
        logger.exception("describer: the title model in %s did not load, so scores go without it", folder)
        return None
    if model.references is None:
        logger.error("describer: the title model in %s has no reference titles' vectors, so scores go "
                     "without it (python -m libs.titlemodel makes them)", folder)
        return None
    return model


def titles(db, model: Model, *, sleep=time.sleep) -> None:
    """The title model's part of a score, made for every person and posting waiting for theirs
    (`libs.fit.liken`), newest posting first, for as long as this runs. A thread of its own, so a board that
    is slow to answer holds no score up; and here because this is the one process that stays up beside the
    texts, so the model's memory is held once. A round lasts and rests as long as a LinkedIn round rests: one
    clock, not two."""
    while True:
        try:
            made = fit.liken(db, model, deadline=monotonic() + LINKEDIN_REST_SECONDS)
        except Exception:
            logger.exception("describer: a round of the title model failed; scores go without it meanwhile")
            made = 0
        if not made:
            sleep(LINKEDIN_REST_SECONDS)


def main() -> int:
    configure("describer")
    # The site proxy's address carries a password, and a traceback would carry it.
    install()
    db = database()
    if not linkedin_enabled():
        logger.warning("describer: LinkedIn is switched off (HARVEST_LINKEDIN_DISABLED), so no text is read")
    elif site_proxy() is None:
        logger.warning("describer: %s is not set, so no LinkedIn text is read", PROXY_ENV)
    # Loaded before anything reads a text, so the moment it takes most memory is not one the reading shares.
    model = title_model()
    threading.Thread(target=run, args=(db,), kwargs={"boards": True}, name="boards", daemon=True).start()
    if model is not None:
        threading.Thread(target=titles, args=(db, model), name="titles", daemon=True).start()
    run(db)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
