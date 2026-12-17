"""Discount codes, and the affiliates who hand them out (owner, 2026-12-17): made in Admin, kept at Stripe.

A code is a Stripe promotion code on a coupon of its own, made here (`make`), so nothing of it is typed at
Stripe by hand: what it takes off, for how long, on which plans, how often and until when, and, for an
affiliate's, whose account it is (an admin's switch, `User.affiliate_at`) and what they earn. People come by
its link, whose code is kept as they sign up (`User.joined_with`) and is in their first payment form, or type
it there themselves (`billing_routes._form_with_code`). The subscription it starts is marked with it
(`billing_routes._keep_marks`), so every invoice after carries it, after its discount has ended.

What an affiliate earned is worked out from Stripe each time it is asked (`_earned`): each payment made in a
month by a subscription marked with their code, within the months their commission lasts, less any tax in it,
counted once it has stood `COMMISSION_HOLD_DAYS` without a refund or a dispute (owner: "30 days later, if
kept"). Admin and the affiliate's own page (`/affiliate`) read the same one, so they cannot differ. Kept here
is only what Stripe cannot know: that a month was paid out (`Payout`). An affiliate is told totals, never who.
The Affiliate Terms (`libs/legal/affiliates.md`) say the same rules.
"""
from __future__ import annotations

import hashlib
import logging
import uuid as _uuid
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

import stripe
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from pydantic import BaseModel, Field, model_validator
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from libs.db import find, get, insert, now
from libs.db.models import Payout, User
from libs.membership import CODE, COMMISSION_HOLD_DAYS, COMMISSION_PAY_DAYS
from libs.notify import site_url
from libs.obs import audit
from services.api import billing_routes
from services.api.admin_routes import require_admin
from services.api.billing_routes import PLANS_KEY
from services.api.deps import current_user, get_db, rate_limit

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin/codes", tags=["codes"])
mine = APIRouter(prefix="/affiliate", tags=["affiliate"])

# What this site writes on an affiliate's code at Stripe, beside the plans it is for (`PLANS_KEY`): whose
# account it is, by its id and never a name or an address, and their commission.
AFFILIATE_KEY, RATE_KEY, MONTHS_KEY = "affiliate", "commission_percent", "commission_months"


class NewCode(BaseModel):
    code: Annotated[str, Field(pattern=CODE)]
    percent_off: Annotated[int, Field(ge=1, le=100)]
    # The first payment after any free trial, a number of months from when it is used, or every payment.
    duration: Literal["once", "repeating", "forever"]
    months: Annotated[int, Field(ge=1, le=36)] | None = None
    plans: Annotated[list[Literal["member", "starter"]], Field(min_length=1, max_length=2)]
    max_uses: Annotated[int, Field(ge=1, le=1_000_000)] | None = None
    # The last day it can be used, to its end in UTC.
    last_day: date | None = None
    first_time_only: bool = False
    # Whose it is, the account of an affiliate; and what they earn of each payment it brings, for how many
    # months from when it is used, 0 for as long as the subscription is paid.
    affiliate: _uuid.UUID | None = None
    commission_percent: Annotated[int, Field(ge=1, le=100)] | None = None
    commission_months: Annotated[int, Field(ge=0, le=120)] | None = None

    @model_validator(mode="before")
    @classmethod
    def _as_kept(cls, data: object) -> object:
        """The code as Stripe keeps it: capitals, without spaces around it."""
        if isinstance(data, dict) and isinstance(data.get("code"), str):
            return {**data, "code": data["code"].strip().upper()}
        return data

    @model_validator(mode="after")
    def _whole(self) -> NewCode:
        if (self.duration == "repeating") != (self.months is not None):
            raise ValueError("months go with a discount for some months, and only with it")
        if (self.affiliate is None) != (self.commission_percent is None) or (
                (self.affiliate is None) != (self.commission_months is None)):
            raise ValueError("an affiliate's code needs whose it is, their commission and its months")
        if self.last_day is not None and self.last_day < now().date():
            raise ValueError("its last day has passed")
        return self


