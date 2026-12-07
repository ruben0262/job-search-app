"""The world map (owner, 2026-12-05: "a world map ... where all the jobs are listed around the world ... like
in a spy movie"; that evening, "all the jobs ... from the corpus"): every job a Jobs page can show, counted by
country and gathered by town, and the newest as they come. Public, as the landing page draws it before anybody
has an account, each job with its title and town but never its company or its address (owner: "dots, counts,
title and city"). The list beside the map is a signed-in person's, and follows their plan as their Jobs page
does (owner: "titles 7 days late")."""
from __future__ import annotations

import re
import uuid as _uuid
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from pymongo.database import Database

from libs.corpus import worldmap
from libs.corpus.boards import apply_on
from libs.corpus.freshness import platform_windows
from libs.corpus.geo import CONTINENTS, countries_in
from libs.db import get, now
from libs.db.models import CorpusJob, CountedMap, User
from libs.documents.saved import for_jobs
from libs.matching import green_words, marks, with_words
from libs.membership import jobs_as_of
from libs.settings import PLATFORM_TICK_MIN
from libs.tenant.filters import UserFilters, candidate_conditions
from libs.tenant.repository import TenantRepository
from services.api.dashboard_routes import bookmarked
from services.api.deps import current_user, get_db
from services.api.saved_routes import JobDocument, job_document

router = APIRouter(tags=["map"])

# The newest jobs sent at a look, and the jobs listed beside the map. The map shows each sent arriving, spread
# over the time to the next look (`live.ts`): 60 were the map's first fifteen seconds at four a second, half a
# slowed phone's main thread in their words alone; twelve are some seven seconds (2026-12-06).
PINGS, LISTED = 12, 40
# The words of a search looked for in a title, at most: each is a scan of every open job's title.
SEARCH_WORDS = 4
_SHOWN = {"title": 1, "country": 1, "city": 1, "described_at": 1}


class Ping(BaseModel):
    """A job as the map shows it arriving: where on the map, when, and what; no company and no address. Where
    is its town, or where its country's name is written for a job that names no town."""
    id: int
    x: float
    y: float
    at: datetime
    country: str | None
    city: str | None
    title: str


class MapView(BaseModel):
    """Every job a Jobs page can show, in all and by country, the towns they are in as [x, y, jobs], busiest
    first, and the newest, oldest first. A job that names no town is counted in its country and is on no
    town. `as_of` is what the next look asks from (`/map/pings`). Without a search, counted at most a harvest
    run ago (`CountedMap`)."""
    as_of: datetime
    total: int
    countries: dict[str, int]
    spots: list[tuple[float, float, int]]
    pings: list[Ping]


class Pings(BaseModel):
    as_of: datetime
    pings: list[Ping]


class MapJob(BaseModel):
    id: int
    title: str
    company: str | None
    city: str | None
    country: str | None
    at: datetime
    url: str
    apply_on: str
    bookmarked: bool
    # Its CV and cover letter made before, newest first, as a Jobs page's card has them.
    documents: list[JobDocument]


class MapJobs(BaseModel):
    """The newest jobs of a place that the person's plan shows, and how many it shows them later (none for a
    member)."""
    jobs: list[MapJob]
    waiting: int


def narrowed(request: Request, q: str | None = Query(None, max_length=100), remote: bool = False,
             mine: bool = False, db: Database = Depends(get_db)) -> list[dict]:
    """What the map is narrowed to, each a condition, none by default: every job coming in (owner, 2026-12-07:
    "by default it just shows the corpus without the users filters so they can see all the jobs incoming"). A
    search, every one of its words in a title; remote only; and one of the person's own words
    (`libs.matching.with_words`), for somebody signed in."""
    words = (q or "").split()[:SEARCH_WORDS]
    theirs = green_words(TenantRepository(db).get_config(current_user(request, db))) if mine else None
    return [*({"title": {"$regex": re.escape(word), "$options": "i"}} for word in words),
            *([{"is_remote": True}] if remote else []),
            *([with_words(db, theirs)] if theirs is not None else [])]


def _open(db: Database, narrow: list[dict]) -> list[dict]:
    """The jobs the map shows, as conditions: those a Jobs page can show anybody, read by its own rule with
    nobody's own filters (`candidate_conditions`: open, read, in the shelf life, not one somebody added for
    themselves), narrowed as asked (`narrowed`)."""
    return [*candidate_conditions(UserFilters(max_age_hours=platform_windows(db).max_age_hours)), *narrow]


def _count(db: Database, shown: list[dict]) -> tuple[dict[str, int], list[list[float]]]:
    """These jobs by country, and by town as [x, y, jobs], busiest first."""
    countries: dict[str, int] = {}
    spots: dict[tuple[float, float], int] = {}
    by_town = {"_id": {"country": "$country", "city": "$city"}, "n": {"$sum": 1}}
    for row in db[CorpusJob.COLLECTION].aggregate([{"$match": {"$and": shown}}, {"$group": by_town}]):
        country, jobs = row["_id"].get("country"), row["n"]
        if country:
            countries[country] = countries.get(country, 0) + jobs
        if (point := worldmap.where(country, row["_id"].get("city"))) is not None:
            spots[point] = spots.get(point, 0) + jobs
    return countries, [[x, y, jobs] for (x, y), jobs in sorted(spots.items(), key=lambda spot: -spot[1])]


