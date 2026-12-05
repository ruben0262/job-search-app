"""The world map (owner, 2026-12-05: "a world map ... where all the jobs are listed around the world ... like
in a spy movie"): the jobs whose text was read in the last day, counted by country and gathered by town, and
the newest as they come. Public, as the landing page draws it before anybody has an account, each job with its
title and town but never its company or its address (owner: "dots, counts, title and city"). The list beside
the map is a signed-in person's, and follows their plan as their Jobs page does (owner: "titles 7 days
late")."""
from __future__ import annotations

import re
import uuid as _uuid
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from pymongo.database import Database

from libs.corpus import worldmap
from libs.corpus.boards import apply_on
from libs.corpus.geo import CONTINENTS, countries_in
from libs.corpus.repository import TYPED
from libs.db import get, now
from libs.db.models import CorpusJob, User
from libs.membership import jobs_as_of
from services.api.dashboard_routes import bookmarked
from services.api.deps import current_user, get_db

router = APIRouter(tags=["map"])

# What the map calls live: the jobs whose text was read in the last day, as many as a day of harvests finds.
LIVE_HOURS = 24
# The busiest towns drawn, the newest jobs sent at a look, and the jobs listed beside the map.
SPOTS, PINGS, LISTED = 400, 60, 40
# The words of a search looked for in a title, at most: each is a scan of the day's titles.
SEARCH_WORDS = 4
_SHOWN = {"title": 1, "country": 1, "city": 1, "described_at": 1}


class Ping(BaseModel):
    """A job as the map shows it arriving: where on the map, when, and what; no company and no address."""
    id: int
    x: float
    y: float
    at: datetime
    country: str | None
    city: str | None
    title: str


class MapView(BaseModel):
    """The last day on the map: its jobs in all and by country, the towns they are in as [x, y, jobs], busiest
    first, and the newest, oldest first. `as_of` is what the next look asks from (`/map/pings`); `hours` how
    long the day is, which the page says rather than knows."""
    as_of: datetime
    hours: int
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


class MapJobs(BaseModel):
    """The newest jobs of a place that the person's plan shows, and how many of the last day it shows them
    later (none for a member)."""
    jobs: list[MapJob]
    waiting: int


def _live(q: str | None, since: datetime) -> dict:
    """The jobs read since then that the map shows: open, kept for everybody (not one somebody added for
    themselves), with every one of these words in their title."""
    where: dict = {"described_at": {"$gt": since}, "closed_at": None, "source": {"$ne": TYPED}}
    words = (q or "").split()[:SEARCH_WORDS]
    if words:
        where["$and"] = [{"title": {"$regex": re.escape(word), "$options": "i"}} for word in words]
    return where


def _ping(job: dict) -> Ping | None:
    point = worldmap.where(job.get("country"), job.get("city"))
    return Ping(id=job["_id"], x=point[0], y=point[1], at=job["described_at"], country=job.get("country"),
                city=job.get("city"), title=job["title"]) if point else None


def _newest(db: Database, where: dict) -> list[Ping]:
    """The newest of these, oldest first, as the map shows them arriving."""
    rows = list(db[CorpusJob.COLLECTION].find(where, _SHOWN).sort("described_at", -1).limit(PINGS))
    return [ping for ping in map(_ping, reversed(rows)) if ping]


@router.get("/map/world", response_class=FileResponse,
            responses={200: {"content": {"application/json": {}}, "description": "`libs/corpus/world.json`"}})
def world() -> FileResponse:
    """The countries' outlines (`scripts/build_map.py`), the same for everybody until they are built again. In
    the contract, as JSON: an address the contract does not list is the site's page (`guard.page_asked`)."""
    return FileResponse(worldmap.WORLD_FILE, media_type="application/json",
                        headers={"Cache-Control": "public, max-age=86400"})


@router.get("/map", response_model=MapView)
def live_map(q: str | None = Query(None, max_length=100), db: Database = Depends(get_db)) -> MapView:
    """The last day's jobs with these words in their title, by country and by town, and the newest of them."""
    as_of = now()
    where = _live(q, as_of - timedelta(hours=LIVE_HOURS))
    countries: dict[str, int] = {}
    spots: dict[tuple[float, float], int] = {}
    by_town = {"_id": {"country": "$country", "city": "$city"}, "n": {"$sum": 1}}
    for row in db[CorpusJob.COLLECTION].aggregate([{"$match": where}, {"$group": by_town}]):
        country, jobs = row["_id"].get("country"), row["n"]
        if country:
            countries[country] = countries.get(country, 0) + jobs
        if (point := worldmap.where(country, row["_id"].get("city"))) is not None:
            spots[point] = spots.get(point, 0) + jobs
    busiest = sorted(spots.items(), key=lambda spot: spot[1], reverse=True)[:SPOTS]
    return MapView(as_of=as_of, hours=LIVE_HOURS, total=sum(countries.values()), countries=countries,
                   spots=[(x, y, jobs) for (x, y), jobs in busiest], pings=_newest(db, where))


@router.get("/map/pings", response_model=Pings)
def pings(since: datetime, q: str | None = Query(None, max_length=100),
          db: Database = Depends(get_db)) -> Pings:
    """The jobs read since the last look, the newest `PINGS` of them, oldest first."""
    as_of = now()
    return Pings(as_of=as_of, pings=_newest(db, _live(q, max(since, as_of - timedelta(hours=LIVE_HOURS)))))


@router.get("/map/jobs", response_model=MapJobs)
def map_jobs(q: str | None = Query(None, max_length=100),
             continent: Literal[tuple(CONTINENTS)] | None = None,
             country: str | None = Query(None, pattern=r"^[A-Z]{2}$"),
             db: Database = Depends(get_db), user_id: _uuid.UUID = Depends(current_user)) -> MapJobs:
    """The newest jobs of a country or a continent with these words in their title, as the person's plan shows
    them: a member's are the day's, a waiting account's the newest it can see (`jobs_as_of`), with how many of
    the day's wait for it."""
    where = _live(q, now() - timedelta(hours=LIVE_HOURS))
    if country or continent:
        where["country"] = country or {"$in": countries_in([continent])}
    waiting = 0
    if (behind := jobs_as_of(db, get(db, User, user_id))) is not None:
        waiting = db[CorpusJob.COLLECTION].count_documents(
            {**where, "described_at": {"$gt": max(behind, where["described_at"]["$gt"])}})
        where["described_at"] = {"$lte": behind}
    rows = list(db[CorpusJob.COLLECTION].find(
        where, {**_SHOWN, "company": 1, "url": 1, "source": 1}).sort("described_at", -1).limit(LISTED))
    kept = bookmarked(db, user_id, [row["_id"] for row in rows]) if rows else set()
    return MapJobs(waiting=waiting, jobs=[
        MapJob(id=row["_id"], title=row["title"], company=row.get("company"), city=row.get("city"),
               country=row.get("country"), at=row["described_at"], url=row["url"],
               apply_on=apply_on(row["source"]), bookmarked=row["_id"] in kept)
        for row in rows])
