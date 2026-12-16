"""Direct company ATS job boards — real company postings, not aggregators."""
from __future__ import annotations

import html
import itertools
import json
import os
import re
import threading
import unicodedata
from dataclasses import dataclass, field
import defusedxml.ElementTree as ET   # not stdlib ET: these parse third-party feeds
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import partial
from time import monotonic
from typing import Any, Callable

import httpx

from libs.corpus.filters import epoch_to_iso, is_within_hours
from libs.corpus.ats import AtsRepository
from libs.corpus.geo import country_name, posting_country, read_country, workday_country
from libs.corpus.postings import fetch_job, strip_html
from libs.corpus.repository import MIN_DESCRIPTION
from libs.corpus.site_limits import (
    ATS_AT_ONCE,
    ATS_FAMILY_AT_ONCE,
    ATS_LARGEST_ANSWER,
    ATS_TIMEOUT,
    LEVER_TIMEOUT,
    TEAMTAILOR_PAGE,
    TEAMTAILOR_PAGES,
)
from services.harvester.fetch import make_shared_client
from services.harvester.sources.base import JobLink, Unfinished

_BOARD_TURNS = threading.BoundedSemaphore(ATS_AT_ONCE)

# One pooled client shared by every board poll.
_CLIENT: httpx.Client | None = None
_CLIENT_LOCK = threading.Lock()


