"""The world map (owner, 2026-12-05: "a world map ... where all the jobs are listed around the world ... like
in a spy movie"; that evening, "all the jobs ... from the corpus"): every job a Jobs page can show, counted by
country and gathered by town, and the newest as they come. Public, as the landing page draws it before anybody
has an account, each job with its title and town but never its company or its address (owner: "dots, counts,
title and city"). The list beside the map is a signed-in person's, and follows their plan as their Jobs page
does (owner: "titles 7 days late")."""
from __future__ import annotations

import re
import uuid as _uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from pymongo.database import Database

from libs import fit, languages
from libs.corpus import mapcount, worldmap
from libs.corpus.boards import apply_on, board_name
from libs.corpus.geo import CONTINENTS, continent_of, countries_in, search_of, towns_named
from libs.corpus.words import norm
from libs.db import find_one, get, now
from libs.db.models import CorpusJob, CountedMap, User
from libs.documents.saved import for_jobs
from libs.matching import green_words, marks, narrowing, with_words
from libs.membership import PLANS, jobs_as_of, tier
from libs.tenant.repository import TenantRepository
from services.api.dashboard_routes import Employer, FeedSource, bookmarked
from services.api.deps import current_user, get_db
from services.api.saved_routes import JobDocument, job_document

router = APIRouter(tags=["map"])

# The newest jobs sent at a look, and the jobs listed beside the map. The map shows each sent arriving, spread
# over the time to the next look (`live.ts`): 60 were the map's first fifteen seconds at four a second, half a
# slowed phone's main thread in their words alone; twelve are some seven seconds (2026-12-06).
PINGS, LISTED = 12, 40
# The words of a search looked for in a title, at most.
SEARCH_WORDS = 4
# The towns offered under the map's search as a name is typed: a few, so the one wanted is seen at a glance.
TOWNS_OFFERED = 6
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


class MapTown(BaseModel):
    """A town offered by name, where it is on the map, how many jobs the map shows in it, and the region it is
    in (`MapRegion`), if any; or a whole country, named in a search ("nurse in Germany"), its town empty."""
    country: str
    town: str
    x: float
    y: float
    jobs: int
    region: str | None


class MapTowns(BaseModel):
    """The places a search is offered (`towns`), and what is left of it when one is picked: its job's words,
    "nurse" of "nurse in Budapest", none of "Buda" or "Budapest"."""
    towns: list[MapTown]
    words: str


class MapRegion(BaseModel):
    """A region of a country (`worldmap.Region`: a county of Hungary, a state of Germany), named in the
    language the page is read in, the box round its towns on the map, [west, north, east, south], and its
    towns with jobs as last counted (`towns_in`), busiest first."""
    code: str
    name: str
    box: tuple[float, float, float, float]
    towns: list[MapTown]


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
    member); and what the map's filters offer them: My search's words, whether their plan and documents make a
    match score, and every job site with how many of the map's jobs came from it, most first."""
    jobs: list[MapJob]
    waiting: int
    words: list[str]
    match_scores: bool
    sources: list[FeedSource]


def narrowed(request: Request, background: BackgroundTasks, *, q: str | None = Query(None, max_length=100),
             remote: bool = False, mine: bool = False, word: list[str] = Query([], max_length=50),
             source: list[str] = Query([], max_length=60), company: list[Employer] = Query([], max_length=20),
             min_fit: int | None = Query(None, ge=1, le=10), db: Database = Depends(get_db)) -> list[dict]:
    """What the map is narrowed to, each a condition, none by default: every job coming in (owner, 2026-12-07:
    "by default it just shows the corpus without the users filters so they can see all the jobs incoming");
    and the filters a Jobs page has, where they mean something for every open job (owner, 2026-12-08): a
    search, every one of its job's words in a title (`searched`, `titled`); remote only, from the job sites
    picked, from the employers named (`libs.matching.narrowing`); one of the person's own words (`mine`) or
    each of those picked (`libs.matching.with_words`); and a match score, which the jobs of their list alone
    have (`libs.fit.kept_at_least`), kept after this answer when none is (`libs.fit.fill`), as the Jobs page
    does."""
    words = searched(db, q)[0] if q else []
    user_id = current_user(request, db) if mine or min_fit else None
    theirs = green_words(TenantRepository(db).get_config(user_id)) if mine else None
    return [*([titled(words)] if words else []),
            *narrowing(remote=True if remote else None, source=source, company=company),
            *([with_words(db, theirs)] if theirs is not None else []),
            *(with_words(db, [norm(each)]) for each in word),
            *([_fits(db, user_id, min_fit, background)] if min_fit else [])]


