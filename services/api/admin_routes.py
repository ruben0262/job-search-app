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
from pymongo.errors import ExecutionTimeout

from libs import templates
from libs.contracts.config import WORKPLACE_NAMES, location_search_name, migrate_config
from libs.corpus.boards import board_name
from libs.corpus.freshness import platform_windows
from libs.corpus.geo import COUNTRIES
from libs.corpus.repository import DESCRIBE_MAX_FAILURES, CorpusRepository
from libs.db import delete_account, find, get, now
from libs.db.models import (
    BuiltDocument,
    CorpusJob,
    DeletedAccount,
    OpenAlert,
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
from libs.matching import green_words, norm, page
from libs.membership import (
    FREE,
    MEMBER,
    ONGOING,
    PLAN_KINDS,
    SHARES,
    STARTER,
    WAITS,
    is_admin,
    is_member,
    members,
    plan_of,
    standing,
    starters,
    tier,
)
from libs.obs import audit
from libs.ops import archive_copy, evaluate, platform_health
from libs.ops.countries import RANGES_HOURS, by_country
from libs.ops.health import overview
from libs.ops.latency import stage_breakdown, stage_detail
from libs.ops.pipeline import give_up, pipeline, read_next
from libs.ops.pipeline import sources as found_by_source
from libs.settings import (
    CLAUDE_EFFORTS,
    DEFAULT_CLAUDE_EFFORT,
    DEFAULT_DOCUMENT_MODELS,
    DEFAULT_GPT_EFFORT,
    DEFAULTS,
    GPT_EFFORTS,
    HARVEST_SOURCES,
    MODELS,
    all_settings,
    freshness_hours,
    list_most,
    put,
    queries_per_cycle,
    results_per_query,
    snapshot,
)
from libs.tenant import applications
from libs.tenant.repository import TenantRepository
from services.api.billing_routes import Plan, _stripe_answers, end_membership, hold_billing, priced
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
    # Since when it has held, as the health check first saw it (`libs.ops.announce`); none before it has.
    since: datetime | None = None


class BoardCount(BaseModel):
    # One ATS, and the company boards held on it: read every run, and given up on.
    ats: str
    live: int
    dead: int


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
    accounts_new_day: int
    paying: int
    trialing: int
    jobs_new_day: int
    last_found_at: datetime | None
    boards: list[BoardCount]


@router.get("/health", response_model=Health)
def health(db: Database = Depends(get_db), admin: User = Depends(require_admin)) -> dict:
    """Every number the Health tab shows, plus the conditions that currently need a person: an account one
    of them names is in its alert, and the accounts they were read from stay here."""
    state = platform_health(db)
    alerts = evaluate(state)
    audit(logger, "admin.health", user=admin.id, alerts=len(alerts))
    since = {row["_id"]: row["since"] for row in db[OpenAlert.COLLECTION].find({}, {"since": 1})}
    return {**state.as_dict(), **overview(db),
            "alerts": [{**vars(alert), "since": since.get(alert.key)} for alert in alerts]}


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


# The list's order: what needs looking at first.
LISTED = ("payment_failed", "trial", "paying", "paused", "free_access", "admin", "free", "choosing")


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
    # Every account once, by `libs.membership.PLAN_KINDS`.
    plans: dict[str, int]
    # Trials that end in the next seven days, and so are about to be charged unless cancelled.
    trials_ending: int
    # Running, and set to end at the period's end.
    cancelling: int
    # The accounts made in the last 30 days, and how many of them are members now.
    joined_30d: int
    joined_30d_members: int
    # What paying accounts bring a month, each at the price it pays (`User.subscription_price`, kept when its
    # plan's price changes), in the smallest unit of the membership's currency: None while one of them has a
    # price Stripe cannot be read for, or none read yet.
    monthly: int | None
    # The membership as Stripe has it, and its trial (`billing_routes.plan`).
    plan: Plan | None
    rows: list[SubscriptionRow]


@router.get("/subscriptions")
def subscriptions(db: Database = Depends(get_db), admin: User = Depends(require_admin)) -> Subscriptions:
    """Who is on which plan, what is about to change, and what the membership brings in: Admin's Subscriptions
    tab (owner, 2026-11-12)."""
    users = find(db, User, {}, projection=LIGHT)
    kinds = {user.id: plan_of(user) for user in users}
    soon, month_ago = now() + timedelta(days=7), now() - timedelta(days=30)
    member_ids = set(db[User.COLLECTION].distinct("_id", members()))
    starter_ids = set(db[User.COLLECTION].distinct("_id", starters()))
    tiers = {user.id: STARTER if user.id in starter_ids else MEMBER if user.id in member_ids else FREE
             for user in users}
    price = billing_plan(db)
    # Each paying account at its own price: the plan's of the day overstates or understates what comes in once
    # it has changed, as Starter's counted at the membership's did.
    paying = [priced(user.subscription_price) for user in users if kinds[user.id] == "paying"]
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


Standing = Literal["current", "ended", "unverified", "deleted"]


class AccountRow(BaseModel):
    id: str
    email: str
    # Which of Admin's lists it is on (`libs.membership.standing`), or deleted.
    standing: Standing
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
    # A deleted account's: when, by which admin (None: by them), and when what is kept of it is erased.
    deleted_at: datetime | None = None
    deleted_by: str | None = None
    erased_at: datetime | None = None


class AccountsPage(BaseModel):
    total: int
    offset: int
    page_size: int
    # How many accounts each list holds, the search applied.
    counts: dict[str, int]
    users: list[AccountRow]


JOINED = [("created_at", 1), ("_id", 1)]


@router.get("/users")
def users(db: Database = Depends(get_db), admin: User = Depends(require_admin), *,
          q: str = Query("", max_length=200), offset: int = Query(0, ge=0),
          show: Standing | Literal["all"] = "current") -> AccountsPage:
    """A page of one of the account lists, the first to join first, with no credential material of any kind;
    `q` finds the accounts whose address has it. `current` first: an address confirmed and a plan that has not
    ended (owner, 2026-12-02: "we don't show who has ended their sub or has not verified their email"). A
    deleted account is listed as it was until its record is erased (`DeletedAccount`). Every account was read
    whole on each open of Admin and all of them drawn: 1.9 s and 196 MB at ten thousand (2026-11-20)."""
    audit(logger, "admin.users", user=admin.id, show=show)
    lists = standing()
    # An address is stored in lower case.
    search = {"email": {"$regex": re.escape(q.strip().lower())}} if q.strip() else {}
    where = {name: {"$and": [search, rule]} for name, rule in lists.items()}
    counts = {name: db[User.COLLECTION].count_documents(rule) for name, rule in where.items()}
    counts["deleted"] = db[DeletedAccount.COLLECTION].count_documents(search)
    counts["all"] = sum(counts.values())
    if show == "deleted":
        rows = list(db[DeletedAccount.COLLECTION].find(search, sort=JOINED, skip=offset, limit=USERS_PAGE))
    elif show == "all":
        rows = list(db[User.COLLECTION].aggregate([
            {"$match": search}, {"$project": LIGHT},
            {"$unionWith": {"coll": DeletedAccount.COLLECTION, "pipeline": [{"$match": search}]}},
            {"$sort": dict(JOINED)}, {"$skip": offset}, {"$limit": USERS_PAGE}]))
    else:
        rows = list(db[User.COLLECTION].find(where[show], LIGHT, sort=JOINED, skip=offset, limit=USERS_PAGE))
    # Each listed account's list, asked by the lists' own rules rather than worked out again here.
    ids = [row["_id"] for row in rows if "deleted_at" not in row]
    on = {each: name for name, rule in lists.items()
          for each in db[User.COLLECTION].distinct("_id", {"$and": [{"_id": {"$in": ids}}, rule]})}
    return AccountsPage(total=counts[show], offset=offset, page_size=USERS_PAGE, counts=counts,
                        users=[_gone(DeletedAccount.from_doc(row)) if "deleted_at" in row
                               else _row(User.from_doc(row), on.get(row["_id"], "current")) for row in rows])


def _row(user: User, listed: Standing) -> AccountRow:
    return AccountRow(id=str(user.id), email=user.email, standing=listed, status=user.status,
                      telegram=user.telegram_status, is_admin=is_admin(user),
                      membership=user.subscription_status, free_access=user.free_access_at is not None,
                      onboarded=user.onboarding_completed_at is not None, last_active_at=user.last_active_at)


def _gone(record: DeletedAccount) -> AccountRow:
    return AccountRow(id=str(record.id), email=record.email, standing="deleted", status="deleted",
                      telegram="unconfigured", is_admin=record.plan == "admin",
                      membership=record.subscription_status, free_access=record.plan == "free_access",
                      onboarded=False, last_active_at=record.last_active_at, deleted_at=record.deleted_at,
                      deleted_by=record.deleted_by, erased_at=record.expires_at)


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
    affiliate_at: datetime | None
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
            free_access_at=user.free_access_at, affiliate_at=user.affiliate_at,
            stripe_customer_id=user.stripe_customer_id,
            subscription_id=user.subscription_id, subscription_status=user.subscription_status,
            plan_chosen_at=user.plan_chosen_at, trial_ends_at=user.trial_ends_at,
            period_ends_at=user.period_ends_at, cancels_at=user.cancels_at, last_paid_at=user.last_paid_at,
            last_paid_amount=user.last_paid_amount, currency=user.currency,
            billing_synced_at=user.billing_synced_at),
        usage=_usage(db, user),
        limits=all_for(user))


