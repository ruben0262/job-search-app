"""Tier 2 — Remote job-board REST APIs and RSS feeds via httpx.

Field maps and quirks below were confirmed against the live APIs (2026-06/07):

  Source           Call                                          date field (format)           url
  ───────────────  ───────────────────────────────────────────  ────────────────────────────  ────────────────────────────────────
  Himalayas        GET  jobs/api?limit=                          pubDate (epoch s)              job["applicationLink"]  (remote-focused)
  JustJoin.it      GET  candidate-api/offers?from=&itemsCount= (newest first)  publishedAt (ISO)  justjoin.it/job-offer/slug workplaceType
  NoFluffJobs      POST search/posting (rawSearch body)          posted (epoch ms)              nofluffjobs.com/job/url fullyRemote=bool
  WorkingNomads    GET  api/exposed_jobs/ (the whole board)      pub_date (ISO)                 url                     (all remote)
  Profession.hu    GET  sitemap-listings-*-hu.xml, then each new ad's page   lastmod, else its page's day   <loc>   (HU on-site mostly)
  Arbeitnow        GET  api/job-board-api?page= (whole, no date order)  created_at (epoch s)           job["url"]              (Europe, DE most)
  Remote OK        GET  api (the whole board, its terms first)   date (ISO)                     job["url"]              (all remote)
  Platsbanken      GET  search?published-after=&sort=pubdate-desc  publication_date (Stockholm)  webpage_url             (Sweden, CC0)
  Reed             GET  jobs?pageno= (its site's list), sitemaps  displayDate (London)           url                     (UK, key)
  Úřad práce ČR    GET  volna-mista-prirustek-<day>.json (a day's changes)  datumZmeny (Prague)   portalId   (Czechia)
  Arbeitsagentur   GET  pc/v6/jobs (newest change first), v4 jobdetails  aenderungsdatum (Berlin)   referenznummer  (Germany)
  HZZ              GET  sezonski.hzz.hr's sitemap, each ad's page  datePosted (a day)  (Croatia's seasonal jobs)
  Net-Empregos     GET  rss.asp (its 1,000 newest, their text cut)        pubDate (RFC 822)   link  (Portugal)
  NVA              GET  data/pub_vakance_list (newest first), each ad's record  publicesanas_laiks (Riga)  id  (Latvia)
  France Travail   POST public/v2/offres/recherche (newest first, 150 a request)  dateCreationIso (Paris)  idOffre  (France)

Every adapter is a generator (`base`): it yields what it reads a page at a time, keeps what went up inside its
window (`max_age_hours`) by the source's own date, reads a list kept newest first back to the last full read
(`since`, `base.newest_first`) however many pages that is, and raises when it could not read to its end, which the
run says and the next run reads back past.

**Five adapters were removed on 2026-08-04** — Remotive, Arbeitnow, RemoteOK, WeWorkRemotely and
DreamJobs — along with the VC-board module. Each was pinged from the production box with a real
keyword, an unrelated one and nonsense, and answered identically to all three, or had stopped
publishing. A source that cannot be asked for anything is not part of a targeted harvest
(ROADMAP 6t), and an adapter nothing calls reads as current. They are recoverable from this
commit if any of them is ever brought back as a pure feed. Arbeitnow and Remote OK were, on 2026-11-22, no board
being asked a word since 2026-11-04. Remotive stays out: its terms forbid showing its jobs on another job site, and
it holds them back a day.

--- ported from the reference instance, 2026-07-27 ---

Lifted from `job-search/pipeline/sources/http_apis.py` by
`retired/services/harvester/sources/port_from_reference.py`. Parsing, pagination and per-source quirks are
unchanged on purpose — they are the tuned part, and a faithful copy stays diffable against the
original.

The one systematic change: this module no longer constructs `httpx.Client` itself. Every client
comes from `services.harvester.fetch`, which is what keeps "whose credential paid for this fetch"
answerable, and what stops an ambient `HTTP_PROXY` silently routing the shared harvest through one
user's proxy.
"""
from __future__ import annotations

import base64
import html
import itertools
import json
import math
import os
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from email.utils import format_datetime, parsedate_to_datetime
from time import monotonic
from typing import Any
from zoneinfo import ZoneInfo

import defusedxml.ElementTree as ET   # not stdlib ET: these parse third-party feeds
import httpx

from libs.corpus.filters import epoch_to_iso, is_within_hours, parse_date
from libs.corpus.geo import country_name, net_empregos_place
from libs.corpus.postings import jsonld_posting, reed_employment, strip_html
from libs.corpus.repository import MIN_DESCRIPTION
from libs.corpus.site_limits import (
    ARBEITNOW_PACE,
    ARBEITSAGENTUR_AT_ONCE,
    ARBEITSAGENTUR_PAGE,
    ARBEITSAGENTUR_PAGES,
    APPRENTICESHIPS_PAGE,
    EFINANCIALCAREERS_PAUSE,
    FRANCE_TRAVAIL_DEPTH,
    FRANCE_TRAVAIL_PACE,
    FRANCE_TRAVAIL_PAGE,
    HELPLAVORO_PAUSE,
    JOBBIRD_PAUSE,
    HIMALAYAS_LATE,
    JOBICY_MOST,
    MEINJOB_PAUSE,
    NHS_PAGE,
    NVA_PAGE,
    PLATSBANKEN_LAST,
    PLATSBANKEN_PAGE,
    PROFESSION_AT_ONCE,
    REED_NET_MOST,
    REED_DEEPEST,
    REED_PAGE,
    SITEMAP_AT_ONCE,
    SITEMAP_NEWEST,
    STELLENANZEIGEN_PAUSE,
    TEACHING_PAGE,
    WEB3CAREER_MOST,
    WILLHABEN_PAUSE,
)
from libs.secrets import redacting
from libs.settings import DEFAULT_SOURCE_QUERIES_PER_CYCLE
from services.harvester.fetch import make_shared_client
from services.harvester.sources.base import (
    JobLink,
    Unfinished,
    each_at_once,
    is_since,
    newest_first,
    since_of,
    turn,
)

# What a JSON API is asked for; the rest of every request's headers is `PAGE_HEADERS` (`fetch._options`).
_JSON = {"Accept": "application/json"}


# Every board here is read whole: each job it lists in its window is kept, and people's words are matched
# on the stored jobs, title and text (owner, 2026-11-04). None is asked for a word or filtered by one.


# ── Himalayas ────────────────────────────────────────────────────────


def gather_himalayas(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Himalayas' whole list, newest first, 20 a page, each page asked from where the one before ended (its
    `nextCursor`), back to the last full read and `HIMALAYAS_LATE` before it: a page was six minutes of a Tuesday
    afternoon (2026-12-01), when five pages a run, the most it was read to before, were half an hour.
    Not by `offset`, as it was until 2026-12-12: every page is a copy its CDN keeps two hours, each made at its
    own moment, and pages counted from the top of a list that had moved between them do not fit together. Six
    asked together held 28 of their 120 jobs twice (by cursor, none), and of the jobs it listed in 24 hours
    production held 510 of 751: of one batch 18, 31 and 5 came at three runs and 137 never. A first page that
    says it is an older copy than `HIMALAYAS_LATE` leaves the read unfinished: the jobs made since are in no page.
    A search per word cost a request per word, 20 jobs each; the list costs the same however many words there are.
    """
    endpoint = cfg.get("endpoint", "https://himalayas.app/jobs/api")
    max_age = cfg.get("max_age_hours", 24)
    after: str | None = None
    with make_shared_client() as client:
        def page(number: int) -> list[dict]:
            nonlocal after
            if number and not after:
                return []
            response = client.get(endpoint, params={"cursor": after} if number else None).raise_for_status()
            age = int(response.headers.get("age") or 0)
            if not number and age > HIMALAYAS_LATE.total_seconds():
                raise Unfinished(f"its list is a copy {age // 60} minutes old")
            body = response.json()
            after = body.get("nextCursor")
            return body.get("jobs", [])

        for jobs in newest_first(page, lambda j: epoch_to_iso(j.get("pubDate")), since_of(cfg) - HIMALAYAS_LATE,
                                 until=cfg.get("until")):
            out = []
            for j in jobs:
                iso = epoch_to_iso(j.get("pubDate"))
                url = j.get("applicationLink") or j.get("guid")
                if not url or not is_within_hours(iso, max_age):
                    continue
                loc = j.get("locationRestrictions") or []
                out.append(JobLink(
                    url=url, title=j.get("title", ""), company=j.get("companyName", ""),
                    location=", ".join(loc) if isinstance(loc, list) else str(loc),
                    source="himalayas", date_posted=iso, employment=j.get("employmentType") or "",
                    snippet=_striptags(j.get("description")) or j.get("excerpt", ""), is_remote=True))
            yield out


# ── JustJoin.it (v2 cursor API) ──────────────────────────────────────

def gather_justjoinit(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Just Join IT's own offer API, newest first by `publishedAt`, `itemsCount` a page from the cursor `from`, back
    to the last full read. One run added 323 offers in the three days to 2026-12-01, past the 300 three pages held.

    `publishedAt` moves an offer up its list, again every few days: dated by it, 450 of the 501 stored on 2026-12-27
    had gone up over three weeks before. An offer is dated by `lastPublishedAt`, as its own page dates it (12 of 12
    pages' `datePosted`, 2026-12-28), and one moved up the list alone is not new.

    Moved 2026-11-02: `api.justjoin.it/v2/user-panel/offers/by-cursor` has answered 503 to everything
    since 2026-11-01, and the site itself reads `justjoin.it/api/candidate-api/offers`, which carries the
    same records."""
    endpoint = cfg.get("endpoint", "https://justjoin.it/api/candidate-api/offers")
    max_age = cfg.get("max_age_hours", 24)
    per_page = int(cfg.get("per_page", 100))
    with make_shared_client() as client:
        def page(number: int) -> list[dict]:
            return client.get(endpoint, params={"from": number * per_page, "itemsCount": per_page}
                              ).raise_for_status().json().get("data", [])

        for offers in newest_first(page, lambda j: j.get("publishedAt"), since_of(cfg), size=per_page,
                                   until=cfg.get("until")):
            out = []
            for j in offers:
                posted = j.get("lastPublishedAt") or j.get("publishedAt")
                slug = j.get("slug")
                if not slug or not is_within_hours(posted, max_age):
                    continue
                skills = " ".join(s.get("name", "") for s in (j.get("requiredSkills") or []) if isinstance(s, dict))
                # workplaceType is exact: remote / hybrid / office. Hybrid must not become
                # is_remote=False (reads as on-site) — tag the location instead.
                wt = (j.get("workplaceType") or "").lower()
                loc = j.get("city", "") or ""
                if wt == "hybrid":
                    loc = f"{loc} (Hybrid)".strip()
                out.append(JobLink(
                    url=f"https://justjoin.it/job-offer/{slug}", title=j.get("title", ""),
                    company=j.get("companyName", ""), location=loc,
                    source="justjoinit", date_posted=posted, snippet=skills,
                    employment=", ".join([j.get("workingTime") or ""] + [str(kind.get("type")) for kind in
                                                                          j.get("employmentTypes") or []]),
                    is_remote=(True if wt == "remote" else (False if wt == "office" else None)),
                ))
            yield out


# ── NoFluffJobs (POST search) ────────────────────────────────────────

