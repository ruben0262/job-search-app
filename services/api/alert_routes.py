"""The Alerts page: a person's named alerts, made, changed, switched off and deleted, and what each one found
(owner, 2026-11-17). What an alert catches is `libs.alerts`; the notifier sends it."""
from __future__ import annotations

import logging
import uuid as _uuid
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pymongo.database import Database

from libs import fit, limits
from libs.alerts import last_read, tidy_names, tidy_words, would_have_found
from libs.corpus.terms import learn
from libs.db import find, find_one, get, insert, now
from libs.db.models import CHANNELS, Alert, PushSubscription, User, UserJobState
from libs.matching import green_words
from libs.membership import has
from libs.obs import audit
from libs.settings import HARVEST_SOURCES
from libs.tenant.filters import UserFilters
from libs.tenant.repository import TenantRepository
from services.api.dashboard_routes import CountryCode, Narrowing, Offers, offers_of
from services.api.deps import current_user, get_db, with_alerts
from services.api.link_routes import MarkedJobs, marked_jobs
from services.api.map_routes import counted, towns_in

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/alerts", tags=["alerts"])

# How far back an alert's count of what it found reaches, as the page says it.
FOUND_DAYS = 7

Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class AlertIn(Narrowing):
    """An alert as the page sends it: the person's Jobs list with words of its own, narrowed by the filters a
    list has (`Narrowing`, as the Jobs page names them). Every filter given must hold for a job; any one value
    of a filter will do."""
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    # In place of My search's words, one of which a job must have; changing them changes this alert alone.
    # None: My search's own, as they are now. Empty: no word asked for.
    words: list[Term] | None = Field(None, max_length=50)
    # In place of My search's countries, with its continents and towns, as for words: None, My search's.
    country: list[CountryCode] | None = Field(None, max_length=250)
    min_fit: int | None = Field(None, ge=1, le=10)
    channels: list[Literal[CHANNELS]] = Field(
        default_factory=lambda: ["bell", "push", "telegram"])
    on: bool = True


class AlertOut(AlertIn):
    # Every field is there in an answer, defaults included, and the page's types say so.
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    id: int
    created_at: datetime
    # How many jobs it found in the last `FOUND_DAYS` days, and when it last found one.
    found: int
    last_found_at: datetime | None


class AlertSaved(AlertOut):
    # How many jobs it would have found in the last `FOUND_DAYS` days, said as it is saved: an alert that will
    # find nothing is seen to then, not after days of silence.
    would_have_found: int


class AlertsPage(BaseModel):
    alerts: list[AlertOut]
    # Whether their plan has alerts: without, the page offers the plans instead.
    can: bool
    # The most they may have; None is unlimited.
    most: int | None
    # Whether a match score can be asked for: their plan has scores and their documents make one.
    scores: bool
    # When the alerts last read new jobs, which the page says to show they are running.
    checked_at: datetime | None
    # Where an alert can reach them, so a card says when one it sends to is not set up: their Telegram as
    # `TelegramState` says it, and how many phones or browsers have notifications on.
    telegram: Literal["unconfigured", "waiting", "connected", "broken"]
    phones: int
    found_days: int
    # My search's words and countries: what a new alert starts with, and what one that keeps them looks for.
    my_words: list[str]
    my_countries: list[str]


@router.get("")
def alerts_page(db: Database = Depends(get_db), user_id: _uuid.UUID = Depends(current_user)) -> AlertsPage:
    """Their alerts, each with how much it found lately, and what the page offers to make one with."""
    user = get(db, User, user_id)
    found = {row["_id"]: row for row in db[UserJobState.COLLECTION].aggregate([
        {"$match": {"user_id": user_id, "alerted_at": {"$gte": now() - timedelta(days=FOUND_DAYS)}}},
        {"$unwind": "$alerts"},
        {"$group": {"_id": "$alerts", "n": {"$sum": 1}, "last": {"$max": "$alerted_at"}}}])}
    alerts = [_out(alert, found.get(alert.id))
              for alert in find(db, Alert, {"user_id": user_id}, sort=[("_id", 1)])]
    scored = has(db, user_id, "match_scores") and fit.profile(db, user) is not None
    most = limits.resolve(user, "alerts_per_account")
    # None is unlimited, and the page says so.
    phones = db[PushSubscription.COLLECTION].count_documents({"user_id": user_id})
    config = TenantRepository(db).get_config(user_id)
    countries = UserFilters.from_config(config, max_age_hours=0).countries or ()
    return AlertsPage(alerts=alerts, can=has(db, user_id, "alerts"), most=most, scores=scored,
                      checked_at=last_read(db), telegram=user.telegram_status, phones=phones,
                      found_days=FOUND_DAYS, my_words=green_words(config), my_countries=sorted(countries))


@router.get("/places")
def places(country: list[CountryCode] = Query([], max_length=250), db: Database = Depends(get_db),
           _: _uuid.UUID = Depends(current_user)) -> Offers:
    """What an alert's filters offer: every country and job site with open jobs, not only those of the
    person's list, as an alert can reach beyond My search (owner, 2026-12-08); and the towns of the countries
    asked for, as every country's are too many to send (`CountedMap.towns`). Counted once a harvest run."""
    kept = counted(db)
    towns = towns_in(db, country)
    def busiest(counts: dict[str, int]) -> list[tuple[str, int]]:
        return sorted(counts.items(), key=lambda each: (-each[1], each[0]))
    return offers_of(busiest(kept.sources), busiest(kept.countries),
                     [(f"{code}/{town}", jobs) for code in country for town, jobs in towns.get(code, [])])


