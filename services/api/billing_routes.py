"""Membership, paid through Stripe (owner, 2026-11-11): the payment form, Stripe's portal, and Stripe's word
on what changed.

Stripe is the record of every membership. `sync` copies a customer's subscription from Stripe onto their
account whole, never one event's slice of it, so it does not matter which events arrive, in what order or how
often. leadops fixed a bug from each of those: a status taken from an invoice event, an older event written
over a newer one, Stripe's times replaced with the server's. It runs when Stripe says something changed
(`/billing/webhook`) and when the person comes back from Stripe (`/billing/refresh`), so the site opens the
moment they have paid, not whenever the webhook arrives.

The payment form is Stripe's own, inside this site's page (CLAUDE.md §0: never leave the site to finish a
step). Changing, cancelling or paying what is owed happens on Stripe's portal, as the owner asked: Stripe
does not let the portal sit inside another page.
"""
from __future__ import annotations

import functools
import logging
import os
import re
import uuid as _uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Literal

import stripe
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from pymongo.database import Database
from starlette.concurrency import run_in_threadpool

from libs import settings
from libs.db import find, find_one, get, now
from libs.db.models import User
from libs.membership import MEMBER, ONGOING, PAID, PRICES_FROM_ENV, STARTER, is_member, tier, trial_days
from libs.notify import site_url
from libs.notify.admins import MEMBER_LEFT, NEW_MEMBER, PAYMENT_FAILED, tell_admins
from libs.obs import audit
from services.api.deps import current_user, get_db, rate_limit

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/billing", tags=["billing"])

# How long one call to Stripe may take before it counts as failed (the SDK's own default is 80 s), and how
# often it is tried again. The SDK sends each retried POST with the same idempotency key, so a retry never
# makes a second customer or charge.
STRIPE_TIMEOUT_SEC = 10
STRIPE_RETRIES = 2

# What Stripe tells this site about, every one read the same way: the customer's subscription, read again.
# The webhook endpoint at Stripe sends these (deploy/SERVER.md).
EVENTS = frozenset({
    "checkout.session.completed",
    "customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted",
    "customer.subscription.paused", "customer.subscription.resumed",
    "invoice.paid", "invoice.payment_failed",
})

# Where RoleLogic, the bot in the owner's Discord server, finds a member's Discord account: on their Stripe
# customer and running subscription (owner, 2026-11-19). It gives that account the plan's role, Starter or
# Member, changes it with the plan and takes it when the plan ends. The name is RoleLogic's setting.
DISCORD_KEY = "discord_user_id"

# On the addresses Stripe sends a person back to: the app reads Stripe again before it draws (`/refresh`).
BACK = "stripe=back"

# What an account holds of Stripe's (`sync`): forgotten together when Stripe has no such customer.
STRIPE_COPY = ("stripe_customer_id", "subscription_id", "subscription_status", "subscription_plan",
               "subscription_price", "subscription_next_price", "trial_ends_at", "period_ends_at",
               "cancels_at", "last_paid_at", "last_paid_amount", "currency")

# The plans a person can pay for, each sold at the price Admin keeps for it (`price_id`). The membership's is
# needed for billing to be set up at all; without Starter's there is no Starter plan anywhere on the site: no
# card, no checkout.
SOLD = (MEMBER, STARTER)

# What a membership needs from the environment (deploy/server.env.example). The prices are Admin's since
# 2026-12-17 (`stripe_prices`).
STRIPE_ENV = ("STRIPE_SECRET_KEY", "STRIPE_PUBLISHABLE_KEY", "STRIPE_WEBHOOK_SECRET")


def setup_problems() -> list[str]:
    """What is wrong with the Stripe settings, said once as the API starts: a missing one, keys from both
    test and live mode, which makes the payment form fail with nothing on this side to say why, or a price
    left in the environment, which nothing reads since Admin keeps them."""
    problems = [f"{name} is not set" for name in STRIPE_ENV if not os.environ.get(name, "").strip()]
    secret, public = (os.environ.get(name, "") for name in STRIPE_ENV[:2])
    if secret and public and ("_test_" in secret) != ("_test_" in public):
        problems.append("STRIPE_SECRET_KEY and STRIPE_PUBLISHABLE_KEY are from different modes (test, live)")
    problems += [f"{name} is still set: the plans' prices are kept in Admin → Subscriptions since they were "
                 "moved there, so take it out of server.env"
                 for name in PRICES_FROM_ENV.values() if os.environ.get(name, "").strip()]
    return problems


def _env(name: str) -> str:
    """A Stripe setting from the environment. Missing, the request fails where it can be seen, 503 and an
    error in the log, rather than a membership that silently cannot start."""
    value = os.environ.get(name, "").strip()
    if not value:
        logger.error("billing: %s is not set, so nobody can pay for a membership", name)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Payments aren't set up yet. "
                                                                        "Try again later.")
    return value


@functools.cache
def _stripe() -> stripe.StripeClient:
    """One client a process, so its connections are kept; each thread gets its own session."""
    return stripe.StripeClient(_env("STRIPE_SECRET_KEY"), max_network_retries=STRIPE_RETRIES,
                               http_client=stripe.RequestsClient(timeout=STRIPE_TIMEOUT_SEC))


@contextmanager
def _stripe_answers(doing: str) -> Iterator[None]:
    """Stripe, called for a person waiting on the answer: if it fails they are told to try again, and the
    log says what failed."""
    try:
        yield
    except stripe.StripeError as exc:
        logger.warning("billing: Stripe failed to %s: %s", doing, exc)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Stripe didn't answer. Try again in a minute.") from exc