def _usage(db: Database, user: User) -> AdminUsage:
    # Their list at "Any time", read as the Jobs page reads it (`list_most`) and counted where it counts its
    # own: by the database (`libs.matching.page`), the one job it must hand back unread. Every match was
    # brought here to be counted, 5,884 postings and 675 ms for one account (2026-11-20).
    jobs = page(db, user, since=None, scan=list_most(db), wanted={}, order="best", offset=0, limit=1,
                found_after=user.last_active_at)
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
    # The daily email, which everybody on the list gets (`libs.mail.daily`).
    alerts = [name for name, on in (("email", user.unsubscribed_at is None),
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
    # What `claude_effort`, `gpt_effort` and each provider's model may be set to, so Admin offers the server's
    # lists rather than a copy of them.
    efforts: list[str] = list(CLAUDE_EFFORTS)
    gpt_efforts: list[str] = list(GPT_EFFORTS)
    models: dict[str, list[str]] = {provider: list(names) for provider, names in MODELS.items()}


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
    the longer, and never sees fewer new jobs at once (`libs.membership.SHARES`). The members' chat is a link
    people open: a web address, or nothing."""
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
    if key in SHARES.values():
        stored = all_settings(db)
        one_in = {name: int(body.value if name == key else stored[name]) for name in SHARES.values()}
        free, starter = one_in[SHARES[FREE]], one_in[SHARES[STARTER]]
        if min(free, starter) < 0:
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                detail="One in how many: 1 is every new job, 0 is none of them at once.")
        if free and (not starter or starter > free):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=(
                f"Starter would see fewer new jobs at once than Free: one in {starter or 'none'}, against "
                f"one in {free}. Keep Starter's share no smaller than Free's."))
    if key == "stripe_prices":
        # A price kept here and not made at Stripe sells nothing, and Stripe's portal would not switch to it.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=(
            "A plan's price is changed with Change price, under Subscriptions: it is made at Stripe there."))
    if key == "members_channel_url" and body.value and not str(body.value).startswith("https://"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            detail="The members' chat link must be a web address starting with https://")
    if key in ("document_models", "claude_effort", "gpt_effort", *STORAGE_SETTINGS):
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


# The numbers among them, and what each may be: days apart for the archive's copy (0 never), days a deleted
# account is listed, and jobs moved by one archive pass.
STORAGE_NUMBERS = {"archive_copy_every_days": (0, 3650), "deleted_account_keep_days": (1, 3650),
                   "archive_batch": (100, 50_000)}
STORAGE_SETTINGS = ("archive_copy", *STORAGE_NUMBERS)


def _storage_setting(key: str, value: object) -> object:
    """The archive's machine, each part a plain name or path, since it goes into `ssh` and `rsync` as it is;
    or a number in its bounds (`STORAGE_NUMBERS`). A 400 otherwise."""
    if key == "archive_copy":
        if (why := archive_copy.problem(value)) is not None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=why)
        return {"host": str(value.get("host") or "").strip(), "user": str(value.get("user") or "").strip(),
                "port": value.get("port", 22), "folder": str(value.get("folder") or "").strip()}
    least, most = STORAGE_NUMBERS[key]
    if not isinstance(value, int) or not least <= value <= most:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"A number from {least:,} to {most:,}.")
    return value


def _writers(key: str, value: object) -> object:
    """A model's name for each provider and each thing written (`libs.settings.WRITES`), or Claude's effort
    for each document, or a 400. Whether a provider knows a name is not known here: a wrong one fails
    everything written on it, which Admin's hint says."""
    if key in STORAGE_SETTINGS:
        return _storage_setting(key, value)
    if key == "claude_effort":
        if not isinstance(value, dict) or set(value) - set(DEFAULT_CLAUDE_EFFORT) or any(
                level not in CLAUDE_EFFORTS for level in value.values()):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=(
                f"Claude's effort is one of {', '.join(CLAUDE_EFFORTS)}, for a CV or a cover letter."))
        return value
    if key == "gpt_effort":
        if not isinstance(value, dict) or set(value) - set(DEFAULT_GPT_EFFORT) or any(
                level not in GPT_EFFORTS for level in value.values()):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=(
                f"ChatGPT's effort is its own or one of {', '.join(GPT_EFFORTS[1:])}, for a CV or a letter."))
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


