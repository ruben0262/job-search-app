"""The front page and the jobs page. Both ask `libs.matching`, the one answer to "which jobs"."""
from __future__ import annotations

import logging
import uuid as _uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, StringConstraints, ValidationError, field_validator
from pymongo.database import Database

from libs import fit, prompts
from libs.corpus import salary
from libs.corpus.boards import apply_on, board_name
from libs.corpus.freshness import platform_windows, shelf_life
from libs.corpus.geo import CITIES, CONTINENTS, continent_of, country_name
from libs.corpus.postings import paragraphs
from libs.corpus.texts import texts
from libs.db import get, now
from libs.db.models import BuiltDocument, CorpusJob, User, UserJobState
from libs.db.models.tenant import record_state
from libs.documents import about
from libs.documents.saved import for_jobs
from libs.matching import Match, norm, offers, page
from libs.matching import narrowing as narrowed
from libs.membership import FREE, PLANS, Arrival, arrival, choosing, is_admin, tier, trial_for
from libs.obs import audit
from libs.onboarding import onboarding_state
from libs.settings import HARVEST_SOURCES, list_most, snapshot
from libs.tenant import applications
from libs.tenant.filters import theirs_now, theirs_to_open
from services.api.deps import current_user, get_db
from services.api.onboarding_routes import AboutLength, OnboardingSteps, about_length
from services.api.saved_routes import JobDocument, job_document

logger = logging.getLogger(__name__)
router = APIRouter(tags=["dashboard"])

FEED_PAGE = 25
# How many jobs' texts one request may ask for: a ceiling on a script, four pages' worth. A page asks for its
# own (`web/src/jobtext.ts`).
TEXTS_AT_ONCE = 100


class DashboardBanner(BaseModel):
    level: Literal["error", "warning", "info"]
    key: str
    text: str


class PlanDashboard(BaseModel):
    """Between the email link and setting up: Free or the membership, picked first (owner, 2026-11-12), and
    nothing else of the site until it is (`libs.membership.choosing`)."""
    stage: Literal["plan"]
    is_admin: bool
    member: bool


class OnboardingDashboard(BaseModel):
    stage: Literal["onboarding"]
    # `onboarding_state(...).as_dict()`, in onboarding's own model: its pages are onboarding's to define.
    onboarding: OnboardingSteps
    is_admin: bool
    # On a paid plan, or given one (`libs.membership`); without one the site is theirs, a share of the new
    # jobs at once and the rest a week late.
    member: bool
    # What their plan gives (`libs.membership.PLANS`): what a page shows or offers by.
    areas: list[str]


# A continent, by the code `libs.corpus.geo.CONTINENTS` gives it; a country, by its ISO code; a town, with its
# country ("DE/Berlin", as the filters offer it, `libs.matching.offered`).
Continent = Literal[tuple(CONTINENTS)]
CountryCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
Town = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}/.+$", max_length=90)]
# An employer, by whole words of its name: "LEGO" is "The LEGO Group" too.
Employer = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class Narrowing(BaseModel):
    """The filters every list has and every alert keeps, named as `/feed` takes them (`narrowing`): remote
    only, as many continents, countries, towns ("DE/Berlin"), job sites and employers as are picked."""
    remote: bool = False
    source: list[str] = Field([], max_length=60)
    continent: list[Continent] = Field([], max_length=len(CONTINENTS))
    country: list[CountryCode] = Field([], max_length=250)
    city: list[Town] = Field([], max_length=200)
    company: list[Employer] = Field([], max_length=20)


class JobFilters(Narrowing):
    """The Jobs page's filters, named as `/feed` takes them, kept for each person so the page opens as they
    left it, on any device (owner, 2026-11-07). A field left out is its default, which is what a new
    account sees. Places and job sites are lists, as many of each as somebody picks (owner, 2026-11-24)."""
    q: str = Field("", max_length=200)
    # "Last 24 hours" for everybody until they choose another (owner, 2026-11-07). None: "Any time", the
    # whole job shelf life.
    since_hours: int | None = Field(24, ge=1, le=24 * 60)
    sort: Literal["best", "newest", "arrived"] = "best"
    # False: only the jobs with no CV made yet. None: every job.
    made: bool | None = None
    word: list[str] = Field(default_factory=list, max_length=50)
    min_words: int = Field(1, ge=1, le=50)
    # Only the jobs whose match score shows this or more (`libs.fit`); None: every job.
    min_fit: int | None = Field(None, ge=1, le=10)

    @field_validator("source", "country", "city", mode="before")
    @classmethod
    def _one_of_each(cls, value: object) -> object:
        """Filters saved before 2026-11-24 held one job site, country and city each, a city by its slug
        ("munich"): as a list of it, a city named as a town is now."""
        if not isinstance(value, str):
            return value
        place = CITIES.get(value)
        return [f"{next(iter(place.countries))}/{place.label}" if place else value] if value else []