class Code(BaseModel):
    id: str
    code: str
    active: bool
    percent_off: float
    duration: str
    months: int | None
    plans: list[str]
    uses: int
    max_uses: int | None
    ends_at: datetime | None
    first_time_only: bool
    # An affiliate's: whose, by their address; what they earn; the link they share, and how many signed up by
    # it and confirmed their email.
    affiliate: str | None
    commission_percent: int | None
    commission_months: int | None
    link: str | None
    joined: int


class Affiliate(BaseModel):
    id: str
    email: str


class Codes(BaseModel):
    codes: list[Code]
    # The accounts a code can be made for (`User.affiliate_at`).
    affiliates: list[Affiliate]


def _marks(held: object) -> dict:
    metadata = getattr(held, "metadata", None)
    return metadata.to_dict() if metadata is not None else {}


def _whose(db: Database, promos: list[stripe.PromotionCode]) -> dict[str, User]:
    """The affiliates of these codes, by the id the codes carry: none for an account since deleted."""
    ids = {_uuid.UUID(whose) for promo in promos if (whose := _marks(promo).get(AFFILIATE_KEY))}
    return {str(user.id): user for user in find(db, User, {"_id": {"$in": list(ids)}})}


def _address(whose: dict[str, User], marks: dict) -> str | None:
    if not (held := marks.get(AFFILIATE_KEY)):
        return None
    return whose[held].email if held in whose else "a deleted account"


def _as_codes(db: Database, promos: list[stripe.PromotionCode]) -> list[Code]:
    whose = _whose(db, promos)
    joined = {row["_id"]: row["people"] for row in db[User.COLLECTION].aggregate([
        {"$match": {"joined_with": {"$in": [promo.code for promo in promos]},
                    "email_verified_at": {"$ne": None}}},
        {"$group": {"_id": "$joined_with", "people": {"$sum": 1}}}])}
    return [_as_code(promo, _address(whose, _marks(promo)), joined.get(promo.code, 0)) for promo in promos]


def _as_code(promo: stripe.PromotionCode, affiliate: str | None, joined: int) -> Code:
    coupon = promo.promotion.coupon
    marks = _marks(promo)
    return Code(
        id=promo.id, code=promo.code, active=promo.active, percent_off=coupon.percent_off or 0,
        duration=coupon.duration, months=getattr(coupon, "duration_in_months", None),
        plans=[plan for plan in marks.get(PLANS_KEY, "").split(",") if plan], uses=promo.times_redeemed,
        max_uses=promo.max_redemptions,
        ends_at=datetime.fromtimestamp(promo.expires_at, UTC) if promo.expires_at else None,
        first_time_only=bool(getattr(promo.restrictions, "first_time_transaction", False)),
        affiliate=affiliate,
        commission_percent=int(marks[RATE_KEY]) if marks.get(RATE_KEY) else None,
        commission_months=int(marks[MONTHS_KEY]) if marks.get(MONTHS_KEY) else None,
        link=site_url(f"/?code={promo.code}") if affiliate else None, joined=joined)


def _ours(client: stripe.StripeClient) -> list[stripe.PromotionCode]:
    """Every code this site made (its `plans` mark), newest first, with its coupon."""
    found = client.v1.promotion_codes.list(params={"limit": 100, "expand": ["data.promotion.coupon"]})
    return [promo for promo in found.auto_paging_iter() if _marks(promo).get(PLANS_KEY)]


@router.get("")
def codes(db: Database = Depends(get_db), admin: User = Depends(require_admin)) -> Codes:
    """Every code made here, newest first, with how often each was used, and who one can be made for."""
    with billing_routes.admin_asks("list the codes"):
        made = _ours(billing_routes._stripe())
    return Codes(codes=_as_codes(db, made), affiliates=[
        Affiliate(id=str(user.id), email=user.email)
        for user in find(db, User, {"affiliate_at": {"$ne": None}}, sort=[("email", 1)])])


