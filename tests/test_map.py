"""The world map (owner, 2026-12-05): the last day's jobs where they are, for anybody, the newest as they
come, and beside it the list a person's plan shows."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

import pytest

from libs.corpus import worldmap
from libs.corpus.geo import CITIES
from libs.db import insert, now
from libs.db.models import CorpusJob, User
from tests.conftest import access_cookie, agreed

pytest.importorskip("fastapi")


def _job(db, title: str, country: str | None, city: str | None, hours: float = 1.0, **more) -> CorpusJob:
    return insert(db, CorpusJob(url=f"https://example.com/{uuid.uuid4()}", source="linkedin", title=title,
                                company="Acme", country=country, city=city,
                                described_at=now() - timedelta(hours=hours), **more))


@pytest.fixture()
def jobs(db, monkeypatch):
    monkeypatch.setenv("DISABLE_RATE_LIMIT", "1")
    _job(db, "Registered Nurse", "DE", "Berlin")
    _job(db, "Backend Engineer", "DE", "Munich", hours=2)
    _job(db, "Nurse", "FR", "Paris", hours=3)
    _job(db, "Welder", "PL", None, hours=4)
    # Not the day's: read yesterday, a week ago, or closed.
    _job(db, "Nurse", "DE", "Berlin", hours=30)
    _job(db, "Night Nurse", "DE", "Hamburg", hours=24 * 8)
    _job(db, "Nurse", "DE", "Berlin", closed_at=now())


def _signed_in(running, db, **plan) -> None:
    user = insert(db, User(email=f"{uuid.uuid4()}@example.com", password_hash="x", status="active",
                           active=True, onboarding_completed_at=now(), **agreed(), **plan))
    running.cookies.clear()
    running.cookies.set("access_token", access_cookie(db, user.id), path="/")


def test_the_day_is_counted_where_it_is_for_anybody_without_a_company(running, jobs):
    running.cookies.clear()
    body = running.get("/map", headers={"Accept": "application/json"}).json()
    assert body["countries"] == {"DE": 2, "FR": 1, "PL": 1}
    assert [*worldmap.where("DE", "Berlin"), 1] in body["spots"]
    assert [*worldmap.where("PL", None), 1] in body["spots"], "a job with no town is at its country"
    assert [ping["title"] for ping in body["pings"]] == [
        "Welder", "Nurse", "Backend Engineer", "Registered Nurse"]
    assert {"company", "url"}.isdisjoint(body["pings"][0]), "a visitor sees no company and no address"

    narrowed = running.get("/map", params={"q": "nurse"}, headers={"Accept": "application/json"}).json()
    assert narrowed["countries"] == {"DE": 1, "FR": 1}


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
    """A member's list is the day's; a free account's the newest it can see, and how many wait."""
    _signed_in(running, db, subscription_status="active")
    member = running.get("/map/jobs", params={"country": "DE"}).json()
    assert ([job["title"] for job in member["jobs"]], member["waiting"]) == (
        ["Registered Nurse", "Backend Engineer"], 0)
    assert member["jobs"][0]["apply_on"] == "LinkedIn"
    assert not member["jobs"][0]["bookmarked"]
    assert running.put(f"/jobs/{member['jobs'][0]['id']}/bookmarked").status_code < 300
    assert running.get("/map/jobs", params={"country": "DE"}).json()["jobs"][0]["bookmarked"], \
        "a job saved from the map shows saved there"
    europe = running.get("/map/jobs", params={"continent": "EU", "q": "nurse"}).json()
    assert [job["title"] for job in europe["jobs"]] == ["Registered Nurse", "Nurse"]

    _signed_in(running, db)
    free = running.get("/map/jobs", params={"country": "DE"}).json()
    assert ([job["title"] for job in free["jobs"]], free["waiting"]) == (["Night Nurse"], 2)

    running.cookies.clear()
    assert running.get("/map/jobs").status_code == 401


def test_every_town_the_site_names_lies_in_its_country_on_the_map():
    """The towns' points and the countries' outlines are two files from two sources (`scripts/build_map.py`):
    each town of `CITIES` inside the box its country's tap zooms to."""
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
