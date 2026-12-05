"""When a posting can still reach somebody: one rule, read by everything that asks."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from libs import settings
from libs.settings import PLATFORM_TICK_MIN

# A posting time at midnight is a date, not a time, and so is none at all: a board that gives only a day.
DATE_ONLY = {"$or": [{"$eq": [{"$ifNull": ["$posted_at", None]}, None]},
                     {"$eq": ["$posted_at", {"$dateTrunc": {"date": "$posted_at", "unit": "day"}}]}]}


@dataclass(frozen=True)
class PlatformWindows:
    """The operator setting every account's filters are built from: the job shelf life.

    Identical for every account by definition — it is a platform setting — and `filters_for` read it
    from the database **once per account**. In a loop over every account that is N queries returning the
    same answer. Measured at fifty accounts: 351 queries for one health check.

    Read once with `platform_windows` and passed down. Not a cache: nothing is stored and nothing
    expires, so there is no second copy to go stale (CLAUDE.md §1).
    """

    max_age_hours: int


def platform_windows(session) -> PlatformWindows:
    """Read the platform-wide filter settings once, for a caller about to loop over accounts."""
    return PlatformWindows(max_age_hours=int(settings.get(session, "job_max_age_hours")))


def showable(windows: PlatformWindows, *, now: datetime | None = None) -> dict:
    """Whether a posting is still young enough to reach somebody: the Jobs page's rule
    (`libs.tenant.filters`), and so the text queue's (`repository.awaiting_description_conditions`), the
    words search's (`libs.corpus.terms`) and the admin's (`libs.ops`). One rule, because a second one
    disagreed: the text queue read LinkedIn's date-only time as midnight, so every LinkedIn job still
    without its text left the queue at midnight UTC, one listed at 23:50 included (2026-11-05).

    One window for every board, the operator's job shelf life. Each board had a floor of its own until
    2026-12-05 (`min_age_hours`, at most a week), for a shelf life of hours: at six, fifteen of seventeen
    boards had nothing to show (2026-08-09). Under a shelf life of weeks no floor reached past it, so they
    went (owner: "I'd still keep jobs around, but we can remove it if its useless"). A shelf life set under a
    week again would bring that back.

    The second half is about which clock to read. Most sources report a real posting time and are
    judged on it. A few report a date only — every `posted_at` at midnight — so by mid-morning
    their whole catalogue looks half a day old however fresh it is. Those are judged on
    `first_seen_at` instead, which is trustworthy here because the harvest runs every fifteen
    minutes and every ATS token is polled every cycle: when we first saw a posting is a better
    statement about its age than a date stamped to midnight.
    """
    reference = now or datetime.now(UTC)
    cutoff = reference - timedelta(hours=windows.max_age_hours)
    # Judge a date with no time, and a posting with none, on when we found it.
    clock = {"$cond": [DATE_ONLY, "$first_seen_at", "$posted_at"]}
    # The rule above is computed per posting, so no index can narrow by it. Said plainly as well, the
    # bound it implies is what the words index reads by (`open_terms_newest`), newest first, and stops.
    # Without it, at 1.5 million postings a match read every one with a person's words, up to 586,000,
    # and took 199 s (2026-11-04).
    since = candidate_since(windows.max_age_hours, now=reference)
    return {"$and": [{"first_seen_at": {"$gte": since}}, {"$expr": {"$gte": [clock, cutoff]}}]}


def shelf_life(windows: PlatformWindows) -> int:
    """How long a job stays on a Jobs page, in hours, by `showable`'s rule: the operator's job shelf life
    (Admin → Settings), for every board alike since 2026-12-05. What "Any time" reads back to. The shortest
    went with the line that said it (owner, 2026-12-05)."""
    return windows.max_age_hours


def candidate_since(max_age_hours: int, *, now: datetime) -> datetime:
    """The oldest a posting can have been found and still be anybody's candidate: the shelf life
    (`showable`), and a day to spare for a board whose clock runs ahead of ours. Nothing older is matched,
    so nothing older is searched for a new word (`libs.corpus.terms`)."""
    return now - timedelta(hours=max_age_hours + 24)


def read_since(read_at: datetime | None, *, now: datetime, most: float, oldest: datetime) -> datetime:
    """From when a list is read this run (a LinkedIn place, a board): its last read to the end and one run
    before it, so a job listed at the edge of one read is inside the next, however long ago that was, as far
    back as `oldest` (`candidate_since`); `most` hours, the operator's window, for a list never read whole."""
    if read_at is None:
        return now - timedelta(hours=most)
    return max(oldest, read_at.replace(tzinfo=read_at.tzinfo or UTC) - timedelta(minutes=PLATFORM_TICK_MIN))
