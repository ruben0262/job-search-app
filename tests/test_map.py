"""The world map (owner, 2026-12-05): every job a Jobs page can show, where it is, for anybody, the newest as
they come, and beside it the list a person's plan shows."""
from __future__ import annotations

import gzip
import json
import uuid
from datetime import timedelta

import pytest

from libs import fit
from libs.corpus import mapcount, titles, worldmap
from libs.corpus.geo import CITIES, PLACES_FILE
from libs.db import insert, now
from libs.db.models import BuiltDocument, CorpusJob, CountedMap, FitScore, User, UserConfig, Word
from libs.languages import LANGUAGES
from tests.conftest import access_cookie, agreed

pytest.importorskip("fastapi")


def _job(db, title: str, country: str | None, city: str | None, hours: float = 1.0, *,
         source: str = "linkedin", **more) -> CorpusJob:
    return insert(db, CorpusJob(url=f"https://example.com/{uuid.uuid4()}", source=source, title=title,
                                company="Acme", country=country, city=city,
                                described_at=now() - timedelta(hours=hours), **more))


@pytest.fixture()
def jobs(db, monkeypatch):
    monkeypatch.setenv("DISABLE_RATE_LIMIT", "1")
    _job(db, "Registered Nurse", "DE", "Berlin")
    _job(db, "Backend Engineer", "DE", "Munich", hours=2)
    _job(db, "Nurse", "FR", "Paris", hours=3)
    _job(db, "Welder", "PL", None, hours=4)
    _job(db, "Nurse", "DE", "Berlin", hours=30)
    _job(db, "Night Nurse", "DE", "Hamburg", hours=24 * 8)
    # On no Jobs page: closed, found before the shelf life, or added by somebody for themselves.
    _job(db, "Nurse", "DE", "Berlin", closed_at=now())
    _job(db, "Nurse", "DE", "Berlin", hours=24 * 40, first_seen_at=now() - timedelta(days=40))
    _job(db, "Nurse", "DE", "Berlin", source="typed")


def _signed_in(running, db, **plan) -> User:
    user = insert(db, User(email=f"{uuid.uuid4()}@example.com", password_hash="x", status="active",
                           active=True, onboarding_completed_at=now(), **agreed(), **plan))
    running.cookies.clear()
    running.cookies.set("access_token", access_cookie(db, user.id), path="/")
    return user


def _map(running, **params) -> dict:
    return running.get("/map", params=params, headers={"Accept": "application/json"}).json()


def test_every_job_a_jobs_page_shows_is_counted_where_it_is_for_anybody(running, jobs):
    """Every job, not the last day's (owner, 2026-12-05: "all the jobs ... from the corpus"), each at its
    town; one that names no town is counted in its country and is no light: a light marks where a job is."""
    running.cookies.clear()
    body = _map(running)
    assert (body["total"], body["countries"]) == (6, {"DE": 4, "FR": 1, "PL": 1})
    towns = [("DE", "Berlin", 2), ("DE", "Munich", 1), ("DE", "Hamburg", 1), ("FR", "Paris", 1)]
    assert sorted(body["spots"]) == sorted([*worldmap.where(code, town), jobs] for code, town, jobs in towns)
    assert [ping["title"] for ping in body["pings"]] == [
        "Night Nurse", "Nurse", "Welder", "Nurse", "Backend Engineer", "Registered Nurse"]
    assert {"company", "url"}.isdisjoint(body["pings"][0]), "a visitor sees no company and no address"
    welder = next(ping for ping in body["pings"] if ping["title"] == "Welder")
    assert (welder["x"], welder["y"]) == worldmap.centre("PL"), "shown arriving where its country is named"

    assert _map(running, q="nurse")["countries"] == {"DE": 3, "FR": 1}


