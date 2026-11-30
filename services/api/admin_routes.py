"""The operator's read-only view of the platform."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid as _uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, TypeAdapter, ValidationError, create_model
from pymongo.database import Database

from libs import templates
from libs.contracts.config import WORKPLACE_NAMES, location_search_name, migrate_config
from libs.corpus.boards import board_name
from libs.corpus.freshness import platform_windows, shelf_life
from libs.corpus.geo import COUNTRIES
from libs.corpus.repository import CorpusRepository
from libs.db import delete_account, find, get, now
from libs.db.models import (
    Alert,
    AtsToken,
    BuiltDocument,
    CorpusJob,
    PushSubscription,
    QueueJob,
    User,
    UserDocument,
    UserJobState,
)
from libs.db.models.user import LIGHT
from libs.documents.read import LANGUAGE_NAMES
from libs.limits import all_for, describe, set_limit
from libs.llm.accounts import listing as ai_listing
from libs.matching import green_words, norm, page, scan_for
from libs.membership import (
    FREE,
    MEMBER,
    ONGOING,
    STARTER,
    WAITS,
    choosing,
    is_admin,
    is_member,
    members,
    starters,
    tier,
)
from libs.obs import audit
from libs.ops import evaluate, platform_health
from libs.ops.countries import RANGES_HOURS, by_country
from libs.ops.latency import stage_breakdown, stage_detail
from libs.ops.pipeline import pipeline
from libs.ops.pipeline import sources as found_by_source
from libs.settings import (
    CLAUDE_EFFORTS,
    DEFAULT_CLAUDE_EFFORT,
    DEFAULT_DOCUMENT_MODELS,
    DEFAULT_SOURCE_MIN_AGE_HOURS,
    DEFAULTS,
    HARVEST_SOURCES,
    OPERATOR_FIELDS,
    SOCIAL_NETWORKS,
    all_settings,
    ats_companies_per_cycle,
    freshness_hours,
    pages_per_cycle,
    put,
    queries_per_cycle,
    results_per_query,
    snapshot,
    social_links,
    source_min_ages,
)
from libs.tenant import applications
from libs.tenant.repository import TenantRepository
from services.api.billing_routes import Plan, _stripe_answers, end_membership, hold_billing
from services.api.billing_routes import plan as billing_plan
from services.api.dashboard_routes import _span
from services.api.deps import current_user, get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin", tags=["admin"])


def require_admin(db: Database = Depends(get_db),
                  user_id: _uuid.UUID = Depends(current_user)) -> User:
    """404, not 403."""
    user = get(db, User, user_id)
    # The env var or the row.
    granted = user is not None and is_admin(user)
    if not granted:
        logger.warning("admin: refused %s", user_id)
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="not found")
    return user


# What each handler here answers is said in its type, which the site's own types are made from
# (`web/src/api-types.ts`): the Admin pages kept a copy of every shape by hand, 250 lines, one of them with a
# part the server had stopped sending. A field is declared when a page reads it, and only then sent.

class LaneDepth(BaseModel):
    lane: str
    ready: int
    claimed: int
    dead: int
    oldest_ready_min: float | None


class HealthAlert(BaseModel):
    # `page` needs somebody now; `warn` needs somebody today.
    severity: Literal["page", "warn"]
    key: str
    text: str
    action: str
    user_email: str | None


class Health(BaseModel):
    checked_at: datetime
    lanes: list[LaneDepth]
    users_total: int
    users_active: int
    corpus_rows: int
    database_bytes: int
    disk_used_bytes: int
    disk_total_bytes: int
    alerts: list[HealthAlert]


@router.get("/health", response_model=Health)
def health(db: Database = Depends(get_db), admin: User = Depends(require_admin)) -> dict:
    """Every number the Health tab shows, plus the conditions that currently need a person: an account one
    of them names is in its alert, and the accounts they were read from stay here."""
    state = platform_health(db)
    alerts = evaluate(state)
    audit(logger, "admin.health", user=admin.id, alerts=len(alerts))
    return {**state.as_dict(), "alerts": [vars(alert) for alert in alerts]}


class OutcomeRow(BaseModel):
    """How far a group of applications got; a stage counts every one that reached it or went past it."""
    group: str
    applied: int
    interview: int
    offer: int
    hired: int
    rejected: int


@router.get("/outcomes")
def outcomes(db: Database = Depends(get_db), admin: User = Depends(require_admin)) -> list[OutcomeRow]:
    """What people say happened after they applied, by the CV they sent (`libs.tenant.applications`)."""
    return [OutcomeRow(**row) for row in applications.outcomes(db)]


# Where an account's plan stands, one word each, in the order the Subscriptions tab draws them: every account
# counted once (`_plan_of`).
PLAN_KINDS = ("paying", "trial", "payment_failed", "paused", "free_access", "admin", "choosing", "free")


# Stripe's word for a subscription that runs, as the tab groups it. Ended or never begun is the free plan.
BY_STATUS = {"active": "paying", "trialing": "trial", "past_due": "payment_failed",
             "unpaid": "payment_failed", "paused": "paused"}
# The list's order: what needs looking at first.
LISTED = ("payment_failed", "trial", "paying", "paused", "free_access", "admin", "free", "choosing")


def _plan_of(user: User) -> str:
    """One account's place among `PLAN_KINDS`: an admin or free access first, whatever Stripe says, then
    Stripe's word for their subscription, then the plan page not yet passed, then the free plan."""
    if is_admin(user):
        return "admin"
    if user.free_access_at is not None:
        return "free_access"
    if user.subscription_status in BY_STATUS:
        return BY_STATUS[user.subscription_status]
    return "choosing" if choosing(user, False) else "free"


