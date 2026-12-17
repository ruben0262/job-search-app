"""The pricing on the landing page (owner, 2026-11-12 and 2026-11-16): Free, the whole site with each job a
week after it is found; Starter, the jobs sooner, alerts and match scores; and Member, everything, with its
free trial.

Which lines each card ticks, gives apart and crosses out is worked out here, from the plans fixed in code
(`libs.membership.PLANS`) and the settings the site itself reads (how long each plan waits for a job, the
members' chat), so no card can promise what the site does not keep. Which of what a plan lacks its card
crosses out, and what it gives apart as a bonus, is the operator's, in Admin (`pricing_cards`). A line is sent
by its name (`LineKey`) and worded by the site, in each language it is read in (`web/src/i18n`, `offer`;
owner, 2026-12-05: "the offer should be translated too"): the contract makes it word every name sent here.
Until then every word was typed in Admin, in English alone, where a line changed in one language would have
left the others behind. What a plan costs is Stripe's, what it is shown as reduced from is `price_was` and how
many days are free is `trial_days`, each read where the site itself reads them (`billing_routes.plan`).
"""
from __future__ import annotations

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, ValidationError, model_validator
from pymongo.database import Database

from libs import settings
from libs.db.models import User
from libs.membership import AREAS, FREE, MEMBER, PLANS, STARTER, trial_days, wait_hours
from libs.obs import audit
from services.api import billing_routes
from services.api.admin_routes import require_admin
from services.api.billing_routes import Plan
from services.api.deps import get_db

logger = logging.getLogger(__name__)

router = APIRouter(tags=["pricing"])

PlanName = Literal["free", "starter", "member"]

# Every line a card can say, by name. `now` and `wait`: how soon a plan sees a new job, for one that does not
# wait and for one that does, its own wait filled in by the site (`Pricing.waits`).
LineKey = Literal["now", "wait", "every_site", "company_sites", "never_twice", "filters", "save", "track",
                  "alerts", "match_score", "match_filter", "cvs", "covers", "ats_checks", "add_job",
                  "team_access"]

# What every account has (owner, 2026-11-17: "reduce some negative parts of the free plan and instead, add
# more positives"): Free's own lines, and "Everything in Free plan" on the cards after it.
EVERYONE: tuple[LineKey, ...] = ("every_site", "company_sites", "never_twice", "filters", "save", "track")

# The paid areas a card says in lines of their own, a line or more each; how soon a plan sees a job is `wait`
# and `now`. A card crosses an area out by its first line.
AREA_LINES: dict[str, tuple[LineKey, ...]] = {
    "alerts": ("alerts",), "match_scores": ("match_score", "match_filter"), "cvs": ("cvs",),
    "covers": ("covers",), "ats_checks": ("ats_checks",), "add_job": ("add_job",),
    "team_access": ("team_access",)}
LINED_AREAS = tuple(area for area in AREAS if area != "early_jobs")


class PricingCard(BaseModel):
    """What one card crosses out and gives apart, the operator's."""
    # Up to four of what its plan lacks, each by its first line (owner, 2026-11-17: "adding like 3-4 negatives
    # to each offer except member"): areas, in `AREAS`' order.
    crossed: Annotated[list[str], Field(max_length=4)] = []
    # Areas its plan has, given apart and marked as a bonus (owner, 2026-11-17: "the ATS check as a bonus to
    # the members plan").
    bonus: Annotated[list[str], Field(max_length=2)] = []


class PricingCards(BaseModel):
    free: PricingCard
    starter: PricingCard
    member: PricingCard

    @model_validator(mode="after")
    def _true_to_the_plans(self) -> PricingCards:
        """A card crosses out only what its plan lacks and gives as a bonus only what it has, each once: the
        plans say which (`libs.membership.PLANS`), never the operator."""
        for plan in PLANS:
            card = getattr(self, plan)
            if len(set(card.crossed)) < len(card.crossed) or len(set(card.bonus)) < len(card.bonus):
                raise ValueError(f"{plan}: each area once")
            if lacked := [area for area in card.crossed if area not in AREAS or area in PLANS[plan]]:
                raise ValueError(f"{plan} cannot cross out {lacked}: only what its plan lacks")
            if given := [area for area in card.bonus if area == "early_jobs" or area not in PLANS[plan]]:
                raise ValueError(f"{plan} cannot give {given} as a bonus: only what its plan has")
        return self