def test_a_harvest_run_counts_the_map_and_a_look_never_does(running, db, jobs, monkeypatch):
    """Every open job is counted once a harvest run, at its end, and never by a look: at 2.1 million jobs a
    count took 13.6 s for the page that found it a run old, and every page asking in those seconds counted it
    again (2026-12-12). A new job is shown arriving meanwhile."""
    from services.harvester import __main__ as harvester
    running.cookies.clear()
    assert _map(running)["total"] == 6
    _job(db, "Electrician", "ES", "Madrid", hours=-0.01)
    db[CountedMap.COLLECTION].update_one({}, {"$set": {"counted_at": now() - timedelta(days=1)}})
    body = _map(running)
    assert (body["total"], body["pings"][-1]["title"]) == (6, "Electrician"), "a look counted the map"
    for step in ("_run_shared", "_run_linkedin_pass", "_find_words"):
        monkeypatch.setattr(harvester, step, lambda: 0)
    assert harvester.main([]) == 0
    assert _map(running)["countries"] == {"DE": 4, "ES": 1, "FR": 1, "PL": 1}
    assert _map(running, q="electrician")["total"] == 1, "a search is counted as it is asked"


def test_a_search_for_a_job_finds_its_jobs_and_offers_no_town(running, db, jobs):
    """Owner, 2026-12-12: "when we search for jobs ... we get cities or towns listed instead of jobs ... it
    should not bring up suggestions we should just be able to search for the jobs themselves in proper
    language". A job's words find the jobs with them in their titles, in any case and whatever is said around
    them, and offer no place, though towns' names start with them ("nurse": Nurseries) or are them (Driver, a
    town in Australia, has no job); a place's whole name is offered ("Berlin", "Germany", "Bécs" for Vienna),
    and with a job ("nurse jobs in Berlin") it is offered with the job's words, which stay the search when the
    place is picked. A name half typed is still offered the towns it starts, though some job's title has it
    for a word, while no more jobs have it than the busiest of those towns: among 2 million titles "Bud",
    "Lon" and "Man" each named some, and no town came up until a letter more (2026-12-12)."""
    _signed_in(running, db, subscription_status="active")
    _job(db, "Lorry Driver", "AT", "Vienna")
    _job(db, "MUN Technician", "PL", None)
    _map(running)

    def towns(q: str) -> tuple[list[tuple[str, str]], str]:
        found = running.get("/map/towns", params={"q": q}).json()
        return [(town["country"], town["town"]) for town in found["towns"]], found["words"]

    searched = _map(running, q="NURSE jobs")
    assert searched["countries"] == {"DE": 3, "FR": 1}
    assert [ping["title"] for ping in searched["pings"]] == [
        "Night Nurse", "Nurse", "Nurse", "Registered Nurse"], "its newest, oldest first, as they arrive"
    found = running.get("/map/jobs", params={"q": "registered nurse"}).json()["jobs"]
    assert [job["title"] for job in found] == ["Registered Nurse"]
    assert towns("nurse") == ([], "nurse")
    assert towns("driver") == ([], "driver")
    assert towns("Berlin") == ([("DE", "Berlin")], "")
    assert towns("nurse jobs in Berlin") == ([("DE", "Berlin")], "nurse")
    assert _map(running, q="nurse jobs in Berlin")["countries"] == {"DE": 3, "FR": 1}, "a place is no word"
    assert towns("nurse in germany") == ([("DE", "")], "nurse")
    assert towns("Bécs") == ([("AT", "Vienna")], "")
    assert ("DE", "Berlin") in towns("Berl")[0]
    assert ("DE", "Munich") in towns("Mun")[0], "as many jobs in Munich as titles with the word"