class SubscriptionRow(BaseModel):
    """An account with a subscription or free access, as its row stores it."""
    id: str
    email: str
    plan: str
    # The plan their account is on now (`libs.membership.tier`): what the site gives them.
    tier: Literal["free", "starter", "member"]
    subscription_status: str | None
    trial_ends_at: datetime | None
    period_ends_at: datetime | None
    cancels_at: datetime | None
    last_paid_at: datetime | None
    last_paid_amount: int | None
    currency: str | None
    free_access_at: datetime | None


class Subscriptions(BaseModel):
    accounts: int
    # Members as the site lets them in (`libs.membership.members`): paying, in a trial, free access, admins.
    members: int
    # Of them, the ones on Starter (`libs.membership.starters`).
    starters: int
    # Every account once, by `PLAN_KINDS`.
    plans: dict[str, int]
    # Trials that end in the next seven days, and so are about to be charged unless cancelled.
    trials_ending: int
    # Running, and set to end at the period's end.
    cancelling: int
    # The accounts made in the last 30 days, and how many of them are members now.
    joined_30d: int
    joined_30d_members: int
    # What paying accounts bring a month, each at its own plan's price, in the smallest unit of the
    # membership's currency: None without Stripe's price for every plan somebody pays for.
    monthly: int | None
    # The membership as Stripe has it, and its trial (`billing_routes.plan`).
    plan: Plan | None
    rows: list[SubscriptionRow]


@router.get("/subscriptions")
def subscriptions(db: Database = Depends(get_db), admin: User = Depends(require_admin)) -> Subscriptions:
    """Who is on which plan, what is about to change, and what the membership brings in: Admin's Subscriptions
    tab (owner, 2026-11-12)."""
    users = find(db, User, {}, projection=LIGHT)
    kinds = {user.id: _plan_of(user) for user in users}
    soon, month_ago = now() + timedelta(days=7), now() - timedelta(days=30)
    member_ids = set(db[User.COLLECTION].distinct("_id", members()))
    starter_ids = set(db[User.COLLECTION].distinct("_id", starters()))
    tiers = {user.id: STARTER if user.id in starter_ids else MEMBER if user.id in member_ids else FREE
             for user in users}
    price, prices = billing_plan(db), {MEMBER: billing_plan(db), STARTER: billing_plan(db, STARTER)}
    # Each paying account at its plan's price: Starter's at the membership's overstated what came in.
    paying = [prices[tiers[user.id]] for user in users if kinds[user.id] == "paying"]
    held = [user for user in users if user.subscription_status is not None or user.free_access_at is not None]
    # Payment failed first, then trials by when they end, then paying, paused and the rest.
    held.sort(key=lambda user: (LISTED.index(kinds[user.id]),
                                user.trial_ends_at or user.period_ends_at or now()))
    joined = [user for user in users if user.created_at and user.created_at >= month_ago]
    audit(logger, "admin.subscriptions", user=admin.id)
    return Subscriptions(
        accounts=len(users), members=len(member_ids), starters=len(starter_ids),
        plans={kind: sum(1 for each in kinds.values() if each == kind) for kind in PLAN_KINDS},
        trials_ending=sum(1 for user in users if user.subscription_status == "trialing" and user.trial_ends_at
                          and user.trial_ends_at <= soon),
        cancelling=sum(1 for user in users if user.subscription_status in ONGOING and user.cancels_at),
        joined_30d=len(joined), joined_30d_members=sum(1 for user in joined if user.id in member_ids),
        monthly=sum(each.amount for each in paying) if price and all(paying) else None,
        plan=price,
        rows=[SubscriptionRow(id=str(user.id), email=user.email, plan=kinds[user.id], tier=tiers[user.id],
                              subscription_status=user.subscription_status, trial_ends_at=user.trial_ends_at,
                              period_ends_at=user.period_ends_at, cancels_at=user.cancels_at,
                              last_paid_at=user.last_paid_at, last_paid_amount=user.last_paid_amount,
                              currency=user.currency, free_access_at=user.free_access_at)
              for user in held[:500]])


# How many accounts a page of Admin's list holds.
USERS_PAGE = 50


class AccountRow(BaseModel):
    id: str
    email: str
    status: str
    telegram: str
    # Effective access, not just the column.
    is_admin: bool
    # Stripe's word for their membership (None: never had one), and whether an admin let them in.
    membership: str | None
    free_access: bool
    onboarded: bool
    # The whole of account lifecycle now: an operator reads this and decides whether to delete. Nothing
    # acts on it automatically (ROADMAP 6c).
    last_active_at: datetime | None


class AccountsPage(BaseModel):
    total: int
    offset: int
    page_size: int
    users: list[AccountRow]


