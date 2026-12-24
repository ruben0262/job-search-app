"""Who has which plan, and what each plan lets an account do. One answer, asked wherever the site gives
something, so no page can give it to somebody another holds back from.

Three plans, fixed here (owner, 2026-11-16: "make sure this remains from now on"), each with everything the
one before it has (`PLANS`): Free, the whole of the site with one in five new jobs as they are found and every
job a week later; Starter, one in two and every job sooner, notifications, and a cover letter for each job;
and Member, every job the moment it is found, match scores, CVs, a job added by its link and the team's own
chat. What an account may do is asked by area (`has`, `having`), never by plan, so a page asks "does this
account have alerts", not "which plan is it on". How many new jobs reach a plan that waits as they are found
(`SHARES`), and how long the rest take (`WAITS`), are the operator's; which jobs those are, and when each
reaches a plan's list, is one rule, asked wherever a job is listed, counted, opened or sent (`Arrival`).

The site is everybody's (owner, 2026-11-12): a free account signs up, sets up its search and uses every page.
A paid plan is a Stripe subscription, billed automatically and managed at Stripe: the membership's after its
free days, Starter's from its first day (`TRIALS`). Which plan it is for is its price there, copied onto the
account (`subscription_plan`). Stripe is the record of it; an account holds Stripe's answer as last read
(`services.api.billing_routes.sync`). Stripe moves a subscription between its states itself — trialing to
active when the first payment goes through, past_due when one fails, canceled when a cancelled period runs
out — so nothing here compares one of its dates with this server's clock. Stripe's test clocks run ahead of
it, and leadops' rule that did kept a cancelled account open.
"""
from __future__ import annotations

import os
import uuid as _uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from pymongo.database import Database

from libs import settings
from libs.db import next_ids, now
from libs.db.models import User

# What pays for a plan: a free trial, or a subscription whose last payment went through. A failed payment
# ends what it gives at once (owner, 2026-11-11), and paying gives it back.
PAID = ("trialing", "active")
# A subscription still running, paid up or not. A second must not start beside it, so instead of the
# payment form they get Stripe's portal, to pay what is owed or change it.
ONGOING = (*PAID, "past_due", "unpaid", "paused")

FREE, STARTER, MEMBER = "free", "starter", "member"

# What the paid plans give, each asked for by name where the site gives it (`has`, `having`), in the order the
# pricing cards say them. Their words on the cards are the site's, in each language (`web/src/i18n`, `offer`);
# which card ticks which is `PLANS`, so no wording can promise what a plan does not give.
AREAS: tuple[str, ...] = (
    # A job reaches a member's list once its text is read, minutes after it is found (`libs.matching`).
    "early_jobs",
    # Sent as a job joins their list (`libs.notify.owed` reads `libs.matching`), so a plan that waits for a
    # job is alerted when its wait is over.
    "alerts",
    # Shown on the job cards to whoever has it, and a filter on the Jobs page (`libs.fit`).
    "match_scores",
    "cvs",
    "covers",
    # A line of its own on the cards (owner, 2026-11-16: "worth saying because its high value"), though
    # nothing asks for it by name: every document is checked as it is made
    # (`services.docgen.pdf.inspect_pdf`), so it comes with `cvs` and `covers` and with nothing else, which
    # `tests/test_pricing.py` holds the plans to. Not checked the same way: a CV's text, its headings in order
    # and its email read back as an ATS reads them; a letter's text alone, that it reads back whole and in
    # lines. Delivered either way, with the answer kept (`BuiltDocument.ats_ok`): "checked", never "passes".
    "ats_checks",
    # Add a job (`services.api.link_routes`): theirs to track, with a CV and a letter for it like any other.
    "add_job",
    # A chat the owner runs (`members_channel_url`), linked on the Help page: promised only while it is set.
    "team_access",
)