def _counted(db: Database) -> CountedMap:
    """Every job the map shows without a search, counted at most a harvest run ago (`CountedMap`)."""
    kept = get(db, CountedMap, "all")
    if kept is None or now() - kept.counted_at > timedelta(minutes=PLATFORM_TICK_MIN):
        countries, spots = _count(db, _open(db, []))
        kept = CountedMap(id="all", counted_at=now(), countries=countries, spots=spots)
        db[CountedMap.COLLECTION].replace_one({"_id": kept.id}, kept.to_doc(), upsert=True)
    return kept


def _ping(job: dict) -> Ping | None:
    country, town = job.get("country"), job.get("city")
    point = worldmap.where(country, town) or worldmap.centre(country)
    return Ping(id=job["_id"], x=point[0], y=point[1], at=job["described_at"], country=country, city=town,
                title=job["title"]) if point else None


def _newest(db: Database, shown: list[dict], since: datetime | None = None) -> list[Ping]:
    """The newest of these, read since then, oldest first, as the map shows them arriving."""
    after = [{"described_at": {"$gt": since}}] if since else []
    rows = list(db[CorpusJob.COLLECTION].find({"$and": [*shown, *after]}, _SHOWN)
                .sort("described_at", -1).limit(PINGS))
    return [ping for ping in map(_ping, reversed(rows)) if ping]


@router.get("/map/world", response_class=FileResponse,
            responses={200: {"content": {"application/json": {}}, "description": "`libs/corpus/world.json`"}})
def world() -> FileResponse:
    """The countries' outlines (`scripts/build_map.py`), the same for everybody until they are built again. In
    the contract, as JSON: an address the contract does not list is the site's page (`guard.page_asked`)."""
    return FileResponse(worldmap.WORLD_FILE, media_type="application/json",
                        headers={"Cache-Control": "public, max-age=86400"})


@router.get("/map", response_model=MapView)
def live_map(narrow: list[dict] = Depends(narrowed), db: Database = Depends(get_db)) -> MapView:
    """Every job a Jobs page can show, narrowed as asked (`narrowed`), by country and town, and the newest."""
    shown = _open(db, narrow)
    if narrow:
        countries, spots = _count(db, shown)
    else:
        kept = _counted(db)
        countries, spots = kept.countries, kept.spots
    return MapView(as_of=now(), total=sum(countries.values()), countries=countries,
                   spots=[(x, y, int(jobs)) for x, y, jobs in spots], pings=_newest(db, shown))


@router.get("/map/pings", response_model=Pings)
def pings(since: datetime, narrow: list[dict] = Depends(narrowed), db: Database = Depends(get_db)) -> Pings:
    """The jobs read since the last look, the newest `PINGS` of them, oldest first."""
    as_of = now()
    return Pings(as_of=as_of, pings=_newest(db, _open(db, narrow), since))


@router.get("/map/jobs", response_model=MapJobs)
def map_jobs(narrow: list[dict] = Depends(narrowed),
             continent: Literal[tuple(CONTINENTS)] | None = None,
             country: str | None = Query(None, pattern=r"^[A-Z]{2}$"),
             db: Database = Depends(get_db), user_id: _uuid.UUID = Depends(current_user)) -> MapJobs:
    """The newest jobs of a country or a continent, narrowed as the map is (`narrowed`), as the person's plan
    shows them: a member's are every one the map shows, a waiting account's the newest it can see
    (`jobs_as_of`), with how many wait for it. Less one they skipped or applied to, which leaves their Jobs
    page for good (`libs.matching.their_jobs`) and so this list too, now that it has the same buttons."""
    shown = _open(db, narrow)
    skipped, applied = marks(db, user_id)
    if skipped or applied:
        shown.append({"_id": {"$nin": [*skipped, *applied]}})
    if country or continent:
        shown.append({"country": country or {"$in": countries_in([continent])}})
    waiting = 0
    if (behind := jobs_as_of(db, get(db, User, user_id))) is not None:
        waiting = db[CorpusJob.COLLECTION].count_documents(
            {"$and": [*shown, {"described_at": {"$gt": behind}}]})
        shown.append({"described_at": {"$lte": behind}})
    listed = {**_SHOWN, "company": 1, "url": 1, "source": 1}
    rows = list(db[CorpusJob.COLLECTION].find({"$and": shown}, listed).sort("described_at", -1).limit(LISTED))
    ids = [row["_id"] for row in rows]
    kept, made = (bookmarked(db, user_id, ids), for_jobs(db, user_id, ids)) if rows else (set(), {})
    return MapJobs(waiting=waiting, jobs=[
        MapJob(id=row["_id"], title=row["title"], company=row.get("company"), city=row.get("city"),
               country=row.get("country"), at=row["described_at"], url=row["url"],
               apply_on=apply_on(row["source"]), bookmarked=row["_id"] in kept,
               documents=[job_document(each) for each in made.get(row["_id"], [])])
        for row in rows])