@contextmanager
def admin_asks(doing: str) -> Iterator[None]:
    """Stripe, called for an operator in Admin: a reason it must not be done (a ValueError) or Stripe's
    refusal said as a 400 with its reason, so the form says what to change; Stripe not answering a 503."""
    try:
        yield
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except stripe.InvalidRequestError as exc:
        logger.warning("billing: Stripe refused to %s: %s", doing, exc)
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            detail=f"Stripe refused it: {exc.user_message or exc}") from exc
    except stripe.StripeError as exc:
        logger.warning("billing: Stripe failed to %s: %s", doing, exc)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Stripe didn't answer. Try again in a minute.") from exc


def _time(stamp: int | None) -> datetime | None:
    return datetime.fromtimestamp(stamp, UTC) if stamp else None


def _rank(subscription: stripe.Subscription) -> tuple[int, int]:
    """Which of a customer's subscriptions is theirs: one that pays, else one still owed for, else the
    newest."""
    order = 0 if subscription.status in PAID else 1 if subscription.status in ONGOING else 2
    return order, -subscription.created


def sync(db: Database, user: User) -> User:
    """Their membership as Stripe has it now, written onto their account; the account as written. Raises
    `stripe.StripeError` when Stripe cannot be read, and then writes nothing."""
    if not user.stripe_customer_id:
        return user
    started = now()
    try:
        found = _stripe().v1.subscriptions.list(params={
            "customer": user.stripe_customer_id, "status": "all", "limit": 20,
            # Its discount and its latest invoice's: the promotion code it was started with (`_code_of`).
            # And a switch booked for the end of the month (`_next_price`).
            "expand": ["data.latest_invoice", "data.discounts", "data.latest_invoice.discounts",
                       "data.schedule"]}).data
    except stripe.InvalidRequestError as exc:
        if (exc.code, exc.param) != ("resource_missing", "customer"):
            raise
        # A customer these keys never made: made in test mode before the live keys, or deleted at Stripe.
        # Forgotten with all that was read of it, so a membership from test mode opens nothing, and the
        # next payment form makes a real customer.
        logger.warning("billing: Stripe has no customer %s with these keys; %s's copy of it is forgotten",
                       user.stripe_customer_id, user.id)
        db[User.COLLECTION].update_one({"_id": user.id}, {"$set": {
            **dict.fromkeys(STRIPE_COPY), "billing_synced_at": now()}})
        return get(db, User, user.id)
    running = [each.id for each in found if each.status in ONGOING]
    if len(running) > 1:
        # Two payment forms finished at the same moment (`checkout` ends the older ones it can see), and
        # both bill.
        logger.error("billing: %s has %d running subscriptions, %s: refund and cancel all but one at Stripe",
                     user.id, len(running), ", ".join(running))
    fields: dict = {"billing_synced_at": started}
    if current := min(found, key=_rank, default=None):
        _keep_marks(user, current)
        items = current.items.data
        fields.update(
            subscription_id=current.id, subscription_status=current.status, currency=current.currency,
            subscription_plan=_plan_of(db, current),
            subscription_price=getattr(getattr(items[0], "price", None), "id", None) if items else None,
            subscription_next_price=_next_price(current),
            trial_ends_at=_time(current.trial_end),
            # On the item since Stripe's 2025-03-31 API (leadops read it off the subscription and got 0).
            period_ends_at=_time(items[0].current_period_end if items else None),
            # Running: when it is set to stop. Ended: when it stopped.
            cancels_at=_time(current.cancel_at if current.status in ONGOING else current.ended_at))
        invoice = current.latest_invoice
        if (isinstance(invoice, stripe.Invoice) and invoice.status == "paid" and invoice.amount_paid > 0
                and (paid_at := _time(invoice.status_transitions.paid_at))
                and (user.last_paid_at is None or paid_at > user.last_paid_at)):
            fields.update(last_paid_at=paid_at, last_paid_amount=invoice.amount_paid)
    # Written only over an older read. Stripe sends several events at once, the last failed payment and the
    # cancel within a second (2026-11-11), and of two syncs the one that read Stripe first may finish last.
    was = db[User.COLLECTION].find_one_and_update(
        {"_id": user.id, "$or": [{"billing_synced_at": None}, {"billing_synced_at": {"$lte": started}}]},
        {"$set": fields}, projection={"subscription_status": 1})
    if was is None:
        logger.info("billing: %s was read from Stripe again meanwhile; this older read is not written",
                    user.id)
        return get(db, User, user.id)
    # What the write replaced, not what was read before it: each of several events at once read the same old
    # state, so each said the change (three lines for one trial, 2026-11-11).
    if "subscription_status" in fields and fields["subscription_status"] != was.get("subscription_status"):
        audit(logger, "billing.status_changed", user=user.id, was=was.get("subscription_status"),
              now=fields["subscription_status"])
        _tell_admins(db, user, was.get("subscription_status"), fields)
    return get(db, User, user.id)


def _next_price(subscription: stripe.Subscription) -> str | None:
    """The price a subscription moves to when the month paid for ends, where a switch to the cheaper plan is
    booked: the last step of the schedule Stripe's portal makes for one (`SWITCHING`). None without one."""
    schedule = getattr(subscription, "schedule", None)
    if not isinstance(schedule, stripe.SubscriptionSchedule) or not schedule.phases:
        return None
    to, held = schedule.phases[-1]["items"][0].price, subscription.items.data[0].price.id
    return to if to != held else None