def gather_nofluffjobs(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """No Fluff Jobs' whole list, newest first by when each posting went up or was last renewed: 17,835 postings
    over 131 pages, a page about 45 minutes (2026-12-01). A run walks from the first page back to the last full
    read, by the time a posting was renewed, and keeps every posting that went up inside its window. The page
    number goes in the address; in the body it is ignored. Config keys: `cities` (optional), `source_label`
    (default nofluffjobs).
    """
    endpoint = cfg.get("endpoint", "https://nofluffjobs.com/api/search/posting")
    max_age = cfg.get("max_age_hours", 24)
    cities = cfg.get("cities") or []
    label = cfg.get("source_label", "nofluffjobs")
    criteria: dict[str, Any] = {"city": [c.lower() for c in cities]} if cities else {}
    seen: set[str] = set()
    with make_shared_client(headers={**_JSON, "Content-Type": "application/json"}, follow_redirects=True) as client:
        def page(number: int) -> list[dict]:
            return client.post(endpoint, params={"page": number + 1, "salaryCurrency": cfg.get("currency", "PLN"),
                                                 "salaryPeriod": "month", "region": "pl"},
                               json={"criteriaSearch": criteria, "page": number + 1}
                               ).raise_for_status().json().get("postings") or []

        for postings in newest_first(page, lambda j: epoch_to_iso(j.get("renewed") or j.get("posted")),
                                     since_of(cfg), until=cfg.get("until")):
            out = []
            for j in postings:
                slug = j.get("url")
                iso = epoch_to_iso(j.get("posted"))
                if not slug or slug in seen or not is_within_hours(iso, max_age):
                    continue
                seen.add(slug)
                title = j.get("title", "")
                out.append(JobLink(
                    url=f"https://nofluffjobs.com/job/{slug}", title=title,
                    company=j.get("name", ""), location=_nofluffjobs_place(j.get("location")), source=label,
                    date_posted=iso, snippet=title, employment=(j.get("salary") or {}).get("type") or "",
                    # fullyRemote=false could be hybrid — unknown, not on-site.
                    is_remote=(True if j.get("fullyRemote") else None),
                ))
            yield out


def _nofluffjobs_place(location: Any) -> str:
    """Where a No Fluff Jobs posting is: its first place with a town ("Warsaw, Poland"), or the country of its
    first place. Its first place is often a province alone, with no town, and its town comes after "Remote":
    read off the first place, 27 of 76 postings on the first page had no place at all, so passed every
    country filter (2026-11-24)."""
    places = [each for each in (location or {}).get("places") or [] if isinstance(each, dict)] \
        if isinstance(location, dict) else []
    there = next((each for each in places if each.get("city") and each["city"] != "Remote"), None)
    country = next((each["country"].get("name", "") for each in ([there] if there else places)
                    if isinstance(each.get("country"), dict)), "")
    return ", ".join(part for part in ((there or {}).get("city", ""), country) if part)


def gather_workingnomads(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Working Nomads public JSON API (/api/exposed_jobs/) — all-remote board.

    Reprobed 2026-07-23: the old RSS feeds (`?category=...&format=rss`) now 301-redirect to HTML
    and no longer parse. `GET /api/exposed_jobs/` returns the full current listing (36 jobs over three
    weeks, 2026-12-01) as a JSON array — no auth, so one request is all of it. Field map: `url` (direct),
    `title`, `company_name`, `description` (HTML), `tags` (comma string), `location` (free text, e.g.
    "REMOTE, Canada"/"Germany"/"Global"), `pub_date` ISO-8601 with tz offset. is_remote=True (remote-only board)."""
    endpoint = cfg.get("endpoint", "https://www.workingnomads.com/api/exposed_jobs/")
    max_age = cfg.get("max_age_hours", 24)
    with make_shared_client() as client:
        data = client.get(endpoint).raise_for_status().json()
    yield [JobLink(url=j["url"].strip(), title=(j.get("title") or "").strip(),
                   company=(j.get("company_name") or "").strip(),
                   location=(j.get("location") or "Remote").strip(), source="workingnomads",
                   date_posted=j.get("pub_date"), snippet=_striptags(j.get("description")), is_remote=True)
           for j in (data if isinstance(data, list) else [])
           if (j.get("url") or "").strip() and is_within_hours(j.get("pub_date"), max_age)]


def _striptags(html: str | None) -> str:
    """An HTML fragment as readable text, its paragraphs and list items kept (job descriptions come
    as HTML). The one way the harvester reads markup, so every board's text is laid out alike."""
    return strip_html(html or "")


# ── Jobicy ────────────────────────────────────────────────────────────


def gather_jobicy(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Jobicy public JSON API (jobicy.com/api/v2/remote-jobs) — free, no auth, all remote.

    One GET per configured tag (?tag=<t>&count=<n>), the newest first, at most 100 a request and no page after
    it: 100 were 41 minutes of a burst on 2026-12-01, so a list whose oldest job is newer than the last full read
    may have lost the ones between, and says so. Every job is kept. Where it may be done (`jobGeo`, "USA" or
    "Anywhere") is its location, which each person's countries judge.
    """
    endpoint = cfg.get("endpoint", "https://jobicy.com/api/v2/remote-jobs")
    max_age = cfg.get("max_age_hours", 24)
    count = int(cfg.get("count", JOBICY_MOST))
    since = since_of(cfg)
    seen: set[str] = set()
    with make_shared_client() as client:
        for tag in cfg.get("tags", []) or [""]:
            jobs = client.get(endpoint, params={"count": count, **({"tag": tag} if tag else {})}
                              ).raise_for_status().json().get("jobs", [])
            if len(jobs) >= count and all(is_since(j.get("pubDate"), since) for j in jobs):
                logger.warning("jobicy%s: its %d newest all went up after the last full read at %s, so jobs between "
                               "may be missing", f" tag {tag!r}" if tag else "", len(jobs), f"{since:%Y-%m-%d %H:%M} UTC")
            out = []
            for j in jobs:
                url = j.get("url")
                if not url or url in seen or not is_within_hours(j.get("pubDate"), max_age):
                    continue
                seen.add(url)
                out.append(JobLink(
                    url=url, title=j.get("jobTitle", ""), company=j.get("companyName", ""),
                    location=j.get("jobGeo") or "Remote", source="jobicy", date_posted=j.get("pubDate"),
                    employment=", ".join(j.get("jobType") or []),
                    # The whole text: the excerpt is 150 characters, and kept as the job's text it was never
                    # read in full, as anything past `MIN_DESCRIPTION` counts as described.
                    snippet=_striptags(j.get("jobDescription") or j.get("jobExcerpt")), is_remote=True))
            yield out


# ── web3.career ───────────────────────────────────────────────────────

WEB3CAREER = "https://web3.career/api/v1"
WEB3CAREER_KEY = "WEB3CAREER_TOKEN"


def gather_web3career(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """web3.career's jobs: crypto and blockchain companies' roles of every kind, from its free API, whose token is made
    with an email and the site it is for (web3.career/web3-jobs-api). One ask for its newest, `WEB3CAREER_MOST`, each
    whole: it has no page after them, so a list whose oldest job is newer than the last full read may have lost the
    ones between, and says so. Each job's address is its `apply_url`: its terms ask that every link to a job be that
    one, followed and with nothing added, and the jobs page's links are `noreferrer` only. Where a job is, a town and
    country or "Remote", is judged by each person's countries. Its token goes in the address, which `cycle._said`
    cuts from what is said of a read that stopped. Built from its documentation (2026-12-12), its answer a list with
    the jobs' list inside, and when a job went up "may vary" in form: the date is read from what it gives. An answer
    holding no jobs stops the read with what it said: its newest are never none."""
    since, max_age = since_of(cfg), cfg.get("max_age_hours", 24)
    with make_shared_client() as client:
        body = client.get(WEB3CAREER, params={"token": os.environ.get(WEB3CAREER_KEY, "").strip(),
                                              "limit": WEB3CAREER_MOST}).raise_for_status().json()
    jobs = next((part for part in body if isinstance(part, list)), [part for part in body if isinstance(part, dict)])
    if not jobs:
        # Read as a board with nothing new, every run: none of its jobs was stored ever (production, 2026-12-13).
        raise RuntimeError(f"its answer held no jobs: {str(body)[:150]}")
    if len(jobs) >= WEB3CAREER_MOST and all(is_since(_web3_posted(j), since) for j in jobs):
        logger.warning("web3career: its %d newest all went up after the last full read at %s, so jobs between may be "
                       "missing", len(jobs), f"{since:%Y-%m-%d %H:%M} UTC")
    kept = [JobLink(url=j.get("apply_url") or j["url"], title=(j.get("title") or "").strip(),
                    company=(j.get("company") or "").strip(), location=(j.get("location") or "").strip() or "Remote",
                    source="web3career", date_posted=_web3_posted(j), snippet=_striptags(j.get("description")),
                    is_remote=True if j.get("remote") else None)
            for j in jobs if (j.get("apply_url") or j.get("url")) and is_within_hours(_web3_posted(j), max_age)]
    if not kept:
        # It listed none on every run, its answer holding jobs (production, 2026-12-14): which rule took them.
        old = sum(not is_within_hours(_web3_posted(j), max_age) for j in jobs)
        logger.warning("web3career: none of its %d jobs kept: %d older than %.0f h, the newest of them %s, the "
                       "first's date as it wrote it %s; %d without a link", len(jobs), old, max_age,
                       max(filter(None, map(_web3_posted, jobs)), default="undated"),
                       {field: jobs[0][field] for field in ("date_epoch", "postedAt", "posted_at", "date")
                        if field in jobs[0]}, sum(not (j.get("apply_url") or j.get("url")) for j in jobs))
    yield kept


def _web3_posted(job: dict) -> str | None:
    """When a web3.career job went up, as ISO, from the first of its fields that gives it: a count of seconds, an ISO
    date or one written as mail writes it ("Fri, 11 Dec 2026 09:30:00 GMT")."""
    for field in ("date_epoch", "postedAt", "posted_at", "date"):
        text = str(job.get(field) or "").strip()
        if text.isdigit():
            return epoch_to_iso(text)
        if (moment := parse_date(text)) is not None:
            return moment.isoformat()
        if (written := _http_time(text)) is not None:
            return written
    return None


# ── Findwork.dev ──────────────────────────────────────────────────────

def gather_findwork(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Findwork.dev API (findwork.dev/api/jobs/) — dev-focused, remote flag. Requires a FREE
    token: set FINDWORK_API_KEY in .env. Disabled (nothing read) when the key is absent. Its whole list, newest
    first, back to the last full read. Unmeasured: no key here."""
    token = os.environ.get("FINDWORK_API_KEY") or cfg.get("api_key") or ""
    if not token:
        logger.info("findwork: no FINDWORK_API_KEY set — skipping (free key at findwork.dev/developers/ after sign-in)")
        return
    endpoint = cfg.get("endpoint", "https://findwork.dev/api/jobs/")
    max_age = cfg.get("max_age_hours", 24)
    seen: set[str] = set()
    with make_shared_client(headers={**_JSON, "Authorization": f"Token {token}"}, follow_redirects=True) as client:
        def page(number: int) -> list[dict]:
            return client.get(endpoint, params={"sort_by": "date", "page": number + 1}
                              ).raise_for_status().json().get("results", [])

        for results in newest_first(page, lambda j: j.get("date_posted"), since_of(cfg), until=cfg.get("until")):
            out = []
            for j in results:
                url = (j.get("url") or "").strip()
                if not url or url in seen or not is_within_hours(j.get("date_posted"), max_age):
                    continue
                seen.add(url)
                out.append(JobLink(
                    url=url, title=j.get("role", ""), company=j.get("company_name", ""),
                    location=j.get("location") or "Remote", source="findwork",
                    date_posted=j.get("date_posted"), snippet=_striptags(j.get("text")),
                    is_remote=(True if j.get("remote") else None)))
            yield out


# ── Adzuna ────────────────────────────────────────────────────────────

# The countries Adzuna actually serves. A vendor fact, so it lives beside the vendor's adapter:
# asking for a code outside this list is a 404, and the user-facing location list is much wider
# (`libs.corpus.geo` knows all 27 EU members; Adzuna covers eight of them).
ADZUNA_COUNTRIES: frozenset[str] = frozenset({
    "at", "au", "be", "br", "ca", "ch", "de", "es", "fr", "gb", "in", "it",
    "mx", "nl", "nz", "pl", "sg", "us", "za",
})


def adzuna_countries(wanted) -> list[str]:
    """Adzuna's editions of the countries a run reads (`kept_countries`, as the run gives them to every board).
    Its own list, built beside the run's, was replaced by the run's on every run from 2026-12-13: it asked
    none, read nothing and said nothing."""
    return sorted({code.lower() for code in wanted or ()} & ADZUNA_COUNTRIES)

# The ceiling comes from `libs.settings`, which is where the operator's value lives too. A constant
# here as well would be the defect this project ships most often: the panel showing one number
# while the code reads another, with nothing erroring.


def gather_adzuna(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Adzuna aggregator API — broad EU coverage, native recency (max_days_old). Requires FREE
    credentials: ADZUNA_APP_ID and ADZUNA_APP_KEY, without either of which it is not read (`KEY_GATED`).

    One GET per country somebody picked, with no word: its newest `results_per_page` jobs. The free
    tier allows ~250 calls a day against a run every fifteen minutes, so `max_queries` countries are
    asked a run and the rest on the next (`turn`): a whole country is more than the tier can read, so
    each is read at its newest: the one board here that is not read back to its last full read, by its plan.
    Unmeasured: no key here. is_remote is left None (Adzuna has no exact remote flag) so the workplace filter
    decides."""
    app_id = os.environ.get("ADZUNA_APP_ID") or cfg.get("app_id") or ""
    app_key = os.environ.get("ADZUNA_APP_KEY") or cfg.get("app_key") or ""
    max_age = cfg.get("max_age_hours", 24)
    per_page = int(cfg.get("results_per_page", 50))
    countries = adzuna_countries(cfg.get("countries"))
    budget = int(cfg.get("max_queries") or DEFAULT_SOURCE_QUERIES_PER_CYCLE["adzuna"])
    asked = [countries[index] for index in turn(len(countries), budget)]

    max_days = max(1, round(max_age / 24))
    seen: set[str] = set()
    failed: list[Exception] = []
    # Its key goes in the address, which a failure's warning carries whole (2026-12-13).
    with redacting(app_key), make_shared_client(headers=_JSON, follow_redirects=True) as client:
        for country in asked:
            params = {"app_id": app_id, "app_key": app_key, "results_per_page": per_page,
                      "max_days_old": max_days, "sort_by": "date", "content-type": "application/json"}
            try:
                results = client.get(f"https://api.adzuna.com/v1/api/jobs/{country}/search/1",
                                     params=params).raise_for_status().json().get("results", [])
            except Exception as exc:
                logger.warning("adzuna %s failed: %s", country, exc)
                failed.append(exc)
                continue
            out = []
            for j in results:
                url = (j.get("redirect_url") or "").strip()
                if not url or url in seen:
                    continue
                iso = j.get("created")
                if not is_within_hours(iso, max_age):
                    continue
                seen.add(url)
                out.append(JobLink(
                    url=url, title=j.get("title", ""),
                    company=(j.get("company") or {}).get("display_name", ""),
                    location=(j.get("location") or {}).get("display_name", ""),
                    source="adzuna", date_posted=iso,
                    employment=", ".join(j.get(key) or "" for key in ("contract_time", "contract_type")),
                    snippet=_striptags(j.get("description")), is_remote=None,
                ))
            yield out
    if asked and len(failed) == len(asked):
        # Every country refused, a key Adzuna does not take among the reasons: said in Admin, not only in the
        # log, where a read that ends well with nothing found says nothing (2026-12-13).
        raise failed[-1]


# ── Boards read from the sitemaps they publish for crawlers ───────────

PROFESSION = "https://www.profession.hu"


def profession_job(url: str, posting: dict, posted: str | None) -> JobLink:
    """A Profession.hu ad as a job, in the country its page gives, Hungary where it gives none: it lists jobs
    abroad too, their places in Hungarian ("Svájc", "Bratislava-Staré Mesto, Szlovákia"), and every one was in
    Hungary until 2026-12-14 (64 stored). Its place read in that country, as a board's own word (`within`): a
    list of Hungary's counties and its neighbours is Hungary's. Remote only on a remote word in its title;
    hybrid tags its place."""
    title, low = posting["title"], posting["title"].lower()
    code = posting.get("country", "").upper()
    code = code if len(code) == 2 else "HU"
    location = ", ".join(part for part in (posting["location"], country_name(code)) if part)
    if "hibrid" in low or "hybrid" in low:
        location += " (Hybrid)"
    return JobLink(url=url, title=title, company=posting["company"], location=location, within=code,
                   source="profession", date_posted=posted, snippet=posting["description"], employment=posting.get("employment") or "",
                   is_remote=True if ("remote" in low or "távmunka" in low) else None)


# The box beside a Profession.hu ad of its hours, schedule and kind of employment, each a bullet: its JSON-LD
# gives only the kind ("Alkalmazotti jogviszony").
_PROFESSION_BOX = re.compile(r'classificationType">(.*?)</div>', re.S)


def profession_page(response: httpx.Response) -> dict | None:
    """A Profession.hu ad's page: its JSON-LD, and the words of the box beside it ("Teljes munkaidő, Kötött
    munkarend, Alkalmazotti jogviszony")."""
    page = response.raise_for_status().text
    posting = jsonld_posting(page)
    if posting and (box := _PROFESSION_BOX.search(page)):
        posting["employment"] = ", ".join(html.unescape(word).strip()
                                          for word in re.findall(r'bullet-wrapper">([^<]+)<', box.group(1)))
    return posting


def board_job(source: str) -> Callable[[str, dict, str | None], JobLink]:
    """A board's job page as a job: its town, without the postcode some write before it ("1020 Wien"), then its
    country by name, from the code its page gives ("AT", "it") or as it names it ("Österreich"): a town alone is no
    country ("UTRECHT" on Jobbird, "Rapallo (GE)" on Helplavoro), and a page with no town gives its country for one."""
    def job(url: str, posting: dict, posted: str | None) -> JobLink:
        said = posting.get("country", "")
        town = "" if posting["location"] == said else re.sub(r"^\d{4,5} ", "", posting["location"])
        place = ", ".join(part for part in (town, country_name(said.upper()) if len(said) == 2 else said) if part)
        return JobLink(url=url, title=posting["title"], company=posting["company"], location=place, source=source,
                       date_posted=posted, snippet=posting["description"],
                       employment=posting.get("employment") or "")
    return job


def ejobs_page(response: httpx.Response) -> dict | None:
    """An eJobs ad's page: its JSON-LD, which gives every ad Romania for its country, one abroad too ("Franta",
    "Străinătate", 2026-12-12): one placed abroad keeps its town alone."""
    page = response.raise_for_status().text
    posting = jsonld_posting(page)
    if posting and '"Străinătate"' in page:
        posting["country"] = ""
    return posting


def djinni_page(response: httpx.Response) -> dict | None:
    """A Djinni ad's page: its JSON-LD, which puts a job done only remotely in no place, and says who may take it: a
    country's people ("UA"), or Europe's."""
    page = response.raise_for_status().text
    posting = jsonld_posting(page)
    if posting and not posting["country"]:
        whose = re.search(r'"addressCountry": "([A-Z]{2})"|"addressRegion": "(Europe)"', page)
        posting.update(location="Remote", country=(whose.group(1) or whose.group(2)) if whose else "")
    return posting


# What a CV.lt ad's page gives: its title, its company before it in the page's own title and its day after, its town
# and hours, and its text, on the page or, a third of them, in the script that draws the employer's own.
_CVLT = {"title": re.compile(r'og:title" content="([^"]*)"'), "page": re.compile(r"<title>(.*?)</title>", re.S),
         "location": re.compile(r'Miestas:</div>\s*<div class="font-semibold">\s*([^<]*)'),
         "employment": re.compile(r'Laikas:</div>\s*<div class="font-semibold text-end">\s*([^<]*)')}
_CVLT_TEXT = re.compile(r"""<div class="job-offer">(.*?)<div class="lg:hidden">|loadHTMLContent\('(.*?)'\)""", re.S)


def cvlt_page(response: httpx.Response) -> dict | None:
    """A CV.lt ad's page, which has no JSON-LD: read from the page itself."""
    page = response.raise_for_status().text
    read = {name: html.unescape(found.group(1)).strip() if (found := field.search(page)) else ""
            for name, field in _CVLT.items()}
    text, named = _CVLT_TEXT.search(page), read.pop("page").rpartition(", ")
    if not read["title"] or not text:
        return None
    return {**read, "company": named[0].removesuffix(read["title"]).strip(), "posted": named[2], "country": "LT",
            "description": strip_html(text.group(1) or json.loads(f'"{text.group(2)}"'))}


# The day HZZ's seasonal site last took in its ads, before its system was switched off.
HZZ_IMPORTED = "2026-12-23"
# An ad's page there: the post, its employer's name and then contact, and what it asks for and offers.
_HZZ_AD = re.compile(r'job-detail-description">(.*?)<h3[^>]*>Poslodavac</h3>.*?<span>(.*?)</span>.*?'
                     r'(<h3[^>]*>Posloprimac</h3>.*?)<div class="sharebox-job"', re.S)


def hzz_page(response: httpx.Response) -> dict | None:
    """An ad on the seasonal site of HZZ, Croatia's employment service: its JSON-LD names neither its employer nor
    its country, so those, its town and its text are the page's, without its employer's contact. Its job board
    (burzarada.hzz.hr), read until then, has answered nobody since 2026-12-10, and its system ends on 29 December for
    a new one in late January. The seasonal site holds the 349 ads of its last import. Each import makes every ad
    anew and gives the addresses out again (349 ads under 349 numbers in a row, the oldest from September), so one
    from a later import is passed over: its address would open another employer's ad after the next."""
    page = response.raise_for_status().text
    posting, ad = jsonld_posting(page), _HZZ_AD.search(page)
    if not posting or not ad or f'modified_time" content="{HZZ_IMPORTED}' not in page:
        return {}
    town = re.search(r"Lokacija:</strong>\s*<span>([^<]*)", ad.group(1))
    return {**posting, "company": html.unescape(ad.group(2)).strip(), "country": "HR",
            "location": html.unescape(town.group(1)).strip().title() if town else "",
            "description": strip_html(ad.group(1) + ad.group(3))}


@dataclass(frozen=True)
class SitemapBoard:
    """A board read from the sitemaps it publishes for crawlers (`sitemap_board`): by a run, and by the completeness
    check (`services.harvester.coverage`)."""
    roots: tuple[str, ...]                 # its sitemaps, the indexes naming them, or its feed (RSS) of its newest
    job: Callable[[str, dict, str | None], JobLink]
    country: str                           # where its jobs are, which its sitemaps do not say
    at_once: int = SITEMAP_AT_ONCE         # its pages read at once
    pause: float = 0                       # seconds before each of its pages, where its robots.txt asks a delay
    read: Callable[[httpx.Response], dict | None] | None = None   # its page as read, past its JSON-LD
    files: str = ""                        # what an index's sitemap of its jobs has in its address
    listings: str = ""                     # what a job's address has, beside a sitemap's other pages
    newest_first: bool = False             # its sitemaps list the newest first: each read to the window's edge
    last_files: int = 0                    # only its newest this many sitemaps of jobs, kept in the order of their
                                           # numbers, the newest last (0: every one)
    newest: int = 0                        # only the jobs of its newest this many numbers, where it dates its old
                                           # ones anew, on their pages too (0: every one)


# eFinancialCareers' sites in Europe, each its own country's jobs, none of one in another's (2026-12-12: the UK
# 10,420, Germany 8,681, France 8,257, the Netherlands 2,126, Ireland 1,479, Luxembourg 865, Belgium 739, Denmark,
# Italy and Sweden under ten each).
EFINANCIALCAREERS_SITES = ("co.uk", "de", "fr", "nl", "ie", "lu", "be", "dk", "it", "se")

# Each board read from its sitemaps, each job's page whole with its schema.org JobPosting. The first seven by their
# owners' consent (owner, 2026-12-12: "we have consent"), measured that day unless said; the rest, from willhaben on,
# since their robots.txt lets anybody read them and their terms say nothing against it, read and measured on 2026-12-30:
SITEMAP_BOARDS: dict[str, SitemapBoard] = {
    # Every ad Profession.hu lists: one sitemap per field of work, 23 of them, 10,301 ads in 1.7 MB, each with the
    # moment it last changed (2026-12-01). Its RSS feed, read until then, held its 15 newest, four minutes of a
    # weekday morning: the platform held 61% of its ads, and none of their companies (CHANGELOG).
    "profession": SitemapBoard((f"{PROFESSION}/sitemap-listings-index-hu.xml",), profession_job, "Hungary",
                               at_once=PROFESSION_AT_ONCE, read=profession_page),
    # Austria's largest board: 12,577 jobs in one sitemap made once a day (at about 16:00 UTC), each listed at the
    # moment it went up, so a day late; its own list is drawn in the browser, nothing in its page.
    "karriere": SitemapBoard(("https://www.karriere.at/static/sitemaps/sitemap-jobs-https.xml",),
                             board_job("karriere"), "Austria"),
    # The Netherlands': about 101,000 open jobs, 5,000 a sitemap in the order of their numbers, the newest on the
    # last, 4,000 to 5,000 new a day; its closed jobs' sitemaps beside them are not read. Its newest three, more
    # than two days of jobs: it dated some 90,000 older ones anew one morning, two to four weeks old by their
    # numbers, and those were read first while 4,021 of the 4,199 on its newest sitemap waited (2026-12-16).
    "jobbird": SitemapBoard(("https://www.jobbird.com/nl/sitemaps/index.xml",), board_job("jobbird"),
                            "Netherlands", at_once=1, pause=JOBBIRD_PAUSE, files="/jobs.xml?page=",
                            listings="/vacature/", last_files=3),
    # Romania's largest: 10,299 jobs in 68 sitemaps, one a field of work, each dated anew at 05:00 every morning.
    "ejobs": SitemapBoard(("https://www.ejobs.ro/sitemap-listings-index.xml",), board_job("ejobs"), "Romania",
                          read=ejobs_page),
    # Italy's: about 39,000 offers in four sitemaps, newest first, dated by the day, about 3,000 a weekday; 2.2 MB
    # each and never compressed, so each is read only to the window's edge. Its courses beside them are not read.
    "helplavoro": SitemapBoard(("https://www.helplavoro.it/sitemap.xml",), board_job("helplavoro"), "Italy",
                               at_once=1, pause=HELPLAVORO_PAUSE, files="/xmlofferte",
                               listings="/offerta-di-lavoro", newest_first=True),
    # Croatia's seasonal jobs, reused with their source named, as the site asks ("uz navođenje izvora").
    "hzz": SitemapBoard(("https://sezonski.hzz.hr/job_listing-sitemap.xml",), board_job("hzz"), "Croatia",
                        read=hzz_page, listings="/sezonski-posao/"),
    # Finance's jobs: each country's site has one sitemap of every job it lists, dated by the day.
    "efinancialcareers": SitemapBoard(
        tuple(f"https://www.efinancialcareers.{site}/sitemap-secure/latestjobs/xml" for site in EFINANCIALCAREERS_SITES),
        board_job("efinancialcareers"), "", at_once=1, pause=EFINANCIALCAREERS_PAUSE),
    # Austria's largest marketplace: 14,799 jobs, 6,458 of them dated inside two days, their pages with them, where its
    # numbers rise by 330 to 510 a day: job 13117020, months old, said it was first published on 24 December.
    "willhaben": SitemapBoard(("https://cache.willhaben.at/jobs/service/public/sitemaps/sitemap_job.xml",),
                              board_job("willhaben"), "Austria", at_once=1, pause=WILLHABEN_PAUSE,
                              newest=SITEMAP_NEWEST),
    # One company's site for each part of Austria, and South Tyrol's: 13,467 jobs. Their sitemaps date an old one anew,
    # its page does not. South Tyrol's gives 1,194 of its jobs in Italian too, at another address, which is not read.
    "tirolerjobs": SitemapBoard(
        tuple(f"https://www.{site}/sitemap.jobs.xml" for site in (
            "tirolerjobs.at", "salzburgerjobs.at", "kaerntnerjobs.at", "steirerjobs.at", "wienerjobs.at",
            "oberoejobs.at", "vorarlbergerjobs.at", "suedtirolerjobs.it")),
        board_job("tirolerjobs"), "Austria", listings="/jobs/"),
    # The Oberösterreichische Nachrichten's, Upper Austria: 974 jobs, listed without a date, each read once.
    "nachrichten": SitemapBoard(("https://jobs.nachrichten.at/sitemap.xml",), board_job("nachrichten"), "Austria",
                                listings="/stellenangebot/"),
    # Austria's: 2,813 jobs, from 8 to 140 a day.
    "meinjob": SitemapBoard(("https://meinjob.at/sitemap.xml",), board_job("meinjob"), "Austria", at_once=1,
                            pause=MEINJOB_PAUSE, listings="/job/"),
    # Germany's: 54,094 jobs, 8,908 dated inside two days, 9 in 120 of those gone up in them: a page's own date is true.
    "stellenanzeigen": SitemapBoard(
        ("https://www.stellenanzeigen.de/sitemaps/Ox5gK2ir7deJ69index-sitemap/",), board_job("stellenanzeigen"),
        "Germany", at_once=1, pause=STELLENANZEIGEN_PAUSE, files="job-sitemap"),
    # Germany's jobs in the environment: 930, listed without a date, each read once.
    "greenjobs": SitemapBoard(("https://www.greenjobs.de/sitemap.xml",), board_job("greenjobs"), "Germany",
                              listings="/stellenanzeige/"),
    # Lithuania's: 1,098 jobs.
    "cvlt": SitemapBoard(("https://www.cv.lt/sitemaps/sitemap_cvl_jobads_current.xml",), board_job("cvlt"),
                         "Lithuania", read=cvlt_page),
    # Estonia's, a small one: 72 jobs. Its large ones are read by nobody without their written consent.
    "kandideeri": SitemapBoard(("https://www.kandideeri.ee/sitemaps/jobs-1.xml",), board_job("kandideeri"), "Estonia"),
    # Belarus's: 12,298 jobs, some 500 new a day by their numbers, and old ones dated anew every day, on their pages too.
    "joblab": SitemapBoard(("https://joblab.by/shared/sitemap/vacancy.xml",), board_job("joblab"), "Belarus",
                           newest=SITEMAP_NEWEST),
    # IT jobs in Ukraine, and remote ones for Ukraine's people, Europe's or anybody: its feed of its 100 newest, some
    # 16 hours of them.
    "djinni": SitemapBoard(("https://djinni.co/jobs/rss/",), board_job("djinni"), "", read=djinni_page),
}


def sitemap_board(board: SitemapBoard, cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """A board read from its sitemaps: every listing they date inside the window that is not stored, and was not
    read at that date before, is read from its own page, those never read first and the newest of them first (eJobs
    dates every listing anew at 05:00 and answers about 16 pages a run: some 2,000 read already took a day's pages
    while 970 of its 8,786 waited unread, 2026-12-27), `at_once` at a time and `pause` seconds apart; its
    schema.org JobPosting gives its title, company, place and whole text (`job` makes it a job, dated by `_went_up`).
    A listing gone but still in its sitemap answers a redirect or a 404 (41 of 589 on Profession, 2026-12-01), and
    is passed over.

    Each listing read is remembered with its date beside the board's files' tags (`validators`), and read again only
    when a sitemap dates it anew: a listing stored under another board's posting, which `stored` never names, was
    read again every run while it lasted (13 of a run's 20 on Profession, 2026-12-01). By its date, and not as
    changed since the last full read, a sitemap that lags (karriere.at's, made once a day, each listing at the
    moment it went up), one dating a listing by its day alone (eFinancialCareers', Helplavoro's) and one dating
    every listing anew each morning (eJobs') each give every listing once. One remembered and then stored, or dated
    before the window, is forgotten.

    Each sitemap is asked with the tag of the copy last read, so one unchanged answers 304 and is not read again,
    and its tag is kept once every listing it gave was read. Where the run's time runs out first, or the board asks
    us to slow down (`job_pages`), the read ends there and the next run reads on: the listings read are remembered.
    Held back to the last full read instead, a list read again every run outgrew what a run could read (Reed's
    sitemaps, 2026-12-07)."""
    max_age, until = float(cfg.get("max_age_hours", 24)), cfg.get("until")
    stored = cfg.get("stored") or (lambda urls: set())
    known, keep = cfg.get("validators") or (dict, _forget)
    seen = known()
    edge = datetime.now(UTC) - timedelta(hours=max_age)
    with make_shared_client() as client:
        listed, tags = sitemap_listed(client, board, edge, seen=seen)
        held = stored(list(listed))
        new = sorted((url for url in listed if url not in held and seen.get(url) != listed[url]),
                     key=lambda url: (url not in seen, listed[url] or ""), reverse=True)
        marks = [(url, None, False) for url, at in seen.items()
                 if url in held or (parse_date(at) is not None and not is_since(at, edge))]
        done = 0
        try:
            for url, posting in job_pages(client, new, at_once=board.at_once, logger=logger, read=board.read,
                                          pause=board.pause):
                done += 1
                marks.append((url, listed[url], True))
                if posting:
                    yield [board.job(url, posting, _went_up(listed[url], posting["posted"]))]
                if until is not None and monotonic() >= until:
                    logger.warning("%s: the run's time ran out with %d of its %d new listings read; the next run "
                                   "reads on", url.split("/")[2], done, len(new))
                    break
        finally:
            keep(marks + (tags if done == len(new) else []))


def job_pages(client, urls: list[str], *, at_once: int, logger,
              read: Callable[[httpx.Response], dict | None] | None = None,
              pause: float = 0) -> Iterator[tuple[str, dict | None]]:
    """Each address's own page read, `at_once` at a time and `pause` seconds apart, for its schema.org JobPosting or
    as its board's `read` reads it: the address and what was read, `{}` for a page gone (a redirect, a 404, a 410),
    `None` for one with nothing to read, said once for all and not stored. A page that does not answer (a 5xx, or
    no connection) is passed over and said, to be read another time: one of karriere.at's answered 500 among
    hundreds that answered (2026-12-12). The pages not begun are not asked after the board asks us to slow down
    (429), which ends the read, said, or refuses us (403), which ends it unfinished: Profession.hu asked it of a
    read of 231 pages, eight at once (2026-12-12)."""
    def page(url: str) -> dict | object | None:
        if pause:
            time.sleep(pause)
        try:
            response = client.get(url, follow_redirects=False)
        except httpx.TransportError:
            return _UNANSWERED
        if response.status_code >= 500:
            return _UNANSWERED
        if response.is_redirect or response.status_code in (404, 410):
            return {}
        if response.status_code == 429:
            raise _SlowDown
        if response.status_code == 403:
            raise Unfinished(f"its site refused us (403) with {len(urls)} pages to read")
        return read(response) if read else jsonld_posting(response.raise_for_status().text)

    unread: list[str] = []
    done = unanswered = 0
    try:
        for url, posting in zip(urls, each_at_once(page, urls, at_once), strict=True):
            done += 1
            if posting is _UNANSWERED:
                unanswered += 1
                continue
            if posting is None:
                unread.append(url)
            yield url, posting
    except _SlowDown:
        logger.warning("%s: it asked us to slow down (429) with %d of %d pages read; the next run reads on",
                       urls[0].split("/")[2], done, len(urls))
    if unanswered:
        logger.warning("%s: %d page(s) did not answer, to be read another time", urls[0].split("/")[2], unanswered)
    if unread:
        logger.warning("%s: %d page(s) had nothing to read, so were not stored, e.g. %s",
                       unread[0].split("/")[2], len(unread), unread[0])


class _SlowDown(Exception):
    """A board's 429 to one of its pages."""


# A page that did not answer, beside the answers `job_pages` gives.
_UNANSWERED = object()


def _went_up(changed: str | None, posted: str | None) -> str | None:
    """When a sitemap's listing went up: the moment its sitemap says it changed, where its page says it went up that
    day, else the page's own date. An ad edited is listed again at the moment of the edit: 5 of 25 Profession ads
    changed in a day had gone up from 1 to 20 days before (2026-12-01). A sitemap that dates it by the day alone
    gives the page's own moment that day."""
    day = _day(posted)
    if day is None or (_day(changed) == day and len((changed or "").strip()) > 10):
        return changed
    return posted


def _day(when: str | None) -> date | None:
    """The day a board's time names, on the board's own clock. Read as UTC's day (`parse_date`), a moment between
    midnight and one in Berlin, two in summer, was the day before the one its page names, so a job that went up
    in that hour was dated by its day alone (2026-12-24)."""
    try:
        return datetime.fromisoformat((when or "").strip()).date()
    except ValueError:
        read = parse_date(when)
        return read.date() if read else None


# The date of a listing whose sitemap gives none, so that one read is remembered (`sitemap_board`) as any other is.
_UNDATED = "undated"


def sitemap_listed(client, board: SitemapBoard, edge: datetime, *,
                   seen: dict[str, str] | None = None) -> tuple[dict[str, str], list[tuple[str, str, bool]]]:
    """Every job a board's sitemaps date at or after `edge`, with when, and the tag of each sitemap read. A root is a
    sitemap, or an index of them, each read that has `files` in its address. A sitemap asked with the tag of the
    copy last read (`seen`) and unchanged answers 304, and gives nothing; an index is asked afresh every time, for
    its sitemaps change while it does not."""
    seen = seen or {}
    listed: dict[str, str] = {}
    tags: list[tuple[str, str, bool]] = []

    def one(address: str) -> None:
        answer = _sitemap(client, address, seen.get(address), edge if board.newest_first else None)
        if answer is None:
            return
        kind, entries, tag = answer
        if kind == "sitemap":
            files = [child for child, _changed in entries if board.files in child]
            for child in files[-board.last_files:]:     # -0: every one
                one(child)
            return
        if tag:
            tags.append((address, tag, True))
        jobs = [(url, at) for url, at in entries if url and board.listings in url]
        if board.newest:
            jobs = sorted(jobs, key=lambda job: int(re.search(r"\d+(?=\D*$)", job[0]).group()))[-board.newest:]
        listed.update((url, at or _UNDATED) for url, at in jobs if is_since(at, edge))

    for root in board.roots:
        one(root)
    return listed, tags


def _sitemap(client, address: str, tag: str | None,
             edge: datetime | None) -> tuple[str, list[tuple[str, str | None]], str | None] | None:
    """A sitemap as it arrives: whether it is an index (`sitemap`) or a list of pages (`url`, a feed's `item`s too),
    each entry's address with when it last changed, and its tag; `None` when it is unchanged since the copy tagged
    `tag`. With `edge`, a list kept newest first is read only to the first entry before it. By the tags' own names:
    Reed's job sitemaps name the standard's namespace with "https://", its index and everybody else's with "http://"
    (2026-12-01). A page that is no sitemap ends the read unfinished with what it says: eFinancialCareers' "Scheduled Maintenance", sent
    with a 200 to our address alone, was read as a sitemap of no jobs for four days (2026-12-27)."""
    def named(element) -> str:
        return element.tag.rsplit("}", 1)[-1]

    kind, entries = "url", []
    with client.stream("GET", address, headers={"If-None-Match": tag} if tag else {}) as response:
        if response.status_code == 304:
            return None
        response.raise_for_status()
        for _event, element in ET.iterparse(_Arriving(response.iter_bytes()), events=("end",)):
            if named(element) in ("url", "sitemap", "item"):
                kind = "sitemap" if named(element) == "sitemap" else "url"
                field = {named(part): (part.text or "").strip() for part in element}
                entries.append((field.get("loc") or field.get("link", ""),
                                field.get("lastmod") or _rfc822(field.get("pubDate"))))
                element.clear()
                if edge is not None and kind == "url" and not is_since(field.get("lastmod"), edge):
                    break
        if not entries and named(element) not in ("urlset", "sitemapindex", "rss"):
            raise Unfinished(f"its sitemap answered with another page: {' '.join(' '.join(element.itertext()).split())}")
        return kind, entries, response.headers.get("etag")


class _Arriving:
    """An answer's bytes as a file to parse while they arrive."""

    def __init__(self, chunks: Iterator[bytes]):
        self._chunks, self._left = chunks, b""

    def read(self, size: int = -1) -> bytes:
        while size < 0 or len(self._left) < size:
            chunk = next(self._chunks, None)
            if chunk is None:
                break
            self._left += chunk
        out, self._left = (self._left, b"") if size < 0 else (self._left[:size], self._left[size:])
        return out


def sitemap_entries(client, address: str, tag: str) -> list[tuple[str, str | None]]:
    """A sitemap's entries (`url`) or an index's sitemaps (`sitemap`): each address, with when it last changed."""
    answer = _sitemap(client, address, None, None)
    return [entry for entry in answer[1] if answer[0] == tag] if answer else []


# ── Arbeitnow ─────────────────────────────────────────────────────────

ARBEITNOW_API = "https://www.arbeitnow.com/api/job-board-api"


def gather_arbeitnow(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Arbeitnow's free API, read whole each run: the jobs of its five sites (.com, .co.uk, .fr, .ch, .nl) with
    their whole text, each page a slice of each site's list, 100 of .com's and 50 of each other's; 30 pages, 6,023
    jobs of its last seven days, 10 MB as sent, a page every `ARBEITNOW_PACE` seconds (2026-12-01). Each site's list is newest first only roughly: .com's
    held 60 jobs under a day old among older ones, one 0.7 hours old on its 26th page of 27, so no page says the
    rest are older. Its sitemaps date a job by when it was last looked at, about 500 an hour (16 of 16 not held had
    gone up between August and November), and its job numbers are in no order of time. Its terms: "a free public
    API for jobs, please do not abuse", a link back appreciated (a card's "Apply on Arbeitnow")."""
    max_age, until = cfg.get("max_age_hours", 24), cfg.get("until")
    with make_shared_client(headers=_JSON) as client:
        for page in itertools.count(1):
            if until is not None and monotonic() >= until:
                raise Unfinished(f"the run's time ran out at page {page}")
            body = client.get(ARBEITNOW_API, params={"page": page}).raise_for_status().json()
            yield [JobLink(url=j["url"], title=j.get("title", ""), company=j.get("company_name", ""),
                           location=j.get("location", ""), source="arbeitnow",
                           date_posted=epoch_to_iso(j.get("created_at")), snippet=_striptags(j.get("description")),
                           employment=", ".join(j.get("job_types") or []),
                           # Not remote could be hybrid: unknown, not on-site.
                           is_remote=True if j.get("remote") else None)
                   for j in body.get("data") or []
                   if j.get("url") and is_within_hours(epoch_to_iso(j.get("created_at")), max_age)]
            if not (body.get("links") or {}).get("next"):
                return
            time.sleep(ARBEITNOW_PACE)


# ── Remote OK ─────────────────────────────────────────────────────────

def gather_remoteok(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Remote OK's free API: its whole board, newest first with each job's text, in one request (100 jobs over five
    days, 2026-12-01). The first item is its terms: a link back to the job on Remote OK and its name shown, which a
    card's "Apply on Remote OK" is (`libs.corpus.boards`)."""
    max_age = cfg.get("max_age_hours", 24)
    with make_shared_client(headers=_JSON) as client:
        data = client.get("https://remoteok.com/api").raise_for_status().json()
    yield [JobLink(url=j["url"], title=j.get("position", ""), company=j.get("company", ""),
                   location=j.get("location") or "Remote", source="remoteok", date_posted=j.get("date"),
                   snippet=_striptags(j.get("description")), is_remote=True)
           for j in data if isinstance(j, dict) and j.get("url") and is_within_hours(j.get("date"), max_age)]


# ── Platsbanken (Sweden's public employment service) ─────────────────

# Its times are Stockholm's, written without an offset: an ad read at 19:51 UTC said it went up at 20:36
# (2026-11-22).
_STOCKHOLM = ZoneInfo("Europe/Stockholm")


def gather_platsbanken(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Every ad Sweden's public employment service published since the last full read, newest first, 100 a page until
    a short one, each with its whole text and its own link to apply: JobTech's official JobSearch API, no key, the
    ads under CC0. 148 went up in the 27 hours to a Sunday evening (2026-11-22). The window is asked in minutes, so
    the API's clock decides it, not ours; its search reads no further than its 2,000th ad, which is said."""
    window = max(1, round((datetime.now(UTC) - since_of(cfg)).total_seconds() / 60))
    with make_shared_client(headers=_JSON) as client:
        def page(number: int) -> list[dict]:
            if number * PLATSBANKEN_PAGE >= PLATSBANKEN_LAST:
                logger.warning("platsbanken: %d ads went up since the last full read, past the %d its search reads",
                               number * PLATSBANKEN_PAGE, PLATSBANKEN_LAST)
                return []
            return client.get("https://jobsearch.api.jobtechdev.se/search", params={
                "published-after": window, "sort": "pubdate-desc", "limit": PLATSBANKEN_PAGE,
                "offset": number * PLATSBANKEN_PAGE}).raise_for_status().json().get("hits") or []

        # Every ad it sends went up inside the window, which the search itself asked for.
        for hits in newest_first(page, lambda ad: None, since_of(cfg), size=PLATSBANKEN_PAGE, until=cfg.get("until")):
            out = []
            for ad in hits:
                if not ad.get("webpage_url"):
                    continue
                where = ad.get("workplace_address") or {}
                country = where.get("country")
                posted = ad.get("publication_date")
                apply = (ad.get("application_details") or {}).get("url") or ""
                out.append(JobLink(
                    url=ad["webpage_url"], title=ad.get("headline", ""),
                    company=(ad.get("employer") or {}).get("name", ""),
                    location=", ".join(part for part in (
                        where.get("municipality"), "Sweden" if country in (None, "", "Sverige") else country) if part),
                    source="platsbanken", snippet=_striptags((ad.get("description") or {}).get("text")),
                    employment=", ".join((ad.get(key) or {}).get("label") or "" for key in (
                        "working_hours_type", "employment_type", "duration")),
                    date_posted=_local(posted, _STOCKHOLM) if posted else None,
                    application_url=apply if apply.startswith("http") else None))
            yield out


def _local(posted: str | None, zone: ZoneInfo) -> str | None:
    """A board's time as one with its offset: its country's (Platsbanken's Stockholm, Reed's London) where it
    gives none."""
    if not posted:
        return None
    when = datetime.fromisoformat(posted)
    return (when if when.tzinfo else when.replace(tzinfo=zone)).isoformat()


# ── Reed (the UK) ─────────────────────────────────────────────────────

REED = "https://www.reed.co.uk"


def gather_reed(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """The UK's jobs from Reed, as its keyed API gives them (`reed_search`), then each one its sitemaps list and
    the search let past, once they are rebuilt (`_reed_sitemaps`).

    Its site's own list, newest first, was read from 2026-12-01: its Cloudflare refused the server every run, at
    its first page (403), while it answered the laptop on the same address, and refused the laptop too with a
    captcha on 2026-12-10. A wall is never got round: production stored no Reed job from 2026-12-01 20:29 UTC
    until this. Its API is what Reed gives programs, on the owner's key."""
    with make_shared_client(headers=_JSON) as client:
        yield from reed_search(client, cfg, logger)
        yield from _reed_sitemaps(client, cfg, logger)


def reed_search(client, cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Reed's API's search with no word: as deep as it reads (`REED_DEEPEST`), each job dated inside the window.
    It lists in an order of its own, neither by date nor by number, and the order moves: on a Saturday afternoon
    (2026-12-12, six reads from 13:44 to 15:48 UTC) its 2,000 held 23 to 74 jobs dated that day, anywhere from 0
    to 1,900 deep, and of the 75 its website showed made in that time, 53 (71%) were in a later read's 2,000; the
    rest are its sitemaps' net's. Its first three pages, read until 2026-12-01, held 3,000 to 3,800 jobs new to the
    platform a weekday. Its date has no time, so a window counts from midnight. Its text is a teaser of 450 characters
    ending "...", left out: the whole, its hours and where it is applied to are read from Reed's details API by
    the describer (`libs.corpus.postings`)."""
    max_age = cfg.get("max_age_hours", 48)
    for skip in range(0, REED_DEEPEST, REED_PAGE):
        jobs = client.get(f"{REED}/api/1.0/search", params={"resultsToTake": REED_PAGE, "resultsToSkip": skip}
                          ).raise_for_status().json().get("results") or []
        yield [JobLink(url=j["jobUrl"], title=j.get("jobTitle") or "", company=j.get("employerName") or "",
                       location=_in_uk(j.get("locationName")), source="reed", date_posted=_reed_day(j.get("date")))
               for j in jobs if j.get("jobUrl") and is_within_hours(_reed_day(j.get("date")), max_age)]
        if len(jobs) < REED_PAGE:
            return


def _reed_day(day: str | None) -> str | None:
    """Reed's "12/12/2026" as an ISO date, or `None` where it gives none."""
    try:
        return datetime.strptime(day or "", "%d/%m/%Y").date().isoformat()
    except ValueError:
        return None


def _reed_sitemaps(client, cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Reed's live-jobs sitemaps, every job it has open (111,308 in three files, 1.9 MB, 2026-12-01), said to be
    rebuilt about twice a day (they say when; a 12-hour cache), and read once after each rebuild: every job changed
    inside the window that is not held is read from Reed's details API, one at a time, the newest changed first,
    `REED_NET_MOST` a rebuild. The safety net behind the search, for the jobs its order keeps past its depth. From
    its API, its pages being behind the same wall as its list; a burst of 1,390 reads eight at once was refused
    (403) for an hour (2026-12-01). What they list lags: a file said rebuilt at 17:25 held nothing changed after
    11:02.

    Anything that stops it, a refusal, the run's time spent, its sitemaps walled as its list is, ends the net and
    not the run: the search's read stands and is the next run's start. Ending the run with it left the mark where
    it was, so each run read the whole list again and met a net of 39,946 pages it could never read before being
    refused (2026-12-07, the dev copy)."""
    until, max_age = cfg.get("until"), cfg.get("max_age_hours", 48)
    stored = cfg.get("stored") or (lambda urls: set())
    try:
        files = [address for address, _ in sitemap_entries(client, f"{REED}/sitemap.xml", "sitemap")
                 if "/live-jobs-" in address]
        rebuilt = [address for address in files
                   if is_since(_http_time(client.head(address).headers.get("last-modified")), since_of(cfg))]
        if not rebuilt:
            return
        changed = {url: at for address in rebuilt for url, at in sitemap_entries(client, address, "url")
                   if url and is_within_hours(at, max_age)}
        known = stored(list(changed))
        missing = sorted((url for url in changed if url not in known), key=lambda url: changed[url] or "",
                         reverse=True)
        for url in missing[:REED_NET_MOST]:
            if until is not None and monotonic() >= until:
                raise Unfinished("the run's time ran out")
            if job := _reed_details(client, url):
                yield [job]
    except (Unfinished, httpx.HTTPError) as stop:
        logger.warning("reed: its sitemaps' net stopped, %s; the search's read stands", stop)
        return
    logger.info("reed: its sitemaps were rebuilt; %d jobs changed in the window, %d the search had not given, the "
                "newest %d read from its API", len(changed), len(missing), min(len(missing), REED_NET_MOST))


def _reed_details(client, url: str) -> JobLink | None:
    """A job its sitemap lists, from Reed's details API: `None` for one it no longer has (a blank job numbered 0,
    or a 404). A refusal ends the net (`_reed_sitemaps`)."""
    number = re.search(r"/(\d+)(?:[/?#]|$)", url)
    answer = client.get(f"{REED}/api/1.0/jobs/{number.group(1)}") if number else None
    if answer is None or answer.status_code in (404, 410):
        return None
    if answer.status_code in (403, 429):
        raise Unfinished(f"its API refused us ({answer.status_code})")
    job = answer.raise_for_status().json()
    if not job.get("jobId"):
        return None
    return JobLink(url=url, title=job.get("jobTitle") or "", company=job.get("employerName") or "",
                   location=_in_uk(job.get("locationName")), source="reed", date_posted=_reed_day(job.get("datePosted")),
                   snippet=strip_html(job.get("jobDescription") or ""), employment=reed_employment(job),
                   application_url=job.get("externalUrl") if job.get("externalUrl") != job.get("jobUrl") else None)


def _in_uk(where: str | None) -> str:
    """A Reed place, in the UK: a town the place list does not know is still there, the only country Reed lists.
    Its API gives a postcode for most ("NN11DE"): alone, 168 of 200 could not be placed (2026-11-23)."""
    where = where or ""
    return where if "united kingdom" in where.lower() else f"{where}, United Kingdom".lstrip(", ")


def _http_time(text: str | None) -> str | None:
    """An HTTP date ("Tue, 01 Dec 2026 13:53:43 GMT") as ISO, or `None`, which `is_since` takes as new."""
    try:
        return parsedate_to_datetime(text or "").isoformat()
    except (TypeError, ValueError):
        return None


# ── Teaching Vacancies (England's schools, the Department for Education) ─────


def gather_teachingvacancies(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """The Department for Education's open API of every school job in England: 100 a page, newest first, each a
    schema.org JobPosting with its whole text, no key, under the Open Government Licence (its one exception: no
    fee for contacting, interviewing or hiring somebody who answered a listing). 5,782 jobs on 2026-12-01, its
    first page that day's. A date has no time, so the walk reads back to the start of the day of the last full
    read, and ends at the first page with nothing from then."""
    max_age = cfg.get("max_age_hours", 48)
    since = since_of(cfg).replace(hour=0, minute=0, second=0, microsecond=0)
    with make_shared_client(headers=_JSON) as client:
        def page(number: int) -> list[dict]:
            return client.get("https://teaching-vacancies.service.gov.uk/api/v1/jobs.json",
                              params={"page": number + 1}).raise_for_status().json().get("data") or []

        for jobs in newest_first(page, lambda j: j.get("datePosted"), since, size=TEACHING_PAGE,
                                 until=cfg.get("until")):
            out = []
            for j in jobs:
                if not j.get("url") or not is_within_hours(j.get("datePosted"), max_age):
                    continue
                town = (((j.get("jobLocation") or {}).get("address") or {}).get("addressLocality") or "").strip()
                out.append(JobLink(
                    url=j["url"], title=j.get("title") or "",
                    company=(j.get("hiringOrganization") or {}).get("name") or "",
                    location=f"{town}, United Kingdom".lstrip(", "), source="teachingvacancies",
                    date_posted=j.get("datePosted"), snippet=_striptags(j.get("description")),
                    employment=", ".join(kinds if isinstance(kinds := j.get("employmentType") or [], list)
                                         else [kinds])))
            yield out


# ── NAV Arbeidsplassen (Norway's public employment service) ───────────

NAV_FEED = "https://pam-stilling-feed.nav.no"


def gather_nav(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Norway's job ads, most of those advertised in the country, from NAV's official feed: everything changed
    since the last full read (If-Modified-Since), page after page to its end (86 changes in two hours of a Monday
    afternoon, 76 live; 2026-11-23). Its terms let a job site show the ads, and ask that a withdrawn one leave at
    once: it is passed on closed. Its token (`NAV_API_TOKEN`, asked of NAV by email) is added by the fetch layer. A
    live ad's text, when it went up and its link to apply are read from its entry (`libs.corpus.postings`), once.
    Each change is an entry, so an ad changed twice is in it twice (75 entries for 65 ads in two hours,
    2026-11-23): it is passed on once, as it stands at the last, after the feed's end."""
    address, headers = f"{NAV_FEED}/api/v1/feed", {"If-Modified-Since": format_datetime(since_of(cfg), usegmt=True)}
    until, latest = cfg.get("until"), {}
    with make_shared_client(headers=_JSON) as client:
        while True:
            if until is not None and monotonic() >= until:
                raise Unfinished("the run's time ran out before the feed's end")
            page = client.get(address, headers=headers).raise_for_status().json()
            for item in page.get("items") or []:
                entry = item.get("_feed_entry") or {}
                if entry.get("uuid"):
                    latest[entry["uuid"]] = JobLink(
                        url=f"https://arbeidsplassen.nav.no/stillinger/stilling/{entry['uuid']}",
                        title=entry.get("title") or "", company=entry.get("businessName") or "",
                        location=f"{(entry.get('municipal') or '').title()}, Norway".lstrip(", "), source="nav",
                        closed=entry.get("status") != "ACTIVE")
            if not page.get("items") or not page.get("next_url"):
                break
            address, headers = f"{NAV_FEED}{page['next_url']}", {}
    yield list(latest.values())


# ── Feina Activa (Catalonia's public employment service, the SOC) ─────

FEINA_ACTIVA = "https://feinaactiva.gencat.cat/api/offers/offers-xml"


def gather_feinaactiva(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Catalonia's public employment service (the SOC): every offer it publishes, in one XML file made as it is
    asked, in two lists, its board's and its offices' (4,949 offers on 2026-11-23, 116 dated that day by 17:00).
    Under the Generalitat's open licence: reuse, commercial too, crediting the SOC and leaving the text as it
    is. 7.5 MB a read, not compressed and with nothing to ask from, so the whole file each run. A date has no
    time, so a window counts from midnight. Its text is the offer's own parts, one after another, contract and
    hours with them: 420 of 4,949 had under 200 characters without, 208 with."""
    with make_shared_client() as client:
        root = ET.fromstring(client.get(FEINA_ACTIVA).raise_for_status().content)
    out: list[JobLink] = []
    for ad in root.iter("ad"):
        day, url = (ad.findtext("date") or "").strip().split("/"), (ad.findtext("url") or "").strip()
        posted = "-".join(reversed(day)) if len(day) == 3 else None
        if (not url.startswith("https://") or ad.findtext("status") != "PUBLISHED"
                or not is_within_hours(posted, cfg.get("max_age_hours", 48))):
            continue
        # The catalogue's way of writing a town with its article ("Albi, L'"), turned the way it is said.
        name, _, article = (ad.findtext("city") or "").strip().title().partition(", ")
        town = f"{article}{'' if article.endswith("'") else ' '}{name}" if article else name
        parts = ((ad.findtext(part) or "").strip()
                 for part in ("content", "experience", "requirements", "studies", "contract", "workingHours"))
        out.append(JobLink(url=url, title=(ad.findtext("title") or "").strip(),
                           company=(ad.findtext("company") or "").strip(), location=f"{town}, Spain".lstrip(", "),
                           source="feinaactiva", date_posted=posted, snippet="\n\n".join(p for p in parts if p),
                           employment=", ".join((ad.findtext(part) or "").strip()
                                                for part in ("contract", "workingHours"))))
    yield out


# ── Úřad práce ČR (Czechia's labour office) ───────────────────────────

UP_CZ = "https://data.mpsv.cz/od/soubory"
# Its times are Prague's, written as if they were UTC: the 30 November file, written at 22:05 UTC, held changes
# "at" 22:57 (2026-11-30).
_PRAGUE = ZoneInfo("Europe/Prague")


def gather_uradprace(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Every vacancy Czechia's labour office publishes, from MPSV's open data: one file a day of the day's changes,
    each new, changed or withdrawn ad whole (Monday 2026-11-30: 421 new, 569 changed, 978 withdrawn, 9.9 MB). No
    key, and no rights kept: "neobsahuje autorská díla … není autorskoprávně chráněnou databází" (data.mpsv.cz,
    podmínky užití). Each day's file in the window is asked for every run with the ETag of the copy last read
    (`validators`): one read already answers 304, one not made yet 404, and its tag is kept once its jobs are
    stored. Not as changed since our last run: a file is published after the time it says it was written, so
    every one from 2 to 5 December answered 304 to that, and none of their 737 new ads was read. They come late:
    the 30 November file was written at 22:05 UTC that day; the 1 December one never came.

    A withdrawn ad is passed on closed, and one its employer asked not to publish is passed over. Each ad's page
    is drawn by a script, so its text is the record's own: what the employer wrote, the skills and benefits it
    lists, then its pay and hours as the record states them. One shorter than a job is shown with
    (`MIN_DESCRIPTION`) is passed over, as its page would give the describer the site's menus instead: 129 of 421
    new ads, 2026-11-30. Its contact people's names, mail addresses and telephones are never read."""
    max_age, until = float(cfg.get("max_age_hours", 96)), cfg.get("until")
    known, keep = cfg.get("validators") or (dict, _forget)
    tags = known()
    today, towns, short = datetime.now(_PRAGUE).date(), None, 0
    days = [f"{today - timedelta(days=back)}" for back in range(math.ceil(max_age / 24), -1, -1)]
    keep([(day, None, False) for day in tags if day not in days])
    with make_shared_client(headers=_JSON) as client:
        for left, day in enumerate(days):
            if until is not None and monotonic() >= until:
                raise Unfinished(f"the run's time ran out with {len(days) - left} day files to ask for")
            response = client.get(f"{UP_CZ}/volna-mista-prirustek/volna-mista-prirustek-{day}.json",
                                  headers={"If-None-Match": tags[day]} if day in tags else {})
            if response.status_code in (304, 404):
                continue
            ads = response.raise_for_status().json().get("polozky") or []
            towns = towns or {town["id"]: town["nazev"]["cs"] for town in
                              client.get(f"{UP_CZ}/ciselniky/obce.json").raise_for_status().json()["polozky"]}
            out = []
            for ad in ads:
                url = f"https://up.gov.cz/volna-mista-v-cr#/volna-mista-detail/{ad['portalId']}"
                if _cz_code(ad, "typZmenyOpenData") == "zruseny":
                    out.append(JobLink(url=url, source="uradprace", closed=True))
                    continue
                posted = _went_up(_local(ad["datumZmeny"].removesuffix("Z"), _PRAGUE), ad["datumVlozeni"][:10])
                if _cz_code(ad, "zverejnovat") == "ne" or not is_within_hours(posted, max_age):
                    continue
                text = _cz_text(ad)
                if len(text) < MIN_DESCRIPTION:
                    short += 1
                    continue
                place = ad.get("mistoVykonuPrace") or {}
                where = [(place.get("obec") or {}).get("id")] + [
                    ((spot.get("adresa") or {}).get("obec") or {}).get("id") for spot in place.get("pracoviste") or []]
                town = next((towns[code] for code in where if code in towns), "")
                apply = ad.get("urlAdresa") or ""
                out.append(JobLink(url=url, title=(ad.get("pozadovanaProfese") or {}).get("cs") or "",
                                   company=(ad.get("zamestnavatel") or {}).get("nazev") or "",
                                   location=f"{town}, Czechia".lstrip(", "), source="uradprace", date_posted=posted,
                                   snippet=text, application_url=apply if apply.startswith("http") else None,
                                   employment=_cz_kinds(ad)))
            yield out
            # Its jobs are stored once the run asks for the next batch: only then is the file read.
            keep([(day, response.headers.get("etag"), True)])
    if short:
        logger.info("uradprace: %d ads in the window passed over, under %d characters of their own text",
                    short, MIN_DESCRIPTION)


def _forget(_polls) -> None:
    """Where a run keeps no validators (the completeness check): every file is read whole."""


def _cz_code(ad: dict, field: str) -> str:
    """The last part of one of its codes: "novy" of "TypyZmenOpenData/novy"."""
    return ((ad.get(field) or {}).get("id") or "").rsplit("/", 1)[-1]


# Its kinds of working relationship, in words.
_CZ_KINDS = {"plny": "plný úvazek", "zkraceny": "zkrácený úvazek", "dpp": "dohoda o provedení práce",
             "dpc": "dohoda o pracovní činnosti", "sluzebni": "služební poměr"}


def _cz_kinds(ad: dict) -> str:
    """Its hours and term in words: each kind of relationship it offers, and "na dobu určitou" (for a fixed time)
    where it ends on a date or is offered only as an agreement to do work (a DPP or DPČ), work as it is needed."""
    codes = [(kind.get("id") or "").rsplit("/", 1)[-1] for kind in ad.get("pracovnePravniVztahy") or []]
    fixed = ad.get("terminUkonceniPracovnihoPomeru") or (codes and set(codes) <= {"dpp", "dpc"})
    return ", ".join([_CZ_KINDS[code] for code in codes if code in _CZ_KINDS] + (["na dobu určitou"] if fixed else []))


def _cz_text(ad: dict) -> str:
    """What the employer wrote, the skills it asks for and the benefits it gives, then its pay and hours."""
    parts = [(ad.get("upresnujiciInformace") or {}).get("cs") or ""]
    parts += [item.get("popis") or "" for field in ("pozadovanaDovednost", "vyhodyVolnehoMista")
              for item in ad.get(field) or []]
    facts, pay = [], [f"{n:,}".replace(",", " ") for n in dict.fromkeys(
        n for n in (ad.get("mesicniMzdaOd"), ad.get("mesicniMzdaDo")) if n)]
    if pay:
        facts.append(f"Mzda: {' – '.join(pay)} CZK {'za hodinu' if _cz_code(ad, 'typMzdy') == 'hod' else 'měsíčně'}.")
    if ad.get("pocetHodinTydne"):
        facts.append(f"Úvazek: {ad['pocetHodinTydne']} hodin týdně.")
    return "\n\n".join(part.strip() for part in (*parts, " ".join(facts)) if part.strip())


# ── The Bundesagentur für Arbeit (Germany's employment agency) ───────

ARBEITSAGENTUR = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
# The key its job search documents for every caller (bund.dev's jobsuche-api), the same for all: not a secret.
ARBEITSAGENTUR_KEY = {"X-API-Key": "jobboerse-jobsuche"}
# Its times are Berlin's, written without an offset: a list read at 09:05 UTC said 10:05 (2026-12-02).
_BERLIN = ZoneInfo("Europe/Berlin")


def gather_arbeitsagentur(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Germany's employment agency's job search (990,388 jobs on 2026-12-02), the owner's permission given
    (2026-12-02): its list, newest change first, 100 a page, back to the last full read, as far as its 100th page
    (16 hours of a weekday, 2026-12-02); each job first published inside the window and not held yet, here or as
    another board's (`held`), read whole from its details, 8 at once (200 in 1.9 s with no refusal, 199 of them
    with 200 characters or more). Known by its address alone, the 1,400 another board had were read whole again
    every run, and no run reached the list's end from 21 to 27 December. A change to an older job is in the list
    too, and its first publication keeps it out. A refusal (403, 429) ends the run's read unfinished, the jobs not
    begun not asked. It closes a kept-alive connection as it is reused, now and then ("Server disconnected without
    sending a response", after 1,264 jobs of a first run, 2026-12-02): such a request is asked once more, on a new
    one."""
    since, max_age, until = since_of(cfg), cfg.get("max_age_hours", 48), cfg.get("until")
    stored, held = cfg.get("stored") or (lambda urls: set()), cfg.get("held") or (lambda link: False)
    with make_shared_client(headers={**_JSON, **ARBEITSAGENTUR_KEY}) as client:
        def page(number: int) -> list[dict]:
            if number >= ARBEITSAGENTUR_PAGES:
                logger.warning("arbeitsagentur: its list reads no further than its %d pages, %d jobs, and the "
                               "last full read was further back", ARBEITSAGENTUR_PAGES,
                               ARBEITSAGENTUR_PAGES * ARBEITSAGENTUR_PAGE)
                return []
            return _again(client.get, f"{ARBEITSAGENTUR}/pc/v6/jobs", params={
                "size": ARBEITSAGENTUR_PAGE, "page": number + 1}).raise_for_status().json().get("ergebnisliste") or []

        def details(job: dict) -> dict:
            if until is not None and monotonic() >= until:
                raise Unfinished("the run's time ran out before every new job's text was read")
            number = base64.b64encode(job["referenznummer"].encode()).decode()
            response = _again(client.get, f"{ARBEITSAGENTUR}/pc/v4/jobdetails/{number}")
            if response.status_code in (403, 429):
                raise Unfinished(f"its job search refused us ({response.status_code})")
            return response.json() if response.status_code == 200 else {}

        for jobs in newest_first(page, lambda job: _local(job.get("aenderungsdatum"), _BERLIN), since,
                                 size=ARBEITSAGENTUR_PAGE, until=until):
            fresh = {f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{job['referenznummer']}": job
                     for job in jobs if job.get("referenznummer")
                     and is_within_hours(job.get("datumErsteVeroeffentlichung"), max_age)}
            known = stored(list(fresh))
            new = [job for url, job in fresh.items() if url not in known and not held(_arbeitsagentur_job(job, {}))]
            yield [_arbeitsagentur_job(job, read) for job, read in
                   zip(new, each_at_once(details, new, ARBEITSAGENTUR_AT_ONCE), strict=True)]


def _again(send, url: str, **kwargs) -> httpx.Response:
    """A request (`client.get`, `client.post`), asked once more if the server closed the connection it was sent
    on."""
    try:
        return send(url, **kwargs)
    except httpx.RemoteProtocolError:
        return send(url, **kwargs)


def _arbeitsagentur_job(job: dict, read: dict) -> JobLink:
    """One job from its place in the list and its details: its text without the markdown it is written in."""
    where = ((job.get("stellenlokationen") or [{}])[0].get("adresse") or {})
    land = where.get("land") or "DEUTSCHLAND"
    text = re.sub(r"(?m)^#{1,6}\s*", "", read.get("stellenangebotsBeschreibung") or "").replace("**", "")
    return JobLink(url=f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{job['referenznummer']}",
                   title=job.get("stellenangebotsTitel") or job.get("hauptberuf") or "",
                   company=job.get("firma") or "",
                   location=", ".join(part for part in (where.get("ort"), "Germany" if land == "DEUTSCHLAND"
                                                        else land.title()) if part),
                   source="arbeitsagentur", snippet=text.strip(), application_url=job.get("externeURL"),
                   employment=_arbeitsagentur_kinds(read),
                   date_posted=_went_up(_local(job.get("aenderungsdatum"), _BERLIN),
                                        job.get("datumErsteVeroeffentlichung")))


def _arbeitsagentur_kinds(read: dict) -> str:
    """Its hours and term in words, from its details' flags: "Vollzeit, Teilzeit, befristet"."""
    return ", ".join(word for word, said in (
        ("Vollzeit", read.get("arbeitszeitVollzeit")),
        ("Teilzeit", any(value for key, value in read.items() if key.startswith("arbeitszeitTeilzeit"))),
        ("befristet", read.get("vertragsdauer") == "BEFRISTET"),
        ("unbefristet", read.get("vertragsdauer") == "UNBEFRISTET"),
        ("freiberuflich", read.get("stellenangebotsart") == "SELBSTAENDIGKEIT")) if said)


# ── Net-Empregos (Portugal) ──────────────────────────────────────────

NET_EMPREGOS = "https://www.net-empregos.com"


def gather_netempregos(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Portugal's largest free job board, the owner's permission given (2026-12-02): its feed of its 1,000 newest
    jobs (a day and a quarter, 1.2 MB), whole each run in its one request, as Remote OK's is, each job in the window
    not held yet with the feed's own text: its company, category, zone and the first 350 characters of its offer.
    Its pages are not read: after about seventy in a run they showed a candidate's sign-in instead of the offer
    (927 of 1,000, 2026-12-02). One shorter than a job is shown with is passed over, as its page would give the
    describer that sign-in."""
    max_age, stored = cfg.get("max_age_hours", 48), cfg.get("stored") or (lambda urls: set())
    with make_shared_client() as client:
        root = ET.fromstring(client.get(f"{NET_EMPREGOS}/rss.asp").raise_for_status().content)
    items = [item for item in root.iter("item") if (item.findtext("link") or "").startswith(NET_EMPREGOS)]
    known = stored([item.findtext("link") for item in items])
    out, short = [], 0
    for item in items:
        url, posted = item.findtext("link"), _rfc822(item.findtext("pubDate"))
        if url in known or not is_within_hours(posted, max_age):
            continue
        text = strip_html(html.unescape(item.findtext("description") or "")).replace("Ver Oferta de Emprego", "")
        if len(text.strip()) < MIN_DESCRIPTION:
            short += 1
            continue
        zone, title = re.search(r"Zona:\s*([^\n]+)", text), (item.findtext("title") or "").strip()
        out.append(JobLink(url=url, title=title,
                           company=(item.findtext("{http://purl.org/dc/elements/1.1/}creator") or "").strip(),
                           location=net_empregos_place(zone.group(1).strip() if zone else "", title),
                           source="netempregos", date_posted=posted, snippet=text.strip()))
    if short:
        logger.info("netempregos: %d jobs passed over, under %d characters", short, MIN_DESCRIPTION)
    yield out


def _rfc822(when: str | None) -> str | None:
    """A feed's date ("Tue, 1 Dec 2026 23:13:34 GMT") in ISO, or None."""
    try:
        return parsedate_to_datetime(when).isoformat() if when else None
    except (TypeError, ValueError):
        return None


# ── NVA (Latvia's State Employment Agency) ───────────────────────────

NVA = "https://cvvp.nva.gov.lv"
_RIGA = ZoneInfo("Europe/Riga")


def gather_nva(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Latvia's State Employment Agency's vacancies, open data (CC0) and open to read: its own list, newest first to
    the second, 100 a page, back to the last full read (some 1,200 open on 2026-12-30, 28 to 57 new a weekday), each
    not stored yet read whole from its record: what the employer wrote and asks for, then its pay. Its file on
    data.gov.lv has no text and is made once a night. One shorter than a job is shown with (`MIN_DESCRIPTION`, 4 of
    60) is passed over: a script draws its page. Its contact's name, mail address and telephone are never read."""
    max_age, stored, short = cfg.get("max_age_hours", 48), cfg.get("stored") or (lambda urls: set()), 0
    with make_shared_client(headers=_JSON) as client:
        def ask(what: str, **params) -> Any:
            return client.get(f"{NVA}/data/{what}", params=params).raise_for_status().json()

        def posted(ad: dict) -> str | None:
            return _local(ad.get("publicesanas_laiks"), _RIGA)

        for ads in newest_first(lambda number: ask("pub_vakance_list", limit=NVA_PAGE, offset=number * NVA_PAGE),
                                posted, since_of(cfg), size=NVA_PAGE, until=cfg.get("until")):
            fresh = {f"{NVA}/#/pub/vakances/{ad['id']}": ad for ad in ads if is_within_hours(posted(ad), max_age)}
            known, out = stored(list(fresh)), []
            for url, ad in fresh.items():
                if url in known:
                    continue
                read = ask(f"pub_vakance/{ad['id']}")
                parts = [strip_html(read.get(part) or "") for part in ("darba_apraksts", "papildus_prasibas")]
                if read.get("alga_no_lidz"):
                    parts.append(f"Alga: {read['alga_no_lidz']} EUR ({read.get('algas_izm_veids') or 'bruto'})")
                text = "\n\n".join(part for part in parts if part)
                if len(text) < MIN_DESCRIPTION:
                    short += 1
                    continue
                out.append(JobLink(
                    url=url, title=(ad.get("kla_profesija_nosaukums") or "").capitalize(),
                    # "SIA", as everybody writes a limited company, which a quarter of them write out.
                    company=re.sub("(?i)sabiedrība ar ierobežotu atbildību", "SIA",
                                   ad.get("uzn_uznemums_nosaukums") or ""),
                    location=f"{ad.get('vieta') or ''}, Latvia".lstrip(", "),
                    source="nva", date_posted=posted(ad), snippet=text,
                    employment=", ".join(read.get(kind) or "" for kind in ("slodze", "darba_veids"))))
            yield out
    if short:
        logger.info("nva: %d vacancies passed over, under %d characters", short, MIN_DESCRIPTION)


# ── France Travail (France's public employment service) ──────────────

FRANCE_TRAVAIL = "https://api.francetravail.fr/exp-rechercheoffre/public/v2/offres/recherche"
# Its regions, by the INSEE codes its own search page asks with ("84R"): thirteen on the mainland and five
# overseas. Their lists held 41,821 of the 41,911 offers the whole country's did in a week (2026-12-12).
FRANCE_TRAVAIL_REGIONS = ("84", "27", "53", "24", "94", "44", "32", "11", "28", "75", "76", "52", "93",
                          "01", "02", "03", "04", "06")
_PARIS = ZoneInfo("Europe/Paris")


def gather_francetravail(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """France Travail's own offers (167,856 open, 7,201 new in a day, 2026-12-12), the owner's permission given
    (2026-12-12): the list its site's search page reads, open to anybody (no key, no sign-in), newest first by
    when each was made, 150 a request, each with its whole text, back to the last full read. It reads no further
    than its 1,050th offer: where the last full read was further back (a first read, a stoppage) each region's own
    list is read as far, and a region whose list still ends short is said. Not the offers of its partner boards,
    another 49,000 a day shown on its site: those are other job sites'. An offer under 200 characters is passed
    over. A refusal (403, 429) ends the read unfinished."""
    since, max_age, until = since_of(cfg), cfg.get("max_age_hours", 24), cfg.get("until")
    seen: set[str] = set()
    short: list[str] = []
    thin = 0
    with make_shared_client(headers=_JSON) as client:
        def read(region: str) -> Iterator[list[dict]]:
            def page(number: int) -> list[dict]:
                first = number * FRANCE_TRAVAIL_PAGE
                if first >= FRANCE_TRAVAIL_DEPTH:
                    short.append(region)
                    return []
                time.sleep(FRANCE_TRAVAIL_PACE)
                response = _again(client.post, FRANCE_TRAVAIL, json={
                    "range": f"{first}-{first + FRANCE_TRAVAIL_PAGE - 1}", "tri": 1, "offresPartenaires": False,
                    **({"lieux": [{"code": f"{region}R"}]} if region else {})})
                if response.status_code in (403, 429):
                    raise Unfinished(f"its job list refused us ({response.status_code})")
                return response.raise_for_status().json().get("listeOffres") or []

            return newest_first(page, lambda offer: _local(offer.get("dateCreationIso"), _PARIS), since,
                                size=FRANCE_TRAVAIL_PAGE, until=until)

        def kept(offers: list[dict]) -> list[JobLink]:
            nonlocal thin
            new = [offer for offer in offers if offer.get("idOffre") and offer["idOffre"] not in seen
                   and is_within_hours(_local(offer.get("dateCreationIso"), _PARIS), max_age)]
            seen.update(offer["idOffre"] for offer in new)
            jobs = [_francetravail_job(offer) for offer in new]
            thin += sum(1 for job in jobs if len(job.snippet) < MIN_DESCRIPTION)
            return [job for job in jobs if len(job.snippet) >= MIN_DESCRIPTION]

        for offers in read(""):
            yield kept(offers)
        if short:
            # The whole country's list ended before the last full read: each region's reaches as far again.
            short.clear()
            for region in FRANCE_TRAVAIL_REGIONS:
                for offers in read(region):
                    yield kept(offers)
            if short:
                logger.warning("francetravail: the lists of %d region(s) end before the last full read at %s, so "
                               "offers made between are not read: %s", len(short), f"{since:%Y-%m-%d %H:%M} UTC",
                               ", ".join(short))
    if thin:
        logger.info("francetravail: %d new offers passed over, under %d characters", thin, MIN_DESCRIPTION)


def _francetravail_job(offer: dict) -> JobLink:
    """An offer as a job: its town, or its département where it names none, its text with its pay, contract and
    hours after it, and its contract and hours as it words them ("CDD - 6 Mois, Temps partiel")."""
    facts = " ".join(f"{label} : {' '.join(str(value).split())}." for label, value in (
        ("Salaire", offer.get("salaireLib") or offer.get("salaireComment")),
        ("Contrat", offer.get("typeContratLibLong")), ("Durée du travail", offer.get("dureeTravailLib"))) if value)
    where = (offer.get("lieuTravailCommuneLib") or offer.get("lieuTravailDepartementLib") or "").strip()
    return JobLink(
        url=f"https://candidat.francetravail.fr/offres/recherche/detail/{offer['idOffre']}",
        title=(offer.get("intituleOffre") or "").strip(), company=(offer.get("nomEntreprise") or "").strip(),
        location=f"{where}, France".lstrip(", "), source="francetravail",
        date_posted=_local(offer.get("dateCreationIso"), _PARIS),
        snippet="\n\n".join(part for part in ((offer.get("description") or "").strip(), facts) if part),
        employment=", ".join(word for word in (offer.get("typeContratLibLong"), offer.get("dureeTravailLibConverti"))
                             if word and word != "Non renseigné"))


# ── NHS Jobs (England and Wales) ─────────────────────────────────────

NHS_JOBS = "https://www.jobs.nhs.uk/api/v1/search_xml"


def gather_nhsjobs(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """Every vacancy NHS Jobs advertises (11,856 on 2026-12-07; 500 went up between noon and 16:16 that Monday),
    from the feed NHSBSA documents for reuse: "it is intended that this end point can be used by website developers
    wishing to embed results within their own pages or make use of the data in some other way" (its spec, V1.07).
    Newest first, 100 a page, back to the last full read. Its text is a cut of the advert, 142 to 153 characters,
    and its pages' terms forbid copying them without an agreement, so they are never read: a job's text is that cut
    and the facts its feed gives, pay, contract and closing date (owner, 2026-12-07), and one still too short to be
    shown is passed over. Times are London's, written without an offset, to the nanosecond. Its feed says nothing
    of a job's hours, and its lists of full-time and of part-time jobs do: read first, as far back, a job offered
    both ways being on both (2026-12-09)."""
    since, max_age, until = since_of(cfg), cfg.get("max_age_hours", 48), cfg.get("until")
    short = 0
    with make_shared_client() as client:
        def page(number: int, **only: str) -> list:
            return list(ET.fromstring(client.get(NHS_JOBS, params={
                "sort": "publicationDateDesc", "limit": NHS_PAGE, "page": number + 1, **only,
            }).raise_for_status().content).iter("vacancyDetails"))

        hours: dict[str | None, list[str]] = {}
        for pattern in ("full-time", "part-time"):
            for items in newest_first(lambda number, pattern=pattern: page(number, workingPattern=pattern),
                                      _nhs_posted, since, size=NHS_PAGE, until=until):
                for item in items:
                    hours.setdefault(item.findtext("id"), []).append(pattern)

        for items in newest_first(page, _nhs_posted, since, size=NHS_PAGE, until=until):
            out = []
            for item in items:
                posted, text, url = _nhs_posted(item), _nhs_text(item), (item.findtext("url") or "").strip()
                if not url.startswith("https://") or not is_within_hours(posted, max_age):
                    continue
                if len(text) < MIN_DESCRIPTION:
                    short += 1
                    continue
                town = (item.findtext("locations/location") or item.findtext("location") or "").split(",")[0]
                out.append(JobLink(url=url, title=(item.findtext("title") or "").strip(),
                                   company=(item.findtext("employer") or "").strip(), location=_in_uk(town.strip()),
                                   source="nhsjobs", date_posted=posted, snippet=text,
                                   employment=", ".join([*hours.get(item.findtext("id"), []),
                                                         item.findtext("type") or ""])))
            yield out
    if short:
        logger.info("nhsjobs: %d jobs passed over, under %d characters with their facts", short, MIN_DESCRIPTION)


_LONDON = ZoneInfo("Europe/London")


def _nhs_posted(item) -> str | None:
    """When it went up, in London's time: its nine digits of a second cut to six."""
    when = (item.findtext("postDate") or "").strip()
    return _local(re.sub(r"(\.\d{6})\d+$", r"\1", when), _LONDON) if when else None


def _nhs_text(item) -> str:
    """The cut of its advert, then its pay, contract and closing date as its feed states them. Its pay has no
    period: of 500, 419 topped £10,000, a year's, and 34 were under £100, an hour's; the 7 between are left
    without one."""
    pay = [float(n) for n in re.findall(r"£([\d.]+)", item.findtext("salary") or "")]
    facts = []
    if pay:
        period = " a year" if max(pay) >= 10_000 else " an hour" if max(pay) < 100 else ""
        facts.append(f"Salary: {' to '.join(f'£{n:,.2f}'.removesuffix('.00') for n in pay)}{period}.")
    if (kind := (item.findtext("type") or "").strip()):
        facts.append(f"Contract: {kind}.")
    if (closes := (item.findtext("closeDate") or "").strip()):
        facts.append(f"Closes {closes}.")
    return "\n\n".join(part for part in ((item.findtext("description") or "").strip(), " ".join(facts)) if part)


# ── Find an apprenticeship (England) ─────────────────────────────────

APPRENTICESHIPS = "https://api.apprenticeships.education.gov.uk/vacancies/vacancy"
# Its key, made by the owner with a name, an email and a password; without it the board is not read.
APPRENTICESHIPS_KEY = "APPRENTICESHIPS_API_KEY"


def gather_apprenticeships(cfg: dict[str, Any], logger) -> Iterator[list[JobLink]]:
    """England's apprenticeships, from the Department for Education's Display Advert API, which Find an
    apprenticeship's adverts come from (3,726 live on 2026-12-07, 60 to 100 a working day, 28% in construction,
    engineering and care): newest first ("AgeDesc ... from newest to oldest"), 100 a page, each with its whole
    text (`IncludeDetails`), back to the last full read. "All content is available under the Open Government
    Licence v3.0." Built from its published specification before a key was made: what each address line holds
    is unmeasured, so a town is the first of the last lines given."""
    since, max_age, until = since_of(cfg), cfg.get("max_age_hours", 48), cfg.get("until")
    key = os.environ.get(APPRENTICESHIPS_KEY, "").strip()
    with make_shared_client(headers={**_JSON, "X-Version": "2", "Ocp-Apim-Subscription-Key": key}) as client:
        def page(number: int) -> list[dict]:
            return client.get(APPRENTICESHIPS, params={
                "Sort": "AgeDesc", "PageSize": APPRENTICESHIPS_PAGE, "PageNumber": number + 1, "IncludeDetails": "true",
            }).raise_for_status().json().get("vacancies") or []

        for ads in newest_first(page, lambda ad: ad.get("postedDate"), since, size=APPRENTICESHIPS_PAGE,
                                until=until):
            yield [JobLink(url=ad["vacancyUrl"], title=(ad.get("title") or "").strip(),
                           company=(ad.get("employerName") or "").strip(), location=_in_uk(_apprenticeship_town(ad)),
                           source="apprenticeships", date_posted=ad.get("postedDate"),
                           snippet=strip_html(ad.get("fullDescription") or ad.get("description") or ""),
                           application_url=ad["applicationUrl"] if str(ad.get("applicationUrl") or "").startswith(
                               "http") else None)
                   for ad in ads if ad.get("vacancyUrl") and is_within_hours(ad.get("postedDate"), max_age)]


def _apprenticeship_town(ad: dict) -> str:
    """Its first address's last line given, before the postcode: a town or a county."""
    where = (ad.get("addresses") or [{}])[0] or {}
    return next((where[line].strip() for line in ("addressLine4", "addressLine3", "addressLine2", "addressLine1")
                 if (where.get(line) or "").strip()), "")
