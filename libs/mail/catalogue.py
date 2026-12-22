"""The emails Admin → Emails lists, and each one as a test an admin sends to themselves, made by the code that
makes the real one: what they read is what people get. A link that would sign somebody in or set a password is
a sample that does nothing; the daily email is their own, of the last day.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from pymongo.database import Database

from libs.auth.tokens import RESET_TTL, VERIFICATION_TTL
from libs.db import now
from libs.db.models import User
from libs.mail import daily, review, unsubscribe
from libs.mail.templates import existing_account_email, receipt_email, reset_email, verification_email
from libs.notify import site_url


@dataclass(frozen=True)
class Email:
    key: str
    name: str
    # Who gets it and when, as Admin says it.
    when: str
    # The setting that switches it on, where one does (`libs.settings`): 1 on, 0 off.
    switch: str | None = None


EMAILS = (
    Email("verify", "Confirm your email", "When somebody signs up. In the language of the page they used."),
    Email("existing", "You already have an account", "When an address with an account signs up again."),
    Email("reset", "Reset your password", "When somebody asks for a new password."),
    Email("receipt", "We got your message", "When somebody writes to us from a contact form."),
    Email("daily", "Daily email", "Each morning, the new jobs on their Jobs page. None when nothing is new."),
    Email("review", "Review request", "Once, 3 days after they set up: an honest review on Trustpilot.",
          switch="review_email"),
)


class NothingToSend(LookupError):
    """The email would not be sent to them now: their daily email, with nothing new on their Jobs page."""


def sample(db: Database, key: str, user: User) -> tuple[str, str, str | None, dict[str, str]]:
    """Subject, text, HTML and headers of the email `key` names, as `user` would get it."""
    # In place of the one-time code a real link carries: it opens the page, which says the link did not work.
    code = "sample-link-for-a-test"
    if key == "verify":
        return (*verification_email(site_url(f"/verify#token={code}"), VERIFICATION_TTL), {})
    if key == "existing":
        return (*existing_account_email(site_url("/signin"), site_url(f"/reset#token={code}"),
                                        RESET_TTL), {})
    if key == "reset":
        return (*reset_email(site_url(f"/reset#token={code}"), RESET_TTL), {})
    if key == "receipt":
        return (*receipt_email("M-0"), None, {})
    if key == "daily":
        made = daily.compose(db, user, now() - timedelta(days=1))
        if made is None:
            raise NothingToSend("Your Jobs page has nothing new from the last day, so there is no daily "
                                "email to send you. Try again when it has.")
        return (*made[:3], unsubscribe.headers(user.id))
    if key == "review":
        return (*review.compose(user.id), unsubscribe.headers(user.id))
    raise KeyError(f"no email {key!r}; known: {[email.key for email in EMAILS]}")