@router.post("")
def make(body: NewCode, db: Database = Depends(get_db), admin: User = Depends(require_admin)) -> Code:
    """A code, made at Stripe: a coupon for what it takes off, for how long and on which plans' products, and
    the promotion code people type, with its limits and, for an affiliate's, their commission. One that was
    ever made is refused, ended or not: an ended code's link and the people it brought stay its affiliate's.
    Left half made by Stripe, the same asking finishes it (its idempotency keys)."""
    prices = {plan: billing_routes.price_id(db, plan) for plan in body.plans}
    if missing := [plan for plan, price in prices.items() if not price]:
        named = ", ".join(plan.title() for plan in missing)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"{named} has no price to take it off.")
    if body.affiliate is not None and (
            (whose := get(db, User, body.affiliate)) is None or whose.affiliate_at is None):
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            detail="That account is not an affiliate. Turn it on, on its page in Admin.")
    asked = hashlib.sha256(body.model_dump_json().encode()).hexdigest()[:16]
    marks = {PLANS_KEY: ",".join(body.plans)}
    if body.affiliate is not None:
        marks |= {AFFILIATE_KEY: str(body.affiliate), RATE_KEY: str(body.commission_percent),
                  MONTHS_KEY: str(body.commission_months)}
    client = billing_routes._stripe()
    with billing_routes.admin_asks("make the code"):
        if any(promo.code == body.code for promo in _ours(client)):
            raise ValueError(f"{body.code} was made before. Pick another.")
        products = [billing_routes._price(price).product for price in prices.values()]
        coupon = client.v1.coupons.create(params={
            "percent_off": body.percent_off, "duration": body.duration,
            **({"duration_in_months": body.months} if body.duration == "repeating" else {}),
            "applies_to": {"products": products}, "name": body.code,
            "metadata": {PLANS_KEY: marks[PLANS_KEY]}},
            options={"idempotency_key": f"coupon-{body.code}-{asked}"})
        made = client.v1.promotion_codes.create(params={
            "promotion": {"type": "coupon", "coupon": coupon.id}, "code": body.code, "metadata": marks,
            **({"max_redemptions": body.max_uses} if body.max_uses else {}),
            **({"expires_at": int(datetime.combine(body.last_day, time.max, UTC).timestamp())}
               if body.last_day else {}),
            **({"restrictions": {"first_time_transaction": True}} if body.first_time_only else {})},
            options={"idempotency_key": f"code-{body.code}-{asked}"})
        made = client.v1.promotion_codes.retrieve(made.id, params={"expand": ["promotion.coupon"]})
    audit(logger, "admin.code_made", user=admin.id, code=body.code, affiliate=body.affiliate)
    return _as_codes(db, [made])[0]


@router.post("/{code_id}/end")
def end(code_id: Annotated[str, Path(pattern=r"^promo_\w+$")], db: Database = Depends(get_db),
        admin: User = Depends(require_admin)) -> Code:
    """A code nobody can use from now on. Who used it keeps its discount for as long as it was given, and an
    affiliate's commission on them runs on (Affiliate Terms)."""
    client = billing_routes._stripe()
    with billing_routes.admin_asks("end the code"):
        client.v1.promotion_codes.update(code_id, params={"active": False})
        ended = client.v1.promotion_codes.retrieve(code_id, params={"expand": ["promotion.coupon"]})
    audit(logger, "admin.code_ended", user=admin.id, code=ended.code)
    return _as_codes(db, [ended])[0]


class Owed(BaseModel):
    """What one code earned its affiliate in a month, in one currency, in its smallest unit."""
    affiliate: str
    code_id: str
    code: str
    currency: str
    # Payments that stood `COMMISSION_HOLD_DAYS` with no refund or dispute: what they paid, less tax, and the
    # commission on it.
    payments: int
    paid: int
    commission: int
    # Payments still inside those days, and what they will earn if they stand.
    waiting: int
    waiting_commission: int
    # Payments refunded or disputed inside those days: no commission.
    undone: int
    # What was paid out for it, and when (`paid_out`). None: not yet.
    paid_out: int | None
    paid_out_at: datetime | None