def test_a_job_is_found_in_its_forms_and_at_the_end_of_a_compound(running, db, jobs):
    """Owner, 2026-12-12: "search for the jobs themselves in proper language". A word finds the word it is the
    plural of, and the compound that names it last, as German, Dutch, Hungarian and the Nordic languages
    name a job, accents aside; but no word it only starts: "nurse" is no Nursery. Found by its letters as
    typed, "nurses" found none of these nurses' jobs, and "entwickler" no Softwareentwickler (2026-12-12)."""
    _job(db, "Softwareentwickler (m/w/d)", "DE", "Munich")
    _job(db, "Áruházvezető", "HU", "Budapest")
    _job(db, "Nursery Practitioner", "FR", "Paris")
    running.cookies.clear()

    assert _map(running, q="nurses")["countries"] == {"DE": 3, "FR": 1}
    assert _map(running, q="nurse")["countries"] == {"DE": 3, "FR": 1}
    assert _map(running, q="entwickler")["countries"] == {"DE": 1}
    assert _map(running, q="vezeto")["countries"] == {"HU": 1}
    assert _map(running, q="practitioners nursery")["countries"] == {"FR": 1}


def test_a_search_reads_the_keys_of_its_words_and_no_others(db, jobs):
    """Asked with a pattern the database cannot bound by its start, as Python's own is, flagged Unicode, a
    search read every key of every title, and "nurse" took 75 s and more at 2.1 million jobs (2026-12-12)."""
    for n in range(200):
        _job(db, f"Welder {n}", "PL", None)
    where = {"$and": mapcount.shown(db, [titles.asked("nurses entwickler")])}
    plan = db.command("explain", {"find": CorpusJob.COLLECTION, "filter": where}, verbosity="executionStats",
                      codec_options=db.codec_options)["executionStats"]
    assert plan["totalKeysExamined"] < 50, f"read {plan['totalKeysExamined']} keys for two words"


def test_a_search_among_a_places_newest_reads_those_jobs_alone(db, jobs):
    """See it working asks for one place's jobs of the last days, again every few seconds. By the words alone
    it read every open job with them, wherever and however old: 9,135 for a day's 39 managers in Hungary, of
    122,000 jobs, where production has 2.1 million (2026-12-25)."""
    for n in range(60):
        _job(db, f"Nurse {n}", "PL", None)
        _job(db, f"Nurse {n}", "DE", None, hours=24 * 9)
    asked = mapcount.shown(db, [titles.asked("nurse"), {"country": "DE"},
                                {"described_at": {"$gt": now() - timedelta(days=1)}}])
    plan = db.command("explain", {"find": CorpusJob.COLLECTION, "filter": {"$and": asked}},
                      verbosity="executionStats", codec_options=db.codec_options)["executionStats"]
    assert plan["nReturned"] == 1
    assert plan["totalDocsExamined"] <= 5, f"read {plan['totalDocsExamined']} jobs for one"


def _live(running, **params) -> dict:
    running.cookies.clear()
    return running.get("/jobs/live", params=params, headers={"Accept": "application/json"}).json()


def _said(answer: dict) -> tuple:
    return answer["found"], answer["days"], answer["country"], answer["town"]


def test_a_visitor_sees_the_real_jobs_of_the_job_they_type_from_the_nearest_place_that_has_any(
        running, db, jobs):
    """See it working (owner, 2026-12-25: "has to show it working in real time or do something more useful"):
    anybody types a job and sees real ones. The last day's near them; the last week's where a day has few, as
    at Christmas, when "Könyvelő" in Hungary found none; their country's where the town they name has none;
    and anybody's where that has none. Never the company, the address, a closed job, somebody's own, or one a
    site dates tomorrow."""
    for n in range(6):
        _job(db, f"Welder {n}", "PL", "Gdansk", posted_at=now() - timedelta(hours=n + 1))
    _job(db, "Welder", "PL", "Gdansk", hours=48, first_seen_at=now() - timedelta(hours=48))
    _job(db, "Welder of tomorrow", "PL", "Gdansk", posted_at=now() + timedelta(days=1))
    _job(db, "Nurse", "FR", "Lyon", hours=50, first_seen_at=now() - timedelta(hours=50))
    # As the last harvest run left it: the places with jobs are the ones a search can name.
    mapcount.recount(db)

    welders = _live(running, q="welder", country="PL")
    assert _said(welders) == (7, 1, "PL", None), "the day's: the six, and the one the site gave no time"
    assert [job["title"] for job in welders["jobs"]][1:] == [f"Welder {n}" for n in range(6)]
    assert {"company", "url"}.isdisjoint(welders["jobs"][0])

    lyon = _live(running, q="nurses in Lyon", country="DE")
    assert (_said(lyon), lyon["jobs"][0]["city"]) == ((1, 7, "FR", "Lyon"), "Lyon"), "the place they name"
    assert _said(_live(running, q="nurse in Munich")) == (2, 7, "DE", None), "none there: its country's"
    assert _said(_live(running, q="welder", country="HU")) == (7, 1, None, None), "none there: anywhere"


