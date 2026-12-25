"""The site's public pages, and each one as a browser draws it.

The site is one file that its own code draws in the browser (`web/index.html`), so a client that does not
run that code read the same thing at every address: the word "Mahoraga" and one line under it. That is
bingbot most of the time, the AI search crawlers, and every link preview (SEO audit, 2026-11-25). The
docgen worker, the one process with a browser (`services.docgen.pages`), draws each public page as a
visitor sees it and keeps the copy here; the API gives the copy to the clients that do not draw pages
themselves (`services.api.page_routes`).
"""
from __future__ import annotations

import re

from pymongo.database import Database

from libs.db import get, now
from libs.db.models import DrawnPage
from libs.languages import LANGUAGES, landing
from libs.legal import DOCUMENTS

# The landing page in each language the site is read in, each at its own address: `/`, `/hu`.
LANDINGS = tuple(landing(language) for language in LANGUAGES)

# The landing page's sections that are pages of their own too (owner, 2026-12-23: "so we have /what
# /how /contact and so on ... and we scan it in seo as well properly"; "for hun we can make the pages as
# well"), each in every language the landing page is, at the landing page's address in that language and the
# section's own (`/how`, `/hu/how`), with the title and the description its head says. The site draws each
# (`web/src/landing/sections.ts`). Not the hero, which is the landing page itself, nor the map, the scroll
# behind it, whose address is the app's Map tab. The plans are at /plans, since /pricing is their data, and a
# crawler that asks for anything is given the data at an address the API answers (`services/api/guard.py`).
SECTIONS = {
    "/what": {
        "en": ("What it is",
               "Every job site, one list for you. Mahoraga reads them all and keeps only the jobs that "
               "fit, so you stop checking sites one by one."),
        "hu": ("Miről szól",
               "Minden állásoldal egy listában. Mindet átnézzük helyetted és csak a hozzád illő állásokat "
               "tartjuk meg. Nem kell többé egyenként végigjárnod az oldalakat."),
    },
    "/how": {
        "en": ("How it works",
               "You apply, Mahoraga does the rest: new jobs the moment they're posted, a match score on each "
               "and a CV made for every job. Hours of searching, done for you."),
        "hu": ("Így működik",
               "Jelentkezz, a többit mi intézzük: új állások, amint megjelennek, illeszkedés minden "
               "álláshoz és mindegyikhez szabott önéletrajz."),
    },
    "/why": {
        "en": ("Mahoraga, ChatGPT or job sites",
               "ChatGPT and job sites leave the searching and the rewriting to you. Mahoraga does both, so "
               "you apply first, with a CV made for the job."),
        "hu": ("Mahoraga, ChatGPT vagy állásoldalak",
               "A ChatGPT és az állásoldalak rád hagyják a keresgélést és az átírást. A Mahoraga mindkettőt "
               "elvégzi, így elsőként jelentkezel, álláshoz szabott önéletrajzzal."),
    },
    "/demo": {
        "en": ("See it working",
               "Type the job you want and see real ones as they're posted: how many are new near you, where "
               "they are and which job site they're on. No account needed."),
        "hu": ("Működés közben",
               "Írd be, milyen munkát keresel, és nézd meg a valódi állásokat, ahogy megjelennek: mennyi új "
               "van a közeledben, hol vannak és melyik oldalon. Regisztráció nélkül."),
    },
    "/plans": {
        "en": ("Plans",
               "Start free, with jobs from every job site. Upgrade to see more new jobs the moment they're "
               "posted, with notifications and a CV made for each job."),
        "hu": ("Csomagok",
               "Kezdd el ingyen, minden állásoldal állásaival. Nagyobb csomaggal több új állást látsz "
               "azonnal, értesítést kapsz és minden álláshoz szabott önéletrajzot."),
    },
    "/contact": {
        "en": ("Contact", "Got a question? Ask us. A person reads every message and replies by email."),
        "hu": ("Kapcsolat", "Kérdezz bátran. Minden üzenetet elolvasunk és e-mailben válaszolunk."),
    },
}


def in_language(language: str, path: str) -> str:
    """A landing address in a language: `/how` in Hungarian is `/hu/how`, as `/` is `/hu`."""
    return landing(language) if path == "/" else landing(language).rstrip("/") + path


# Each section's page in each language, by its address: the section and the language it is in.
SECTION_PAGES = {in_language(language, path): (path, language) for path in SECTIONS for language in LANGUAGES}

# The pages anybody may read and a search engine may list: the landing pages, their sections and the legal
# pages. Every other address is somebody's own page, or none, and is said to be for no index.
PUBLIC = (*LANDINGS, *SECTION_PAGES, *(f"/{name}" for name in DOCUMENTS))

# The site's code, as a page names it. Vite names the file by what is in it, so it says which deploy a
# page was drawn by.
_CODE = re.compile(r'<script\b[^>]*\btype="module"[^>]*\bsrc="([^"]+)"')


def code(html: str) -> str | None:
    """The site's code this page runs: the deploy it belongs to."""
    found = _CODE.search(html)
    return found.group(1) if found else None


def drawn(db: Database, path: str, shell: str) -> str | None:
    """The page as a browser drew it, while it belongs to the deploy serving `shell`. A copy from an older
    deploy names code that deploy removed, and would draw nothing for a person who opened it."""
    kept = get(db, DrawnPage, path)
    return kept.html if kept is not None and code(kept.html) == code(shell) else None


def keep(db: Database, path: str, html: str) -> None:
    """Keep a page as drawn, in place of the last copy of it."""
    page = DrawnPage(id=path, html=html, drawn_at=now())
    db[DrawnPage.COLLECTION].replace_one({"_id": path}, page.to_doc(), upsert=True)