class ReadyDashboard(BaseModel):
    """What every signed-in page needs before it draws. No count of matches: the jobs page is the
    front page and counts its own list, and asking here as well was a second full match run on every
    load — /dashboard went from 150 ms to 13 ms (median, 2,000 rows) without it."""
    stage: Literal["ready"]
    is_admin: bool
    # Their name as they last saved it (`/onboarding/identity`): whose account the menu's foot is (owner,
    # 2026-12-11). Set before a dashboard is ready (`libs.onboarding.state`, "review"): None only by a fault.
    name: str | None
    # On a paid plan, or given one (`libs.membership`); without one the site is theirs, a share of the new
    # jobs at once and the rest a week late.
    member: bool
    # What their plan gives (`libs.membership.PLANS`): what a page shows or offers by.
    areas: list[str]
    # How many jobs they said they applied to — moved only by "Mark as applied".
    applied: int
    banners: list[DashboardBanner]
    # What the Jobs page opens with: theirs as they left it, or the defaults.
    job_filters: JobFilters
    # How much their About you says: too little, and the menu, the bell and My documents ask for more (owner,
    # 2026-11-22).
    about: AboutLength
    # Their plan (`libs.membership.tier`), and how long after a member the new jobs outside its share reach
    # their list, in hours (`libs.membership.Arrival.wait`): 0 where none waits, a member's. Which way up a
    # page's button names (owner, 2026-11-23), and whether Jobs asks how many wait (`/feed/waiting`).
    plan: Literal["free", "starter", "member"]
    wait_hours: int
    # The free days a membership would start with for them (`libs.membership.trial_for`), which the menu's way
    # up offers (owner, 2026-12-22: "wrapped in 7 day free trial"): none on Starter, or after any
    # subscription.
    trial_days: int
    # An admin made them an affiliate (`User.affiliate_at`): the menu has their page.
    affiliate: bool


class FeedSalary(BaseModel):
    min: float
    max: float
    currency: str
    period: str
    raw: str


class FeedJob(BaseModel):
    id: int
    title: str
    company: str | None
    location: str | None
    # The country the place was read as, as an ISO code: what the card names first.
    country: str | None
    is_remote: bool | None
    url: str
    source: str
    # What its button says after "Apply on": the board's name, or "the job's site" for one somebody added.
    apply_on: str
    # The green words that matched, anywhere in the job: why it is on the page.
    words: list[str]
    posted_at: datetime | None
    first_seen_at: datetime | None
    # When it reached their list (`libs.membership.Arrival.when`): as its text was read, or their plan's wait
    # after that for a job outside its share. What makes it new. None for a job not read from their Jobs
    # list: one they brought in by its link.
    reached_at: datetime | None
    # Read off its text, which the card itself does not carry (owner, 2026-11-21: "remove the jobs
    # descriptions"): the page reads the whole text ahead, from `/jobs/descriptions`, so a job opens at once.
    salary: FeedSalary | None
    # The CVs and cover letters made for it, newest first: still downloadable after a refresh.
    documents: list[JobDocument]
    # They bookmarked it: it is under Bookmarks too.
    bookmarked: bool
    # How well it fits them, 1 to 10 (`libs.fit`), for a plan with match scores and documents to compare with;
    # None otherwise.
    fit: int | None = None


class FeedSource(BaseModel):
    name: str
    # The board's name as people write it: "LinkedIn", "No Fluff Jobs".
    label: str
    # How many of their jobs came from it, before any filter.
    jobs: int


class FeedWord(BaseModel):
    name: str
    # How many of their jobs have it, before any filter.
    jobs: int


class FeedPlace(BaseModel):
    # A continent's code (`libs.corpus.geo.CONTINENTS`), a country's ISO code, or a town with its country:
    # "DE/Berlin".
    value: str
    label: str
    # How many of the list's jobs are there, before any filter.
    jobs: int
    # Where it is: a country's continent, a town's country. None for a continent.
    within: str | None = None