def test_the_jobs_coming_in_are_shown_from_every_site_and_a_search_with_none_still_shows_them(
        running, db, jobs, monkeypatch):
    """With nothing typed, the jobs as they come in: near them where there is a list of them, else anywhere.
    A site is read in one go, so the newest alone were all one site's: each has its turn. A search nothing
    answers, as a word half typed, says so over the same jobs, and never over an empty box."""
    from services.api import map_routes

    for n in range(20):
        _job(db, f"Baker {n}", "DE", "Berlin", posted_at=now() - timedelta(minutes=n))
    _job(db, "Teacher", "DE", "Berlin", source="teachingvacancies", posted_at=now() - timedelta(hours=9))

    coming = _live(running, country="DE")
    assert _said(coming) == (None, 1, "DE", None)
    assert {"linkedin", "teachingvacancies"} == {job["source"] for job in coming["jobs"]}
    ages = [job["at"] for job in coming["jobs"]]
    assert ages == sorted(ages, reverse=True), "newest first"
    assert _said(_live(running, country="FR")) == (None, 1, None, None), "one job is no list"

    # A run that reads many older jobs after the newest: that afternoon's gave way to that morning's.
    monkeypatch.setattr(map_routes, "LATELY", 7)
    for n in range(8):
        _job(db, f"Clerk {n}", "DE", "Berlin", hours=0, posted_at=now() - timedelta(hours=20))
    assert _live(running, country="DE")["jobs"][0]["title"] == "Baker 0"

    assert _said(_live(running, q="!!!", country="DE")) == (None, 1, "DE", None), "no word is nothing typed"
    none = _live(running, q="zzyzx", country="DE")
    assert none["found"] == 0
    assert none["jobs"], "the jobs coming in, under the word that nothing answers"


def test_a_job_written_before_its_title_was_kept_for_the_search_is_found_after_the_deploy(running, db, jobs):
    """A posting is given its title's keys as it is written (`CorpusJob.title_keys`); one written by the code
    before is given them by the deploy's database step (`read_titles`), or a search never finds it."""
    from libs.corpus.repository import read_titles

    before = _job(db, "Plumber", "ES", "Madrid")
    db[CorpusJob.COLLECTION].update_one({"_id": before.id}, {"$unset": {"title_keys": ""}})
    running.cookies.clear()
    assert _map(running, q="plumber")["total"] == 0
    assert read_titles(db) == 1
    assert _map(running, q="plumber")["countries"] == {"ES": 1}


def test_the_map_page_asks_for_the_outlines_and_gets_them(running):
    """The outlines' address is a page's too: asked for as data, it is the data and not the page."""
    world = running.get("/map/world", headers={"Accept": "application/json"}).json()
    assert {"DE", "FR", "PL"} <= {country["id"] for country in world["countries"]}
    assert "Europe" in {continent["name"] for continent in world["continents"]}


