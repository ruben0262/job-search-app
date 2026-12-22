"""Every email the platform sends to people, in one place (owner, 2026-12-22: "an email section so we can
find these things in the code easily"). Admin → Emails lists them (`catalogue.EMAILS`), each with a test an
admin sends to themselves.

| Email                         | Its words (`templates`)  | Who gets it, and when                          |
|-------------------------------|--------------------------|------------------------------------------------|
| Confirm your email            | `verification_email`     | sign-up (`services.api.auth_routes`)           |
| You already have an account   | `existing_account_email` | a sign-up with a taken address (`auth_routes`) |
| Reset your password           | `reset_email`            | asked for when signing in (`auth_routes`)      |
| We got your message           | `receipt_email`          | a contact form (`services.api.contact_routes`) |
| The daily email of new jobs   | `digest_email`           | everybody on the list, each morning (`daily`)  |
| Tell us what we can do better | `review_email`           | everybody on the list, once (`review`)         |

The last two go to "the list", which every account starts on and leaves in one tap or in Settings
(`unsubscribe`). Every email counts against the mailbox's daily cap (`quota`), and the list's stop short of
it, so a confirmation link can always go. `sender` hands each to the mail server.
"""
from libs.mail.quota import (
    DEFAULT_DAILY_CAP,
    MailCapReached,
    daily_cap,
    send_within_cap,
    sent_last_24h,
)
from libs.mail.sender import (
    ConsoleSender,
    EmailSender,
    MailError,
    SmtpSender,
    sender_from_env,
)
from libs.mail.templates import (
    DigestJob,
    digest_email,
    existing_account_email,
    receipt_email,
    reset_email,
    review_email,
    verification_email,
)

__all__ = [
    "DEFAULT_DAILY_CAP",
    "ConsoleSender",
    "DigestJob",
    "EmailSender",
    "MailCapReached",
    "MailError",
    "SmtpSender",
    "daily_cap",
    "digest_email",
    "existing_account_email",
    "receipt_email",
    "reset_email",
    "review_email",
    "send_within_cap",
    "sender_from_env",
    "sent_last_24h",
    "verification_email",
]