def _tell_admins(db: Database, user: User, was: str | None, fields: dict) -> None:
    """A membership begun, paid for, failing or ended, told to the operators (`libs.notify.admins`)."""
    status, plan = fields["subscription_status"], (fields.get("subscription_plan") or "member").title()
    if status == "trialing":
        tell_admins(db, NEW_MEMBER, f"{user.email}, {plan}, trial started")
    elif status == "active":
        paying = "trial ended, now paying" if was == "trialing" else "paying"
        tell_admins(db, NEW_MEMBER, f"{user.email}, {plan}, {paying}")
    elif status in ("past_due", "unpaid") and was in PAID:
        tell_admins(db, PAYMENT_FAILED, f"{user.email}, {plan}")
    elif status not in ONGOING and was in ONGOING:
        tell_admins(db, MEMBER_LEFT, f"{user.email}, {plan}")


def _discord(user: User) -> dict[str, str]:
    """Their Discord account as Stripe's metadata holds it: \"\" takes it off."""
    return {DISCORD_KEY: user.discord_id or ""}


def tell_discord(user: User) -> None:
    """Their Discord account, or none, on their Stripe customer and running subscription, where RoleLogic
    reads it. Nothing for somebody Stripe has no customer for yet: theirs is made with it (`_customer`), and
    a subscription with it (`checkout`). Raises `stripe.StripeError`."""
    if not user.stripe_customer_id:
        return
    client = _stripe()
    client.v1.customers.update(user.stripe_customer_id, params={"metadata": _discord(user)})
    if user.subscription_id and user.subscription_status in ONGOING:
        client.v1.subscriptions.update(user.subscription_id, params={"metadata": _discord(user)})


# What the site writes on a subscription besides Discord's: the promotion code it was started with, and when
# it started, kept after the code's discount has ended, so each invoice after carries them
# (`parent.subscription_details.metadata`) for the affiliate's statement (`codes_routes.statement`).
CODE_KEY, CODE_SINCE_KEY = "promotion_code", "promotion_code_since"

# On each code this site makes, the plans it is for (`codes_routes`), which marks it as the site's.
PLANS_KEY = "plans"


def _metadata_of(held: object) -> dict:
    metadata = getattr(held, "metadata", None)
    return metadata.to_dict() if metadata is not None else {}


def _code_of(subscription: stripe.Subscription) -> str | None:
    """The promotion code a subscription has, as Stripe shows it while its discount lasts: on the
    subscription, or on its latest invoice, which keeps a once-only code's after it has left the
    subscription."""
    invoice = subscription.latest_invoice
    billed = (getattr(invoice, "discounts", None) or []) if isinstance(invoice, stripe.Invoice) else []
    discounts = [*(getattr(subscription, "discounts", None) or []), *billed]
    return next((code for each in discounts
                 if isinstance(code := getattr(each, "promotion_code", None), str)), None)


def _keep_marks(user: User, subscription: stripe.Subscription) -> None:
    """A running subscription told what it lacks: their Discord account (one a payment form opened before they
    linked it started, or one changed at Stripe), and, once, the promotion code it was started with. Not told,
    it is said, and told at Stripe's next word."""
    held = _metadata_of(subscription)
    wanted = {DISCORD_KEY: user.discord_id or ""}
    if not held.get(CODE_KEY) and (code := _code_of(subscription)):
        since = getattr(subscription, "start_date", None) or subscription.created
        wanted |= {CODE_KEY: code, CODE_SINCE_KEY: str(since)}
    changed = {key: value for key, value in wanted.items() if (held.get(key) or "") != value}
    if subscription.status not in ONGOING or not changed:
        return
    try:
        _stripe().v1.subscriptions.update(subscription.id, params={"metadata": changed})
        logger.info("billing: Stripe told %s on %s for %s", ", ".join(sorted(changed)), subscription.id,
                    user.id)
    except stripe.StripeError as exc:
        logger.warning("billing: Stripe was not told %s on %s for %s (%s)", ", ".join(sorted(changed)),
                       subscription.id, user.id, exc)


def price_id(db: Database | settings.Snapshot, which: str) -> str:
    """The price at Stripe a new subscription to this plan is made on, or "" while the plan is not sold."""
    held = settings.get(db, "stripe_prices")
    return str(held.get(which) or "") if isinstance(held, dict) else ""


def _sold(db: Database, which: str) -> str:
    """This plan's price, for a subscription being made or changed. Without one the request fails where it can
    be seen, 503 and an error in the log, rather than a membership that silently cannot start."""
    if not (price := price_id(db, which)):
        logger.error("billing: the %s plan has no price, so nobody can pay for it: Admin → Subscriptions",
                     which)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Payments aren't set up yet. "
                                                                        "Try again later.")
    return price


def _plan_of(db: Database, subscription: stripe.Subscription) -> str:
    """Which plan a subscription is for: the plan whose price it is on; else the plan whose product its
    price is on, as every price Admin makes for a plan is (`change_price`), so somebody paying an older one is
    on the plan they joined, at the price they joined at (the cards' "Price locked for life"); else the plan
    the site wrote on it when it sold it (every subscription since 2026-11-16), for a price on a product made
    by hand beside the plan's; else the membership, as every subscription was before there were two. The last
    two are said. Raises `stripe.StripeError`, only for an older price."""
    items = subscription.items.data
    price = getattr(items[0], "price", None) if items else None
    held, product = getattr(price, "id", None), getattr(price, "product", None)
    sold = [(plan, current) for plan in SOLD if (current := price_id(db, plan))]
    for plan, current in sold:
        if held == current:
            return plan
    for plan, current in sold:
        if product is not None and _price(current).product == product:
            return plan
    marked = _metadata_of(subscription).get("plan")
    plan = marked if marked in SOLD else MEMBER
    logger.warning("billing: %s's price %s is on product %s, neither plan's; read as %s, %s", subscription.id,
                   held, product, plan, "as it was sold" if marked in SOLD else "as before there were two")
    return plan


