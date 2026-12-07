"""Message bodies: each email as plain text, and as HTML in the site's look (owner, 2026-11-12:
"improve on email designs"). The text is what a client without HTML shows, and what a reader who
prefers it gets.

The HTML is laid out the way email clients read it: tables, every style inline, no pictures to be
blocked and no script. Every link is shown in full under its button, as the text always did, so it
can still be copied, and a reader can see where it goes before following it.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from html import escape
from itertools import groupby

BRAND = "Mahoraga"
# The site's purple (`web/src/styles.css`, `--accent`), white on it 5:1.
ACCENT = "#8b3dff"
INK = "#0f1013"
MUTED = "#5b5d66"
LINE = "#e7e7ec"
EMAIL_FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
_FOOTER = f"{BRAND} · The job search that runs itself"

# The emails that sign a person up, in the language of the page they asked from (owner, 2026-12-05: everything
# else the platform writes to people stays English), informal as the site is. Each language has every word.
_SAID: dict[str, dict[str, str]] = {
    "en": {
        "hi": "Hi,",
        "or_open": "Or open this link:",
        "footer": _FOOTER,
        "verify_subject": "Confirm your email",
        "verify_text": "Confirm this address to finish setting up your {brand} account:",
        "verify_preview": "One tap to finish setting up your {brand} account.",
        "verify_body": ("Tap the button to confirm this address and finish setting up your {brand} "
                        "account."),
        "verify_button": "Confirm my email",
        "once": "The link works once and expires in {lasts}.",
        "verify_not_you": ("If you did not sign up, ignore this — nothing was created that you need to "
                           "undo."),
        "verify_small": ("The link works once and expires in {lasts}. If you didn't sign up, ignore this "
                         "email: nothing was created that you need to undo."),
        "reset_subject": "Reset your password",
        "reset_text": "Someone asked to reset the password for this account:",
        "reset_not_you": ("If that was not you, ignore this. Your password has not changed, and nobody "
                          "can change it without\nthis link."),
        "reset_preview": "Choose a new password for your account.",
        "reset_body": ("Someone asked to reset the password for your {brand} account. If it was you, "
                       "choose a new one:"),
        "reset_button": "Choose a new password",
        "reset_small": ("The link works once and expires in {lasts}. If it wasn't you, ignore this email: "
                        "your password hasn't changed, and nobody can change it without this link."),
        "existing_subject": "You already have an account",
        "existing_text": ("Someone asked to sign up with this address, and it already has a {brand} "
                          "account. Sign in here:"),
        "existing_forgot_text": ("Forgot your password? Choose a new one (the link works once and expires "
                                 "in {lasts}):"),
        "existing_not_you": "If that was not you, ignore this. Nothing has changed.",
        "existing_preview": "This address already has a {brand} account. Sign in.",
        "existing_body": ("Someone asked to sign up with this address, and it already has a {brand} "
                          "account. Sign in with your password:"),
        "existing_button": "Sign in",
        "existing_forgot": 'Forgot your password? <a href="{reset}">Choose a new one</a>.',
        "existing_small": ("The password link works once and expires in {lasts}. If it wasn't you, ignore "
                           "this email: nothing has changed."),
    },
    "hu": {
        "hi": "Szia,",
        "or_open": "Vagy nyisd meg ezt a linket:",
        "footer": f"{BRAND} · Az álláskeresés, ami magától megy",
        "verify_subject": "Erősítsd meg az e-mail-címedet",
        "verify_text": "Erősítsd meg ezt a címet és kész is a {brand}-fiókod:",
        "verify_preview": "Egy kattintás és kész a {brand}-fiókod.",
        "verify_body": "Kattints a gombra, erősítsd meg ezt a címet és kész is a {brand}-fiókod.",
        "verify_button": "E-mail-cím megerősítése",
        "once": "A link egyszer használható és {lasts} múlva lejár.",
        "verify_not_you": ("Ha nem regisztráltál, nyugodtan hagyd figyelmen kívül ezt az e-mailt. Semmi nem "
                           "jött létre, amit vissza kellene vonnod."),
        "verify_small": ("A link egyszer használható és {lasts} múlva lejár. Ha nem regisztráltál, nyugodtan"
                         " hagyd figyelmen kívül ezt az e-mailt. Semmi nem jött létre, amit vissza kellene "
                         "vonnod."),
        "reset_subject": "Új jelszó beállítása",
        "reset_text": "Valaki új jelszót kért ehhez a fiókhoz:",
        "reset_not_you": ("Ha nem kértél új jelszót, hagyd figyelmen kívül ezt az e-mailt. A jelszavad nem "
                          "változott és"
                          "\nenélkül a link nélkül senki sem változtathatja meg."),
        "reset_preview": "Válassz új jelszót a fiókodhoz.",
        "reset_body": "Valaki új jelszót kért a {brand}-fiókodhoz. Ha kérted, válassz újat:",
        "reset_button": "Új jelszó választása",
        "reset_small": ("A link egyszer használható és {lasts} múlva lejár. Ha nem kértél új jelszót, hagyd "
                        "figyelmen kívül ezt az e-mailt. A jelszavad nem változott és enélkül a link nélkül "
                        "senki sem változtathatja meg."),
        "existing_subject": "Már van fiókod",
        "existing_text": ("Valaki ezzel a címmel próbált regisztrálni, de már van {brand}-fiókod. Itt "
                          "bejelentkezhetsz:"),
        "existing_forgot_text": ("Elfelejtetted a jelszavadat? Válassz újat. A link egyszer használható és "
                                 "{lasts} múlva lejár:"),
        "existing_not_you": ("Ha nem próbáltál regisztrálni, hagyd figyelmen kívül ezt az e-mailt. Semmi sem"
                             " változott."),
        "existing_preview": "Már van {brand}-fiókod ezzel a címmel. Jelentkezz be.",
        "existing_body": ("Valaki ezzel a címmel próbált regisztrálni, de már van {brand}-fiókod. Jelentkezz"
                          " be a jelszavaddal:"),
        "existing_button": "Bejelentkezés",
        "existing_forgot": 'Elfelejtetted a jelszavadat? <a href="{reset}">Válassz újat</a>.',
        "existing_small": ("A jelszóhoz tartozó link egyszer használható és {lasts} múlva lejár. Ha nem "
                           "próbáltál regisztrálni, hagyd figyelmen kívül ezt az e-mailt. Semmi sem "
                           "változott."),
    },
}


def _words(language: str) -> dict[str, str]:
    return _SAID.get(language, _SAID["en"])


def _lasts(ttl: timedelta, language: str = "en") -> str:
    """"24 hours", "an hour": how long a link works, from the token's own lifetime (`libs.auth.tokens`), which
    the caller passes: imported here, `libs.auth` brought its password hashing into the notifier's image,
    which sends the daily email and does not install it."""
    hours = round(ttl.total_seconds() / 3600)
    if language == "hu":
        return "egy óra" if hours == 1 else f"{hours} óra"
    return "an hour" if hours == 1 else f"{hours} hours"


# ── the layout ──────────────────────────────────────────────────────────────────────────────────

def _button(label: str, url: str) -> str:
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:28px 0 8px">'
            f'<tr><td style="border-radius:999px;background:{ACCENT}">'
            f'<a href="{escape(url)}" style="display:inline-block;padding:14px 28px;border-radius:999px;'
            f'color:#ffffff;font:600 16px/1 {EMAIL_FONT};text-decoration:none">{escape(label)}</a>'
            f"</td></tr></table>")


def _link_in_full(url: str, said: str = "Or open this link:") -> str:
    return (f'<p style="margin:16px 0 0;color:{MUTED};font:13px/1.5 {EMAIL_FONT}">{escape(said)}<br>'
            f'<a href="{escape(url)}" style="color:{ACCENT};word-break:break-all">{escape(url)}</a></p>')


def _para(text: str) -> str:
    return f'<p style="margin:0 0 12px;color:{INK};font:16px/1.6 {EMAIL_FONT}">{text}</p>'


def _small(text: str) -> str:
    return (f'<p style="margin:20px 0 0;padding-top:18px;border-top:1px solid {LINE};color:{MUTED};'
            f'font:13px/1.6 {EMAIL_FONT}">{text}</p>')


def _page(*, preview: str, heading: str, body: str, footer: str, language: str = "en") -> str:
    """One email: the name at the top, a white card with the heading and what it says, a small footer."""
    dot = (f'<span style="display:inline-block;width:12px;height:12px;margin-right:8px;border-radius:50%;'
           f'background:{ACCENT}"></span>')
    title = (f'<h1 style="margin:0 0 14px;color:{INK};font:700 26px/1.2 {EMAIL_FONT};letter-spacing:-0.02em">'
             f"{escape(heading)}</h1>")
    foot = f'style="padding:20px 8px 0;color:{MUTED};font:12px/1.6 {EMAIL_FONT};text-align:center"'
    return f"""\