# What each plan has of them, fixed in code (owner, 2026-11-16), each with all the one before it has. The
# match score and its filter are the membership's, and Starter has a cover letter for each job in their place
# (owner, 2026-12-23: "move the match score benefits to the member role ... add a new benefit that is strong
# in starter plan ... then it would be a no brainer to get the member sub"). Its letters are checked as every
# document is, but the ATS check is the membership's to promise (owner, 2026-12-23: "there is ATS check in
# there which is fine for now, but i won't say it").
PLANS: dict[str, tuple[str, ...]] = {
    FREE: (),
    STARTER: ("alerts", "covers"),
    MEMBER: tuple(AREAS),
}

# The setting that says how many free days a new subscription to each plan starts with, the operator's in
# Admin: the membership's (owner, 2026-11-11: "a 7 day free trial"). Starter has none (owner, 2026-11-17: "we
# do not offer a 7 day free trial on the starter plan"), so it is billed from its first day.
TRIALS = {MEMBER: "trial_days"}

# The setting that says how long after it is found a job reaches the list of each plan without `early_jobs`:
# a week for Free (owner, 2026-11-12), three days for Starter (2026-11-16), each the operator's in Admin.
WAITS = {FREE: "free_delay_hours", STARTER: "starter_delay_hours"}

# The setting that says how many of the new jobs reach a plan without `early_jobs` as they are found, one in
# so many, before its wait brings it the rest (owner, 2026-12-23: "the 1 in 5 and 1 in 2 models are great"):
# one in five for Free, one in two for Starter, each the operator's in Admin.
SHARES = {FREE: "free_one_in", STARTER: "starter_one_in"}


def admin_emails() -> set[str]:
    """`ADMIN_EMAILS`, read per call rather than at import: a restart is a slow way to fix an env var."""
    raw = os.environ.get("ADMIN_EMAILS", "")
    return {entry.strip().lower() for entry in raw.split(",") if entry.strip()}


def is_admin(user: User) -> bool:
    """An operator, by the env var or by the row."""
    return bool(user.is_admin) or user.email.lower() in admin_emails()


def members() -> dict:
    """The accounts on a paid plan, or given one, as a filter on `users`: paying or in their trial, let in by
    an admin (`free_access_at`, whatever Stripe says), or an admin."""
    return {"$or": [{"subscription_status": {"$in": list(PAID)}}, {"free_access_at": {"$ne": None}},
                    {"is_admin": True}, {"email": {"$in": sorted(admin_emails())}}]}


def is_member(db: Database, user_id: _uuid.UUID) -> bool:
    """Whether this account is on a paid plan, or given one: asked exactly as `members` asks it. What that
    plan lets it do is `has`."""
    return db[User.COLLECTION].count_documents({"_id": user_id, **members()}, limit=1) > 0


def starters() -> dict:
    """The accounts on the Starter plan, as a filter on `users`: paying for it, and neither let in by an
    admin nor one, who have everything whatever they pay for."""
    return {"subscription_status": {"$in": list(PAID)}, "subscription_plan": STARTER,
            "free_access_at": None, "is_admin": {"$ne": True}, "email": {"$nin": sorted(admin_emails())}}


def having(area: str) -> dict:
    """The accounts that have this area, as a filter on `users`: every account on a plan that has it. Free has
    none, so an area of Starter's is every paid account's, and one of Member's alone every paid one's but
    Starter's."""
    if area not in AREAS:
        raise KeyError(f"unknown area {area!r}; known: {sorted(AREAS)}")
    return members() if area in PLANS[STARTER] else {"$and": [members(), {"$nor": [starters()]}]}


def has(db: Database, user_id: _uuid.UUID, area: str) -> bool:
    """Whether this account has this area, asked exactly as `having` asks it."""
    return db[User.COLLECTION].count_documents({"$and": [{"_id": user_id}, having(area)]}, limit=1) > 0