def end_membership(user: User) -> None:
    """Their customer at Stripe deleted, which cancels every subscription of theirs at once, so nothing more
    is charged: what deleting their account owes them. Stripe keeps the invoices it must. Raises
    `stripe.StripeError` if Stripe cannot be reached, so the account is never deleted while it still bills."""
    if not user.stripe_customer_id:
        return
    try:
        _stripe().v1.customers.delete(user.stripe_customer_id)
    except stripe.InvalidRequestError as exc:
        if exc.code != "resource_missing":
            raise
        logger.warning("billing: %s's Stripe customer %s was already gone", user.id, user.stripe_customer_id)
    audit(logger, "billing.customer_deleted", user=user.id, customer=user.stripe_customer_id)


def hold_billing(db: Database, user: User, *, free: bool) -> None:
    """Free access stops what Stripe charges, and ending it starts it again (owner, 2026-11-12: "turn it
    on, make it free, and then turn it off and it's activated again, and this can be in cycles"). On: their
    running subscription's payment collection paused with each invoice voided, Stripe's own way to give a
    service free for a while, and an invoice already owed voided too, which Stripe would otherwise keep
    retrying. Off: collection resumed, from the next payment. Either is safe to repeat. Nothing for somebody
    without a running subscription. Raises `stripe.StripeError`, so the switch does not move when Stripe did
    not."""
    user = sync(db, user)
    if user.subscription_status not in ONGOING:
        return
    client = _stripe()
    if free:
        client.v1.subscriptions.update(user.subscription_id,
                                       params={"pause_collection": {"behavior": "void"}})
        owed = client.v1.invoices.list(params={"subscription": user.subscription_id, "status": "open"}).data
        for invoice in owed:
            client.v1.invoices.void_invoice(invoice.id)
    else:
        client.v1.subscriptions.update(user.subscription_id, params={"pause_collection": ""})
    sync(db, user)
    audit(logger, "billing.collection_paused" if free else "billing.collection_resumed", user=user.id,
          subscription=user.subscription_id)


def _customer(db: Database, user: User) -> User:
    """Their customer at Stripe, made the first time: one for the life of the account, so every payment and
    the portal share one history. The idempotency key makes two clicks at once one customer."""
    if user.stripe_customer_id:
        return user
    customer = _stripe().v1.customers.create(
        params={"email": user.email, "metadata": {"user_id": str(user.id), **_linked(user)}},
        options={"idempotency_key": f"customer-{user.id}"})
    db[User.COLLECTION].update_one({"_id": user.id, "stripe_customer_id": None},
                                   {"$set": {"stripe_customer_id": customer.id}})
    logger.info("billing: %s is Stripe customer %s", user.id, customer.id)
    return get(db, User, user.id)


def _linked(user: User) -> dict[str, str]:
    """Their Discord account for a customer or subscription being made, if they linked one before it."""
    return {DISCORD_KEY: user.discord_id} if user.discord_id else {}


def trial_for(db: Database, user: User, which: str = MEMBER) -> int:
    """The free days their payment form for this plan starts with: the plan's own (`libs.membership.TRIALS`,
    none for Starter), if they never had a subscription."""
    return trial_days(db, which) if user.subscription_id is None else 0


class Plan(BaseModel):
    """A plan to pay for: its price as Stripe has it, and the free days a new subscription to it starts with
    (none for Starter)."""
    # In the smallest unit of `currency`: cents.
    amount: int
    currency: str
    # Every `interval_count` `interval`s: "month" and 1 is monthly.
    interval: str
    interval_count: int
    trial_days: int


@functools.cache
def _price(price: str) -> stripe.Price:
    """Read once a process: a price at Stripe never changes, nor the product it is on. A new one has a new id
    (`change_price`)."""
    return _stripe().v1.prices.retrieve(price)


def priced(price: str | None, trial: int = 0) -> Plan | None:
    """What a price at Stripe costs, with these free days, or None without one, without Stripe set up or
    when Stripe cannot be read: the page then says nothing of a price rather than a wrong one."""
    if not (price and os.environ.get("STRIPE_SECRET_KEY")):
        return None
    try:
        held = _price(price)
    except stripe.StripeError:
        logger.warning("billing: Stripe did not answer for the price %s; the page goes without it", price,
                       exc_info=True)
        return None
    return Plan(amount=held.unit_amount, currency=held.currency, interval=held.recurring.interval,
                interval_count=held.recurring.interval_count, trial_days=trial)


def plan(db: Database, which: str = "member") -> Plan | None:
    """What this plan costs somebody joining it now: None while it has no price, and then no Starter plan is
    offered."""
    return priced(price_id(db, which), trial_days(db, which))