class PricingEditor(BaseModel):
    """What Admin picks from: the cards' choices as saved, and which plans tick each area's lines
    (`libs.membership.PLANS`; the others may cross them out)."""
    cards: PricingCards
    ticked_on: dict[str, list[PlanName]]


class PlanLines(BaseModel):
    """What a card says of its plan, by name, ticked and crossed out by the plans (`lines_of`)."""
    # The plan whose card is before this one, all of which this one has, said first: "Everything in Free
    # plan". None on Free's.
    everything_in: Literal["free", "starter"] | None = None
    # Ticked: how soon it sees a new job where that is sooner than the plan before it, then what it adds.
    gives: list[LineKey]
    # Given apart, marked as a bonus (`PricingCard.bonus`).
    bonus: list[LineKey] = []
    # Crossed out: what a plan after it gives and it does not.
    lacks: list[LineKey]
    # What moving up to it from Free brings, in one list, as the upgrade page says it: how soon it sees a new
    # job where that is sooner than Free, then every line of what it has, its bonus last. Never put together
    # from the cards: Member's, "Everything in" Starter's, then said a member sees new jobs after 3 days, and
    # right away (owner, 2026-11-22).
    adds: list[LineKey]


class PlansLines(BaseModel):
    free: PlanLines
    starter: PlanLines
    member: PlanLines


class Pricing(BaseModel):
    lines: PlansLines
    # How long each plan waits for a new job, in hours, 0 for none: what its `wait` line says.
    waits: dict[str, int]
    # The membership's free days for a new subscription (`libs.membership.TRIALS`); 0 is none. Starter has
    # none: its own are its `Plan.trial_days`.
    trial_days: int
    # Stripe's price, or None while Stripe is not set up or cannot be read: the card then names no price.
    plan: Plan | None
    # The Starter plan's, or None while it has no price at Stripe: its card is then not shown to visitors.
    starter: Plan | None
    # What each plan is shown as reduced from, in its currency's smallest unit; 0 or missing shows none.
    was: dict[str, int]


def cards_of(db: Database | settings.Snapshot) -> PricingCards:
    """The cards' choices as saved, or the defaults if what is saved no longer reads. A card there was none of
    when they were saved is the default one; the words saved before 2026-12-05 are not read."""
    saved = settings.get(db, "pricing_cards")
    try:
        return PricingCards.model_validate({
            name: {**default, **(saved.get(name) or {})}
            for name, default in settings.DEFAULT_PRICING_CARDS.items()})
    except (ValidationError, TypeError, AttributeError) as exc:
        logger.warning("pricing: the saved cards do not read (%s); the landing page shows the defaults", exc)
        return PricingCards.model_validate(settings.DEFAULT_PRICING_CARDS)


def lines_of(db: Database | settings.Snapshot, *, waits: dict[str, int], starter_sold: bool,
             cards: PricingCards) -> PlansLines:
    """What each card says of its plan. A paid card begins with everything in the card before it, Starter's
    once it is sold (`starter_sold`), then ticks how soon it sees a new job (`waits`) where that is sooner,
    and every line of what it adds, but what it gives as a bonus, which it shows apart; Free's ticks how soon,
    and what every account has. Each crosses out its own choice of what its plan lacks (`PricingCard.crossed`,
    three or four of the most telling, owner 2026-11-17), each by its first line, and "right away" only while
    its plan waits. Each also says what it adds to Free, for the upgrade page (`PlanLines.adds`). The members'
    chat is said only while it has a link (`members_channel_url`): what the site cannot give yet, no card
    promises or crosses out."""
    said = [area for area in LINED_AREAS if area != "team_access" or settings.get(db, "members_channel_url")]
    before = {FREE: None, STARTER: FREE, MEMBER: STARTER if starter_sold else FREE}

    def soon(plan: str) -> LineKey:
        return "wait" if waits[plan] else "now"

    def card(plan: str) -> PlanLines:
        own, under = getattr(cards, plan), before[plan]
        has = [area for area in said if area in PLANS[plan] and (under is None or area not in PLANS[under])]
        bonus = [area for area in said if area in own.bonus]
        sooner = under is None or waits[plan] < waits[under]
        return PlanLines(
            everything_in=under,
            gives=[*([soon(plan)] if sooner else []), *(EVERYONE if under is None else ()),
                   *(line for area in has if area not in bonus for line in AREA_LINES[area])],
            bonus=[line for area in bonus for line in AREA_LINES[area]],
            # Only what its plan lacks: `PricingCards` refuses a card that crosses out anything else.
            lacks=[*(["now"] if "early_jobs" in own.crossed and waits[plan] else []),
                   *(AREA_LINES[area][0] for area in said if area in own.crossed)],
            adds=[*([soon(plan)] if waits[plan] < waits[FREE] else []),
                  *(line for area in said if area in PLANS[plan] and area not in bonus
                    for line in AREA_LINES[area]),
                  *(line for area in bonus for line in AREA_LINES[area])])

    return PlansLines(**{plan: card(plan) for plan in PLANS})