class Offers(BaseModel):
    """What a list's filters offer, each with how many of its jobs have it, most first, counted before any
    filter, so another can be picked: the job sites its jobs came from, and the continents, countries and
    towns they are in."""
    sources: list[FeedSource]
    continents: list[FeedPlace]
    countries: list[FeedPlace]
    cities: list[FeedPlace]


def offers_of(sources: list[tuple[str, int]], countries: list[tuple[str, int]],
              cities: list[tuple[str, int]]) -> Offers:
    """`Offers` from the counts the database made (`libs.matching.offered`): each named, each place with
    where it is, and the continents added up from their countries."""
    continents: Counter[str] = Counter()
    for code, count in countries:
        if continent := continent_of(code):
            continents[continent] += count
    return Offers(
        sources=[FeedSource(name=name, label=board_name(name), jobs=count) for name, count in sources],
        continents=[FeedPlace(value=key, label=CONTINENTS[key], jobs=count)
                    for key, count in sorted(continents.items(), key=lambda item: (-item[1], item[0]))],
        countries=[FeedPlace(value=code, label=country_name(code), jobs=count, within=continent_of(code))
                   for code, count in countries],
        cities=[FeedPlace(value=town, label=town.split("/", 1)[1], jobs=count, within=town.split("/", 1)[0])
                for town, count in cities])


def narrowing(*, q: str | None = Query(None, max_length=200), remote: bool | None = None,
              continent: list[Continent] = Query([], max_length=len(CONTINENTS)),
              country: list[CountryCode] = Query([], max_length=250),
              city: list[Town] = Query([], max_length=200),
              source: list[str] = Query([], max_length=60),
              company: list[Employer] = Query([], max_length=20)) -> list[dict]:
    """What a list's own filters ask of a job, as a request names them: `libs.matching.narrowing`, the one
    definition behind Jobs, Bookmarks, Applied and every alert."""
    return narrowed(q=q, remote=remote, continent=continent, country=country, city=city, source=source,
                    company=company)


class Feed(Offers):
    total: int
    jobs: list[FeedJob]
    # Their words found in their jobs, most found first, for the filter that picks some.
    words: list[FeedWord]
    # When this list was read: jobs found after it are the new ones (`found_after`).
    as_of: datetime
    # Of `total`, how many reached the list after `found_after`; `None` when it was not asked. What the page's
    # new-jobs button counts.
    arrived: int | None = None
    # The longest a job stays on the page, in hours (`freshness.shelf_life`): what "Posted" offers no time
    # longer than.
    shelf_longest_hours: int
    # How old a job is before this list can have it, in hours: their plan's wait where it has no share of the
    # new jobs (`libs.membership.Arrival`), else none. "Posted" offers only the times longer than it.
    delay_hours: int = 0
    # More of their jobs matched than one read takes in (`libs.settings.list_most`): the list is the newest
    # of them, and the page says so rather than call it all of them.
    cut: bool
    # This account has match scores: its plan has them, and it has documents to compare with.
    match_scores: bool = False


@router.get("/dashboard")
def dashboard(db: Database = Depends(get_db), user_id: _uuid.UUID = Depends(current_user)
              ) -> PlanDashboard | OnboardingDashboard | ReadyDashboard:
    """Everything the front page shows, in one call. Opening the site is being online: the time is kept to
    the minute, for the admin's account page."""
    user = get(db, User, user_id)
    db[User.COLLECTION].update_one(
        {"_id": user_id, "$or": [{"last_active_at": None},
                                 {"last_active_at": {"$lt": now() - timedelta(minutes=1)}}]},
        {"$set": {"last_active_at": now()}})
    # Their plan, asked once: what it gives and how long it waits are read off it (`libs.membership.PLANS`).
    # The page asked three times over, and read the account twice (2026-11-20).
    plan = tier(db, user_id)
    member, areas = plan != FREE, list(PLANS[plan])
    if choosing(user, member):
        return PlanDashboard(stage="plan", is_admin=is_admin(user), member=member)
    state = onboarding_state(db, user_id, user)
    # Finished once is not enough: a search saved before the minimums (owner, 2026-11-04) is finished on
    # its page, since without a country no job comes in for it.
    unfinished = {page.key for page in state.pages if not page.complete}
    if user.onboarding_completed_at is None or "review" in unfinished:
        # Nothing below is meaningful yet, and empty panels read as a broken product.
        return OnboardingDashboard(stage="onboarding", is_admin=is_admin(user), member=member,
                                   areas=areas, onboarding=OnboardingSteps(**state.as_dict()))

    applied = db[UserJobState.COLLECTION].count_documents({"user_id": user_id, "applied_at": {"$ne": None}})
    return ReadyDashboard(stage="ready", is_admin=is_admin(user), name=user.full_name, member=member,
                          areas=areas, applied=applied, banners=_banners(user, plan),
                          job_filters=_job_filters(user), about=about_length(about.written(db, user_id)),
                          plan=plan, wait_hours=arrival(db, plan).wait, trial_days=trial_for(db, user),
                          affiliate=user.affiliate_at is not None)