def _http() -> httpx.Client:
    global _CLIENT
    if _CLIENT is None:
        with _CLIENT_LOCK:
            if _CLIENT is None:
                _CLIENT = make_shared_client(
                    timeout=ATS_TIMEOUT, follow_redirects=True,
                    limits=httpx.Limits(max_connections=ATS_AT_ONCE, max_keepalive_connections=ATS_AT_ONCE // 2))
    return _CLIENT


# ── token harvesting ─────────────────────────────────────────────────────
# Lowercasing and dedup moved into AtsRepository.add_tokens: normalising at the storage boundary.
def load_harvested(repo: AtsRepository, ats: str) -> list[str]:
    return repo.live_tokens(ats)


# ── ETag cache (conditional polling) ──────────────────────────────────────
# Rows in Postgres, not the reference's whole-map JSON rewrite under a spinlock that lost writers.
def _load_etags(repo: AtsRepository, ats: str) -> dict[str, str]:
    return repo.etags(ats)


# What a fetcher answers for a board its ATS says is not there (a 404, a tenant that gates its API): no jobs,
# to a caller that reads only the jobs, and to the poll the one answer that gives a board up. Told from a
# board with nothing open today, which has jobs another day, by being this very list.
GONE: list[JobLink] = []
# What the poll notes for a board that did not answer at all.
_FAILED = object()
# A board not asked this run: the run's share for the company boards was spent before its turn.
_LATER = object()


# ── generic gather: poll the companies, keep what is recent, dedup ────────────────────

def gather_ats(cfg: dict[str, Any], logger, *, ats: str, repo: AtsRepository,
               fetch_company: Callable[[str, str | None], tuple[list[JobLink] | None, str | None]]
               ) -> Iterator[list[JobLink]]:
    """Poll every known company board for one ATS, conditionally where the board supports ETags, each board's jobs
    passed on the moment it answers: a family's boards took minutes, and a job read in its first second waited for
    the last of them before it was stored (2026-12-01).

    A board is given up (`AtsRepository.record_polls`) only when its ATS says it is not there (`GONE`). One
    that did not answer (a timeout, a 429, a 5xx, the resolver down) says nothing about itself, and one
    with nothing open today has jobs another day: both are asked again next run. Either used to read as an
    empty board, an empty board as a dead one, and nothing asks a dead board again: 542 of the dev copy's 565
    had gone that way (2026-11-20).

    The boards asked longest ago go first, and none is started after `cfg["until"]`, the company boards' share
    of the run (`cycle.run_cycle`): the rest are the first the next run asks. Every board a crawl lists
    (14,294, 2026-11-23) is more than one run can ask, Workable's 3,664 at two at a time above all. A board its ATS
    refuses (429) is asked again after the rest, like any that did not answer (Recruitee then answered 167 of 342),
    and refused again it is the next run's first: Greenhouse refused 857 to 1,147 of its 2,227 a run past its
    allowance (2026-12-12/13), and every board was marked asked, so each run asked in the same order and refused
    the same boards, those found last, which were never read."""
    seed = [str(t).strip().lower() for t in (cfg.get("companies") or []) if str(t).strip()]
    companies = list(dict.fromkeys(
        seed + (load_harvested(repo, ats) if cfg.get("use_harvested", True) else [])))
    if not companies:
        return
    max_age = int(cfg.get("posted_within_hours", 0)) or int(cfg.get("max_age_hours", 24))
    use_cond = cfg.get("conditional", True)
    etags = _load_etags(repo, ats) if use_cond else {}
    # For the ATS whose API names no company (Ashby, Lever): the name the board was stored with, or
    # its address written as words.
    names = repo.names(ats)
    until = cfg.get("until")

    def _one(token: str) -> tuple[str, Any, str | None, str]:
        if until is not None and monotonic() >= until:
            return token, _LATER, None, ""
        try:
            with _BOARD_TURNS:
                jobs, etag = fetch_company(token, etags.get(token) if use_cond else None, within=max_age)
            return token, jobs, etag, ""
        except Unfinished as stop:
            # Its jobs read in part, the rest not answered or past the run's share (`fetch_workday`): the ones
            # read are kept, and the board is the next run's first.
            return token, stop, None, str(stop)
        except Exception as exc:
            # Why, without the board's own address, so the boards that failed alike are counted together.
            return token, _FAILED, None, re.sub(r"https?://\S+", "<url>", f"{type(exc).__name__}: {exc}")[:90]

    tally, seen = _Tally(), set()
    # Per-ATS worker cap: some boards (Recruitee) answer 429 to a burst, so `concurrency` goes lower.
    workers = int(cfg.get("concurrency", ATS_FAMILY_AT_ONCE))
    with ThreadPoolExecutor(max_workers=max(1, min(len(companies), workers))) as pool:
        # A board that did not answer is asked once more, after the rest: of one run's, nearly all were the
        # resolver giving up on a burst of new addresses, and answered a moment later (2026-11-23).
        for first in (True, False):
            for future in as_completed([pool.submit(_one, token) for token in (companies if first else tally.again)]):
                token, jobs, etag, why = future.result()
                kept = []
                for jl in tally.answered(token, jobs, etag, why, first=first):
                    jl.company = jl.company or names.get(token) or token.replace("-", " ").title()
                    if is_within_hours(jl.date_posted, max_age) and jl.url and jl.url not in seen:
                        seen.add(jl.url)
                        kept.append(jl)
                if kept:
                    yield kept
    repo.record_asked(ats, tally.asked)
    if use_cond:
        repo.record_polls(ats, tally.outcomes)
    if tally.refused:
        logger.warning("%s: %d of %d boards refused us (429), the first the next run asks", ats, tally.refused,
                       len(companies))
    if tally.unfinished:
        logger.warning("%s: %d of %d boards read in part, the first the next run asks: %s", ats,
                       tally.unfinished.total(), len(companies), dict(tally.unfinished))
    if tally.unanswered:
        logger.warning("%s: %d of %d boards did not answer twice, and are asked next run: %s", ats,
                       sum(tally.unanswered.values()), len(companies), dict(tally.unanswered.most_common(3)))
    logger.info("%s: polled %d companies (%d unchanged/304, %d asked twice, %d did not answer, %d left for the next "
                "run) -> %d relevant recent jobs", ats, len(companies) - len(tally.later), tally.unchanged,
                len(tally.again), sum(tally.unanswered.values()), len(tally.later), len(seen))


@dataclass
class _Tally:
    """What one family's poll learnt of its boards, written to the repository once every board has answered."""

    asked: list[str] = field(default_factory=list)
    later: list[str] = field(default_factory=list)
    again: list[str] = field(default_factory=list)
    unchanged: int = 0
    refused: int = 0
    outcomes: list[tuple[str, str | None, bool]] = field(default_factory=list)
    unanswered: Counter[str] = field(default_factory=Counter)
    unfinished: Counter[str] = field(default_factory=Counter)

    def answered(self, token: str, jobs: Any, etag: str | None, why: str, *, first: bool) -> list[JobLink]:
        """The jobs one board's answer gives, the board noted for the repository and the log."""
        if jobs is _LATER:
            self.later.append(token)
        elif isinstance(jobs, Unfinished):
            self.later.append(token)
            self.unfinished[why] += 1
            return jobs.jobs
        elif jobs is _FAILED and first:
            self.again.append(token)
        elif jobs is _FAILED and re.search(r"\b429\b", why):   # refused twice: the next run asks it first
            self.later.append(token)
            self.refused += 1
        elif jobs is _FAILED:                     # no answer, twice: nothing learnt about the board
            self.asked.append(token)
            self.unanswered[why] += 1
        else:
            self.asked.append(token)
            self.outcomes.append((token, etag, jobs is not GONE))
            if jobs is None:                      # 304 Not Modified -> nothing new to ingest
                self.unchanged += 1
            return jobs or []
        return []

# ── per-ATS fetch: (token, prev_etag) -> (jobs|None, new_etag) ────────────
# None means 304 Not Modified (board unchanged, skip); `GONE` a board that is not there; [] one with nothing
# open; and an answer that is none of those is raised, for the caller to count.


def _conditional_body(url: str, etag: str | None,
                      timeout: float = ATS_TIMEOUT) -> tuple[bytearray | None, str | None, str]:
    """A board's answer as read, unless it is unchanged (`etag`) or gone: (body|None, new_etag, status), status
    in {'ok','304','dead'}."""
    with _http().stream("GET", url, headers={"if-none-match": etag} if etag else None, timeout=timeout) as r:
        if r.status_code == 304:
            return None, etag, "304"
        if r.status_code == 404:
            return None, None, "dead"
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
        body = bytearray()
        for chunk in r.iter_bytes():
            body += chunk
            if len(body) > ATS_LARGEST_ANSWER:
                raise RuntimeError(f"an answer over {ATS_LARGEST_ANSWER // 1_000_000} MB")
        return body, r.headers.get("etag"), "ok"


def _conditional_get(url: str, etag: str | None,
                     timeout: float = ATS_TIMEOUT) -> tuple[httpx.Response | None, str | None, str]:
    """Returns (response|None, new_etag, status). status in {'ok','304','dead'}."""
    body, new_etag, status = _conditional_body(url, etag, timeout)
    return (None if body is None else httpx.Response(200, content=bytes(body))), new_etag, status


def _postings(body: bytearray, marked: str, keep: Callable[[dict], JobLink | None]) -> list[JobLink]:
    """What a board's answer gives the run: each posting made into a job the moment it is read whole, or into
    nothing for one outside the run's window, its texts let go at once. A posting is an object with the field
    `marked`. Parsed whole first, OpenAI's 14 MB on Ashby held about 100 MB while it was read, and every posting
    of it, though a run keeps the few in its window; Ashby's boards, Lever's and Recruitee's took 203, 228 and
    95 MB above the harvester's 67 (2026-11-24)."""
    found: list[JobLink] = []

    def each(value: dict) -> dict | None:
        if marked not in value:
            return value
        if (link := keep(value)) is not None:
            found.append(link)
        return None

    json.loads(body, object_hook=each)
    return found


def _in_window(date: str | None, within: float | None) -> bool:
    """A job a run keeps, asked before anything is made of it: cleaning every offer's text is what made
    Recruitee's 627 boards take 476 s for 172 jobs in the window, and 226 s once only those were cleaned
    (2026-11-23). `within` is the run's window in hours; none (the seed's probe) is every job."""
    return within is None or is_within_hours(date, within)


def fetch_greenhouse(token: str, etag: str | None = None,
                     within: float | None = None) -> tuple[list[JobLink] | None, str | None]:
    """A board's jobs without their text, which a new job's page gives once (the describer). With it
    (`content=true`) the largest boards answer 12 to 17 times as much, SpaceX 33 MB and Anduril 46 MB, and a board
    is sent whole again whenever one of its jobs changes: 28.9 MB for the laptop's 221 boards without (2026-11-23)."""
    body, new_etag, status = _conditional_body(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", etag)
    if status != "ok":
        return (None if status == "304" else GONE), new_etag

    def keep(j: dict) -> JobLink | None:
        url = (j.get("absolute_url") or "").strip()
        loc, date = ((j.get("location") or {}).get("name") or "").strip(), j.get("first_published") or j.get("updated_at")
        if not url or not _in_window(date, within):
            return None
        return JobLink(url=url, title=(j.get("title") or "").strip(),
                       company=(j.get("company_name") or token).strip(), location=loc,
                       source="greenhouse", date_posted=date, employment=_greenhouse_kind(j),
                       snippet=(j.get("title") or ""), is_remote=(True if "remote" in loc.lower() else None))

    return _postings(body, "absolute_url", keep), new_etag


# The fields a company adds to its Greenhouse jobs for their hours and term, by their names: "Employment Type",
# "Time Type", "Employee Type", "Job Type", "Worker Sub - Type". On 7,000 of 11,176 jobs of 79 boards
# (2026-12-09); "Shift Type" and "Workplace Type" say something else.
_GREENHOUSE_KIND = re.compile(r"(?i)^(?:employment|employee|time|job|worker sub\W*) ?type\b")


def _greenhouse_kind(job: dict) -> str:
    """What a company's own fields say of a Greenhouse job's hours and term: "Full-time, Regular"."""
    return ", ".join(str(field["value"]) for field in job.get("metadata") or []
                     if field.get("value") and _GREENHOUSE_KIND.search(field.get("name") or ""))


def fetch_ashby(token: str, etag: str | None = None,
                within: float | None = None) -> tuple[list[JobLink] | None, str | None]:
    body, new_etag, status = _conditional_body(f"https://api.ashbyhq.com/posting-api/job-board/{token}", etag)
    if status != "ok":
        return (None if status == "304" else GONE), new_etag

    def keep(j: dict) -> JobLink | None:
        url = (j.get("jobUrl") or j.get("applyUrl") or "").strip()
        if not url or j.get("isListed") is False or not _in_window(j.get("publishedAt"), within):
            return None
        loc = (j.get("location") or "").strip()
        return JobLink(url=url, title=(j.get("title") or "").strip(),
                       company="", location=loc, source="ashby",
                       date_posted=j.get("publishedAt"), employment=j.get("employmentType") or "",
                       # The HTML, whose lists are lists: the plain text makes each item a paragraph.
                       snippet=(strip_html(j.get("descriptionHtml") or "") or j.get("descriptionPlain")
                                or j.get("title") or ""),
                       is_remote=(True if (j.get("isRemote") or "remote" in loc.lower()) else None))

    return _postings(body, "jobUrl", keep), new_etag


def fetch_lever(token: str, etag: str | None = None,
                within: float | None = None) -> tuple[list[JobLink] | None, str | None]:
    body, new_etag, status = _conditional_body(f"https://api.lever.co/v0/postings/{token}?mode=json", etag,
                                               timeout=LEVER_TIMEOUT)
    if status != "ok":
        return (None if status == "304" else GONE), new_etag

    def keep(j: dict) -> JobLink | None:
        url = (j.get("hostedUrl") or j.get("applyUrl") or "").strip()
        if not url or not _in_window(epoch_to_iso(j.get("createdAt")), within):
            return None
        loc = ((j.get("categories") or {}).get("location") or "").strip()
        return JobLink(url=url, title=(j.get("text") or "").strip(),
                       company="", location=loc, source="lever",
                       date_posted=epoch_to_iso(j.get("createdAt")),
                       employment=(j.get("categories") or {}).get("commitment") or "",
                       snippet=_lever_text(j) or j.get("text") or "",
                       is_remote=(True if "remote" in loc.lower() else None))

    return _postings(body, "hostedUrl", keep), new_etag


def _lever_text(posting: dict) -> str:
    """A Lever posting whole: its opening, each of its lists under its heading (what you will do, what
    you bring), and its closing. `descriptionPlain` is the opening alone, which is all that was kept
    until 2026-11-03."""
    lists = "".join(f"<h4>{html.escape(each.get('text') or '')}</h4><ul>{each.get('content') or ''}</ul>"
                    for each in posting.get("lists") or [])
    return strip_html(f"<div>{posting.get('description') or ''}</div>{lists}"
                      f"<div>{posting.get('additional') or ''}</div>")


def fetch_smartrecruiters(token: str, etag: str | None = None,
                          within: float | None = None) -> tuple[list[JobLink] | None, str | None]:
    r, new_etag, status = _conditional_get(
        f"https://api.smartrecruiters.com/v1/companies/{token}/postings?limit=100", etag)
    if status != "ok":
        return (None if status == "304" else GONE), new_etag
    out = []
    for j in (r.json().get("content") or []):
        ident = ((j.get("company") or {}).get("identifier") or token).strip()
        # Its own name ("Bosch Group"), not the identifier in its address ("BoschGroup").
        company = ((j.get("company") or {}).get("name") or ident).strip()
        jid = (j.get("id") or "").strip()
        if not jid or not _in_window(j.get("releasedDate"), within):
            continue
        loc = j.get("location") or {}
        loc_str = ", ".join(x for x in [loc.get("city"), (loc.get("country") or "").upper()] if x)
        out.append(JobLink(url=f"https://jobs.smartrecruiters.com/{ident}/{jid}",
                           title=(j.get("name") or "").strip(), company=company, location=loc_str,
                           source="smartrecruiters", date_posted=j.get("releasedDate"),
                           employment=": ".join(x for x in ((j.get("typeOfEmployment") or {}).get("id"),
                                                            (j.get("typeOfEmployment") or {}).get("label")) if x),
                           snippet=(j.get("name") or ""),
                           is_remote=(True if (loc.get("remote") or "remote" in loc_str.lower()) else None)))
    return out, new_etag


def fetch_recruitee(token: str, etag: str | None = None,
                    within: float | None = None) -> tuple[list[JobLink] | None, str | None]:
    body, new_etag, status = _conditional_body(f"https://{token}.recruitee.com/api/offers/", etag)
    if status != "ok":
        return (None if status == "304" else GONE), new_etag

    def keep(j: dict) -> JobLink | None:
        url = (j.get("careers_url") or "").strip()
        # Recruitee dates look like "2026-07-07 12:47:47 UTC" — drop the suffix so the parser accepts it.
        date = (j.get("published_at") or j.get("created_at") or "").replace(" UTC", "").strip() or None
        if not url or not _in_window(date, within):
            return None
        loc = (j.get("location") or ", ".join(x for x in [j.get("city"), j.get("country")] if x)).strip()
        return JobLink(url=url, title=(j.get("title") or "").strip(),
                       company=(j.get("company_name") or token).strip(), location=loc,
                       source="recruitee", date_posted=date, employment=j.get("employment_type_code") or "",
                       snippet=strip_html(j.get("description") or "") or j.get("title") or "",
                       is_remote=(True if (j.get("remote") or "remote" in loc.lower()) else None))

    return _postings(body, "careers_url", keep), new_etag


def fetch_breezy(token: str, etag: str | None = None,
                 within: float | None = None) -> tuple[list[JobLink] | None, str | None]:
    r, new_etag, status = _conditional_get(f"https://{token}.breezy.hr/json", etag)
    if status != "ok":
        return (None if status == "304" else GONE), new_etag
    out = []
    for j in (r.json() or []):
        url = (j.get("url") or "").strip()
        if not url or not _in_window(j.get("published_date"), within):
            continue
        loc = j.get("location") or {}
        city = loc.get("city") or ""
        country = ((loc.get("country") or {}).get("name") or "") if isinstance(loc.get("country"), dict) else ""
        loc_str = ", ".join(x for x in [city, country] if x)
        out.append(JobLink(url=url, title=(j.get("name") or "").strip(),
                           company=token.replace("-", " ").title(), location=loc_str, source="breezy",
                           date_posted=j.get("published_date"), snippet=(j.get("name") or ""),
                           employment=(j.get("type") or {}).get("name") or "",
                           is_remote=(True if (loc.get("is_remote") or "remote" in loc_str.lower()) else None)))
    return out, new_etag




def _wd_date(posted_on: str | None) -> str | None:
    """Workday's postedOn is day-granularity text: 'Posted Today', 'Posted 2 Days Ago'."""
    s = (posted_on or "").lower()
    if "today" in s:
        days = 0
    elif "yesterday" in s:
        days = 1
    else:
        m = re.search(r"(\d+)\+?\s*days?\s+ago", s)
        if not m:
            return None
        days = int(m.group(1))
    return (datetime.now(timezone.utc).date() - timedelta(days=days)).isoformat()


def fetch_workday(token: str, etag: str | None = None, within: float | None = None,
                  countries: frozenset[str] | None = None,
                  place: Callable[[str, str, str], None] | None = None, until: float | None = None,
                  untexted: Callable[[list[str]], set[str]] | None = None,
                  texts: Counter | None = None) -> tuple[list[JobLink] | None, str | None]:
    """token = 'tenant:wdN:site' (all three live in every myworkdayjobs.com job URL). Its list is newest first
    as near as Workday keeps it, 20 a page, by the day each went up, and is read to the first page reaching
    past the window: five pages a board were a run's most until 2026-12-01, when Circle K listed 630 jobs in
    four days and Hitachi 212, and a run read 100 of each. A page the same as the one before ends it.

    Asked for `countries`, the ones people picked, in one list (`_wd_asks`): its own place is "2 Locations" or
    "Store 4707062 Eliot ME" as often as not, and a job in no readable country was kept and shown to everyone;
    21,317 of the 22,475 jobs waiting for their texts were Workday's, most in the United States (production,
    2026-12-13). A job whose place names no country is put in the first of them, most jobs first, whose own
    list holds it. 17 boards (2026-12-13): read whole, 39 asks and 425 jobs kept, 306 in no country; by
    country, 96 asks and 173 kept, 4 in no country. A board listing none of them, or with nothing new on its
    first page, is asked nothing more; one with no countries to ask by is read whole.

    A company whose list holds one country has every job there (owner, 2026-12-14: "find out in another way
    which country its from"), its place as often a hospital ("ADVENTHEALTH LAKE WALES") or a town another
    country has ("Florence", MUSC's, read as Italy). Its jobs found now are put there, and the ones stored
    before (`place`, `CorpusRepository.place_board`): read whole before it was asked by country, 7,338 Workday
    jobs in no country were shown to everyone, and 445 of 13 American employers' were placed in Europe
    (server_db, 2026-12-14). Any other job whose place names no country is put in the one its address names
    (`geo.workday_country`): 18,830 open jobs of companies asked whole were in none (server_db, 2026-12-15).

    Each job of it `untexted` names is given its text before it is stored (`_wd_texts`)."""
    try:
        tenant, wd, site = token.split(":", 2)
    except ValueError:
        return GONE, None    # malformed harvested token -> dead
    api = f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
    base = f"https://{tenant}.{wd}.myworkdayjobs.com/{site}"
    first = _wd_page(api, {}, 0)
    if first is None:
        return GONE, None
    listed_in = _wd_countries(first.get("facets"))
    _, only, only_name = listed_in[1][0] if listed_in and len(listed_in[1]) == 1 else (None, None, None)
    if only and place:
        place(base, only, only_name)
    asks = _wd_asks(listed_in, countries)
    placed: dict[str, tuple[str, str]] = {}
    if asks is None:
        listed = list(_wd_listed(api, {}, within, first=first))
    elif not (ids := [each for each, _, _ in asks[1]] + asks[2]) or not any(
            _in_window(_wd_date(j.get("postedOn")), within) for j in first.get("jobPostings") or []):
        listed = []    # none of them listed (an empty filter is none: the whole list), or nothing new
    else:
        key, picked, unread = asks
        listed = list(_wd_listed(api, {key: ids}, within))
        unsaid = {j.get("externalPath") for j, _ in listed if posting_country(j.get("locationsText")) is None}
        for each, code, name in picked:
            if not unsaid:
                break
            found = unsaid if len(picked) + len(unread) == 1 else unsaid & {
                j.get("externalPath") for j, _ in _wd_listed(api, {key: [each]}, within)}
            placed |= dict.fromkeys(found, (code, name))
            unsaid -= found
    out: list[JobLink] = []
    for j, date in listed:
        path = (j.get("externalPath") or "").strip()
        title = (j.get("title") or "").strip()
        location = (j.get("locationsText") or "").strip()
        if not path or not title:
            continue
        code, name = placed.get(path, (only, only_name))
        if not code and posting_country(location) is None and (code := workday_country(path)):
            name = country_name(code)
        if code and posting_country(location) != code:
            location = f"{location}, {name}" if location else name
        out.append(JobLink(url=base + path, title=title, company=tenant.replace("-", " ").title(),
                           location=location, within=code, source="workday", date_posted=date, snippet=title))
    return _wd_texts(out, countries=countries, until=until, untexted=untexted, texts=texts), None


# The companies' readers add up what their jobs' details answered, one at a time.
_TEXTS_LOCK = threading.Lock()


def _wd_texts(links: list[JobLink], *, countries: frozenset[str] | None, until: float | None,
              untexted: Callable[[list[str]], set[str]] | None, texts: Counter | None) -> list[JobLink]:
    """A company's jobs, each one somebody's country could hold and not stored with its whole text (`untexted`)
    given it now, in the session its list has just opened: Workday answers a job's details there alone. Read in
    a later run, in a session opened again for it, a job waited: 85 for two to ten hours, every text on the
    platform waiting past the hour, all of them Workday's (server_db, 2026-12-16). Now a job is stored with its
    text or not at all, and one left out is read on its company's next read.

    One whose text is too short to show is left out, and one Workday says has gone is closed. The country its
    details name puts it there once stored, where its list and address name none (`JobLink.page_country`).
    When Workday stops answering, or the run's share is spent (`until`), the jobs read are kept and the company
    is the next run's first (`Unfinished`). What each detail answered is added to `texts`, for the log."""
    if untexted is None or not links:
        return links
    waiting = untexted([link.url for link in links])
    kept: list[JobLink] = []
    outcomes: dict[str, int] = {}
    try:
        for link in links:
            if link.url not in waiting or not link.picked(countries):
                kept.append(link)
                continue
            if until is not None and monotonic() >= until:
                raise Unfinished("the run's time ran out before every job's text was read", kept)
            posting = fetch_job(link.url, client=_http(), title=link.title, stats=outcomes)
            if posting.get("throttled"):
                raise Unfinished("Workday did not answer a job's text", kept)
            if posting.get("accepting") is False:
                link.closed = True
            elif len(posting.description) < MIN_DESCRIPTION:
                outcomes["workday_too_short"] = outcomes.get("workday_too_short", 0) + 1
                continue
            else:
                link.snippet, link.page_country = posting.description, posting.get("country")
                link.employment = posting.get("employment") or ""
            kept.append(link)
    finally:
        if texts is not None:
            with _TEXTS_LOCK:
                texts.update(outcomes)
    return kept


def _wd_page(api: str, applied: dict, page: int) -> dict | None:
    """One page of a Workday list, or `None` for a board that is not there: 401 or 403, the tenant gates the
    API; 404 or 422, no such tenant or site. Only its first, unfiltered page says so."""
    r = _http().post(api, json={"appliedFacets": applied, "limit": 20, "offset": page * 20, "searchText": ""})
    if r.status_code in (401, 403, 404, 422) and not applied and not page:
        return None
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    return r.json()


def _wd_listed(api: str, applied: dict, within: float | None,
               first: dict | None = None) -> Iterator[tuple[dict, str | None]]:
    """Each posting of a Workday list in the window, with its day, `first` its first page where it was asked."""
    previous: list | None = None
    for page in itertools.count():
        postings = ((first if first is not None and not page else _wd_page(api, applied, page)) or {}).get(
            "jobPostings") or []
        if postings == previous:
            return
        previous, stale = postings, False
        for j in postings:
            date = _wd_date(j.get("postedOn"))
            if _in_window(date, within):
                yield j, date
            else:
                stale = True
        if stale or len(postings) < 20:
            return


def _wd_countries(facets: list | None) -> tuple[str, list[tuple[str, str | None, str]]] | None:
    """A Workday list's facet of countries: its name, and the id, code and name of each country the company
    lists jobs in, most jobs first, the code `None` where its name does not read ("Hong Kong", one written in
    French). `None` for a list with no facet of countries. Its ids are the same at every company (Airbus,
    Kyndryl, Sandvik), under a name of its own ("locationCountry", "Country"), sometimes inside another
    (2026-12-13)."""
    facet = next((each for each in _wd_facets(facets)
                  if "country" in str(each.get("facetParameter")).lower()), None)
    if facet is None:
        return None
    values = sorted(facet["values"], key=lambda value: -int(value.get("count") or 0))
    return facet["facetParameter"], [(value.get("id"), read_country(value.get("descriptor")),
                                      value.get("descriptor")) for value in values]


def _wd_asks(listed_in: tuple[str, list[tuple[str, str | None, str]]] | None, countries: frozenset[str] | None
             ) -> tuple[str, list[tuple[str, str, str]], list[str]] | None:
    """What a Workday list is asked by for `countries`: its facet's name; the id, code and name of each of
    them it lists jobs in, most jobs first; and the ids of the countries whose names do not read, asked too so
    no job is lost to a name. `None`, read it whole: no countries to ask by, or no facet of countries
    (`_wd_countries`)."""
    if countries is None or listed_in is None:
        return None
    key, read = listed_in
    return key, [each for each in read if each[1] in countries], [each for each, code, _ in read if code is None]


def _wd_facets(facets: list | None) -> Iterator[dict]:
    """A Workday list's facets that name values to ask by, those inside another (`locationMainGroup`) too."""
    for each in facets or []:
        values = each.get("values") or []
        if values and "values" in values[0]:
            yield from _wd_facets(values)
        elif values:
            yield each


def fetch_personio(token: str, etag: str | None = None,
                   within: float | None = None) -> tuple[list[JobLink] | None, str | None]:
    """Public XML feed, ETag-capable. The .de host mirrors .com accounts, so one host serves all."""
    r, new_etag, status = _conditional_get(f"https://{token}.jobs.personio.de/xml", etag)
    if status != "ok":
        return (None if status == "304" else GONE), new_etag
    try:
        root = ET.fromstring(r.content)
    except ET.ParseError:
        return [], new_etag
    out = []
    for pos in root.iter("position"):
        pid = (pos.findtext("id") or "").strip()
        title = (pos.findtext("name") or "").strip()
        date = (pos.findtext("createdAt") or "").strip() or None
        if not pid or not title or not _in_window(date, within):
            continue
        offices = [pos.findtext("office") or ""] + \
                  [o.text or "" for o in pos.findall("additionalOffices/office")]
        loc = ", ".join(dict.fromkeys(x.strip() for x in offices if x and x.strip()))
        # jobDescriptions/*/value carries CDATA HTML paragraphs, each its own.
        desc = strip_html("".join(f"<div>{v.text or ''}</div>" for v in pos.iter("value")))
        hay = f"{loc} {pos.findtext('schedule') or ''}".lower()
        out.append(JobLink(url=f"https://{token}.jobs.personio.de/job/{pid}", title=title,
                           company=(pos.findtext("subcompany") or "").strip() or token,
                           location=loc, source="personio",
                           date_posted=date, snippet=f"{title}\n{desc}",
                           employment=", ".join(x for x in ((pos.findtext("employmentType") or "").strip(),
                                                            (pos.findtext("schedule") or "").strip()) if x),
                           is_remote=(True if "remote" in hay else None)))
    return out, new_etag


def fetch_workable(token: str, etag: str | None = None,
                   within: float | None = None) -> tuple[list[JobLink] | None, str | None]:
    """v1 widget JSON — public, verified 2026-07-08 (the v3 path that 404'd before is POST-only). Each job with
    its whole text (`details=true`), which its page never gives: the page is a script that draws the job, and
    held its title alone for every Workable job stored before (2026-12-13). As fast as without it: 0.16 s
    against 0.26, about five times the bytes, 0.35 MB for a board of 78 jobs."""
    r, new_etag, status = _conditional_get(
        f"https://apply.workable.com/api/v1/widget/accounts/{token}?details=true", etag)
    if status != "ok":
        return (None if status == "304" else GONE), new_etag
    d = r.json()
    company = (d.get("name") or token).strip()
    out = []
    for j in (d.get("jobs") or []):
        url = (j.get("url") or j.get("shortlink") or "").strip()
        date = j.get("published_on") or j.get("created_at")
        if not url or not _in_window(date, within):
            continue
        loc = ", ".join(x for x in [j.get("city"), j.get("country")] if x)
        out.append(JobLink(url=url, title=(j.get("title") or "").strip(), company=company,
                           location=loc, source="workable", date_posted=date,
                           employment=j.get("employment_type") or "",
                           snippet=strip_html(j.get("description") or ""),
                           is_remote=(True if (j.get("telecommuting") or "remote" in loc.lower())
                                      else None)))
    return out, new_etag


# A Teamtailor feed's own fields.
_TT = "{https://teamtailor.com/locations}"


def fetch_teamtailor(token: str, etag: str | None = None,
                     within: float | None = None) -> tuple[list[JobLink] | None, str | None]:
    """A company's public feed (`<token>.teamtailor.com/jobs.rss`), which Teamtailor publishes for job boards to
    read, and a 404 for a company that is not there: each job with its whole text, its time to the second and
    every place it is in, the company as the feed's title names it. Measured 2026-11-23: care homes, restaurants
    and builders in Sweden among the 17 our postings named.

    Read whole every run, never asked "changed since?": the tag its feed sends does not follow its jobs. One
    board sent the same tag with 7 jobs, 4, 2 and none (`offset`, `per_page`), and a `Last-Modified` two months
    before its newest job; production kept the feed's current tag and none of the jobs under it, so every run
    after was told "not modified". Of the jobs its 555 boards listed in 72 hours production held 77%, half
    of those it had stored over half an hour late and a quarter over nine hours (2026-12-12). Whole, the 555
    are 9 s and 44 MB. No tag is sent and none is given back to keep (`AtsRepository.record_polls`)."""
    r, _tag, status = _conditional_get(f"https://{token}.teamtailor.com/jobs.rss", None)
    if status != "ok":
        return GONE, None
    out: list[JobLink] = []
    for page in range(TEAMTAILOR_PAGES):
        if page:
            r = _http().get(f"https://{token}.teamtailor.com/jobs.rss", params={"offset": page * TEAMTAILOR_PAGE},
                            timeout=ATS_TIMEOUT)
            if r.status_code != 200:
                # Not an end of its feed: the board did not answer, and is asked again (`gather_ats`).
                raise RuntimeError(f"HTTP {r.status_code}")
        channel = ET.fromstring(r.content).find("channel")
        items = channel.findall("item") if channel is not None else []
        for item in items:
            url, title = (item.findtext("link") or "").strip(), (item.findtext("title") or "").strip()
            date = _rss_time(item.findtext("pubDate"))
            if not url or not title or not _in_window(date, within):
                continue
            places = dict.fromkeys(", ".join(part for part in (
                (place.findtext(f"{_TT}city") or "").strip(), (place.findtext(f"{_TT}country") or "").strip())
                if part) for place in item.iter(f"{_TT}location"))
            out.append(JobLink(url=url, title=title, company=(channel.findtext("title") or token).strip(),
                               location="; ".join(each for each in places if each), source="teamtailor",
                               date_posted=date, snippet=strip_html(item.findtext("description") or ""),
                               is_remote=True if (item.findtext("remoteStatus") or "").strip() == "fully" else None))
        if len(items) < TEAMTAILOR_PAGE:
            break
    return out, None


def _rss_time(text: str | None) -> str | None:
    """An RSS time ("Mon, 23 Nov 2026 13:58:33 +0100") as ISO, or `None` where it gives none."""
    try:
        return parsedate_to_datetime((text or "").strip()).isoformat()
    except (TypeError, ValueError):
        return None


# The ATS whose board is one name, which a company's own name can be tried as: by the seed list
# (`deploy/scripts/seed_ats.py`) and by the names postings carry (`cycle._boards_by_name`). Workday needs a
# tenant, a data centre and a site, so it is found from postings' links only.
FETCHERS: dict[str, Callable[[str], tuple[list[JobLink] | None, str | None]]] = {
    "greenhouse": fetch_greenhouse, "lever": fetch_lever, "ashby": fetch_ashby, "workable": fetch_workable,
    "recruitee": fetch_recruitee, "personio": fetch_personio, "smartrecruiters": fetch_smartrecruiters,
    "breezy": fetch_breezy, "teamtailor": fetch_teamtailor}


def spellings(name: str) -> list[str]:
    """The board names a company's name is tried as: written together and with hyphens ("grafanalabs",
    "grafana-labs"), accents dropped."""
    plain = unicodedata.normalize("NFKD", name.casefold()).encode("ascii", "ignore").decode()
    words = re.findall(r"[a-z0-9]+", plain)
    return list(dict.fromkeys(["".join(words), "-".join(words)])) if words else []


def gather_greenhouse(cfg: dict[str, Any], logger, repo: AtsRepository) -> Iterator[list[JobLink]]:
    return gather_ats(cfg, logger, repo=repo, ats="greenhouse", fetch_company=fetch_greenhouse)


def gather_ashby(cfg: dict[str, Any], logger, repo: AtsRepository) -> Iterator[list[JobLink]]:
    return gather_ats(cfg, logger, repo=repo, ats="ashby", fetch_company=fetch_ashby)


def gather_lever(cfg: dict[str, Any], logger, repo: AtsRepository) -> Iterator[list[JobLink]]:
    return gather_ats(cfg, logger, repo=repo, ats="lever", fetch_company=fetch_lever)


def gather_smartrecruiters(cfg: dict[str, Any], logger, repo: AtsRepository) -> Iterator[list[JobLink]]:
    return gather_ats(cfg, logger, repo=repo, ats="smartrecruiters", fetch_company=fetch_smartrecruiters)


def gather_recruitee(cfg: dict[str, Any], logger, repo: AtsRepository) -> Iterator[list[JobLink]]:
    return gather_ats(cfg, logger, repo=repo, ats="recruitee", fetch_company=fetch_recruitee)


def gather_breezy(cfg: dict[str, Any], logger, repo: AtsRepository) -> Iterator[list[JobLink]]:
    return gather_ats(cfg, logger, repo=repo, ats="breezy", fetch_company=fetch_breezy)


def gather_workday(cfg: dict[str, Any], logger, repo: AtsRepository) -> Iterator[list[JobLink]]:
    texts: Counter[str] = Counter()
    yield from gather_ats(cfg, logger, repo=repo, ats="workday", fetch_company=partial(
        fetch_workday, countries=cfg.get("countries"), place=cfg.get("place"), until=cfg.get("until"),
        untexted=cfg.get("untexted"), texts=texts))
    if texts:
        logger.info("workday: its jobs' texts, read with their lists: %s", dict(texts))


def gather_personio(cfg: dict[str, Any], logger, repo: AtsRepository) -> Iterator[list[JobLink]]:
    return gather_ats(cfg, logger, repo=repo, ats="personio", fetch_company=fetch_personio)


def gather_workable(cfg: dict[str, Any], logger, repo: AtsRepository) -> Iterator[list[JobLink]]:
    return gather_ats(cfg, logger, repo=repo, ats="workable", fetch_company=fetch_workable)


def gather_teamtailor(cfg: dict[str, Any], logger, repo: AtsRepository) -> Iterator[list[JobLink]]:
    return gather_ats(cfg, logger, repo=repo, ats="teamtailor", fetch_company=fetch_teamtailor)