@router.get("/users")
def users(db: Database = Depends(get_db), admin: User = Depends(require_admin), *,
          q: str = Query("", max_length=200), offset: int = Query(0, ge=0)) -> AccountsPage:
    """A page of the account list, the first to join first, with no credential material of any kind; `q` finds
    the accounts whose address has it. Every account was read whole on each open of Admin and all of them
    drawn: 1.9 s and 196 MB at ten thousand, on a copy made of the dev accounts (2026-11-20)."""
    audit(logger, "admin.users", user=admin.id)
    accounts = db[User.COLLECTION]
    # An address is stored in lower case.
    where = {"email": {"$regex": re.escape(q.strip().lower())}} if q.strip() else {}
    return AccountsPage(
        total=accounts.count_documents(where) if where else accounts.estimated_document_count(),
        offset=offset, page_size=USERS_PAGE,
        users=[AccountRow(id=str(row.id), email=row.email, status=row.status, telegram=row.telegram_status,
                          is_admin=is_admin(row), membership=row.subscription_status,
                          free_access=row.free_access_at is not None,
                          onboarded=row.onboarding_completed_at is not None,
                          last_active_at=row.last_active_at)
               for row in find(db, User, where, projection=LIGHT, sort=[("created_at", 1), ("_id", 1)],
                               skip=offset, limit=USERS_PAGE)])


class AdminAccount(BaseModel):
    id: str
    email: str
    full_name: str | None
    status: str
    is_admin: bool
    telegram: str
    onboarded: bool
    created_at: datetime | None
    email_verified_at: datetime | None
    onboarding_completed_at: datetime | None
    # When they last opened the site, to the minute (`/dashboard`).
    last_active_at: datetime | None
    # Their membership, as Stripe said when last asked (`billing_routes.sync`), and an admin's free access.
    member: bool
    # The plan that makes their account (`libs.membership.tier`): what the site gives them.
    tier: Literal["free", "starter", "member"]
    free_access_at: datetime | None
    stripe_customer_id: str | None
    subscription_id: str | None
    subscription_status: str | None
    # When they picked the free plan on the page after the email link (`POST /billing/free`).
    plan_chosen_at: datetime | None
    trial_ends_at: datetime | None
    period_ends_at: datetime | None
    cancels_at: datetime | None
    last_paid_at: datetime | None
    last_paid_amount: int | None
    currency: str | None
    billing_synced_at: datetime | None


class Tally(BaseModel):
    """A name, and how many jobs on their list it accounts for."""
    name: str
    jobs: int


class AdminUsage(BaseModel):
    """What an account does with the site, for working out what to improve."""
    # What their Jobs page lists at "Any time", and how many of those reached it since they were last here.
    jobs: int
    new_jobs: int
    # How far their applications got (`libs.tenant.applications.outcomes`).
    applications: OutcomeRow
    skipped: int
    # Sent to them by an alert.
    delivered: int
    # CVs and cover letters made for a job, and the looks they are made in.
    cvs_made: int
    covers_made: int
    cv_look: str
    cover_look: str
    # Uploaded.
    cvs: int
    cvs_in_use: int
    cover_letters: int
    # Each green word and each country picked, with the jobs on their list it accounts for: one that finds
    # nothing says 0.
    green_words: list[Tally]
    red_words: list[str]
    countries: list[Tally]
    workplaces: list[str]
    languages: list[str]
    # Where the jobs on their list come from, most first.
    sources: list[Tally]
    # How they hear of new jobs.
    alerts: list[str]
    # The AI accounts linked (`libs.llm.accounts`), and the one their documents are written with.
    ai_accounts: list[str]
    ai_in_use: str | None
    # The last time they did each.
    last_applied_at: datetime | None
    last_made_at: datetime | None
    last_alert_at: datetime | None


class AdminAccountDetail(BaseModel):
    user: AdminAccount
    usage: AdminUsage
    # `None` is unlimited and is a real value, not a missing one.
    limits: dict[str, int | None]