def _job_filters(user: User) -> JobFilters:
    """The filters they left the Jobs page with, or the defaults. Saved ones that no longer read, after a
    filter changed shape, are the defaults, and the log says so."""
    try:
        return JobFilters.model_validate(user.job_filters or {})
    except ValidationError:
        logger.warning("jobs page: %s's saved filters no longer read, so the defaults instead", user.id)
        return JobFilters()


@router.put("/feed/filters")
def save_job_filters(filters: JobFilters, db: Database = Depends(get_db),
                     user_id: _uuid.UUID = Depends(current_user)) -> JobFilters:
    """The Jobs page's filters as they are now, to open with next time. Sent as they change, so a closed
    tab loses nothing."""
    db[User.COLLECTION].update_one({"_id": user_id}, {"$set": {"job_filters": filters.model_dump()}})
    return filters


class AtsMeasured(BaseModel):
    """How many CVs passed every ATS check in our own tests: said on the landing page as a share alone (owner,
    2026-11-15: on the site if above 95.3%; 2026-11-17: "99% passed all ATS checks.", what was tested and
    when taken off the page, so they are said here and not served)."""
    passed: int
    of: int
    # The wordings that wrote the CVs measured: Claude's and the GPT models' own, as one stamp
    # (`libs.prompts.cv_version`).
    prompt: str


# Measured 2026-12-10 (CHANGELOG, round eight): 34 CVs, seventeen made-up people and a posting each
# (`scripts/cvlab/looks/cv-ats.json`), 17 written by Claude Haiku 5.5 and 17 by ChatGPT's Sol with the GPT
# models' own wording, each drawn in all eight looks (272) and read back by two PDF readers, against the
# seven checks of `scripts/cvlab/run.py::ats_checks` that do not depend on what the person has done (owner,
# 2026-12-03: "count the seven checks"). The eighth, the posting's title on the page, is true only where
# that title is theirs, since a CV names no job that is not: 16 of the 34, counted beside the figure and not
# in it (`look.py ats`). By writer: Haiku's 128 of 136 (a driver's licence validity read as a job's dates,
# in each of the eight looks), Sol's 136 of 136, Haiku at medium effort as production runs it. The wordings
# before these (`621cd4e9984b` and `b5b873b1778a`, 2026-12-03) read the same 264; the pair before them
# (`ad44e4913478` and `74f6520da601`, with a bold title line over the introduction) 261 of 272, and the one
# before v45 (`6fcbbabfca70`) 285 of 288 on all eight checks (2026-11-16). **A figure about these
# wordings**: `stats` serves it only while they are the live ones, so a changed prompt takes it off the page
# until it is measured again and this line is rewritten (`tests/test_dashboard.py` holds the two together).
ATS_MEASURED = AtsMeasured(passed=264, of=272, prompt="da9f87af4374+0b592b970e18")


class Board(BaseModel):
    # The source's key: its logo is `web/public/boards/<key>.png` (`tests/test_board_logos.py`).
    key: str
    # Its name as people write it (`libs.corpus.boards.board_name`), as the Jobs page names it too.
    name: str


class Reach(BaseModel):
    """What the landing page shows of what the platform reads, from the code that reads it: the page once
    typed its own and still said 25 sources after that had changed (2026-11-06)."""
    # Every source the harvest reads (`HARVEST_SOURCES`), the company boards' systems and LinkedIn among them,
    # in the strip under the hero, a logo each (owner, 2026-11-24). Four read only with their key at the
    # harvester: Findwork, Adzuna, Reed, and NAV, whose token is awaited.
    boards: list[Board]
    # What our own tests measured of the CVs made here (`ATS_MEASURED`), or None while the CV prompt is not
    # the one they measured: the page then says no figure rather than an old one.
    ats: AtsMeasured | None