class Membership(BaseModel):
    """Where a person's membership stands, for the page that asks them to pay and for Settings."""
    # Has a plan it pays for, or the like (`libs.membership`): paying, in the trial, let in by an admin, or
    # an admin.
    member: bool
    # Which: "free", "starter" or "member" (`libs.membership.tier`). Starter is changed for the membership
    # at Stripe's portal, where every subscription is managed.
    tier: Literal["free", "starter", "member"]
    free_access: bool
    # Stripe's word for their subscription; None if they never had one.
    status: str | None
    # No subscription is running, so the payment form starts one. False: Stripe's portal, to pay what is owed.
    can_start: bool
    # The free days the membership's form starts with (`trial_for`): 0 for somebody who had a subscription
    # before. Starter's has none.
    trial_days: int
    trial_ends_at: datetime | None
    period_ends_at: datetime | None
    cancels_at: datetime | None
    last_paid_at: datetime | None
    last_paid_amount: int | None
    currency: str | None
    # They have a customer at Stripe, so the portal opens for them.
    can_manage: bool
    plan: Plan | None
    # The Starter plan's price; None while there is none to offer (`price_id`).
    starter: Plan | None
    # What their own subscription costs: the price they joined at, kept when their plan's price changes
    # (`User.subscription_price`). What their trial ends in, never `plan` or `starter`, which are the prices
    # of the day. None without a subscription.
    paying: Plan | None
    # What it costs from `period_ends_at`, where a switch to Starter is booked for then. None: none is.
    next: Plan | None
    # Stripe's public key, for the payment form; None until it is set.
    publishable_key: str | None


def membership_of(db: Database, user: User) -> Membership:
    return Membership(
        member=is_member(db, user.id), tier=tier(db, user.id), free_access=user.free_access_at is not None,
        status=user.subscription_status, can_start=user.subscription_status not in ONGOING,
        trial_days=trial_for(db, user), trial_ends_at=user.trial_ends_at, period_ends_at=user.period_ends_at,
        cancels_at=user.cancels_at, last_paid_at=user.last_paid_at, last_paid_amount=user.last_paid_amount,
        currency=user.currency, can_manage=user.stripe_customer_id is not None, plan=plan(db),
        starter=plan(db, STARTER), paying=priced(user.subscription_price),
        next=priced(user.subscription_next_price),
        publishable_key=os.environ.get("STRIPE_PUBLISHABLE_KEY", "").strip() or None)


@router.get("")
def membership(db: Database = Depends(get_db), user_id: _uuid.UUID = Depends(current_user)) -> Membership:
    """Their membership as last read from Stripe: what Settings shows."""
    return membership_of(db, get(db, User, user_id))


@router.get("/plan")
def public_plan(db: Database = Depends(get_db)) -> Plan | None:
    """Public: the sign-up page says what a membership costs before anybody has an account."""
    return plan(db)


class Checkout(BaseModel):
    # What Stripe's form in the page opens with.
    client_secret: str


@router.post("/checkout")
def checkout(request: Request, which: Literal["member", "starter"] = Query("member", alias="plan"),
             db: Database = Depends(get_db), user_id: _uuid.UUID = Depends(current_user)) -> Checkout:
    """Open the payment form for a plan: a new subscription, with its free trial if it has one (the membership
    does, Starter does not) and they never had a subscription.
    Opening it ends any form opened before, so two tabs cannot become two memberships."""
    rate_limit(request, f"checkout:{user_id}", limit=30, per_seconds=3600)
    if which == STARTER and not price_id(db, STARTER):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="That plan is not on offer.")
    with _stripe_answers("open the payment form"):
        # Stripe read first: what it says decides the trial, and a customer it no longer has is replaced.
        user = _customer(db, sync(db, get(db, User, user_id)))
        if user.subscription_status in ONGOING:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                detail="You already have a membership. Manage it in Settings.")
        client = _stripe()
        for older in client.v1.checkout.sessions.list(params={
                "customer": user.stripe_customer_id, "status": "open", "limit": 10}).data:
            try:
                client.v1.checkout.sessions.expire(older.id)
            except stripe.InvalidRequestError as exc:
                # Ended a moment ago by the form opened before this one, which Stripe's list still says is
                # open: a plan switched quickly on the upgrade page (2026-12-11). Nothing left to end.
                logger.warning("billing: form %s for %s was no longer open to end (%s); opening the new one",
                               older.id, user.id, exc.user_message)
        days = trial_for(db, user, which)
        form = {
            # Stripe's own checkout, inside the site's page: official, its price large, its look Stripe's
            # (Dashboard → Settings → Branding), and it never leaves the site (owner, 2026-11-12, after the
            # site-drawn form "doesn't look official").
            "mode": "subscription", "ui_mode": "embedded_page",
            "customer": user.stripe_customer_id, "client_reference_id": str(user.id),
            "line_items": [{"price": _sold(db, which), "quantity": 1}],
            # A card even for a free trial, so the first payment is taken by itself when the trial ends.
            "payment_method_collection": "always",
            "subscription_data": {"metadata": {"user_id": str(user.id), "plan": which, **_linked(user)},
                                  **({"trial_period_days": days} if days else {})},
            # A card finishes in the page (`onComplete`); a payment that goes to a bank's page comes back
            # here. The mark is in the query, not after the `#`, which is the app's own address.
            "redirect_on_completion": "if_required",
            "return_url": site_url(f"/?{BACK}"),
        }
        session = _form_with_code(client, user, which, form)
    audit(logger, "billing.checkout", user=user.id, plan=which, trial_days=days)
    return Checkout(client_secret=session.client_secret)