def searched(db: Database, q: str) -> tuple[list[str], list[tuple[str, str]]]:
    """What is typed in the map's search, read as a person says it (`geo.search_of`): its job's words, and the
    places its last words name whole that the map shows jobs at, as last counted (`counted`)."""
    kept = find_one(db, CountedMap, {"_id": "all"}, projection={"towns": 0})
    countries = kept.countries if kept else {}

    def here(place: tuple[str, str]) -> bool:
        country, town = place
        return bool(countries.get(country)) and (not town or any(
            name == town and jobs for name, jobs in towns_in(db, [country]).get(country, [])))

    words, places = search_of(q, here)
    return words[:SEARCH_WORDS], places


def titled(words: list[str], *, recent: bool = False) -> dict:
    """A condition: every one of these words in a job's title, each as it is typed, anywhere in it, case and
    accents aside. Over every open job, found through the titles' words (`title_words`), where a pattern read
    each of two million titles, 8.3 s a search (2026-12-12); the index finds a word in its forms ("nurses" is
    "nurse"), and the words are then read as they are typed. Over the jobs since the last look (`recent`), a
    handful the newest-first index has found already, a pattern each, as the index would read every job with
    the words again for every look."""
    if recent:
        return {"$and": [{"title": {"$regex": re.escape(each), "$options": "i"}} for each in words]}
    return {"$text": {"$search": " ".join('"' + each.replace('"', "") + '"' for each in words)}}


def narrowed_since(q: str | None = Query(None, max_length=100), narrow: list[dict] = Depends(narrowed),
                   db: Database = Depends(get_db)) -> list[dict]:
    """`narrowed`, for the jobs since the last look: its search read by pattern (`titled`)."""
    words = searched(db, q)[0] if q else []
    return [titled(words, recent=True) if "$text" in each else each for each in narrow]


def _fits(db: Database, user_id: _uuid.UUID, shown: int, background: BackgroundTasks) -> dict:
    """A condition: the job's match score for this person shows `shown` or more, where their plan has one."""
    user = get(db, User, user_id)
    made = fit.profile(db, user) if "match_scores" in PLANS[tier(db, user_id)] else None
    if made is None:
        return {"_id": {"$in": []}}
    kept = fit.kept(db, user_id, made)
    if not kept:
        background.add_task(fit.fill, db, user_id)
    return {"_id": {"$in": fit.kept_at_least(kept, shown)}}


def counted(db: Database) -> CountedMap:
    """Every job the map shows without a search, as counted at the end of the last harvest run
    (`mapcount.recount`), read without its towns (`towns_in`); counted now only where no run has yet."""
    return find_one(db, CountedMap, {"_id": "all"}, projection={"towns": 0}) or mapcount.recount(db)


def towns_in(db: Database, countries: Sequence[str]) -> dict[str, list[list]]:
    """These countries' towns as last counted (`counted`), each [town, jobs], busiest first, read alone."""
    if not countries:
        return {}
    row = db[CountedMap.COLLECTION].find_one({"_id": "all"}, {f"towns.{code}": 1 for code in countries})
    return (row or {}).get("towns") or {}


def _ping(job: dict) -> Ping | None:
    country, town = job.get("country"), job.get("city")
    point = worldmap.where(country, town) or worldmap.centre(country)
    return Ping(id=job["_id"], x=point[0], y=point[1], at=job["described_at"], country=country, city=town,
                title=job["title"]) if point else None


