"""The languages the site is read in, as the server needs them (the words themselves are the site's,
`web/src/i18n`): what a search engine is told of the landing page in each, and which language a request is in,
for the emails that sign a person up. What the platform writes to people itself, alerts, the daily email,
support, stays English (owner, 2026-12-05: "ideally we would communicate in english").
"""
from __future__ import annotations

# In the order the site lists them (`web/src/i18n/index.ts`, `LANGUAGES`, which a test holds this to).
LANGUAGES = ("en", "hu")

# The landing page in a search result, in each language but English, which is `web/index.html`'s own.
DESCRIPTIONS = {
    "hu": "Új állások a LinkedInről, állásportálokról és cégek karrieroldalairól, amint megjelennek. Minden "
          "álláshoz külön önéletrajz, a hivatalos ATS-ellenőrzésekre készítve. Ingyenesen elkezdheti.",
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