def tier(db: Database, user_id: _uuid.UUID) -> str:
    """The plan this account is on: "free", "starter" or "member"."""
    if not is_member(db, user_id):
        return FREE
    on_starter = db[User.COLLECTION].count_documents({"_id": user_id, **starters()}, limit=1) > 0
    return STARTER if on_starter else MEMBER


def areas_of(db: Database, user_id: _uuid.UUID) -> list[str]:
    """Every area this account has, for a page that shows or hides by it."""
    return list(PLANS[tier(db, user_id)])


# A subscription that ran and is over, or never got its first payment: the account is on the free plan,
# and Admin's Accounts leaves it out of its first list (owner, 2026-12-02: "we don't show who has ended
# their sub").
ENDED = ("canceled", "incomplete_expired")

# Where an account's plan stands, one word each, in the order Admin's Subscriptions tab draws them: every
# account counted once (`plan_of`).
PLAN_KINDS = ("paying", "trial", "payment_failed", "paused", "free_access", "admin", "choosing", "free")
# Stripe's word for a subscription that runs, as the tab groups it. Ended or never begun is the free plan.
BY_STATUS = {"active": "paying", "trialing": "trial", "past_due": "payment_failed",
             "unpaid": "payment_failed", "paused": "paused"}


def plan_of(user: User) -> str:
    """One account's place among `PLAN_KINDS`: an admin or free access first, whatever Stripe says, then
    Stripe's word for their subscription, then the plan page not yet passed, then the free plan. Kept with a
    deleted account as it was when it went (`libs.db.delete_account`)."""
    if is_admin(user):
        return "admin"
    if user.free_access_at is not None:
        return "free_access"
    if user.subscription_status in BY_STATUS:
        return BY_STATUS[user.subscription_status]
    return "choosing" if choosing(user, False) else "free"


def standing() -> dict[str, dict]:
    """Admin's Accounts lists, as filters on `users` (owner, 2026-12-02): `current` is an address confirmed
    and a plan that has not ended, or an admin or free access over one that has; `ended` is a membership over
    and nothing over it; `unverified` an address never confirmed."""
    held = {"$or": [{"free_access_at": {"$ne": None}}, {"is_admin": True},
                    {"email": {"$in": sorted(admin_emails())}}]}
    ended = {"subscription_status": {"$in": list(ENDED)}}
    verified = {"email_verified_at": {"$ne": None}}
    return {"current": {"$and": [verified, {"$or": [{"$nor": [ended]}, held]}]},
            "ended": {"$and": [verified, ended, {"$nor": [held]}]},
            "unverified": {"email_verified_at": None}}


def choosing(user: User, member: bool) -> bool:
    """Whether this account is still to pick its plan, Free or a paid one, on the page between the email link
    and setting up (owner, 2026-11-12): not on a paid plan (an admin, free access or a subscription paying),
    never picked Free, never had a subscription (a lapsed one is free without being asked again), and not set
    up yet (an account from before the choice is not sent back to it)."""
    return (not member and user.plan_chosen_at is None and user.subscription_status is None
            and user.onboarding_completed_at is None)


def wait_hours(db: Database | settings.Snapshot, plan: str) -> int:
    """How long after it is found a job reaches the list of an account on this plan, in hours: none with
    `early_jobs`, else the plan's own setting (`WAITS`)."""
    return 0 if "early_jobs" in PLANS[plan] else int(settings.get(db, WAITS[plan]))


def one_in(db: Database | settings.Snapshot, plan: str) -> int:
    """How many new jobs it takes for one to reach the list of an account on this plan as it is found: 1,
    every one, with `early_jobs`, else the plan's own setting (`SHARES`), 0 for none."""
    return 1 if "early_jobs" in PLANS[plan] else int(settings.get(db, SHARES[plan]))


def trial_days(db: Database | settings.Snapshot, plan: str) -> int:
    """How many free days a new subscription to this plan starts with (`TRIALS`): none for a plan without a
    trial."""
    return int(settings.get(db, TRIALS[plan])) if plan in TRIALS else 0