@router.get("/stats", response_model=Reach)
def stats() -> Reach:
    """Public: the landing page asks before anybody has an account."""
    return Reach(boards=[Board(key=key, name=board_name(key)) for key in HARVEST_SOURCES],
                 ats=ATS_MEASURED if prompts.cv_version() == ATS_MEASURED.prompt else None)




def _span(hours: int) -> str:
    """A time as the pages say it (`web/src/time.ts`, `span`): "36 hours", "7 days"."""
    return f"{hours} hours" if hours < 48 or hours % 24 else f"{hours // 24} days"


def _banners(user: User, plan: str) -> list[DashboardBanner]:
    """What the jobs page says above the list: a Telegram that stopped, never an offer to turn alerts on,
    which a member's are from the start, to the bell at least (owner, 2026-11-18), and each with its own
    switch (2026-11-19). Nothing for a free account, whose Telegram sends nothing: what a membership would
    give a plan that waits is said at the top of every page instead (`wait_hours`, `/feed/waiting`)."""
    if plan != FREE and user.telegram_status == "broken":
        return [DashboardBanner(level="warning", key="telegram_broken",
                                text="Telegram stopped taking our messages.")]
    return []


@router.get("/feed")
def feed(*, db: Database = Depends(get_db), user_id: _uuid.UUID = Depends(current_user),
         limit: int = Query(FEED_PAGE, ge=1, le=100),
         offset: int = Query(0, ge=0),
         narrow: list[dict] = Depends(narrowing),
         job: int | None = None,
         since_hours: int | None = Query(None, ge=1, le=24 * 60),
         made: bool | None = None,
         word: list[str] = Query([], max_length=50),
         min_words: int = Query(1, ge=1, le=50),
         min_fit: int | None = Query(None, ge=1, le=10),
         background: BackgroundTasks,
         found_after: datetime | None = None,
         counts: bool = False,
         sort: Literal["best", "newest", "arrived"] = "best") -> Feed:
    """This person's matches, a page at a time: the most of their words first, the newest posted
    first, or the ones that arrived here last first:
    narrowed as every list is (`narrowing`: searched, remote only, in the places and from the job sites
    picked), posted lately, with a document made or not, having every word picked, or at least so many of
    their words — or one job, the one
    an alert's link names, which is either still in their list or not. `found_after` counts the jobs
    that reached the list since it was read (`arrived`), which is how the page learns how many new ones
    there are without reloading. A job reaches it when its text is read, not when it is found: a LinkedIn
    job found before the list was read and read after it is new to them.

    Counted on the whole list, not instead of it: the jobs that left meanwhile, past their shelf life,
    are the difference between the two lengths. Asked for the new ones alone, the page said "100 new
    jobs" and a refresh made the list 15 longer (owner, 2026-11-06). `counts` is that question and nothing
    else, as the page asks it every minute: `total` and `arrived`, with no job, no score and none of what the
    filters offer. It was asked as a whole page of one job, scored and counted every way, to read two numbers.

    A job they skipped or applied to is gone from it for good: Applied lists the second."""
    # "Posted" means on every plan what it means for a member (owner, 2026-12-24: "add the filters to free
    # and starter too so we have 24 hour filters as well and users can see those jobs coming in"): on a plan
    # that waits, a time no longer than its wait lists its share of the new jobs. Only where the operator
    # gives a plan no share is such a time always empty: it is all of their list instead, as the page shows
    # it. New jobs are counted from now, by when each reached their list.
    # The platform's settings read once, all of them: the plan's share and wait, the shelf life and the list's
    # length.
    user, plan, stored = get(db, User, user_id), tier(db, user_id), snapshot(db)
    mine_by = arrival(stored, plan)
    delay = 0 if mine_by.share else mine_by.wait
    if since_hours and since_hours <= delay:
        since_hours = None
    as_of = now()
    windows = platform_windows(stored)
    longest = shelf_life(windows)
    cutoff = now() - timedelta(hours=since_hours) if since_hours else None
    # Made by the database, the page and the counts beside the filters alike (`libs.matching.page`): only the
    # page leaves it. Reading the whole list here took 1,025 ms at 15,554 jobs and grew with the list
    # (2026-11-15). The read reaches as far back as asked, "Any time" being the longest shelf life, and
    # takes in the newest `list_most` of it; what the filters offer is counted inside the time asked, as the
    # list is shown: "golang 5" beside a list of 2 from the last day disagreed (2026-11-07).
    made_for = [] if made is None else db[BuiltDocument.COLLECTION].distinct("job_id", {"user_id": user_id})
    picked = sorted({norm(each) for each in word if each.strip()})
    wanted = [*narrow, *(condition for on, condition in (
        (made is not None, {"_id": {"$in" if made else "$nin": made_for}}),
        (bool(picked), {"words": {"$all": picked}}),
        (min_words > 1, {"nwords": {"$gte": min_words}})) if on)]
    # A time without a zone is UTC, as the database reads one when it does the comparing.
    since = found_after.replace(tzinfo=found_after.tzinfo or UTC) if found_after else None
    # Their match score, for a plan that has it (owner, 2026-11-16: Starter and Member): on each card, worked
    # out with the page; and a filter over the whole list, read from the scores kept for their profile as it
    # is, worked out there and then for a job with none (`libs.fit.at_least`). So it is right the moment their
    # documents change. With nothing kept for their profile, or a filter that found jobs not kept, their list
    # is kept after this answer (`fill`), which makes the next filter quick.
    mine = fit.profile(db, user) if "match_scores" in PLANS[plan] else None
    kept = fit.kept(db, user_id, mine) if mine is not None and min_fit is not None else None
    if kept is not None:
        wanted.append(fit.at_least(mine, kept, min_fit))
    found = page(db, user, since=cutoff, scan=list_most(stored),
                 wanted={"$and": wanted} if wanted else {}, order=sort, offset=offset, limit=limit,
                 found_after=since, fit=None if mine is None or counts else fit.scored(mine),
                 unkept=None if kept is None else fit.unkept(kept), only=job, counts=counts, plan=mine_by,
                 windows=windows)
    if mine is not None and not counts and (found.live or not fit.any_kept(db, user_id, mine)):
        background.add_task(fit.fill, db, user_id)
    ids = [match.job.id for match in found.matches]
    # The text of the page's jobs only: matching never brings it back. Nothing is asked about no jobs.
    text = texts(db, ids)
    documents = for_jobs(db, user_id, ids) if ids else {}
    kept = bookmarked(db, user_id, ids) if ids else set()
    return Feed(**dict(offers_of(found.sources, found.countries, found.cities)),
                total=found.total, arrived=found.arrived,
                jobs=[feed_row(match, text.get(match.job.id), documents.get(match.job.id, []),
                               bookmarked=match.job.id in kept) for match in found.matches],
                words=[FeedWord(name=name, jobs=count) for name, count in found.words],
                as_of=as_of, shelf_longest_hours=longest, delay_hours=delay,
                cut=found.cut, match_scores=mine is not None)