def _form_with_code(client: stripe.StripeClient, user: User, which: str,
                    form: dict) -> stripe.checkout.Session:
    """The payment form, with the affiliate's code they signed up through already in it, on their first
    subscription, while that code can be used and is for this plan. Otherwise with Stripe's own box to type a
    code in: Stripe has one or the other. A code never stops a payment form: one Stripe refuses is left
    out."""
    if user.joined_with and user.subscription_id is None:
        found = client.v1.promotion_codes.list(params={
            "code": user.joined_with, "active": True, "limit": 1}).data
        if found and which in _metadata_of(found[0]).get(PLANS_KEY, "").split(","):
            try:
                return client.v1.checkout.sessions.create(params={
                    **form, "discounts": [{"promotion_code": found[0].id}]})
            except stripe.InvalidRequestError as exc:
                logger.warning("billing: Stripe refused %s in the form for %s (%s); opening it without",
                               user.joined_with, user.id, exc.user_message)
    return client.v1.checkout.sessions.create(params={**form, "allow_promotion_codes": True})


@router.post("/free")
def choose_free(db: Database = Depends(get_db), user_id: _uuid.UUID = Depends(current_user)) -> dict:
    """The free plan, picked on the page between the email link and setting up: on to setting up, no card
    asked (`libs.membership.choosing`). Picked once; picking it again changes nothing."""
    picked = db[User.COLLECTION].update_one({"_id": user_id, "plan_chosen_at": None},
                                            {"$set": {"plan_chosen_at": now()}}).modified_count
    if picked:
        audit(logger, "billing.free_plan", user=user_id)
    return {"status": "ok"}


class Link(BaseModel):
    url: str


@router.post("/portal")
def portal(request: Request, flow: Literal["member", "starter", "cancel"] | None = Query(None),
           db: Database = Depends(get_db), user_id: _uuid.UUID = Depends(current_user)) -> Link:
    """Stripe's page for their membership: pay what is owed, change the card, read invoices, cancel. It
    comes back to Settings, which reads Stripe again. With a `flow` it opens on Stripe's own confirm screen
    for one change, their plan switched (back to the upgrade page) or cancelled (owner, 2026-12-11)."""
    rate_limit(request, f"portal:{user_id}", limit=30, per_seconds=3600)
    if flow == STARTER and not price_id(db, STARTER):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="That plan is not on offer.")
    with _stripe_answers("open the membership portal"):
        # Read first, so a customer Stripe no longer has is a plain answer rather than Stripe's error.
        user = sync(db, get(db, User, user_id))
        if not user.stripe_customer_id:
            raise HTTPException(status.HTTP_409_CONFLICT, detail="There's no membership to manage yet.")
        back = site_url(f"/upgrade?{BACK}" if flow in SOLD else f"/settings?{BACK}")
        # The account's own portal, as saved at Stripe (Settings → Billing → Customer portal), opened already
        # signed in: what its login link opens, without the code by email.
        session = _stripe().v1.billing_portal.sessions.create(params={
            "customer": user.stripe_customer_id, "return_url": back,
            **({"flow_data": _flow(db, user, flow, back)} if flow else {})})
    audit(logger, "billing.portal", user=user.id, flow=flow)
    return Link(url=session.url)


def _flow(db: Database, user: User, flow: str, back: str) -> dict:
    """Stripe's confirm screen for one change to their running subscription, coming back to `back` once it is
    made. Each needs that change allowed in the portal's settings at Stripe, Starter's and the membership's
    prices both listed for a switch (`set_portal`); Stripe refuses it otherwise."""
    if user.subscription_status not in ONGOING:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="There's no plan to change.")
    done = {"type": "redirect", "redirect": {"return_url": back}}
    if flow == "cancel":
        return {"type": "subscription_cancel", "after_completion": done,
                "subscription_cancel": {"subscription": user.subscription_id}}
    # The item the price is on: one per subscription here (`checkout`).
    item = _stripe().v1.subscriptions.retrieve(user.subscription_id).items.data[0].id
    return {"type": "subscription_update_confirm", "after_completion": done, "subscription_update_confirm": {
        "subscription": user.subscription_id, "items": [{"id": item, "price": _sold(db, flow)}]}}


@router.post("/stay")
def stay(request: Request, db: Database = Depends(get_db),
         user_id: _uuid.UUID = Depends(current_user)) -> Membership:
    """A booked switch to Starter called off: they stay on Member, at the price they have. Here because
    Stripe's portal has no button for it (tried on its own pages, 2026-12-17)."""
    rate_limit(request, f"portal:{user_id}", limit=30, per_seconds=3600)
    with _stripe_answers("call off a booked switch of plan"):
        user = sync(db, get(db, User, user_id))
        if not user.subscription_next_price:
            raise HTTPException(status.HTTP_409_CONFLICT, detail="There's no plan to change.")
        client = _stripe()
        client.v1.subscription_schedules.release(
            client.v1.subscriptions.retrieve(user.subscription_id).schedule)
        user = sync(db, user)
    audit(logger, "billing.switch_called_off", user=user.id)
    return membership_of(db, user)


@router.post("/refresh")
def refresh(request: Request, db: Database = Depends(get_db),
            user_id: _uuid.UUID = Depends(current_user)) -> Membership:
    """Stripe read again for somebody back from its form or its portal, so what they did there shows at
    once."""
    rate_limit(request, f"billing-refresh:{user_id}", limit=60, per_seconds=3600)
    with _stripe_answers("read the membership"):
        user = sync(db, get(db, User, user_id))
    logger.info("billing: refreshed %s, %s", user.id, user.subscription_status)
    return membership_of(db, user)


@router.post("/webhook", include_in_schema=False)
async def webhook(request: Request, db: Database = Depends(get_db)) -> dict:
    """Stripe saying a membership changed. The body is read as sent: its signature covers those bytes."""
    return await run_in_threadpool(receive, db, await request.body(), request.headers.get("stripe-signature"))


