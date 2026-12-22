"""The daily email: once a day, at their own morning, the new jobs on their Jobs page since the last one, to
every account on the list (owner, 2026-12-22: "daily messages about jobs to people that have signed up, even
on the free plan"). Until then only the alerts of a paid plan that ticked it sent one. It lists what their
Jobs page lists (`libs.matching.their_jobs`), so a free account's has each job when its page does, a week
late, never sooner.

One a day at most, since every email shares the mailbox's daily cap with sign-up mail (owner, 2026-11-01), and
none when nothing is new. Queued by the notifier's sweep (`dispatch`), not by a clock of its own, and sent by
its `notify` lane (`send`). Left in one tap or in Settings (`libs.mail.unsubscribe`).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from pymongo.database import Database

from libs import limits, settings
from libs.corpus.boards import board_name
from libs.db import now
from libs.db.models import User
from libs.mail import DigestJob, EmailSender, MailError, digest_email, send_within_cap, unsubscribe
from libs.matching import their_jobs
from libs.membership import delay_hours
from libs.notify import site_url
from libs.queue import enqueue

logger = logging.getLogger(__name__)

# The most jobs one email lists, the best first. The rest are a tap away on their Jobs page, which it links.
DIGEST_LIMIT = 20


def on_list() -> dict:
    """The accounts the daily email and the request for a review go to, as a filter on `users`."""
    return {"status": "active", "unsubscribed_at": None}


def due(timezone: str | None, sent_at: datetime | None, hour: int, *, moment: datetime | None = None) -> bool:
    """Whether an account's email is due: past `hour` in their day, and none sent yet today."""
    moment = moment or now()
    if moment.astimezone(ZoneInfo(timezone or "UTC")).hour < hour:
        return False
    return sent_at is None or sent_at < limits.midnight(timezone, moment)


def dispatch(db: Database) -> int:
    """Queue the email of everybody on the list whose is due; how many. On the notifier's sweep, ten seconds
    apart, so it reads only the two fields `due` needs; the `digest` dedup key keeps it to one waiting."""
    hour = int(settings.get(db, "email_digest_hour"))
    moment = now()
    queued = 0
    for row in db[User.COLLECTION].find(on_list(), {"timezone": 1, "email_digest_at": 1}):
        if due(row.get("timezone"), row.get("email_digest_at"), hour, moment=moment) and enqueue(
                db, "notify", row["_id"], payload={"digest": True}, dedup_key="digest") is not None:
            queued += 1
    return queued


def compose(db: Database, user: User, since: datetime) -> tuple[str, str, str, int] | None:
    """Subject, text, HTML and how many jobs it lists, of the email of what reached their Jobs page since
    `since`; None when nothing did. A job reaches a page that waits (`libs.membership.delay_hours`) that long
    after its text is read, so the jobs read that long before `since` are the ones new to it."""
    wait = timedelta(hours=delay_hours(db, user))
    matches = their_jobs(db, user, described_since=since - wait)
    if not matches:
        return None
    shown = [DigestJob(title=match.job.title or "A new job",
                       where=" · ".join(filter(None, (match.job.company, match.job.location))),
                       board=board_name(match.job.source or ""), words=match.words,
                       url=site_url(f"/jobs?job={match.job.id}"))
             for match in matches[:DIGEST_LIMIT]]
    subject, text, html = digest_email(shown, total=len(matches), site=site_url("/jobs"),
                                       unsubscribe=unsubscribe.page_link(user.id),
                                       settings=site_url("/settings"))
    return subject, text, html, len(shown)


def send(db: Database, mailer: EmailSender, user: User) -> int:
    """Email what reached their Jobs page since the last one (a day, the first time); how many jobs it listed.
    Nothing new, nothing is sent. Marked sent either way, so a failure costs one day, not a retry a minute."""
    since = user.email_digest_at or now() - timedelta(days=1)
    db[User.COLLECTION].update_one({"_id": user.id}, {"$set": {"email_digest_at": now()}})
    made = compose(db, user, since)
    if made is None:
        logger.info("daily email: nothing new for %s since %s", user.id, since.isoformat())
        return 0
    subject, text, html, listed = made
    try:
        send_within_cap(db, mailer, user.email, subject, text, purpose="digest", html=html,
                        headers=unsubscribe.headers(user.id))
    except MailError:
        logger.warning("daily email: the one to %s did not go; tomorrow's will try again", user.id,
                       exc_info=True)
        return 0
    logger.info("daily email: sent %s %d job(s)", user.id, listed)
    return listed