# The newest `PINGS` of the jobs read, as the stages that find them.
_NEWEST = [{"$sort": {"described_at": -1}}, {"$limit": PINGS}, {"$project": _SHOWN}]


def _arriving(rows: list[dict]) -> list[Ping]:
    """The newest jobs, oldest first, as the map shows them arriving."""
    return [ping for ping in map(_ping, reversed(rows)) if ping]


def _newest(db: Database, shown: list[dict], since: datetime | None = None) -> list[Ping]:
    """The newest of these, read since then (`_arriving`)."""
    after = [{"described_at": {"$gt": since}}] if since else []
    found = {"$match": {"$and": [*shown, *after]}}
    return _arriving(list(db[CorpusJob.COLLECTION].aggregate([found, *_NEWEST])))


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
    shown = mapcount.shown(db, narrow)
    if narrow:
        countries, spots, _, _, newest = mapcount.count(db, shown, newest=_NEWEST)
        arriving = _arriving(newest)
    else:
        kept = counted(db)
        countries, spots, arriving = kept.countries, kept.spots, _newest(db, shown)
    return MapView(as_of=now(), total=sum(countries.values()), countries=countries,
                   spots=[(x, y, int(jobs)) for x, y, jobs in spots], pings=arriving)


@router.get("/map/pings", response_model=Pings)
def pings(since: datetime, narrow: list[dict] = Depends(narrowed_since),
          db: Database = Depends(get_db)) -> Pings:
    """The jobs read since the last look, the newest `PINGS` of them, oldest first."""
    as_of = now()
    return Pings(as_of=as_of, pings=_newest(db, mapcount.shown(db, narrow), since))


@router.get("/map/towns", response_model=MapTowns)
def towns(q: str = Query(min_length=2, max_length=60), db: Database = Depends(get_db),
          _: _uuid.UUID = Depends(current_user)) -> MapTowns:
    """The places a search can be (owner, 2026-12-10: "people want to search for their home town or city on
    the map ... make sure it comes up"), and none for a job (owner, 2026-12-12: "when we search for jobs, it
    should not bring up suggestions"). The places its last words name whole that the map has jobs at
    (`searched`: "nurse in Budapest", "Bécs", "Germany"); else every town whose name, however it is written,
    starts so (`geo.towns_named`), with a job now or not: it is where they want to work. Unless more open jobs
    have its words in their titles than the busiest of those towns has jobs: then it is a job. A name half
    typed is a word of some title among 2 million ("Bud", "Lon", "Man"), and offered nothing until a letter
    more (2026-12-12). The most jobs first (as last counted, `towns_in`), then the whole name before a part of
    one, the town's own name before another way of writing it, and Europe, whose people the site is for,
    before the rest."""
    words, named = searched(db, q)
    found = dict.fromkeys(named, (True, True)) or towns_named(q)
    counts = towns_in(db, sorted({country for country, _ in found}))
    jobs = {(country, town): n for country, held in counts.items() for town, n in held}
    if words and not named:
        busiest = max((jobs.get(place, 0) for place in found), default=0)
        titled_so = {"$and": mapcount.shown(db, [titled(words)])}
        if db[CorpusJob.COLLECTION].count_documents(titled_so, limit=busiest + 1) > busiest:
            return MapTowns(towns=[], words=q)
    countries = counted(db).countries if any(not town for _, town in found) else {}
    offered = []
    def order(place: tuple[str, str]) -> tuple:
        whole, own = found[place]
        return (-(jobs.get(place, 0) or countries.get(place[0], 0)), not whole, not own,
                continent_of(place[0]) != "EU", place[1])

    for country, town in sorted(found, key=order):
        if (point := worldmap.where(country, town) if town else worldmap.centre(country)) is not None:
            offered.append(MapTown(country=country, town=town, x=point[0], y=point[1],
                                   jobs=jobs.get((country, town), 0) if town else countries.get(country, 0),
                                   region=worldmap.region_of(country, town) if town else None))
        if len(offered) == TOWNS_OFFERED:
            break
    return MapTowns(towns=offered, words=" ".join(words) if named else "")