@router.post("")
def make(body: AlertIn, db: Database = Depends(get_db),
         user_id: _uuid.UUID = Depends(with_alerts)) -> AlertSaved:
    """A new alert, from the next job that joins their list."""
    most = limits.resolve(get(db, User, user_id), "alerts_per_account")
    if most is not None and db[Alert.COLLECTION].count_documents({"user_id": user_id}) >= most:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail=f"You have {most} notifications, the most you can have. Delete one to "
                                   "make another.")
    alert = insert(db, Alert(user_id=user_id, **_tidy(db, user_id, body)))
    audit(logger, "alerts.made", user=user_id, alert=alert.id, channels=",".join(alert.channels))
    return _saved(db, alert, None)


@router.put("/{alert_id}")
def change(alert_id: int, body: AlertIn, db: Database = Depends(get_db),
           user_id: _uuid.UUID = Depends(current_user)) -> AlertSaved:
    """An alert changed. Switching one on needs a plan with alerts; switching it off never does."""
    if body.on:
        with_alerts(db, user_id)
    _theirs(db, user_id, alert_id)
    db[Alert.COLLECTION].update_one({"_id": alert_id}, {"$set": _tidy(db, user_id, body)})
    audit(logger, "alerts.changed", user=user_id, alert=alert_id, on=body.on)
    return _saved(db, _theirs(db, user_id, alert_id), _found(db, user_id, alert_id))


@router.delete("/{alert_id}")
def delete(alert_id: int, db: Database = Depends(get_db),
           user_id: _uuid.UUID = Depends(current_user)) -> dict:
    """An alert gone. What it found stays found; nothing more is sent for it."""
    _theirs(db, user_id, alert_id)
    db[Alert.COLLECTION].delete_one({"_id": alert_id, "user_id": user_id})
    audit(logger, "alerts.deleted", user=user_id, alert=alert_id)
    return {"status": "deleted"}


@router.get("/{alert_id}/jobs")
def found_jobs(alert_id: int, db: Database = Depends(get_db), user_id: _uuid.UUID = Depends(current_user), *,
               offset: int = Query(0, ge=0)) -> MarkedJobs:
    """What this alert found, the latest first, as the Jobs page shows a job: less a job they skipped or
    applied to, and one that closed. A page of it, and how many there are (`marked_jobs`)."""
    alert = _theirs(db, user_id, alert_id)
    words = alert.looks_for(green_words(TenantRepository(db).get_config(user_id)))
    return marked_jobs(db, user_id, {"alerts": alert_id}, "alerted_at", offset, why=True, words=words)


def _tidy(db: Database, user_id: _uuid.UUID, body: AlertIn) -> dict:
    """What an alert stores, checked: job sites the platform reads, and something to look for."""
    words = None if body.words is None else tidy_words(body.words)
    if unknown := [source for source in body.source if source not in HARVEST_SOURCES]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=f"Unknown job sites: {', '.join(unknown)}.")
    if words == [] and not (body.company or body.min_fit):
        # A place or a job site alone is every job there: thousands a day, which nobody reads.
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="Add a word or a company, or pick a match score, so the notification "
                                   "knows what to look for.")
    if body.min_fit and not has(db, user_id, "match_scores"):
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, detail="Match scores come with the membership.")
    learn(db, words or [])
    once = {key: list(dict.fromkeys(getattr(body, key)))
            for key in ("continent", "city", "source", "channels")}
    # A continent or town of its own is a place of its own, with whatever countries it names.
    own = body.country is not None or body.continent or body.city
    return {"name": body.name, "words": words, "min_fit": body.min_fit, "remote": body.remote, **once,
            "country": list(dict.fromkeys(body.country or [])) if own else None,
            "company": tidy_names(body.company), "on": body.on}


def _theirs(db: Database, user_id: _uuid.UUID, alert_id: int) -> Alert:
    alert = find_one(db, Alert, {"_id": alert_id, "user_id": user_id})
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No such notification.")
    return alert


def _found(db: Database, user_id: _uuid.UUID, alert_id: int) -> dict | None:
    rows = list(db[UserJobState.COLLECTION].aggregate([
        {"$match": {"user_id": user_id, "alerts": alert_id,
                    "alerted_at": {"$gte": now() - timedelta(days=FOUND_DAYS)}}},
        {"$group": {"_id": None, "n": {"$sum": 1}, "last": {"$max": "$alerted_at"}}}]))
    return rows[0] if rows else None


def _saved(db: Database, alert: Alert, found: dict | None) -> AlertSaved:
    return AlertSaved(**_out(alert, found).model_dump(),
                      would_have_found=would_have_found(db, alert, FOUND_DAYS))


def _out(alert: Alert, found: dict | None) -> AlertOut:
    found = found or {"n": 0, "last": None}
    shown = {key: value for key, value in alert.to_doc().items() if key not in ("_id", "user_id")}
    # A place no alert sends to now, on one the code before saved while a deploy ran (the daily email, which
    # `libs.alerts.no_email_channel` took off every alert): not said, and gone at the alert's next save.
    shown["channels"] = [way for way in alert.channels if way in CHANNELS]
    return AlertOut(**shown, id=alert.id, found=found["n"], last_found_at=found["last"])