class AffiliateFlag(BaseModel):
    on: bool


@router.put("/users/{user_id}/affiliate")
def set_affiliate(user_id: _uuid.UUID, body: AffiliateFlag, db: Database = Depends(get_db),
                  admin: User = Depends(require_admin)) -> dict:
    """Make an account an affiliate, or stop (owner, 2026-12-17): it has the Affiliate page, and codes can be
    made for it (`codes_routes`). Stopping takes the page away and ends no code."""
    if get(db, User, user_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="no such user")
    db[User.COLLECTION].update_one({"_id": user_id, **({"affiliate_at": None} if body.on else {})},
                                   {"$set": {"affiliate_at": now() if body.on else None}})
    audit(logger, "admin.affiliate", user=admin.id, subject=user_id, on=body.on)
    return {"status": "ok", "id": str(user_id), "affiliate": body.on}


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
    delete_account(db, user_id, by=admin.email)
    audit(logger, "admin.user_deleted", user=admin.id, subject=user_id)
    logger.warning("admin: %s deleted account %s (%s)", admin.id, user_id, email)
    return {"status": "deleted", "id": str(user_id)}


class SourceRow(BaseModel):
    name: str
    hours: int
    queries_per_cycle: int | None
    results_per_query: int | None


class SourceList(BaseModel):
    sources: list[SourceRow]