def test_a_job_read_since_the_last_look_comes_next(running, db, jobs):
    running.cookies.clear()
    as_of = running.get("/map", headers={"Accept": "application/json"}).json()["as_of"]
    assert running.get("/map/pings", params={"since": as_of}).json()["pings"] == []
    _job(db, "Electrician", "ES", "Madrid", hours=-0.01)
    assert [ping["title"] for ping in running.get("/map/pings", params={"since": as_of}).json()["pings"]] == [
        "Electrician"]


def test_the_list_beside_the_map_follows_the_plan(running, db, jobs):
    """A member's list is every job the map shows, each with the CV or letter made for it, less one they
    skipped or applied to, as on their Jobs page; an account's on a plan that waits the newest its list has,
    its share of the new jobs among them (owner, 2026-12-23), and how many wait."""
    member_user = _signed_in(running, db, subscription_status="active")
    member = running.get("/map/jobs", params={"country": "DE"}).json()
    assert ([job["title"] for job in member["jobs"]], member["waiting"]) == (
        ["Registered Nurse", "Backend Engineer", "Nurse", "Night Nurse"], 0)
    assert member["jobs"][0]["apply_on"] == "LinkedIn"
    assert not member["jobs"][0]["bookmarked"]
    assert running.put(f"/jobs/{member['jobs'][0]['id']}/bookmarked").status_code < 300
    assert running.get("/map/jobs", params={"country": "DE"}).json()["jobs"][0]["bookmarked"], \
        "a job saved from the map shows saved there"
    europe = running.get("/map/jobs", params={"continent": "EU", "q": "nurse"}).json()
    assert [job["title"] for job in europe["jobs"]] == ["Registered Nurse", "Nurse", "Nurse", "Night Nurse"]

    engineer, nurse, night = (job["id"] for job in member["jobs"][1:])
    insert(db, BuiltDocument(id=998, user_id=member_user.id, job_id=engineer, kind="cv", mode="ai",
                             filename="cv.pdf", content=b"%PDF", size=4, saved=True))
    assert running.put(f"/jobs/{nurse}/hidden").status_code < 300
    assert running.put(f"/jobs/{night}/applied").status_code < 300
    marked = running.get("/map/jobs", params={"country": "DE"}).json()["jobs"]
    assert [job["title"] for job in marked] == ["Registered Nurse", "Backend Engineer"], \
        "a job skipped or applied to leaves the map's list as it leaves the Jobs page"
    assert [made["kind"] for made in marked[1]["documents"]] == ["cv"], "its CV, to download again"

    def listed() -> tuple[list[str], int]:
        there = running.get("/map/jobs", params={"country": "DE"}).json()
        return [job["title"] for job in there["jobs"]], there["waiting"]

    _signed_in(running, db)
    assert listed() == (["Night Nurse"], 3)
    # Two more found an hour ago, one in Free's share of the new jobs and one in Starter's alone.
    _job(db, "Ward Nurse", "DE", "Berlin", lot=0.1)
    _job(db, "Theatre Nurse", "DE", "Berlin", lot=0.3)
    assert listed() == (["Ward Nurse", "Night Nurse"], 4)
    _signed_in(running, db, subscription_status="active", subscription_plan="starter")
    assert sorted(listed()[0]) == ["Night Nurse", "Theatre Nurse", "Ward Nurse"] and listed()[1] == 3

    running.cookies.clear()
    assert running.get("/map/jobs").status_code == 401