class Statement(BaseModel):
    month: str
    # How long a payment stands before it counts, when every one of the month has, and by when it is paid.
    hold_days: int
    final_on: date
    pay_by: date
    final: bool
    owed: list[Owed]


def _months_after(moment: datetime, months: int) -> datetime:
    """The same day and time so many months on, or the month's last day where it has no such day."""
    year, month = divmod(moment.month - 1 + months, 12)
    year, month = moment.year + year, month + 1
    last = (date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)).day
    return moment.replace(year=year, month=month, day=min(moment.day, last))


def _when(stamp: int) -> datetime:
    return datetime.fromtimestamp(stamp, UTC)


MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"


@router.get("/statement")
def statement(month: Annotated[str, Query(pattern=MONTH)], db: Database = Depends(get_db),
              admin: User = Depends(require_admin)) -> Statement:
    """What every affiliate earned on the payments made in a month, code by code."""
    said = _earned(db, month)
    audit(logger, "admin.statement", user=admin.id, month=month)
    return said


def _earned(db: Database, month: str, only: User | None = None) -> Statement:
    """What the affiliates' codes earned, or `only` one's, on the payments made in a month (Affiliate Terms):
    each by a subscription started with the code, inside the months its commission lasts, counted once it has
    stood its days with no refund or dispute, less any tax in it. Payments still inside their days are said
    apart, as are those undone. An affiliate's own subscription earns them nothing."""
    start = datetime(int(month[:4]), int(month[5:]), 1, tzinfo=UTC)
    end = _months_after(start, 1)
    hold, at = timedelta(days=COMMISSION_HOLD_DAYS), now()
    client = billing_routes._stripe()
    with billing_routes.admin_asks("read the month's payments"):
        theirs = {promo.id: promo for promo in _ours(client) if (held := _marks(promo).get(AFFILIATE_KEY))
                  and (only is None or held == str(only.id))}
        whose = _whose(db, list(theirs.values()))
        # Undone: a refund or a dispute on a payment, by its payment's id, at when it was made.
        undone: dict[str, list[datetime]] = defaultdict(list)
        since = {"created": {"gte": int(start.timestamp())}, "limit": 100}
        for each in [*client.v1.refunds.list(params=since).auto_paging_iter(),
                     *client.v1.disputes.list(params=since).auto_paging_iter()]:
            if each.payment_intent:
                undone[each.payment_intent].append(_when(each.created))
        # Made up to a month before, to find one paid in the month after Stripe's tries.
        invoices = client.v1.invoices.list(params={
            "status": "paid", "limit": 100, "expand": ["data.payments", "data.discounts"],
            "created": {"gte": int((start - timedelta(days=31)).timestamp()), "lt": int(end.timestamp())},
        }).auto_paging_iter()
        rows: dict[tuple[str, str], Owed] = {}
        for invoice in invoices:
            paid_at = _when(invoice.status_transitions.paid_at or invoice.created)
            if not start <= paid_at < end or invoice.amount_paid <= 0:
                continue
            details = getattr(invoice.parent, "subscription_details", None) if invoice.parent else None
            marked = _marks(details) if details is not None else {}
            code = marked.get(billing_routes.CODE_KEY) or next(
                (found for each in invoice.discounts or []
                 if isinstance(found := getattr(each, "promotion_code", None), str)), None)
            if code not in theirs:
                continue
            terms = _marks(theirs[code])
            earner = whose.get(terms[AFFILIATE_KEY])
            if earner is not None and invoice.customer == earner.stripe_customer_id:
                continue
            began = _when(int(marked.get(billing_routes.CODE_SINCE_KEY) or paid_at.timestamp()))
            months = int(terms[MONTHS_KEY])
            if months and paid_at >= _months_after(began, months):
                continue
            row = rows.setdefault((code, invoice.currency), Owed(
                affiliate=_address(whose, terms), code_id=code, code=theirs[code].code,
                currency=invoice.currency, payments=0, paid=0, commission=0, waiting=0,
                waiting_commission=0, undone=0, paid_out=None, paid_out_at=None))
            payments = (invoice.payments.data if invoice.payments else [])
            intents = {getattr(each.payment, "payment_intent", None) for each in payments}
            if any(moment <= paid_at + hold for intent in intents if intent
                   for moment in undone.get(intent, ())):
                row.undone += 1
                continue
            base = invoice.amount_paid - sum(tax.amount for tax in invoice.total_taxes or [])
            # Rounded to the nearest unit, half up.
            earned = (base * int(terms[RATE_KEY]) + 50) // 100
            if paid_at + hold <= at:
                row.payments, row.paid = row.payments + 1, row.paid + base
                row.commission += earned
            else:
                row.waiting, row.waiting_commission = row.waiting + 1, row.waiting_commission + earned
    for paid in find(db, Payout, {"month": month}):
        if row := rows.get((paid.code_id, paid.currency)):
            row.paid_out, row.paid_out_at = paid.amount, paid.paid_at
    final_on = (end + hold).date()
    return Statement(month=month, hold_days=COMMISSION_HOLD_DAYS, final_on=final_on,
                     pay_by=final_on + timedelta(days=COMMISSION_PAY_DAYS), final=end + hold <= at,
                     owed=sorted(rows.values(), key=lambda row: (row.affiliate, row.code, row.currency)))