def trial_for(db: Database | settings.Snapshot, user: User, plan: str = MEMBER) -> int:
    """The free days their payment form for this plan starts with, which the menu's way up offers too (owner,
    2026-12-22: "wrapped in 7 day free trial"): the plan's own (`TRIALS`, none for Starter), if they never had
    a subscription."""
    return trial_days(db, plan) if user.subscription_id is None else 0


@dataclass(frozen=True)
class Arrival:
    """When a new job reaches the list of an account on a plan (owner, 2026-12-23: "the 1 in 5 and 1 in 2
    models are great"): at once where the number the job was given at random as it was stored
    (`CorpusJob.lot`, from 0 up to 1) is under `share`, and `wait` hours after its text is read where it is
    not, or where it has no number yet. Never by how well a job fits anybody: one number a job, the same for
    every account and on every read, so a second free account sees the same jobs at once as the first, and a
    dearer plan's share holds all of a cheaper one's.

    The one definition of it (CLAUDE.md §1), as conditions on a posting for the database, and for a posting in
    hand: the Jobs list and its counts (`libs.matching`), a job opened, marked or written for by its number
    (`libs.tenant.filters.theirs_now`), the map's list, the daily email and the notifications (`libs.alerts`).
    Made by `arrival`, which leaves `wait` 0 where nothing waits and `share` 0 where every job does."""

    share: float
    wait: int

    @property
    def waits(self) -> tuple[int, ...]:
        """How long a job can take to reach the list, in hours: no time, the wait, or either."""
        return (0,) if not self.wait else (0, self.wait) if self.share else (self.wait,)

    def wait_for(self, lot: float | None) -> int:
        """How long a job with this number waits, in hours: none inside the share."""
        return 0 if lot is not None and lot < self.share else self.wait

    def _inside(self) -> dict:
        """A condition: the job is in the share. Never met by a job with no number."""
        return {"lot": {"$lt": self.share}}

    def reached(self) -> list[dict]:
        """The conditions a posting meets once it has reached the list: in the share, or its text read the
        wait ago."""
        if not self.wait:
            return []
        waited = {"described_at": {"$lte": now() - timedelta(hours=self.wait)}}
        return [{"$or": [self._inside(), waited]}] if self.share else [waited]

    def by_found(self) -> tuple[list[dict] | None, list[dict]]:
        """The list's jobs by when they were found, for a read of an index in that order (`libs.matching`):
        the conditions met by those found inside the wait, which are on the list only in the share (None
        where none of them is), and by those found before it. A job is found before its text is read, so
        every job `reached` keeps is one or the other."""
        if not self.wait:
            return None, []
        before = now() - timedelta(hours=self.wait)
        early = [{"first_seen_at": {"$gt": before}}, self._inside()] if self.share else None
        return early, [{"first_seen_at": {"$lte": before}}]

    def waiting(self) -> list[dict] | None:
        """The conditions a posting meets while its text is read and the list does not have it yet: what a
        member sees now and this plan does not. None where nothing waits."""
        if not self.wait:
            return None
        late = [{"described_at": {"$gt": now() - timedelta(hours=self.wait)}}]
        return [*late, {"$nor": [self._inside()]}] if self.share else late

    def since(self, moment: datetime) -> list[dict]:
        """The conditions a posting meets if it reached the list at `moment` or after: its text read since
        then, or that long before it for one that waited."""
        if not self.wait:
            return [{"described_at": {"$gte": moment}}]
        waited = [{"described_at": {"$gte": moment - timedelta(hours=self.wait)}}]
        if not self.share:
            return waited
        return [*waited, {"$or": [{"described_at": {"$gte": moment}}, {"$nor": [self._inside()]}]}]

    def when(self) -> dict | str:
        """An expression: when a posting reached the list. A missing number is no number under the share: an
        expression would read it as the smallest there is."""
        if not self.wait:
            return "$described_at"
        later = {"$dateAdd": {"startDate": "$described_at", "unit": "hour", "amount": self.wait}}
        if not self.share:
            return later
        return {"$cond": [{"$lt": [{"$ifNull": ["$lot", 1]}, self.share]}, "$described_at", later]}