def receive(db: Database, payload: bytes, signature: str | None) -> dict:
    """One event from Stripe, checked against the endpoint's secret so nobody else can send one. 503 when
    Stripe cannot be read back, so Stripe sends it again later."""
    try:
        event = _stripe().construct_event(payload, signature, _env("STRIPE_WEBHOOK_SECRET"))
    except (ValueError, stripe.SignatureVerificationError):
        logger.warning("billing: refused a webhook whose signature does not check out")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="bad signature") from None
    if event.type not in EVENTS:
        logger.info("billing: %s %s needs nothing here", event.type, event.id)
        return {"status": "ignored"}
    customer = getattr(event.data.object, "customer", None)
    user = find_one(db, User, {"stripe_customer_id": customer}) if isinstance(customer, str) else None
    if user is None:
        # Normal: a customer deleted with its account (`end_membership`) still has events on their way, and
        # a Stripe account may sell other things too.
        logger.info("billing: %s %s is for %s, a customer no account here has", event.type, event.id,
                    customer)
        return {"status": "unknown customer"}
    try:
        user = sync(db, user)
    except stripe.StripeError as exc:
        logger.warning("billing: %s %s for %s: Stripe could not be read back (%s); it will send it again",
                       event.type, event.id, user.id, exc)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="try again") from exc
    logger.info("billing: %s %s, %s is %s", event.type, event.id, user.id, user.subscription_status)
    return {"status": "ok"}


# ── the plans' prices and Stripe's portal, from Admin (owner, 2026-12-17: "Admin does it all") ─────────────

# How Stripe's portal changes a subscription, as the Terms say it does (8.8, 9.1; owner, 2026-12-17). A
# switch to a dearer price happens at once, its whole month paid then and a new month begun that day, with
# nothing off for what was left of the month before (nor of a trial, which ends). To a cheaper one it waits
# for the end of the month paid for, as a cancel does, and nothing is refunded. Put on the portal by
# `set_portal` and never by hand at Stripe, so the Terms cannot drift from it. Each tried on Stripe's own
# pages in the sandbox (CHANGELOG, 2026-12-17), a refused card too: the plan stays as it was, and Stripe voids
# what it asked for.
PORTAL_FEATURES = {
    "subscription_cancel": {"enabled": True, "mode": "at_period_end", "proration_behavior": "none"},
    "payment_method_update": {"enabled": True},
    "invoice_history": {"enabled": True},
}
SWITCHING = {"default_allowed_updates": ["price"], "proration_behavior": "none",
             "billing_cycle_anchor": "now", "trial_update_behavior": "end_trial",
             "schedule_at_period_end": {"conditions": [{"type": "decreasing_item_amount"}]}}


def _portal(client: stripe.StripeClient) -> str:
    """The account's own portal configuration, the one every portal page opens with; a 409 while the portal
    was never activated at Stripe, which only its dashboard can do."""
    found = client.v1.billing_portal.configurations.list(params={"is_default": True, "limit": 1}).data
    if not found:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=(
            "Stripe's customer portal is not on yet: Stripe → Settings → Billing → Customer portal → "
            "Activate, then try again."))
    return found[0].id


def set_portal(db: Database, prices: dict[str, str] | None = None) -> None:
    """Stripe's portal set as the Terms say it works (`PORTAL_FEATURES`), switching between the plans' prices,
    these or the ones sold, on while both plans are sold and off otherwise. Raises `stripe.StripeError`, and a
    409 while the portal is not activated (`_portal`)."""
    sold = prices if prices is not None else {plan: price for plan in SOLD if (price := price_id(db, plan))}
    client = _stripe()
    portal = _portal(client)
    listed = [{"product": _price(price).product, "prices": [price]} for price in sold.values()]
    switching = ({"enabled": True, **SWITCHING, "products": listed} if len(sold) == len(SOLD)
                 else {"enabled": False})
    client.v1.billing_portal.configurations.update(portal, params={
        "features": {**PORTAL_FEATURES, "subscription_update": switching}})
    logger.info("billing: Stripe's portal set, switching %s", "between " + ", ".join(sold.values())
                if len(sold) == len(SOLD) else "off")


def _held(price: str) -> stripe.Price | None:
    """A plan's price as these keys' Stripe has it, or None when it has no such price: one from test mode,
    kept here before the keys became live ones, which the plan's next price replaces as its first."""
    try:
        return _price(price)
    except stripe.InvalidRequestError as exc:
        if exc.code != "resource_missing":
            raise
        logger.warning("billing: the price %s kept for a plan is not at this Stripe account (test mode's, "
                       "with live keys?); the plan's next price is made as its first", price)
        return None


