"""The request for a review: one email, three days after somebody finishes setting up, asking for an honest
review of Mahoraga on Trustpilot (owner, 2026-12-22). Sent only while Admin → Emails has it on
(`review_email`), which is off until the owner has read the email; to everybody on the list
(`libs.mail.daily.on_list`), once.

Nothing is offered for a review: Trustpilot's rules forbid it ("You shouldn't provide incentives like
discounts ... when asking for reviews", Guidelines for Businesses), and remove the reviews it finds were paid
for. Asked of everybody alike, never only of those who seem happy, as those rules also ask.

Sent at the time of day they finished setting up, three days on: a time they were using the site, and seldom
the morning the daily email goes. Queued by the notifier's sweep (`dispatch`), sent by its `notify` lane
(`send`).
"""
from __future__ import annotations

import logging
from datetime import timedelta

from pymongo.database import Database

from libs import settings
from libs.db import now
from libs.db.models import User
from libs.legal import OPERATOR
from libs.mail import EmailSender, MailError, review_email, send_within_cap, unsubscribe
from libs.mail.daily import on_list
from libs.notify import site_url
from libs.queue import enqueue_many

logger = logging.getLogger(__name__)

# How long after they finish setting up they are asked: long enough to have used it (owner, 2026-12-22: "after
# 3 days").
ASK_AFTER = timedelta(days=3)
# Where a review is written, and the name Trustpilot lists the app under: its maker's (`OPERATOR`), as
# Trustpilot spells it ("Rate Flow Solutions"), so the email names what the page shows.
REVIEW_URL = "https://www.trustpilot.com/evaluate/flow-solutions.xyz"
LISTED_AS = "Flow Solutions"


def dispatch(db: Database) -> int:
    """Queue the request of everybody on the list who finished setting up `ASK_AFTER` ago and was never asked,
    while it is switched on; how many."""
    if not int(settings.get(db, "review_email")):
        return 0
    due = db[User.COLLECTION].distinct("_id", {**on_list(), "review_asked_at": None,
                                               "onboarding_completed_at": {"$lte": now() - ASK_AFTER}})
    return len(enqueue_many(db, "notify", due, payload={"review": True}, dedup_key="review"))


def compose(user_id) -> tuple[str, str, str]:
    """Subject, text and HTML of the request, with this account's link off the list."""
    return review_email(maker=OPERATOR["name"], listed_as=LISTED_AS, review=REVIEW_URL,
                        unsubscribe=unsubscribe.page_link(user_id), settings=site_url("/settings"))


def send(db: Database, mailer: EmailSender, user: User) -> bool:
    """Ask them, once: marked asked first, so a failure is one lost request, never a second email. Whether it
    went."""
    asked = db[User.COLLECTION].update_one({"_id": user.id, "review_asked_at": None},
                                           {"$set": {"review_asked_at": now()}})
    if not asked.modified_count:
        return False
    subject, text, html = compose(user.id)
    try:
        send_within_cap(db, mailer, user.email, subject, text, purpose="review", html=html,
                        headers=unsubscribe.headers(user.id))
    except MailError:
        logger.warning("review: the request to %s did not go, and is not sent again", user.id, exc_info=True)
        return False
    logger.info("review: asked %s for a review", user.id)
    return True