def test_the_map_shows_every_job_and_is_narrowed_to_remote_ones_and_the_persons_own_words_when_asked(
        running, db, jobs):
    """Every job coming in, and narrowed only when asked (owner, 2026-12-07: "filtered as well, with the users
    key words too, but by default it just shows the corpus"): the counts, the newest and the list alike.
    Remote only; and one of the person's own words, found as their Jobs page finds it: stored on a posting
    searched for it, in a title where the word is not searched for yet. Their words need them signed in."""
    _job(db, "Remote Welder", "PL", "Warsaw", is_remote=True)
    _job(db, "Data Analyst", "FR", "Paris", terms=["sql"])
    insert(db, Word(id="sql"))
    user = _signed_in(running, db, subscription_status="active")
    # "sql" is searched for, and stored on the postings that have it; "welder" not yet.
    insert(db, UserConfig(user_id=user.id, schema_version=2,
                          config={"sections": [{"platform": "all", "keywords": ["Welder", "SQL"]}]}))
    assert _map(running)["total"] == 8

    assert _map(running, remote="true")["countries"] == {"PL": 1}
    mine = _map(running, mine="true")
    assert (mine["countries"], mine["total"]) == ({"PL": 2, "FR": 1}, 3)
    assert {ping["title"] for ping in mine["pings"]} == {"Welder", "Remote Welder", "Data Analyst"}
    listed = running.get("/map/jobs", params={"mine": "true", "remote": "true"}).json()["jobs"]
    assert [job["title"] for job in listed] == ["Remote Welder"]

    running.cookies.clear()
    assert running.get("/map", params={"mine": "true"}).status_code == 401
    assert _map(running)["total"] == 8, "nobody's words without them: every job"


def test_the_map_is_narrowed_by_the_filters_a_jobs_page_has_and_offers_what_they_can_pick(running, db, jobs):
    """The Jobs page's filters on the map (owner, 2026-12-08: "move those filters from the jobs page to the
    map filters"): the job sites and employers picked, every one of the person's own words picked, and a match
    score, which the jobs of their list alone have kept. The list beside it offers what they can pick."""
    lego = _job(db, "Data Analyst", "DK", "Copenhagen", source="greenhouse", terms=["sql"])
    db[CorpusJob.COLLECTION].update_one({"_id": lego.id}, {"$set": {"company": "LEGO A/S"}})
    insert(db, Word(id="sql"))
    user = _signed_in(running, db, subscription_status="active")
    insert(db, UserConfig(user_id=user.id, schema_version=2,
                          config={"sections": [{"platform": "all", "keywords": ["Welder", "SQL"]}]}))

    assert _map(running, source="greenhouse")["countries"] == {"DK": 1}
    assert _map(running, company="acme")["total"] == 6
    assert _map(running, company="LEGO", source="linkedin")["total"] == 0, "every filter holds"
    assert _map(running, word="sql")["countries"] == {"DK": 1}
    assert _map(running, word="welder")["countries"] == {"PL": 1}
    assert _map(running, word=["sql", "welder"])["total"] == 0, "every word picked, as on the Jobs page"

    offered = running.get("/map/jobs").json()
    assert offered["words"] == ["sql", "welder"]
    sites = {(site["name"], site["jobs"]) for site in offered["sources"]}
    assert sites == {("linkedin", 6), ("greenhouse", 1)}
    assert not offered["match_scores"], "no CV, no match score"

    made = {"skills": ["sql"], "titles": []}
    asked = fit.Search.of(db[UserConfig.COLLECTION].find_one({"user_id": user.id})["config"])
    db[User.COLLECTION].update_one({"_id": user.id}, {"$set": {"fit_profile_at": now(), "fit_profile": {
        "version": fit.VERSION, "profile_version": fit.PROFILE_VERSION,
        "search": [list(asked.words), list(asked.languages)], "profile": made}}})
    welder = db[CorpusJob.COLLECTION].find_one({"title": "Welder"})["_id"]
    for job, score in ((lego.id, 8.2), (welder, 5.0)):
        insert(db, FitScore(user_id=user.id, job_id=job, fit=score, key=fit.key(made),
                            expires_at=now() + timedelta(days=1)))
    assert running.get("/map/jobs").json()["match_scores"]
    assert _map(running, min_fit=8)["countries"] == {"DK": 1}
    assert _map(running, min_fit=5)["countries"] == {"DK": 1, "PL": 1}