def change_price(db: Database, which: str, amount: int, currency: str | None, *, by: str) -> None:
    """A new price for people who join this plan from now on (owner, 2026-12-17). People already paying keep
    the one they joined at: Stripe never moves a subscription off its price, and `_plan_of` reads it as this
    plan still. At Stripe, in an order that leaves nothing half done: the portal found, the new price on the
    plan's own product (for its first, a product of its own), the portal set by it, then the price kept here,
    then the old one archived, which ends nobody's subscription. Raises ValueError for a price that must not
    be set, with the reason; `stripe.StripeError`, or a 409 from the portal, and then nothing is kept here,
    while the price made is made only once (its idempotency key), so doing it again finishes it. `currency`
    is for a first price only: after it, every price is in the currency the plans are sold in."""
    stored = dict(settings.get(db, "stripe_prices") or {})
    known = {plan: held for plan in SOLD if (price := price_id(db, plan)) and (held := _held(price))}
    old, other = known.get(which), next((held for plan, held in known.items() if plan != which), None)
    currency = next((held.currency for held in known.values()), (currency or "").lower())
    if not currency:
        raise ValueError("Pick the currency the plans are sold in.")
    if old is not None and old.unit_amount == amount:
        raise ValueError("That is its price already.")
    if which == STARTER and other is not None and amount >= other.unit_amount:
        raise ValueError("Starter must cost less than Member.")
    if which == MEMBER and other is not None and amount <= other.unit_amount:
        raise ValueError("Member must cost more than Starter.")
    was = settings.get(db, "price_was")
    if isinstance(was, dict) and isinstance(was.get(which), int) and 0 < was[which] <= amount:
        raise ValueError("Its crossed-out price is not above the new one: raise it or empty it first, below.")
    client = _stripe()
    _portal(client)
    product = old.product if old is not None else client.v1.products.create(
        params={"name": f"Mahoraga - {which.title()}", "metadata": {"plan": which}},
        options={"idempotency_key": f"product-{which}-{currency}"}).id
    recurring = ({"interval": old.recurring.interval, "interval_count": old.recurring.interval_count}
                 if old is not None else {"interval": "month", "interval_count": 1})
    tax = getattr(old, "tax_behavior", None)
    made = client.v1.prices.create(params={
        "product": product, "unit_amount": amount, "currency": currency, "recurring": recurring,
        **({"tax_behavior": tax} if tax in ("inclusive", "exclusive") else {}), "metadata": {"plan": which}},
        options={"idempotency_key": f"price-{which}-{old.id if old else 'first'}-{amount}-{currency}"})
    set_portal(db, {**{plan: held.id for plan, held in known.items()}, which: made.id})
    settings.put(db, "stripe_prices", {**stored, which: made.id}, by=by)
    audit(logger, "billing.price_changed", plan=which, was=stored.get(which), now=made.id, amount=amount)
    if old is not None:
        try:
            client.v1.prices.update(old.id, params={"active": False})
        except stripe.StripeError as exc:
            logger.warning("billing: the old %s price %s was not archived at Stripe (%s): nothing here "
                           "offers it, and people paying it go on paying it", which, old.id, exc)


def reread_all(db: Database) -> dict[str, int]:
    """Every account with a Stripe customer read from Stripe again, by status: after the keys change between
    test and live, so nobody stays a member on a payment Stripe's other mode took (deploy/SERVER.md, step 10).
    An account Stripe cannot be read for now is counted, left as it was, and named in the log."""
    counted: dict[str, int] = {}
    for user in find(db, User, {"stripe_customer_id": {"$type": "string"}}):
        try:
            status_now = sync(db, user).subscription_status or "none"
        except stripe.StripeError:
            logger.warning("billing: could not read %s from Stripe; left as it was", user.id, exc_info=True)
            status_now = "unread"
        counted[status_now] = counted.get(status_now, 0) + 1
    logger.info("billing: read every customer again: %s", counted)
    return counted


# Every permission the site's restricted key needs at Stripe (deploy/SERVER.md, step 2), by its name in
# Stripe's list, with a call that needs it and changes nothing: a list of one, or a change to something that
# does not exist. Stripe checks the permission first, and its answer names the one missing.
NONE = "none_such"
KEY_NEEDS = {
    "Customers: Write": lambda v: v.customers.update(f"cus_{NONE}", params={"metadata": {"a": "b"}}),
    "Subscriptions: Write": lambda v: v.subscriptions.update(f"sub_{NONE}", params={"metadata": {"a": "b"}}),
    "Checkout Sessions: Write": lambda v: v.checkout.sessions.expire(f"cs_{NONE}"),
    "Customer portal: Write": lambda v: v.billing_portal.sessions.create(params={"customer": f"cus_{NONE}"}),
    "Invoices: Write": lambda v: v.invoices.void_invoice(f"in_{NONE}"),
    "Prices: Write": lambda v: v.prices.update(f"price_{NONE}", params={"active": False}),
    "Products: Write": lambda v: v.products.update(f"prod_{NONE}", params={"active": False}),
    "Coupons: Write": lambda v: v.coupons.update(NONE, params={"metadata": {"a": "b"}}),
    "Promotion Codes: Write": lambda v: v.promotion_codes.update(f"promo_{NONE}", params={"active": False}),
    "Charges and Refunds: Read": lambda v: v.refunds.list(params={"limit": 1}),
    "Disputes: Read": lambda v: v.disputes.list(params={"limit": 1}),
}


def key_problems() -> list[str]:
    """What the Stripe key may not do and the site needs, each by its name in Stripe's list with Stripe's own
    word for it: nothing for a key made right. Raises `stripe.StripeError` when Stripe cannot be asked, and
    for a key it does not know."""
    client, missing = _stripe(), []
    for need, call in KEY_NEEDS.items():
        try:
            call(client.v1)
        except stripe.PermissionError as exc:
            named = ", ".join(sorted(set(re.findall(r"rak_(\w+)", str(exc)))))
            missing.append(f"{need}{f' ({named})' if named else ''}")
        except stripe.InvalidRequestError:
            pass  # allowed, and nothing by that id: what was asked for
    return missing


if __name__ == "__main__":
    # deploy/compose.sh run --rm --no-deps --entrypoint python api -m services.api.billing_routes
    from libs.db import database
    from libs.obs import configure

    configure("api")
    if missing := key_problems():
        raise SystemExit("The Stripe key may not do all the site needs. Edit it at Stripe and add:\n  "
                         + "\n  ".join(missing))
    print("The Stripe key may do all the site needs.")
    print(reread_all(database()))