def _pricing(db: Database, cards: PricingCards | None = None) -> Pricing:
    """The pricing as a visitor sees it: by the choices saved, or by these (Admin's preview, and what it
    saves)."""
    stored = settings.snapshot(db)
    was = settings.get(stored, "price_was")
    starter = billing_routes.plan(db, STARTER)
    waits = {plan: wait_hours(stored, plan) for plan in PLANS}
    return Pricing(lines=lines_of(stored, waits=waits, starter_sold=starter is not None,
                                  cards=cards or cards_of(stored)),
                   waits=waits, trial_days=trial_days(stored, MEMBER),
                   plan=billing_routes.plan(db), starter=starter,
                   # A figure only: anything else saved there shows no reduced-from price, not an error.
                   was={name: amount for name, amount in (was if isinstance(was, dict) else {}).items()
                        if isinstance(amount, int) and amount > 0})


@router.get("/pricing")
def pricing(db: Database = Depends(get_db)) -> Pricing:
    """Public: what the landing page's pricing says, before anybody has an account."""
    return _pricing(db)


@router.get("/admin/pricing")
def pricing_choices(db: Database = Depends(get_db), admin: User = Depends(require_admin)) -> PricingEditor:
    """What each card crosses out and gives apart, saved or the defaults, and which plans tick each area."""
    ticked_on = {area: [plan for plan in PLANS if area in PLANS[plan]] for area in LINED_AREAS}
    return PricingEditor(cards=cards_of(settings.snapshot(db)), ticked_on=ticked_on)


@router.post("/admin/pricing/preview")
def preview_pricing(body: PricingCards, db: Database = Depends(get_db),
                    admin: User = Depends(require_admin)) -> Pricing:
    """The cards as these choices would make them, worked out as the landing page's are, and nothing saved."""
    return _pricing(db, body)


@router.put("/admin/pricing")
def set_pricing(body: PricingCards, db: Database = Depends(get_db),
                admin: User = Depends(require_admin)) -> Pricing:
    """What each card crosses out and gives apart, saved together, as the landing page will show them."""
    settings.put(db, "pricing_cards", body.model_dump(), by=admin.email)
    audit(logger, "admin.pricing", user=admin.id)
    return _pricing(db)


class NewPrice(BaseModel):
    """A plan's price for people who join it from now on, in the smallest unit of its currency: 499 is
    4.99."""
    amount: Annotated[int, Field(gt=0, le=1_000_000)]
    # Only for a plan's first price while neither plan has one: after it, the currency the plans are sold in.
    currency: Annotated[str, Field(pattern=r"^[a-z]{3}$")] | None = None


@router.post("/admin/prices/portal")
def portal_as_the_terms_say(db: Database = Depends(get_db),
                            admin: User = Depends(require_admin)) -> dict:
    """Stripe's portal set as the Terms say it works (`billing_routes.set_portal`): what a price change does
    by itself, for a portal set by hand or never set. Before `/admin/prices/{which}`, which would read
    "portal" as a plan's name."""
    with billing_routes.admin_asks("set Stripe's portal"):
        billing_routes.set_portal(db)
    audit(logger, "admin.portal_set", user=admin.id)
    return {"status": "ok"}


@router.post("/admin/prices/{which}")
def new_price(which: Literal["member", "starter"], body: NewPrice, db: Database = Depends(get_db),
              admin: User = Depends(require_admin)) -> Pricing:
    """A new price for a plan, made at Stripe and sold from now on; people already paying keep theirs
    (`billing_routes.change_price`). The pricing as visitors now see it."""
    with billing_routes.admin_asks("change a price"):
        billing_routes.change_price(db, which, body.amount, body.currency, by=admin.email)
    return _pricing(db)