@router.get("/users/{user_id}")
def user_detail(user_id: _uuid.UUID, db: Database = Depends(get_db),
                admin: User = Depends(require_admin)) -> AdminAccountDetail:
    """One account: who it is, when it was last here, and what it does with the site."""
    user = get(db, User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no such user")

    audit(logger, "admin.user_detail", user=admin.id, subject=user_id)
    return AdminAccountDetail(
        user=AdminAccount(
            id=str(user.id), email=user.email, full_name=user.full_name, status=user.status,
            is_admin=user.is_admin, telegram=user.telegram_status,
            onboarded=user.onboarding_completed_at is not None, created_at=user.created_at,
            email_verified_at=user.email_verified_at, onboarding_completed_at=user.onboarding_completed_at,
            last_active_at=user.last_active_at, member=is_member(db, user.id), tier=tier(db, user.id),
            free_access_at=user.free_access_at, stripe_customer_id=user.stripe_customer_id,
            subscription_id=user.subscription_id, subscription_status=user.subscription_status,
            plan_chosen_at=user.plan_chosen_at, trial_ends_at=user.trial_ends_at,
            period_ends_at=user.period_ends_at, cancels_at=user.cancels_at, last_paid_at=user.last_paid_at,
            last_paid_amount=user.last_paid_amount, currency=user.currency,
            billing_synced_at=user.billing_synced_at),
        usage=_usage(db, user),
        limits=all_for(user))


def _usage(db: Database, user: User) -> AdminUsage:
    # Their list at "Any time", read as far back as the Jobs page reads it (`scan_for`) and counted where
    # it counts its own: by the database (`libs.matching.page`), the one job it must hand back unread. Every
    # match was brought here to be counted, 5,884 postings and 675 ms for one account (2026-11-20).
    jobs = page(db, user, since=None, scan=scan_for(shelf_life(platform_windows(db))[1]), wanted={},
                order="best", offset=0, limit=1, found_after=user.last_active_at)
    words, places = dict(jobs.words), dict(jobs.countries)
    config = migrate_config(TenantRepository(db).get_config(user.id) or {})
    sections = config.get("sections") or []

    def each(field: str) -> list[str]:
        return list(dict.fromkeys(value for section in sections for value in section.get(field) or []))

    def count(collection: str, **where) -> int:
        return db[collection].count_documents({"user_id": user.id, **where})

    def last(collection: str, field: str) -> datetime | None:
        row = db[collection].find_one({"user_id": user.id, field: {"$ne": None}}, {field: 1},
                                      sort=[(field, -1)])
        return row[field] if row else None

    def within(slug: str) -> int:
        """The jobs on their list in a place they picked: a country, or the countries it covers."""
        return sum(places.get(code, 0) for code in COUNTRIES[slug].countries) if slug in COUNTRIES else 0

    documents = list(db[UserDocument.COLLECTION].find({"user_id": user.id}, {"kind": 1, "in_use": 1}))
    cvs = [row for row in documents if row["kind"] == "cv"]
    made = Counter(row["kind"] for row in db[BuiltDocument.COLLECTION].find({"user_id": user.id},
                                                                             {"kind": 1}))
    emailed = db[Alert.COLLECTION].count_documents({"user_id": user.id, "on": True, "channels": "email"}) > 0
    alerts = [name for name, on in (("email", emailed),
                                    ("Telegram", user.telegram_status == "connected"),
                                    ("browser", count(PushSubscription.COLLECTION) > 0)) if on]
    nothing = dict.fromkeys(("applied", *applications.STAGES, applications.REJECTED), 0)
    reached = next((row for row in applications.outcomes(db, user.id) if row["group"] == applications.ALL),
                   {"group": applications.ALL, **nothing})
    accounts = ai_listing(db, user.id)
    return AdminUsage(
        jobs=jobs.total, new_jobs=jobs.arrived or 0,
        applications=OutcomeRow(**reached),
        skipped=count(UserJobState.COLLECTION, dismissed_at={"$ne": None}),
        delivered=count(UserJobState.COLLECTION, notified_at={"$ne": None}),
        cvs_made=made["cv"], covers_made=made["cover"],
        cv_look=templates.chosen(user, "cv").name, cover_look=templates.chosen(user, "cover").name,
        cvs=len(cvs), cvs_in_use=sum(1 for row in cvs if row.get("in_use", True)),
        cover_letters=sum(1 for row in documents if row["kind"] == "cover_letter"),
        green_words=[Tally(name=word, jobs=words.get(norm(word), 0)) for word in green_words(config)],
        red_words=each("exclude_keywords"),
        countries=[Tally(name=location_search_name(slug), jobs=within(slug)) for slug in each("locations")],
        workplaces=[WORKPLACE_NAMES.get(way, (way,))[0] for way in each("workplaces")],
        languages=[LANGUAGE_NAMES.get(code, (code,))[0] for code in config.get("languages") or []],
        sources=[Tally(name=board_name(source), jobs=jobs_from) for source, jobs_from in jobs.sources],
        alerts=alerts,
        ai_accounts=[each.label for each in accounts],
        ai_in_use=next((each.label for each in accounts if each.in_use), None),
        last_applied_at=last(UserJobState.COLLECTION, "applied_at"),
        last_made_at=last(BuiltDocument.COLLECTION, "created_at"),
        last_alert_at=last(UserJobState.COLLECTION, "notified_at"))


class SettingPatch(BaseModel):
    value: dict | list | int | str


def _kind(default: object) -> Any:
    """What a setting holds, read off its default (`libs.settings.DEFAULTS`): a number, a line of text, one of
    either to a name, or a name to those (`document_models`). Anything else to a name is taken as it is."""
    if not isinstance(default, dict):
        return type(default)
    kinds = {_kind(each) for each in default.values()}
    plain = {int, str, dict[str, int], dict[str, str]}
    return dict[str, kinds.pop() if len(kinds) == 1 and kinds <= plain else Any]


# Every setting with what it holds: what Admin is sent, and what it may store. Made from the defaults, so a
# setting added there is in both with nothing to add here.
PlatformSettings = create_model(
    "PlatformSettings", **{key: (_kind(default), ...) for key, default in DEFAULTS.items()})


class SettingsNow(BaseModel):
    settings: PlatformSettings
    # What `claude_effort` may be set to, so Admin offers the server's list rather than a copy of it.
    efforts: list[str] = list(CLAUDE_EFFORTS)


@router.get("/settings")
def read_settings(db: Database = Depends(get_db), admin: User = Depends(require_admin)) -> SettingsNow:
    """What the operator controls, with the defaults filled in for anything unset."""
    audit(logger, "admin.settings_read", user=admin.id)
    return SettingsNow(settings=all_settings(db))


@router.put("/settings/{key}")
def write_setting(key: str, body: SettingPatch, db: Database = Depends(get_db),
                  admin: User = Depends(require_admin)) -> SettingsNow:
    """Set one, unless it would leave a plan's Jobs pages empty or Starter behind Free. An account on a plan
    that waits (`libs.membership.WAITS`) sees a job from that wait until it leaves everybody's list at the job
    shelf life, so the shelf must be the longer: the server kept 11-07's week of shelf while free accounts
    waited a week, and a new one saw "0 jobs" (2026-11-13). Starter has everything Free has, so it never waits
    the longer. The members' chat is a link people open: a web address, or nothing."""
    if key in ("job_max_age_hours", *WAITS.values()):
        stored = all_settings(db)
        hours = {name: int(body.value if name == key else stored[name])
                 for name in ("job_max_age_hours", *WAITS.values())}
        shelf = hours["job_max_age_hours"]
        for plan, wait in ((plan, hours[name]) for plan, name in WAITS.items()):
            if wait >= shelf:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=(
                    f"{plan.title()} accounts would see no jobs: they see each job {_span(wait)} after we "
                    f"find it, and jobs leave after {_span(shelf)}. Keep the job shelf life longer than that "
                    "wait."))
        if hours[WAITS[STARTER]] > hours[WAITS[FREE]]:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=(
                f"Starter would see jobs after Free does: {_span(hours[WAITS[STARTER]])} after we find them, "
                f"against {_span(hours[WAITS[FREE]])}. Keep Starter's wait no longer than Free's."))
    if key == "socials":
        # The site's places on social networks (`SOCIAL_NETWORKS`): a web address each, or empty for none.
        links = body.value if isinstance(body.value, dict) else None
        if links is None or set(links) - set(SOCIAL_NETWORKS) or any(
                not isinstance(link, str) or len(link) > 300 or (link.strip() and not link.strip().startswith(
                    "https://")) for link in links.values()):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=(
                "A social link must be a web address starting with https://, or empty."))
        # A network not named keeps its link: only "" hides one.
        now = social_links(db)
        body.value = {network: links.get(network, now[network]).strip() for network in SOCIAL_NETWORKS}
    if key == "members_channel_url" and body.value and not str(body.value).startswith("https://"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            detail="The members' chat link must be a web address starting with https://")
    if key == "operator":
        # Who runs the site, as every legal page names them (`libs.legal.documents`): a line of text each.
        if not isinstance(body.value, dict) or set(body.value) - set(OPERATOR_FIELDS) or any(
                not isinstance(text, str) or len(text) > 300 for text in body.value.values()):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=(
                f"The legal details are {', '.join(OPERATOR_FIELDS)}: a line of text each, 300 characters at "
                "most."))
        body.value = {field: body.value.get(field, "").strip() for field in OPERATOR_FIELDS}
    if key in ("document_models", "claude_effort"):
        body.value = _writers(key, body.value)
    try:
        # What the setting holds, or nothing is stored: text kept for a number was read back by the harvester
        # as it stood, which stops on it, every run, and Admin could no longer be sent its own settings.
        put(db, key, TypeAdapter(_kind(DEFAULTS[key])).validate_python(body.value), by=admin.email)
    except KeyError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            detail=f"That is not a value {key} takes. Nothing was changed.") from exc

    audit(logger, "admin.settings_write", user=admin.id, setting=key)
    return SettingsNow(settings=all_settings(db))


