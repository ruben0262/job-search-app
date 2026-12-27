"""The languages the site is read in, as the server needs them (the words themselves are the site's,
`web/src/i18n`): what a search engine is told of the landing page in each, and which language a request is in,
for the emails that sign a person up. What the platform writes to people itself, alerts, the daily email,
support, stays English (owner, 2026-12-05: "ideally we would communicate in english").
"""
from __future__ import annotations

# In the order the site lists them (`web/src/i18n/index.ts`, `LANGUAGES`, which a test holds this to).
LANGUAGES = ("en", "hu")

# The landing page in a search result and a shared link, after the site's name: its own big title, with the
# word "job" in it, since there it stands with nothing round it and "Mahoraga" is somebody else's name too.
TITLES = {"en": "Land job interviews faster", "hu": "Hívjanak be állásinterjúra"}
# And its description, in each language but English, which is `web/index.html`'s own.
DESCRIPTIONS = {
    "hu": "Minden állásoldal új állásai egy listában, amint megjelennek. Jelentkezz elsőként az álláshoz "
          "szabott önéletrajzzal. Kezdd el ingyen.",
}

# A language as Open Graph names it, for a link preview.
LOCALES = {"en": "en_GB", "hu": "hu_HU"}


def landing(language: str) -> str:
    """The landing page's address in a language: `/` in English, `/hu` in Hungarian."""
    return "/" if language == "en" else f"/{language}"


def of(accept_language: str | None) -> str:
    """The language a request is in. The site says the one it is read in (`web/src/api.ts`); anything else
    asking, or a language the site is not read in, is English."""
    first = (accept_language or "").split(",")[0].split(";")[0].strip().lower()[:2]
    return first if first in LANGUAGES else "en"
