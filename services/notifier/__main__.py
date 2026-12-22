"""The `notify` lane worker, its two transports (Telegram and Web Push), and the sweep that feeds it: the
alerts' pass over new jobs (`libs.alerts.route`), and the emails to the list that are due (`libs.mail.daily`,
`libs.mail.review`)."""
from __future__ import annotations

import logging
import os
import sys
from collections import Counter
from time import monotonic

from libs.alerts import EVERY_SECONDS, route
from libs.db import database, ensure_schema, get
from libs.db.models import QueueJob, User
from libs.mail import daily, review, sender_from_env
from libs.notify.push import private_key, send
from libs.obs import configure
from libs.queue.worker import run_worker
from libs.secrets import SecretStore, install, redacting
from libs.settings import PLATFORM_TICK_MIN
from libs.telegram import send as telegram
from services.notifier.deliver import deliver

# How often the sweep runs: the alerts' own interval (`libs.alerts.EVERY_SECONDS`), which their lease is too.
DISPATCH_EVERY_SEC = EVERY_SECONDS

logger = logging.getLogger(__name__)

# What the alerts' passes did since the last line, said once a tick rather than once a pass: six passes a
# minute would be 8,640 lines a day (CLAUDE.md §8). The jobs read are the line's point: none, tick after tick,
# is a pass that is not reading, which is how no alert read a job for days unseen (2026-11-18).
_tally: Counter = Counter()
_said = monotonic()


def _dispatch(db) -> None:
    """The sweep: the alerts' pass, which queues whoever it caught a job for, and anybody whose daily email or
    request for a review is due."""
    global _said  # noqa: PLW0603
    done = route(db)
    _tally.update(passes=1, read=done.read, caught=done.caught)
    if monotonic() - _said >= PLATFORM_TICK_MIN * 60:
        logger.info("alerts: %d job(s) read and %d caught in %d pass(es)", _tally["read"], _tally["caught"],
                    _tally["passes"])
        _tally.clear()
        _said = monotonic()
    if emails := daily.dispatch(db):
        logger.info("sweep: enqueued %d daily email(s)", emails)
    if asks := review.dispatch(db):
        logger.info("sweep: enqueued %d request(s) for a review", asks)


_MAILER = None


def _mailer():
    """One sender per process, built on first use: the same SMTP settings as the API's."""
    global _MAILER  # noqa: PLW0603
    if _MAILER is None:
        _MAILER = sender_from_env()
    return _MAILER


def handle(db, job: QueueJob) -> None:
    """One person's run, through their own Telegram bot and every browser they subscribed — or their
    daily email or request for a review, when that is what was queued."""
    for kind, email in (("digest", daily), ("review", review)):
        if (job.payload or {}).get(kind):
            if (user := get(db, User, job.user_id)) is not None:
                email.send(db, _mailer(), user)
            return
    key = private_key(db)
    with SecretStore(db).use(job.user_id, "telegram_bot") as secret, redacting(key):
        token = secret.reveal() if secret else ""
        chat = (lambda chat_id, text, buttons: telegram(token, chat_id, text, buttons)) if token else None
        deliver(db, job.user_id, telegram=chat, push=lambda browser, alert: send(browser, alert, key))


def main(argv: list[str] | None = None) -> int:
    configure("notifier")
    install()
    ensure_schema()

    if "--tick" in (argv if argv is not None else sys.argv[1:]):
        db = database()
        done, emails, asks = route(db), daily.dispatch(db), review.dispatch(db)
        logger.info("dispatcher: %d job(s) read and %d caught by alerts, %d daily email(s) and %d request(s) "
                    "for a review enqueued", done.read, done.caught, emails, asks)
        return 0

    # The dispatcher runs inside the worker, not on its own timer.
    run_worker(database(), "notify", os.environ.get("WORKER_NAME", "notifier-1"), handle,
               periodic=_dispatch, periodic_every=DISPATCH_EVERY_SEC)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