def _writers(key: str, value: object) -> object:
    """A model's name for each provider and each thing written (`libs.settings.WRITES`), or Claude's effort
    for each document, or a 400. Whether a provider knows a name is not known here: a wrong one fails
    everything written on it, which Admin's hint says."""
    if key == "claude_effort":
        if not isinstance(value, dict) or set(value) - set(DEFAULT_CLAUDE_EFFORT) or any(
                level not in CLAUDE_EFFORTS for level in value.values()):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=(
                f"Claude's effort is one of {', '.join(CLAUDE_EFFORTS)}, for a CV or a cover letter."))
        return value
    if not isinstance(value, dict) or set(value) - set(DEFAULT_DOCUMENT_MODELS) or any(
            not isinstance(each, dict) or set(each) - set(DEFAULT_DOCUMENT_MODELS[kind]) or any(
                not isinstance(name, str) or len(name) > 100 for name in each.values())
            for kind, each in value.items()):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=(
            f"Models are named for {', '.join(DEFAULT_DOCUMENT_MODELS)}, each for "
            f"{', '.join(DEFAULT_DOCUMENT_MODELS['cv'])}: a name of 100 characters at most."))
    return {kind: {provider: name.strip() for provider, name in each.items()} for kind, each in value.items()}


class AdminFlag(BaseModel):
    is_admin: bool


