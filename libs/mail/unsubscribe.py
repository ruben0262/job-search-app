"""Leaving the list: the daily email (`libs.mail.daily`) and the request for a review (`libs.mail.review`),
which every account starts on (owner, 2026-12-22). Left from the email in one tap, without signing in, or with
the switch in Settings; joined again only with that switch.

The link in an email names the account and carries a tag only this platform can make (`KeyRing.sign`), so it
cannot be written for somebody else's account. It opens a page with one button (`/unsubscribe`), not a request
that unsubscribes: mail scanners open every link in an email, and would take people off the list unasked. A
mail app's own Unsubscribe button posts to the address in `List-Unsubscribe` instead (RFC 8058), which asks
nothing more.
"""
from __future__ import annotations

import logging
import uuid as _uuid
from urllib.parse import urlencode

from pymongo.database import Database

from libs.db import now
from libs.db.models import User
from libs.notify import site_url
from libs.secrets import KeyRing

logger = logging.getLogger(__name__)


def _message(user_id: _uuid.UUID) -> str:
    return f"unsubscribe:{user_id}"


def _query(user_id: _uuid.UUID) -> str:
    return urlencode({"u": str(user_id), "t": KeyRing.from_env().sign(_message(user_id))})


def page_link(user_id: _uuid.UUID) -> str:
    """The "Stop these emails" link: the page with the one button. Its account and tag after the `#`, where no
    server and no log on the way sees them (`web/src/route.ts`)."""
    return site_url(f"/unsubscribe#{_query(user_id)}")


def headers(user_id: _uuid.UUID) -> dict[str, str]:
    """What tells a mail app how to take this account off the list in one tap (RFC 2369, RFC 8058): the same
    account and tag, posted to the server, which `POST /unsubscribe` answers."""
    return {"List-Unsubscribe": f"<{site_url(f'/unsubscribe?{_query(user_id)}')}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}


def owner(account: str, tag: str) -> _uuid.UUID | None:
    """The account a link names, if its tag is this platform's; None for any other link."""
    try:
        user_id = _uuid.UUID(account)
    except ValueError:
        return None
    return user_id if KeyRing.from_env().signed(_message(user_id), tag) else None


def on_list(db: Database, user_id: _uuid.UUID, on: bool) -> None:
    """Put this account on the list, or take it off. Taking it off again keeps when it first left."""
    if on:
        db[User.COLLECTION].update_one({"_id": user_id}, {"$set": {"unsubscribed_at": None}})
    else:
        db[User.COLLECTION].update_one({"_id": user_id, "unsubscribed_at": None},
                                       {"$set": {"unsubscribed_at": now()}})
    logger.info("mail: %s %s the list", user_id, "joined" if on else "left")