@router.get("/map/regions", response_model=list[MapRegion])
def regions(request: Request, country: str = Query(pattern=r"^[A-Z]{2}$"), db: Database = Depends(get_db),
            _: _uuid.UUID = Depends(current_user)) -> list[MapRegion]:
    """A country's regions, the map's step between it and a town (owner, 2026-12-10: "do the county step in
    the list"): every one with a town GeoNames lists, each with its towns that have jobs. No outlines: the
    map is fitted to its towns (ROADMAP 70)."""
    language = languages.LANGUAGES.index(languages.of(request.headers.get("accept-language")))
    held = worldmap.regions(country)
    towns: dict[str, list[MapTown]] = {code: [] for code in held}
    for town, jobs in towns_in(db, [country]).get(country, []):
        region = worldmap.region_of(country, town)
        if region in towns and (point := worldmap.where(country, town)) is not None:
            towns[region].append(MapTown(country=country, town=town, x=point[0], y=point[1], jobs=jobs,
                                         region=region))
    return [MapRegion(code=code, name=(region.names[language:] or region.names)[0], box=region.box,
                      towns=towns[code]) for code, region in held.items()]


@router.get("/map/jobs", response_model=MapJobs)
def map_jobs(narrow: list[dict] = Depends(narrowed), *,
             continent: Literal[tuple(CONTINENTS)] | None = None,
             country: str | None = Query(None, pattern=r"^[A-Z]{2}$"),
             region: str | None = Query(None, max_length=10), town: str | None = Query(None, max_length=100),
             db: Database = Depends(get_db), user_id: _uuid.UUID = Depends(current_user)) -> MapJobs:
    """The newest jobs of a country, a region of one (`regions`), a town in one (`towns`) or a continent,
    narrowed as the map is
    (`narrowed`), as the person's plan shows them: a member's are every one the map shows, a waiting account's
    the newest it can see (`jobs_as_of`), with how many wait for it. Less one they skipped or applied to,
    which leaves their Jobs page for good (`libs.matching.their_jobs`) and so this list too, now that it has
    the same buttons."""
    shown = mapcount.shown(db, narrow)
    skipped, applied = marks(db, user_id)
    if skipped or applied:
        shown.append({"_id": {"$nin": [*skipped, *applied]}})
    if country or continent:
        shown.append({"country": country or {"$in": countries_in([continent])}})
    if country and town:
        shown.append({"city": town})
    elif country and region:
        held = worldmap.regions(country).get(region)
        shown.append({"city": {"$in": sorted(held.towns) if held else []}})
    waiting = 0
    if (behind := jobs_as_of(db, get(db, User, user_id))) is not None:
        waiting = db[CorpusJob.COLLECTION].count_documents(
            {"$and": [*shown, {"described_at": {"$gt": behind}}]})
        shown.append({"described_at": {"$lte": behind}})
    listed = {**_SHOWN, "company": 1, "url": 1, "source": 1}
    rows = list(db[CorpusJob.COLLECTION].find({"$and": shown}, listed).sort("described_at", -1).limit(LISTED))
    ids = [row["_id"] for row in rows]
    kept, made = (bookmarked(db, user_id, ids), for_jobs(db, user_id, ids)) if rows else (set(), {})
    user = get(db, User, user_id)
    scored = "match_scores" in PLANS[tier(db, user_id)] and fit.profile(db, user) is not None
    sources = sorted(counted(db).sources.items(), key=lambda each: (-each[1], each[0]))
    return MapJobs(waiting=waiting, words=green_words(TenantRepository(db).get_config(user_id)),
                   match_scores=scored, sources=[FeedSource(name=name, label=board_name(name), jobs=jobs)
                                                 for name, jobs in sources], jobs=[
        MapJob(id=row["_id"], title=row["title"], company=row.get("company"), city=row.get("city"),
               country=row.get("country"), at=row["described_at"], url=row["url"],
               apply_on=apply_on(row["source"]), bookmarked=row["_id"] in kept,
               documents=[job_document(each) for each in made.get(row["_id"], [])])
        for row in rows])