@router.put("/users/{user_id}/admin")
def set_admin(user_id: _uuid.UUID, body: AdminFlag, db: Database = Depends(get_db),
              admin: User = Depends(require_admin)) -> dict:
    """Grant or revoke operator access."""
    if user_id == admin.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            detail="You cannot change your own operator access.")

    target = get(db, User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no such user")

    db[User.COLLECTION].update_one({"_id": user_id}, {"$set": {"is_admin": body.is_admin}})
    audit(logger, "admin.access_changed", user=admin.id, subject=user_id, granted=body.is_admin)
    return {"status": "ok", "id": str(user_id), "is_admin": body.is_admin}


class FreeAccess(BaseModel):
    on: bool


@router.put("/users/{user_id}/free-access")
def set_free_access(user_id: _uuid.UUID, body: FreeAccess, db: Database = Depends(get_db),
                    admin: User = Depends(require_admin)) -> dict:
    """Give an account everything a membership gives without paying, or stop: over whatever Stripe says. A
    subscription they have stops charging while it is on and starts again when it is off (`hold_billing`)."""
    target = get(db, User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no such user")
    with _stripe_answers("pause or resume the billing of an account given free access"):
        hold_billing(db, target, free=body.on)
    # Asked twice, as a double click does, it keeps the day it was first given.
    db[User.COLLECTION].update_one({"_id": user_id, **({"free_access_at": None} if body.on else {})},
                                   {"$set": {"free_access_at": now() if body.on else None}})
    audit(logger, "admin.free_access", user=admin.id, subject=user_id, on=body.on)
    return {"status": "ok", "id": str(user_id), "free_access": body.on}


class DeleteConfirmation(BaseModel):
    # The typed address, which must match the account being deleted.
    email: str


@router.delete("/users/{user_id}")
def delete_user(user_id: _uuid.UUID, body: DeleteConfirmation, db: Database = Depends(get_db),
                admin: User = Depends(require_admin)) -> dict:
    """Delete an account and everything belonging to it, immediately and permanently."""
    if user_id == admin.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            detail="You cannot delete your own account from here.")

    target = get(db, User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no such user")

    if body.email.strip().lower() != target.email.lower():
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="That address does not match the account. Nothing was deleted.")

    email = target.email
    # Their membership first: an account deleted while Stripe still bills it is a charge nobody can stop.
    with _stripe_answers("end the membership of an account being deleted"):
        end_membership(target)
    # Credentials and the key that reads them included: both are this account's documents.
    delete_account(db, user_id)
    audit(logger, "admin.user_deleted", user=admin.id, subject=user_id)
    logger.warning("admin: %s deleted account %s (%s)", admin.id, user_id, email)
    return {"status": "deleted", "id": str(user_id)}


class SourceRow(BaseModel):
    name: str
    hours: int
    min_age_hours: int
    queries_per_cycle: int | None
    results_per_query: int | None
    pages_per_cycle: int | None


class AtsCeiling(BaseModel):
    companies_per_cycle: int
    companies_held: int


class SourceList(BaseModel):
    sources: list[SourceRow]
    ats: AtsCeiling


@router.get("/sources", response_model=SourceList)
def sources(db: Database = Depends(get_db), admin: User = Depends(require_admin)) -> dict:
    """Every source the harvester collects from, with the freshness window each one is using. No source is
    asked for a word (owner, 2026-11-04): each is read whole for its window."""
    # Every setting below, from one read of them (`settings.snapshot`).
    stored = snapshot(db)
    floors = source_min_ages(stored)
    return {
        "sources": [{"name": name,
                     "hours": freshness_hours(stored, name),
                     # Its twin, shown beside it: `hours` is how far back the source is asked,
                     # this is how long what it returned stays deliverable. They were set in two
                     # different places, and only this one had no control at all — so widening a
                     # source's harvest window did nothing an operator could see if the floor
                     # below was discarding the result.
                     "min_age_hours": floors.get(name, DEFAULT_SOURCE_MIN_AGE_HOURS),
                     # Calls a run, for the one source metered by the call (Adzuna); `None` elsewhere.
                     "queries_per_cycle": queries_per_cycle(stored, name),
                     # `None` where the source has no result cap to set at all.
                     "results_per_query": results_per_query(stored, name),
                     # `None` for a source that fetches one response rather than walking pages.
                     "pages_per_cycle": pages_per_cycle(stored, name)}
                    for name in HARVEST_SOURCES],
        # The ATS ceiling, with the number it is a ceiling on.
        "ats": {
            "companies_per_cycle": ats_companies_per_cycle(stored),
            "companies_held": db[AtsToken.COLLECTION].count_documents({}),
        },
    }


class CountrySeries(BaseModel):
    # The ISO code, or None for postings whose country cannot be told ("Remote", "Worldwide").
    country: str | None
    name: str
    total: int
    # One per bucket of `CountryChart.starts`.
    counts: list[int]


class SourceSeries(BaseModel):
    # The source's own name ("linkedin"), or None for counts kept before sources were.
    source: str | None
    name: str
    total: int
    # One per bucket of `CountryChart.starts`.
    counts: list[int]


class CountryChart(BaseModel):
    # What a point stands for, in minutes: picked, or by the range, a run up to half a day, an hour to two
    # weeks, a day beyond.
    bucket_minutes: int
    # The steps that can be picked over this range, in minutes (`libs.ops.countries.steps`).
    steps: list[int]
    # When each bucket starts: the range asked for, from the first count if that is later.
    starts: list[datetime]
    # When the first count began; `None` before anything has been counted.
    since: datetime | None
    # Most jobs first, from the sources picked.
    countries: list[CountrySeries]
    # Every source, picked or not, most jobs first.
    sources: list[SourceSeries]
    # LinkedIn jobs still waiting for their text and young enough to reach somebody (the describer's queue).
    waiting: int


@router.get("/countries", response_model=CountryChart)
def countries(db: Database = Depends(get_db), admin: User = Depends(require_admin), *,
              hours: int | None = None, minutes: int | None = None,
              without: list[str] = Query([], max_length=100)) -> dict:
    """New jobs by the country each is in, over the last `hours` or everything counted, a point `minutes`
    long where that is offered, from every source but those `without` (an empty one is the counts kept
    before sources were) (`libs.ops.countries`)."""
    hours = None if hours is None else max(1, min(hours, max(RANGES_HOURS)))
    audit(logger, "admin.countries", user=admin.id, hours=hours, minutes=minutes, without=without)
    waiting = CorpusRepository(db).count_awaiting_description(linkedin=True, windows=platform_windows(db))
    return {**by_country(db, hours=hours, minutes=minutes, without={each or None for each in without}),
            "waiting": waiting}


class LimitPatch(BaseModel):
    # `None` is unlimited and is a real, storable answer — not a missing field.
    value: int | None = None


class LimitSpec(BaseModel):
    """One ceiling as the account page offers it (`libs.limits.describe`)."""
    key: str
    label: str
    default: int | None
    unit: str
    detail: str
    allow_unlimited: bool
    # The values that can be picked, from `libs.limits`: no copy of them is kept in the page.
    choices: list[int]


class LimitCatalogue(BaseModel):
    limits: list[LimitSpec]


class LimitsNow(BaseModel):
    # `None` is unlimited and is a real value, not a missing one.
    limits: dict[str, int | None]


@router.get("/limits", response_model=LimitCatalogue)
def limit_catalogue(admin: User = Depends(require_admin)) -> dict:
    """What can be set, what it defaults to, and what each one means."""
    return {"limits": describe()}


@router.put("/users/{user_id}/limits/{key}")
def set_user_limit(user_id: _uuid.UUID, key: str, body: LimitPatch,
                   db: Database = Depends(get_db),
                   admin: User = Depends(require_admin)) -> LimitsNow:
    """Set one ceiling on one account, or clear it to unlimited."""
    target = get(db, User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no such user")

    try:
        set_limit(db, user_id, key, body.value)
    except KeyError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    audit(logger, "admin.limit_set", user=admin.id, subject=user_id, limit=key, value=body.value)
    return LimitsNow(limits=all_for(get(db, User, user_id)))

# What an operator can page through at once.
CORPUS_PAGE = 50


class CorpusRow(BaseModel):
    id: int
    title: str
    company: str | None
    location: str | None
    source: str | None
    is_remote: bool | None
    # Its whole text stored: what puts it on Jobs pages (`CorpusRepository.set_description`).
    described: bool
    url: str
    first_seen_at: datetime | None


class SourceCount(BaseModel):
    source: str
    count: int


class CorpusPage(BaseModel):
    total: int
    offset: int
    page_size: int
    sources: list[SourceCount]
    jobs: list[CorpusRow]


@router.get("/corpus")
def corpus(db: Database = Depends(get_db), admin: User = Depends(require_admin), *,
           q: str = "", source: str = "", days: int = 30,
           offset: int = 0) -> CorpusPage:
    """Search the shared corpus."""
    window = datetime.now(UTC) - timedelta(days=max(days, 1))
    where: dict = {"first_seen_at": {"$gte": window}}
    if q.strip():
        needle = {"$regex": re.escape(q.strip()), "$options": "i"}
        where["$or"] = [{"title": needle}, {"company": needle}]
    if source.strip():
        where["source"] = source.strip()

    total = db[CorpusJob.COLLECTION].count_documents(where)
    # Newest first by the number each was stored under, the order they were found in, which the database
    # keeps. By when each was found and then its number, no index gave the order: every posting of the
    # thirty days was sorted to show fifty, 115 ms of 42,377 (2026-11-20). Not their text, nor features.
    rows = find(db, CorpusJob, where, sort=[("_id", -1)],
                skip=max(offset, 0), limit=CORPUS_PAGE)
    by_source = [(row["_id"], row["count"]) for row in db[CorpusJob.COLLECTION].aggregate([
        {"$match": {"first_seen_at": {"$gte": window}}},
        {"$group": {"_id": "$source", "count": {"$sum": 1}}}, {"$sort": {"count": -1}}])]

    audit(logger, "admin.corpus", user=admin.id, q=q[:60], total=total)
    return CorpusPage(
        total=total, offset=max(offset, 0), page_size=CORPUS_PAGE,
        sources=[SourceCount(source=name or "unknown", count=count) for name, count in by_source],
        jobs=[CorpusRow(id=row.id, title=row.title, company=row.company, location=row.location,
                        source=row.source, is_remote=row.is_remote, described=row.described_at is not None,
                        url=row.url, first_seen_at=row.first_seen_at)
              for row in rows])


@router.delete("/queue/dead")
def discard_dead_letters(db: Database = Depends(get_db), admin: User = Depends(require_admin), *,
                         lane: str | None = None) -> dict:
    """Clear dead-lettered jobs an operator has read and dealt with."""
    where = {"state": "dead", **({"lane": lane} if lane else {})}
    rows = find(db, QueueJob, where)
    for row in rows:
        logger.warning("admin: discarding dead %s job %s for user %s — last error: %s",
                       row.lane, row.id, row.user_id, (row.last_error or "")[:200])
    db[QueueJob.COLLECTION].delete_many({"_id": {"$in": [row.id for row in rows]}})

    audit(logger, "admin.dead_discarded", user=admin.id, lane=lane or "all", count=len(rows))
    return {"status": "discarded", "count": len(rows), "lane": lane}


class PipelineStage(BaseModel):
    """One step as it stands right now (`libs.ops.pipeline.Stage`)."""
    key: str
    label: str
    what: str
    entered: int | None
    # `None`, not 0, where the step has no queue at all.
    waiting: int | None
    oldest_min: float | None
    # Left the step's queue too old for anybody's Jobs page in the window, never taken.
    missed: int | None
    slow_after_min: int | None
    too_long_after_min: int | None
    note: str | None
    verdict: Literal["ok", "warn", "down"]


class PipelineLane(BaseModel):
    lane: str
    ready: int
    running: int
    dead: int
    done: int


class LaneAccount(PipelineLane):
    """One lane's work for one account: whose, and why."""
    user_id: str
    email: str
    last_error: str | None


class PipelineReport(BaseModel):
    window_hours: int
    stages: list[PipelineStage]
    lanes: list[PipelineLane]
    lane_accounts: list[LaneAccount]


@router.get("/pipeline", response_model=PipelineReport)
def pipeline_shape(db: Database = Depends(get_db), admin: User = Depends(require_admin), *,
                   hours: int = 24) -> dict:
    """Where the jobs are right now, stage by stage."""
    return pipeline(db, hours=max(1, min(hours, 168)))


class SourceFound(BaseModel):
    """One source's window: found, with text, still waiting for text, and its newest."""
    source: str
    found: int
    with_text: int
    waiting: int
    newest: datetime | None


class SourcesFound(BaseModel):
    window_hours: int
    sources: list[SourceFound]


@router.get("/pipeline/sources", response_model=SourcesFound)
def pipeline_sources(db: Database = Depends(get_db), admin: User = Depends(require_admin), *,
                     hours: int = 24) -> dict:
    """Each source's last `hours`: found, with text, waiting for text, newest. Not in the live frame: it
    reads the day's jobs, and once a minute is enough to see a board go quiet."""
    window = max(1, min(hours, 168))
    audit(logger, "admin.pipeline_sources", user=admin.id, hours=window)
    return {"window_hours": window, "sources": found_by_source(db, hours=window)}


# How often the live view recomputes.
STREAM_INTERVAL_SECONDS = 1.0

# A stream is an authorisation held open.
STREAM_MAX_SECONDS = 300


@router.get("/pipeline/stream")
async def pipeline_stream(request: Request, db: Database = Depends(get_db),
                          admin: User = Depends(require_admin), *, hours: int = 24) -> Response:
    """The same numbers as `/pipeline`, pushed once a second."""
    window = max(1, min(hours, 168))
    audit(logger, "admin.pipeline_stream", user=admin.id, hours=window)

    async def frames():
        started = asyncio.get_event_loop().time()
        while True:
            # The client going away is the normal ending.
            if await request.is_disconnected():
                return
            if asyncio.get_event_loop().time() - started > STREAM_MAX_SECONDS:
                # Ends the response; the browser reopens and is authorised again.
                return
            try:
                # Counted on a worker thread: here on the event loop, everybody this process serves waited
                # for it, 78 ms of every second a Pipeline tab was open (2026-11-20).
                payload = json.dumps(await run_in_threadpool(pipeline, db, hours=window))
            except Exception as exc:  # noqa: BLE001 - one bad frame must not kill the stream
                logger.warning("pipeline stream: frame failed, retrying next tick: %s", exc)
                payload = json.dumps({"error": str(exc)})
            # A blank line terminates one server-sent event.
            yield f"data: {payload}\n\n"
            await asyncio.sleep(STREAM_INTERVAL_SECONDS)

    return StreamingResponse(
        frames(), media_type="text/event-stream",
        # Cloudflare and any proxy in between will happily buffer an event stream into uselessness.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


class StageRow(BaseModel):
    """One zone of the pipeline, as the table shows it collapsed (`libs.ops.latency`)."""
    key: str
    label: str
    zone: str
    what: str
    scope: Literal["corpus", "user"]
    caveat: str | None
    p50: float | None
    p90: float | None
    p99: float | None
    worst: float | None
    samples: int
    # `unjudged` is not `unknown`: one is a choice not to colour it, the other too few examples to say.
    verdict: Literal["ok", "warn", "down", "unknown", "unjudged"]
    judged: bool
    amber_after_min: int | None
    red_after_min: int | None


class LatencyReport(BaseModel):
    window_hours: int
    stages: list[StageRow]


class LaneTiming(BaseModel):
    """How long a lane waited and then ran, in seconds, from the queue's own timestamps."""
    lane: str
    samples: int
    wait_p50: float
    wait_p90: float
    run_p50: float
    run_p90: float
    run_max: float


class Backlog(BaseModel):
    waiting: int
    oldest_min: float | None


class SeriesPoint(BaseModel):
    at: datetime
    samples: int
    p50: float | None
    p90: float | None


class StageDetail(BaseModel):
    """What one expanded row shows."""
    key: str
    label: str
    zone: str
    what: str
    caveat: str | None
    window_hours: int
    lane_name: str | None
    lane: LaneTiming | None
    backlog: Backlog | None
    series: list[SeriesPoint]
    reasoning: str | None
    amber_after_min: int | None
    red_after_min: int | None


@router.get("/latency", response_model=LatencyReport)
def latency(db: Database = Depends(get_db), admin: User = Depends(require_admin), *,
            hours: int = 24) -> dict:
    """One row per zone the posting crosses, in pipeline order."""
    window = max(1, min(hours, 24 * 7))
    audit(logger, "admin.latency", user=admin.id, hours=window)
    return {"window_hours": window, "stages": stage_breakdown(db, hours=window)}


@router.get("/latency/{key}", response_model=StageDetail)
def latency_stage(key: str, db: Database = Depends(get_db),
                  admin: User = Depends(require_admin), *, hours: int = 24) -> dict:
    """One zone, expanded: waiting versus running, the backlog, and the hour-by-hour shape."""
    window = max(1, min(hours, 24 * 7))
    try:
        detail = stage_detail(db, key, hours=window)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no such stage") from None
    audit(logger, "admin.latency_stage", user=admin.id, stage=key, hours=window)
    return detail