# How far back the count of what a plan that waits is missing reaches (owner, 2026-12-22: "a 24h mark on it
# ... to see how many new jobs in the last 24h"). Not shorter: measured on production that afternoon, the four
# free accounts set up had 119-413 such jobs in 24 hours and 6-54 in one, and a count of none hides the
# button.
WAITING_HOURS = 24


class Waiting(BaseModel):
    # How many jobs a member with their words and filters sees now that their own list does not have yet, of
    # those that reached a member's list in the last `hours`: the ones outside their plan's share.
    jobs: int
    hours: int


@router.get("/feed/waiting")
def waiting(db: Database = Depends(get_db), user_id: _uuid.UUID = Depends(current_user)) -> Waiting:
    """What a plan that waits is missing (owner, 2026-11-23: "they are seeing x old posts but if they upgrade
    they get to see it instantly"): the jobs a member's list gained in the last day (`WAITING_HOURS`) and
    theirs does not have yet, the ones outside its share (`libs.membership.Arrival.waiting`), or in the whole
    of their wait where it is shorter, counted by the Jobs list's own read as a member's. As much as a count
    of their list costs, 0.2-0.8 s on the dev copy (2026-11-23), so a page asks once, after the list has
    answered; 0 at once for a plan that does not wait."""
    user, plan, stored = get(db, User, user_id), tier(db, user_id), snapshot(db)
    mine_by = arrival(stored, plan)
    hours = min(WAITING_HOURS, mine_by.wait)
    if not hours:
        return Waiting(jobs=0, hours=0)
    found = page(db, user, since=None, scan=list_most(stored), wanted={"$and": mine_by.waiting()},
                 order="best", offset=0, limit=0, found_after=now() - timedelta(hours=hours), counts=True,
                 plan=Arrival(1.0, 0), windows=platform_windows(stored))
    return Waiting(jobs=found.arrived or 0, hours=hours)


