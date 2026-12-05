"""Telling the operators (owner, 2026-12-05: "a notification system for admins, for when new subs arrive ...
... or the health of the application is critical, or any new users appear, or any issue arises").

Each admin (`libs.membership.is_admin`) gets it in their bell, and on every browser they turned notifications
on in, as a person gets a job alert. One way for every kind, so a new kind is a line in the catalogue below.

    tell_admins(db, NEW_ACCOUNT, "someone@example.com")
"""
from __future__ import annotations

import logging
import threading

from pymongo.database import Database

from libs.db import find, insert
from libs.db.models import PushSubscription, User, UserNotification
from libs.membership import admin_emails
from libs.notify import Event, site_url
from libs.notify.push import private_key, send

logger = logging.getLogger(__name__)

# The catalogue: what an operator is told, and where tapping it takes them.
NEW_ACCOUNT = Event("admin.new_account", "info", "New account", "/admin/accounts")
NEW_MEMBER = Event("admin.new_member", "info", "New member", "/admin/subscriptions")
PAYMENT_FAILED = Event("admin.payment_failed", "warning", "A payment failed", "/admin/subscriptions")
MEMBER_LEFT = Event("admin.member_left", "warning", "A membership ended", "/admin/subscriptions")
NEEDS_YOU_NOW = Event("admin.health_page", "error", "Needs you now", "/admin/health")
NEEDS_YOU_TODAY = Event("admin.health_warn", "warning", "Needs you today", "/admin/health")


def admins(db: Database) -> list[User]:
    """Every operator: by the row, or by `ADMIN_EMAILS`, as `is_admin` asks."""
    return find(db, User, {"$or": [{"is_admin": True}, {"email": {"$in": sorted(admin_emails())}}]})


def tell_admins(db: Database, event: Event, body: str, *, wait: bool = False) -> int:
    """One notice to every admin's bell, then to their browsers on a thread of its own: a sign-up or Stripe's
    webhook does not wait on a push service. `wait` for a process about to end, whose thread would end with
    it. How many admins were told; a failure is logged, never raised, since what it is about has happened."""
    try:
        told = admins(db)
        for admin in told:
            insert(db, UserNotification(user_id=admin.id, event=event.slug, level=event.level,
                                        title=event.title, body=body, url=event.url))
    except Exception:
        logger.warning("admins: could not record %s (%s)", event.slug, body, exc_info=True)
        return 0
    ids = [admin.id for admin in told]
    pushing = threading.Thread(target=_push, args=(db, ids, event, body), daemon=True, name="admin-push")
    pushing.start()
    if wait:
        pushing.join()
    return len(told)


def _push(db: Database, ids: list, event: Event, body: str) -> None:
    """Each of their browsers, signed with the platform's key (`libs.notify.push`)."""
    try:
        browsers = find(db, PushSubscription, {"user_id": {"$in": ids}})
        if not browsers:
            return
        key = private_key(db)
        payload = {"title": f"{event.title}: {body}"[:120], "body": body, "url": site_url(event.url or "/")}
        for browser in browsers:
            try:
                send(browser, payload, key)
            except Exception as exc:                                   # noqa: BLE001 - the next browser still
                logger.warning("admins: a browser of %s refused %s: %s", browser.user_id, event.slug, exc)
    except Exception:
        logger.warning("admins: %s reached nobody's browser", event.slug, exc_info=True)