def arrival(db: Database | settings.Snapshot, plan: str) -> Arrival:
    """How new jobs reach the list of an account on this plan (`Arrival`): each at once with `early_jobs`,
    with no wait, or with a share of every one; else one in so many at once (`one_in`) and the rest after
    the plan's wait (`wait_hours`)."""
    wait, among = wait_hours(db, plan), one_in(db, plan)
    return Arrival(share=1 / among if among else 0.0, wait=wait) if wait and among != 1 else Arrival(1.0, 0)


def arrival_of(db: Database, user_id: _uuid.UUID) -> Arrival:
    """How new jobs reach this account's list (`arrival`), by the plan it is on."""
    return arrival(db, tier(db, user_id))


# Where the plans' prices were kept before Admin had them (`prices_from_environment`).
PRICES_FROM_ENV = {MEMBER: "STRIPE_PRICE_ID", STARTER: "STRIPE_STARTER_PRICE_ID"}

# How long a payment from somebody who joined with an affiliate's code must stand, neither refunded nor
# disputed, before it earns the affiliate's commission (owner, 2026-12-17: "30 days later, if kept"): past the
# 14 days anybody may withdraw in (Terms 9.2). The Affiliate Terms say it from here
# (`libs.legal.documents.facts`), and Admin's statement counts by it (`services.api.codes_routes`).
COMMISSION_HOLD_DAYS = 30
# And how long after a month's statement is final they are paid by (Affiliate Terms 4.2; owner, 2026-12-17).
COMMISSION_PAY_DAYS = 15

# How long a payment that failed may stay unpaid before the subscription ends, and its locked price with it
# (owner, 2026-12-17; Terms 8.4, 8.6). Stripe does it, by a setting only its dashboard has ("Retry for up to 2
# weeks", then "cancel the subscription": deploy/SERVER.md), so this is what the Terms say of that setting:
# change the two together.
PAY_WITHIN_DAYS = 14

# A discount or an affiliate's code, as Stripe keeps it: capitals, digits, - and _. Admin makes them
# (`services.api.codes_routes`), and an affiliate's link carries one to sign-up.
CODE = r"^[A-Z0-9][A-Z0-9_-]{2,19}$"


def prices_from_environment(db: Database) -> int:
    """The plans' prices, kept in `server.env` until 2026-12-17, moved into Admin's setting
    (`stripe_prices`): each plan's the setting has none for, so a price changed in Admin since is never put
    back. How many. Run by the deploy's schema step (`python -m libs.db`); the lines can then go from
    `server.env`, and the API's log says so at start while they are there
    (`services.api.billing_routes.setup_problems`)."""
    stored = dict(settings.get(db, "stripe_prices") or {})
    found = {plan: os.environ.get(name, "").strip() for plan, name in PRICES_FROM_ENV.items()}
    moved = {plan: price for plan, price in found.items() if price and not stored.get(plan)}
    if moved:
        settings.put(db, "stripe_prices", {**stored, **moved}, by="server.env")
    return len(moved)


def free_for_existing(db: Database) -> int:
    """Free access for every account there was before memberships began (owner, 2026-11-11: "existing
    accounts get free access right now all of them"); how many. Once: on the first schema step that has it
    (`python -m libs.db`, the deploy's), its counter (`next_ids`) saying so after, so an admin's later Off is
    never undone and nobody who signs up afterwards gets in without paying."""
    if next_ids(db, "membership.free_for_existing")[0] != 1:
        return 0
    return db[User.COLLECTION].update_many({"free_access_at": None},
                                           {"$set": {"free_access_at": now()}}).modified_count