def bookmarked(db: Database, user_id: _uuid.UUID, ids: list[int]) -> set[int]:
    """Which of these jobs this person bookmarked."""
    return set(db[UserJobState.COLLECTION].distinct(
        "job_id", {"user_id": user_id, "job_id": {"$in": ids}, "bookmarked_at": {"$ne": None}}))


def feed_row(match: Match, text: str | None, documents: list[dict], *,
             bookmarked: bool = False) -> FeedJob:
    """One job as its card shows it, with the salary its text states and none of the text."""
    job = match.job
    return FeedJob(id=job.id, title=job.title, company=job.company, location=job.location,
                   country=job.country, is_remote=job.is_remote, url=job.url, source=job.source,
                   apply_on=apply_on(job.source), words=list(match.words), posted_at=job.posted_at,
                   first_seen_at=job.first_seen_at, reached_at=match.reached,
                   salary=salary.extract(text),
                   documents=[job_document(row) for row in documents], bookmarked=bookmarked,
                   fit=None if match.fit is None else fit.shown(match.fit))


class JobDescription(BaseModel):
    text: str


class JobTexts(BaseModel):
    # Each job's whole text, by its number. A job with no text, or not theirs to read, is not in it.
    texts: dict[int, str]


def _texts(db: Database, user_id: _uuid.UUID, ids: list[int]) -> dict[int, str]:
    """The whole text of each of these jobs that this account may read: as stored, or in paragraphs if it
    was stored as one line (`paragraphs`). The one rule for one job and for a page of them. Not the text of a
    job a waiting account's list does not show yet, asked for by its number (`theirs_now`)."""
    readable = sorted(theirs_now(db, user_id, ids))
    return {job_id: paragraphs(text) for job_id, text in texts(db, readable).items() if text}


@router.get("/jobs/descriptions")
def job_descriptions(ids: list[int] = Query(min_length=1, max_length=TEXTS_AT_ONCE),
                     db: Database = Depends(get_db),
                     user_id: _uuid.UUID = Depends(current_user)) -> JobTexts:
    """The whole text of the jobs a page lists, asked for once the list is drawn and before any is opened,
    so opening one waits for nothing (owner, 2026-11-21: "there should be no waiting to open a job")."""
    return JobTexts(texts=_texts(db, user_id, ids))


@router.get("/jobs/{job_id}/description")
def job_description(job_id: int, db: Database = Depends(get_db),
                    user_id: _uuid.UUID = Depends(current_user)) -> JobDescription:
    """One posting's whole description (`_texts`)."""
    text = _texts(db, user_id, [job_id]).get(job_id)
    if text is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="That job has no description.")
    return JobDescription(text=text)


class Step(BaseModel):
    """One thing that happened after "Mark as applied", in the person's own words."""
    stage: Literal["interview", "offer", "hired", "rejected"]
    at: datetime


class AppliedJob(BaseModel):
    id: int
    title: str
    company: str | None
    location: str | None
    url: str
    applied_at: datetime
    documents: list[JobDocument]
    # Oldest first; the last is where the application stands, and none means it is waiting.
    progress: list[Step]


# Where an application stands now: its last step, or "applied" while nothing has been heard.
Stage = Literal["applied", "interview", "offer", "hired", "rejected"]


class Applications(BaseModel):
    """The jobs somebody said they applied to that the page's filters leave, the latest first, and the whole
    record beside them, whatever the filters: how many there are, when each was applied to (the calendar
    counts them by the person's own days), how many stand at each stage, and what the filters offer."""
    jobs: list[AppliedJob]
    total: int
    dates: list[datetime]
    stages: dict[Stage, int]
    offers: Offers


def _stage(row: dict) -> str:
    return (row.get("progress") or [{"stage": "applied"}])[-1]["stage"]