class PaidOut(BaseModel):
    code_id: Annotated[str, Field(pattern=r"^promo_\w+$")]
    month: Annotated[str, Field(pattern=MONTH)]
    currency: Annotated[str, Field(pattern=r"^[a-z]{3}$")]
    # False: marked by mistake, and not paid.
    on: bool


@router.put("/paid")
def paid_out(body: PaidOut, db: Database = Depends(get_db),
             admin: User = Depends(require_admin)) -> Statement:
    """A code's month marked as paid to its affiliate, whose page says so, or not paid after all. The sum is
    the final statement's, read from Stripe again here; a month that is not final, or earned nothing, is
    refused. The whole month as it now stands."""
    where = {"code_id": body.code_id, "month": body.month, "currency": body.currency}
    if body.on:
        said = _earned(db, body.month)
        row = next((each for each in said.owed
                    if (each.code_id, each.currency) == (body.code_id, body.currency)), None)
        if not said.final or row is None or not row.commission:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=(
                "Nothing is owed for that month." if said.final
                else f"That month is not final until {said.final_on:%d %B %Y}."))
        try:
            insert(db, Payout(**where, amount=row.commission, paid_by=admin.id))
        except DuplicateKeyError:
            logger.info("codes: %s of %s was marked as paid already", body.month, body.code_id)
    else:
        db[Payout.COLLECTION].delete_one(where)
    audit(logger, "admin.affiliate_paid", user=admin.id, on=body.on, **where)
    return _earned(db, body.month)


# ── the affiliate's own page (owner, 2026-12-17: "see how many people signed up on their links so they can
# see their payout transparency broken down") ─────────────────────────────────────────────────────────────

def affiliate(request: Request, db: Database = Depends(get_db),
              user_id: _uuid.UUID = Depends(current_user)) -> User:
    """The account, if an admin made it an affiliate; a 403 otherwise."""
    user = get(db, User, user_id)
    if user is None or user.affiliate_at is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="This page is for our affiliates.")
    rate_limit(request, f"affiliate:{user_id}", limit=120, per_seconds=3600)
    return user


@mine.get("")
def my_codes(user: User = Depends(affiliate), db: Database = Depends(get_db)) -> list[Code]:
    """Their codes, newest first: each one's link, how many signed up by it, and how many started a plan."""
    with billing_routes._stripe_answers("list an affiliate's codes"):
        made = [promo for promo in _ours(billing_routes._stripe())
                if _marks(promo).get(AFFILIATE_KEY) == str(user.id)]
    return _as_codes(db, made)


@mine.get("/statement")
def my_statement(month: Annotated[str, Query(pattern=MONTH)], user: User = Depends(affiliate),
                 db: Database = Depends(get_db)) -> Statement:
    """What their codes earned on the payments made in a month, and what was paid out for it."""
    return _earned(db, month, only=user)
