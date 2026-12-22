"""The platform-wide sending cap."""
from __future__ import annotations

import logging
import os
from datetime import timedelta

from pymongo.database import Database

from libs.db import insert, now
from libs.db.models import MailSend
from libs.mail.sender import EmailSender, MailError

logger = logging.getLogger(__name__)

# Below the provider's own limit: Zoho allows a few hundred a day, Gmail nearer 500.
DEFAULT_DAILY_CAP = 400
WINDOW = timedelta(hours=24)
# The emails that go to everybody on the list (`libs.mail.daily`, `libs.mail.review`), one an account:
# they stop this many short of the cap, which is kept for the emails somebody is waiting for (a confirmation
# link, a new password). Without it, a list as long as the cap would take all of it every morning and nobody
# could sign up (2026-12-22: 22 accounts and at most 12 emails a day, against 400).
LIST_PURPOSES = ("digest", "review")
KEPT_FOR_ACCOUNTS = 50


class MailCapReached(MailError):
    """The platform has sent its daily allowance."""


def daily_cap(env: dict[str, str] | None = None) -> int:
    raw = (env if env is not None else os.environ).get("MAIL_DAILY_CAP")
    return int(raw) if raw else DEFAULT_DAILY_CAP


def sent_last_24h(db: Database) -> int:
    return db[MailSend.COLLECTION].count_documents({"sent_at": {"$gte": now() - WINDOW}})


def send_within_cap(db: Database, mailer: EmailSender, to: str, subject: str, body: str,
                    *, purpose: str, cap: int | None = None, reply_to: str | None = None,
                    html: str | None = None, headers: dict[str, str] | None = None) -> str | None:
    """Send, unless the platform is at its cap, and answer with the email's `Message-ID` (`EmailSender`). An
    email to the list stops `KEPT_FOR_ACCOUNTS` short of it."""
    limit = (cap if cap is not None else daily_cap()) - (KEPT_FOR_ACCOUNTS if purpose in LIST_PURPOSES else 0)
    already = sent_last_24h(db)
    if already >= limit:
        logger.error("mail: platform cap reached (%d in 24h, limit %d) — not sending %s",
                     already, limit, purpose)
        raise MailCapReached(f"daily sending cap of {limit} reached")

    sent = mailer.send(to, subject, body, reply_to=reply_to, html=html, headers=headers)
    # Counted once sent: a send that raised did not use the provider's allowance.
    insert(db, MailSend(purpose=purpose))
    return sent