@router.get("/applied")
def applied(*, narrow: list[dict] = Depends(narrowing), stage: list[Stage] = Query([], max_length=5),
            applied_from: datetime | None = None, applied_to: datetime | None = None,
            db: Database = Depends(get_db), user_id: _uuid.UUID = Depends(current_user)) -> Applications:
    """Every job this person said they applied to, the latest first, whether or not it still matches
    their words, narrowed as every list is (`narrowing`), to the stages picked, and to the ones applied to
    from `applied_from` until `applied_to`: a day of the calendar, as the page's own clock bounds it.
    Retention keeps these postings (`libs.corpus.archive.ACTED_ON`)."""
    rows = list(db[UserJobState.COLLECTION].find(
        {"user_id": user_id, "applied_at": {"$ne": None}}, {"job_id": 1, "applied_at": 1, "progress": 1},
        sort=[("applied_at", -1)]))
    jobs = {doc["_id"]: doc for doc in db[CorpusJob.COLLECTION].find(
        {"_id": {"$in": [row["job_id"] for row in rows]}},
        {"title": 1, "company": 1, "location": 1, "url": 1})}
    rows = [row for row in rows if row["job_id"] in jobs]
    kept = set(db[CorpusJob.COLLECTION].distinct("_id", {"$and": [{"_id": {"$in": list(jobs)}}, *narrow]})
               ) if narrow else set(jobs)
    start, end = (when.replace(tzinfo=when.tzinfo or UTC) if when else None
                  for when in (applied_from, applied_to))
    shown = [row for row in rows if row["job_id"] in kept and (not stage or _stage(row) in stage)
             and (start is None or row["applied_at"] >= start) and (end is None or row["applied_at"] < end)]
    documents = for_jobs(db, user_id, [row["job_id"] for row in shown])
    return Applications(
        jobs=[AppliedJob(id=row["job_id"], title=job["title"], company=job.get("company"),
                         location=job.get("location"), url=job["url"], applied_at=row["applied_at"],
                         documents=[job_document(each) for each in documents.get(row["job_id"], [])],
                         progress=row.get("progress") or [])
              for row in shown if (job := jobs[row["job_id"]])],
        total=len(rows), dates=[row["applied_at"] for row in rows], stages=Counter(map(_stage, rows)),
        offers=offers_of(**offers(db, list(jobs))))


class StepRequest(BaseModel):
    stage: Literal["interview", "offer", "hired", "rejected"]


# Before `/jobs/{job_id}/{mark}`, which would otherwise take "progress" for a mark and refuse it.
@router.put("/jobs/{job_id}/progress")
def advance(job_id: int, body: StepRequest, db: Database = Depends(get_db),
            user_id: _uuid.UUID = Depends(current_user)) -> list[Step]:
    """Say what happened next with an application: an interview, an offer, the job, or not this time."""
    try:
        progress = applications.advance(db, user_id, job_id, body.stage)
    except applications.StepRefused as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    audit(logger, "application.progressed", user=user_id, job=job_id, stage=body.stage)
    return progress


@router.delete("/jobs/{job_id}/progress")
def step_back(job_id: int, db: Database = Depends(get_db),
              user_id: _uuid.UUID = Depends(current_user)) -> list[Step]:
    """Take the last step back, for a tap made by mistake."""
    audit(logger, "application.stepped_back", user=user_id, job=job_id)
    return applications.step_back(db, user_id, job_id)


class JobMarks(BaseModel):
    job_id: int
    applied: bool
    hidden: bool
    bookmarked: bool


# "Mark as applied" and "Skip" — the only two things a person records about what they did with a job, and
# nothing else does: making a document is not applying. Either takes the job off their jobs page for good.
# Skip is `hidden` here, as it was called before the page renamed it. A bookmark takes nothing off any
# page: it lists the job under Bookmarks as well (owner, 2026-11-15).
_MARKS = {"applied": "applied_at", "hidden": "dismissed_at", "bookmarked": "bookmarked_at"}


@router.put("/jobs/{job_id}/{mark}", response_model=JobMarks)
@router.delete("/jobs/{job_id}/{mark}", response_model=JobMarks)
def mark_job(job_id: int, mark: Literal["applied", "hidden", "bookmarked"], request: Request,
             db: Database = Depends(get_db),
             user_id: _uuid.UUID = Depends(current_user)) -> JobMarks:
    """PUT records the mark, DELETE takes it back. Only ever this person's own row."""
    # A waiting account marks only what its list shows: Applied would show the rest of a newer job. A mark is
    # taken back whatever their plan shows now.
    theirs = (job_id in theirs_now(db, user_id, [job_id]) if request.method == "PUT"
              else theirs_to_open(db, user_id, job_id))
    if not theirs:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No such job.")
    state = record_state(db, user_id, job_id, **{_MARKS[mark]: now() if request.method == "PUT" else None})
    audit(logger, "job.marked", user=user_id, job=job_id, mark=mark, on=request.method == "PUT")
    return JobMarks(job_id=job_id, applied=state.applied_at is not None,
                    hidden=state.dismissed_at is not None, bookmarked=state.bookmarked_at is not None)