def test_a_country_is_gone_into_by_its_regions_each_listing_its_own_jobs(running, db, jobs):
    """The step between a country and a town (owner, 2026-12-10: "do the county step in the list"): a
    country's regions, each named in the language the page is read in, round its towns on the map and with
    those that have jobs; and a region's list, its jobs alone."""
    _signed_in(running, db, subscription_status="active")
    _map(running)
    bavaria, berlin = worldmap.region_of("DE", "Munich"), worldmap.region_of("DE", "Berlin")
    english = {each["code"]: each for each in running.get("/map/regions", params={"country": "DE"}).json()}
    hungarian = {each["code"]: each["name"] for each in running.get(
        "/map/regions", params={"country": "DE"}, headers={"Accept-Language": "hu"}).json()}
    assert len(english) == 16 and bavaria != berlin
    assert [(town["town"], town["jobs"]) for town in english[bavaria]["towns"]] == [("Munich", 1)]
    assert [(town["town"], town["jobs"]) for town in english[berlin]["towns"]] == [("Berlin", 2)]
    x0, y0, x1, y1 = english[bavaria]["box"]
    x, y = worldmap.where("DE", "Munich")
    assert x0 < x < x1 and y0 < y < y1
    assert hungarian[bavaria] != english[bavaria]["name"], "named in the language the page is read in"

    listed = running.get("/map/jobs", params={"country": "DE", "region": bavaria}).json()["jobs"]
    assert [job["title"] for job in listed] == ["Backend Engineer"]
    assert running.get("/map/jobs", params={"country": "DE", "region": "nowhere"}).json()["jobs"] == []
    found = running.get("/map/towns", params={"q": "munich"}).json()["towns"][0]
    assert (found["town"], found["region"]) == ("Munich", bavaria), "a town found by name says its region"


def test_every_region_a_town_is_in_is_named_in_every_language_the_site_is_read_in():
    """A town's region (`towns.tsv.gz`) is named in `regions.tsv`, in each language: one with no name is a
    step of the map with nothing to call it."""
    lines = gzip.decompress(worldmap.TOWNS_FILE.read_bytes()).decode().splitlines()
    used = {(row[0], row[4]) for row in (line.split("\t") for line in lines) if row[4]}
    rows = [line.split("\t") for line in worldmap.REGIONS_FILE.read_text(encoding="utf-8").splitlines()]
    names = {(row[0], row[1]): row[2:] for row in rows}
    assert len(used) > 3_000 and not used - names.keys()
    assert all(len(each) == len(LANGUAGES) and all(each) for each in names.values())


def test_every_town_a_posting_can_be_given_has_its_point_on_the_map():
    """A posting's town is read by its name in `places.tsv.gz`, and put on the map by its name in
    `towns.tsv.gz` (`scripts/build_places.py`): a town in the first and not in the second is a job with no
    light."""
    def towns(path, columns: slice) -> set[tuple[str, ...]]:
        lines = gzip.decompress(path.read_bytes()).decode().splitlines()
        return {tuple(line.split("\t")[columns]) for line in lines}

    named = {(code, town) for code, town in towns(PLACES_FILE, slice(1, 3)) if town}
    assert len(named) > 150_000 and not named - towns(worldmap.TOWNS_FILE, slice(0, 2))
    assert worldmap.where("HU", "Környe") is not None, "a town of 1,000 people"


def test_every_town_the_site_names_lies_in_its_country_on_the_map():
    """The towns' points and the countries' outlines are two files from two sources (GeoNames and Natural
    Earth): each town of `CITIES` inside the box its country's tap zooms to."""
    boxes = {country["id"]: country["box"] for country in
             json.loads(worldmap.WORLD_FILE.read_text(encoding="utf-8"))["countries"]}
    outside = []
    for place in CITIES.values():
        (code,) = place.countries
        x, y = worldmap.where(code, place.label)
        x0, y0, x1, y1 = boxes[code]
        if not (x0 <= x <= x1 and y0 <= y <= y1):
            outside.append(place.label)
    assert not outside