<!doctype html>
<html lang="{language}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>{escape(heading)}</title>
</head>
<body style="margin:0;padding:0;background:#f4f4f7">
<div style="display:none;max-height:0;overflow:hidden;opacity:0">{escape(preview)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f4f4f7">
<tr><td align="center" style="padding:32px 16px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px">
<tr><td style="padding:0 4px 18px;font:700 18px/1 {EMAIL_FONT};color:{INK}">{dot}{BRAND}</td></tr>
<tr><td style="padding:36px 32px;border:1px solid {LINE};border-radius:20px;background:#ffffff">
{title}
{body}
</td></tr>
<tr><td {foot}>{footer}</td></tr>
</table>
</td></tr>
</table>
</body>
</html>
"""


# ── the emails ──────────────────────────────────────────────────────────────────────────────────

def verification_email(url: str, ttl: timedelta, language: str = "en") -> tuple[str, str, str]:
    """Subject, text and HTML of the email that confirms a new account's address, its link working `ttl`."""
    w, lasts = _words(language), _lasts(ttl, language)
    text = f"""\
{w["hi"]}

{w["verify_text"].format(brand=BRAND)}

  {url}

{w["once"].format(lasts=lasts)}

{w["verify_not_you"]}
"""
    html = _page(
        preview=w["verify_preview"].format(brand=BRAND),
        heading=w["verify_subject"],
        body=(_para(w["verify_body"].format(brand=BRAND))
              + _button(w["verify_button"], url) + _link_in_full(url, w["or_open"])
              + _small(w["verify_small"].format(lasts=lasts))),
        footer=w["footer"], language=language)
    return w["verify_subject"], text, html


def reset_email(url: str, ttl: timedelta, language: str = "en") -> tuple[str, str, str]:
    """Subject, text and HTML of the email that resets a password, its link working `ttl`."""
    w, lasts = _words(language), _lasts(ttl, language)
    text = f"""\
{w["hi"]}

{w["reset_text"]}

  {url}

{w["once"].format(lasts=lasts)}

{w["reset_not_you"]}
"""
    html = _page(
        preview=w["reset_preview"],
        heading=w["reset_subject"],
        body=(_para(w["reset_body"].format(brand=BRAND))
              + _button(w["reset_button"], url) + _link_in_full(url, w["or_open"])
              + _small(w["reset_small"].format(lasts=lasts))),
        footer=w["footer"], language=language)
    return w["reset_subject"], text, html


def existing_account_email(sign_in: str, reset: str, ttl: timedelta,
                           language: str = "en") -> tuple[str, str, str]:
    """Subject, text and HTML of the email to an address that asked to sign up, or for a new confirmation
    link, and already has an account: the way in, and a new password with the `reset` link (working `ttl`).
    The page says the same to everybody, so this email is the only place that tells them."""
    w, lasts = _words(language), _lasts(ttl, language)
    text = f"""\
{w["hi"]}

{w["existing_text"].format(brand=BRAND)}

  {sign_in}

{w["existing_forgot_text"].format(lasts=lasts)}

  {reset}

{w["existing_not_you"]}
"""
    html = _page(
        preview=w["existing_preview"].format(brand=BRAND),
        heading=w["existing_subject"],
        body=(_para(w["existing_body"].format(brand=BRAND))
              + _button(w["existing_button"], sign_in)
              + _para(w["existing_forgot"].format(reset=escape(reset)))
              + _small(w["existing_small"].format(lasts=lasts))),
        footer=w["footer"], language=language)
    return w["existing_subject"], text, html


@dataclass(frozen=True)
class DigestJob:
    """One job as the daily email lists it."""
    title: str
    # "Acme · Berlin"
    where: str
    # "LinkedIn"
    board: str
    # The words of theirs it has: why it is in the email.
    words: tuple[str, ...]
    # The job on the site.
    url: str
    # The alert that caught it, which the email lists it under.
    alert: str = ""


def _digest_heading(alert: str) -> str:
    return (f'<tr><td style="padding:20px 0 4px;color:{INK};font:700 13px/1.4 {EMAIL_FONT};'
            f'letter-spacing:.02em;text-transform:uppercase">{escape(alert)}</td></tr>')


def _digest_row(job: DigestJob) -> str:
    meta = " · ".join(part for part in (job.where, job.board) if part)
    words = "".join(
        f'<span style="display:inline-block;margin:0 6px 6px 0;padding:3px 10px;border-radius:999px;'
        f'background:#eaf8f0;color:#1f6f4a;font:600 12px/1.5 {EMAIL_FONT}">{escape(word)}</span>'
        for word in job.words[:4])
    return (f'<tr><td style="padding:16px 0;border-top:1px solid {LINE}">'
            f'<a href="{escape(job.url)}" '
            f'style="color:{INK};font:600 16px/1.35 {EMAIL_FONT};text-decoration:none">'
            f"{escape(job.title)}</a>"
            f'<div style="margin-top:4px;color:{MUTED};font:14px/1.5 {EMAIL_FONT}">{escape(meta)}</div>'
            + (f'<div style="margin-top:8px">{words}</div>' if words else "")
            + f'<a href="{escape(job.url)}" style="display:inline-block;margin-top:6px;color:{ACCENT};'
            f'font:600 14px/1.5 {EMAIL_FONT};text-decoration:none">See the job &rarr;</a>'
            + "</td></tr>")


def digest_email(jobs: list[DigestJob], *, total: int, site: str, settings: str) -> tuple[str, str, str]:
    """Subject, text and HTML of the daily email: `jobs` listed under the alert that caught each, in the order
    given, out of `total` caught since the last one, with the rest on the site."""
    plural = "s" if total != 1 else ""
    subject = f"{total} new job{plural} for you"
    more = total - len({job.url for job in jobs})

    lines, rows = [f"Your alerts found {total} new job{plural}:", ""], ""
    for alert, caught in groupby(jobs, key=lambda job: job.alert):
        if alert:
            lines += [alert.upper(), ""]
            rows += _digest_heading(alert)
        for job in caught:
            lines += [f"• {job.title}" + (f" — {job.where}" if job.where else ""), f"  {job.url}", ""]
            rows += _digest_row(job)
    if more > 0:
        lines.append(f"And {more} more on the site: {site}")
    lines += ["", f"Choose which alerts send this email: {settings}"]

    table = ('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
             f'style="margin-top:8px">{rows}</table>')
    html = _page(
        preview=f"Your alerts found {total} new job{plural}.",
        heading=subject,
        body=(_para("Found since your last email, under the alert that found each. The green words are why.")
              + table + _button(f"See all {total} on the site" if more > 0 else "Open your alerts", site)),
        footer=(f"You get this email once a day because an alert of yours sends to it. "
                f'<a href="{escape(settings)}" style="color:{MUTED}">Change that on the Alerts page</a>.'
                f"<br>{_FOOTER}"))
    return subject, "\n".join(lines), html