@router.get("/sources", response_model=SourceList)
def sources(db: Database = Depends(get_db), admin: User = Depends(require_admin)) -> dict:
    """Every source the harvester collects from, with the freshness window each one is using. No source is
    asked for a word (owner, 2026-11-04): each is read whole for its window."""
    # Every setting below, from one read of them (`settings.snapshot`).
    stored = snapshot(db)
    return {
        "sources": [{"name": name,
                     "hours": freshness_hours(stored, name),
                     # Calls a run, for the one source metered by the call (Adzuna); `None` elsewhere.
                     "queries_per_cycle": queries_per_cycle(stored, name),
                     # `None` where the source has no result cap to set at all.
                     "results_per_query": results_per_query(stored, name)}
                    for name in HARVEST_SOURCES],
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
    country: str | None
    source: str | None
    is_remote: bool | None
    workplace: str | None
    # Its text: read (what puts it on Jobs pages, `CorpusRepository.set_description`), still waiting for it,
    # given up on after its page failed every read, or the posting closed.
    text: Literal["read", "waiting", "given_up", "closed"]
    url: str
    posted_at: datetime | None
    first_seen_at: datetime | None


class SourceCount(BaseModel):
    source: str
    count: int


class PlaceName(BaseModel):
    slug: str
    name: str


class CorpusPage(BaseModel):
    # At least this many when `capped`; none counted when `slow`.
    total: int
    capped: bool
    # The search read for `SEARCH_MS` and stopped: nothing listed, narrow it.
    slow: bool
    offset: int
    page_size: int
    sources: list[SourceCount]
    places: list[PlaceName]
    jobs: list[CorpusRow]


# How far the corpus tab counts before it says "at least": a search matching most of two million jobs was
# counted whole, 7.7 s for "engineer" on production, and to ten thousand takes 0.2 s (2026-12-02).
COUNT_CAP = 10_000
# And for how long: a filter with thousands of jobs, few of them among the newest (Germany and remote), took
# 3.7 s to count to them and 0.06 s to list its newest fifty (production, 2026-12-02). Past it, "at least"
# what the page reached.
COUNT_MS = 1000
# How long a search may read for its page before it stops and says so: a word no job has is looked for in
# every job of its window, 7.3 s on production (2026-12-02). Narrowed by a source or a shorter time, it is
# quick.
SEARCH_MS = 3000
# Any time, as a window the counts by source can read from the index: with none, they read every job, 1.87 s
# against 0.87 (production, 2026-12-02).
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
TEXT_STATES = {
    "read": {"described_at": {"$ne": None}},
    "waiting": {"$and": [{"closed_at": None}, {"described_at": None},
                         {"describe_failures": {"$lt": DESCRIBE_MAX_FAILURES}}]},
    "given_up": {"$and": [{"closed_at": None}, {"described_at": None},
                          {"describe_failures": {"$gte": DESCRIBE_MAX_FAILURES}}]},
    "closed": {"closed_at": {"$ne": None}},
}


def _text(job: CorpusJob) -> str:
    return ("closed" if job.closed_at else "read" if job.described_at
            else "given_up" if job.describe_failures >= DESCRIBE_MAX_FAILURES else "waiting")


@router.get("/corpus")
def corpus(db: Database = Depends(get_db), admin: User = Depends(require_admin), *,
           q: str = Query("", max_length=500), source: str = "", place: str = "",
           workplace: Literal["", "remote", "hybrid", "onsite"] = "",
           text: Literal["", "read", "waiting", "given_up", "closed"] = "",
           days: int = Query(30, ge=0), offset: int = Query(0, ge=0)) -> CorpusPage:
    """Find any job in the shared corpus (owner, 2026-12-02: "more of a filter ... to find any job we might
    be looking for easier"): words in its title, company or place, its number or its link; its source,
    country, way of working and text; found in the last `days`, 0 for any time. Newest first."""
    window = {"first_seen_at": {"$gte": now() - timedelta(days=days) if days else EPOCH}}
    words = q.strip()
    needle = {"$regex": re.escape(words), "$options": "i"}
    found = ({"_id": int(words)} if words.isdigit()
             else {"$or": [{"url": words}, {"canonical_url": words}, {"application_url": words}]}
             if words.startswith(("http://", "https://"))
             else {"$or": [{"title": needle}, {"company": needle}, {"location": needle}]} if words else {})
    where_from = ({"country": {"$in": sorted(COUNTRIES[place].countries)}} if place in COUNTRIES
                  else {"country": None} if place == "none" else {})
    how = ({"$or": [{"workplace": "remote"}, {"is_remote": True}]} if workplace == "remote"
           else {"workplace": workplace} if workplace else {})
    match = {"$and": [rule for rule in (window, found, {"source": source} if source else {}, where_from, how,
                                        TEXT_STATES.get(text, {})) if rule]}
    jobs = db[CorpusJob.COLLECTION]
    slow = capped = False
    try:
        # Newest first by the number each was stored under, the order they were found in, which the database
        # keeps. By when each was found and then its number, no index gave the order: every posting of the
        # thirty days was sorted to show fifty, 115 ms of 42,377 (2026-11-20). Not their text, nor features.
        rows = find(db, CorpusJob, match, sort=[("_id", -1)], skip=offset, limit=CORPUS_PAGE,
                    max_time_ms=SEARCH_MS)
    except ExecutionTimeout:
        logger.warning("admin: a corpus search read for %d ms and stopped (%s)", SEARCH_MS, q[:60])
        rows, total, slow = [], 0, True
    else:
        try:
            total = jobs.count_documents(match, limit=COUNT_CAP, maxTimeMS=COUNT_MS)
            capped = total >= COUNT_CAP
        except ExecutionTimeout:
            total, capped = offset + len(rows), True
    by_source = jobs.aggregate([{"$match": window}, {"$group": {"_id": "$source", "count": {"$sum": 1}}},
                                {"$sort": {"count": -1}}])
    audit(logger, "admin.corpus", user=admin.id, q=q[:60], total=total)
    return CorpusPage(
        total=total, capped=capped, slow=slow, offset=offset, page_size=CORPUS_PAGE,
        sources=[SourceCount(source=row["_id"] or "unknown", count=row["count"]) for row in by_source],
        places=[PlaceName(slug=slug, name=each.label) for slug, each in COUNTRIES.items()],
        jobs=[CorpusRow(id=row.id, title=row.title, company=row.company, location=row.location,
                        country=row.country, source=row.source, is_remote=row.is_remote,
                        workplace=row.workplace, text=_text(row), url=row.url, posted_at=row.posted_at,
                        first_seen_at=row.first_seen_at)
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
    # Waiting past the step's too-long limit, not yet asked to be read next (`libs.ops.pipeline.stuck`).
    stuck: int | None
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


class LastRead(BaseModel):
    """What a board's last read did: jobs listed, how many were new, how many in no country picked."""
    listed: int
    new: int
    elsewhere: int


class SourceFound(BaseModel):
    """One source's window: found, with text, still waiting for text, its newest, why its last read
    stopped, if it did, and what that read did."""
    source: str
    found: int
    with_text: int
    waiting: int
    newest: datetime | None
    stopped: str | None = None
    last_read: LastRead | None = None


class SourcesFound(BaseModel):
    window_hours: int
    sources: list[SourceFound]


class Moved(BaseModel):
    moved: int


@router.post("/pipeline/text/{action}")
def unstick_texts(action: Literal["read-next", "give-up"], db: Database = Depends(get_db),
                  admin: User = Depends(require_admin)) -> Moved:
    """The jobs stuck at Text read (`libs.ops.pipeline.stuck`): read before the newest by the next text
    passes, or taken out of the queue for good (owner, 2026-12-02: "flush jobs stuck in text read")."""
    moved = (read_next if action == "read-next" else give_up)(db)
    audit(logger, "admin.texts_unstuck", user=admin.id, action=action, moved=moved)
    return Moved(moved=moved)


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

