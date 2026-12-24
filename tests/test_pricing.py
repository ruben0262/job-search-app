"""The landing page's pricing: Free, Starter and Member (owner, 2026-11-12 and 2026-11-16). What each card
says of its plan is worked out from the plans fixed in code and the settings the site reads, so it is what an
account on that plan gets, and nothing it lacks is said (owner, 2026-12-23); each card's bonus is the
operator's; every line is sent by its name and worded by the site in its reader's language (`web/src/i18n`); a
price is Stripe's and the free days the trial setting."""
from __future__ import annotations

import logging
import uuid
from itertools import pairwise

import pytest

from libs import settings
from libs.db import insert
from libs.db.models import User
from libs.membership import AREAS, PLANS

pytest.importorskip("fastapi")

from services.api.pricing_routes import AREA_LINES, EVERYONE, LINED_AREAS

ADMIN = "operator@example.com"
DEFAULTS = settings.DEFAULT_PRICING_CARDS


def said(area: str) -> list[str]:
    """An area's lines, by name, as the cards say them: none for one said on another's line (`covers`)."""
    return list(AREA_LINES.get(area, ()))


EVERY = list(EVERYONE)
MOMENT, SHARE = "now", "share"


@pytest.fixture()
def api(db, running, monkeypatch):
    monkeypatch.setenv("DISABLE_RATE_LIMIT", "1")
    monkeypatch.setenv("ADMIN_EMAILS", ADMIN)
    for name in ("STRIPE_SECRET_KEY", "STRIPE_PRICE_ID"):
        monkeypatch.delenv(name, raising=False)

    from tests.conftest import access_cookie

    operator = insert(db, User(email=ADMIN, password_hash="x", status="active"))
    ordinary = insert(db, User(email=f"{uuid.uuid4()}@example.com", password_hash="x", status="active"))

    def sign_in(http, user):
        http.cookies.set("access_token", access_cookie(db, user.id), path="/")

    # Nobody signed in, as a browser that has just opened the site: the test before may have left one.
    running.cookies.clear()
    return running, db, operator, ordinary, sign_in


def on(db, plan: str) -> User:
    """An account on this plan: nothing paid, or paying for Starter or the membership."""
    paid = {} if plan == "free" else {"subscription_status": "active", "subscription_plan": plan}
    return insert(db, User(email=f"{uuid.uuid4()}@example.com", password_hash="x", status="active", **paid))


def test_anybody_reads_the_cards_with_the_trial_before_they_have_an_account(api):
    """Public, as the landing page is. Without Stripe set up there is no price, rather than a wrong one."""
    http, db, *_ = api

    body = http.get("/pricing").json()

    assert body["waits"] == {"free": 168, "starter": 72, "member": 0}
    assert (body["trial_days"], body["plan"], body["starter"]) == (7, None, None)
    settings.put(db, "trial_days", 14)
    assert http.get("/pricing").json()["trial_days"] == 14, "the setting, not a copy of it"


def test_each_card_says_how_soon_its_plan_sees_a_job_and_only_what_it_gives(api):
    """Owner, 2026-12-23: Free one in five new jobs at once, Starter one in two with notifications and a cover
    letter for each job, Member every one at once with everything; each paid card first saying it has
    everything in the card before it, then what it adds, and the membership the ATS check apart, as a bonus
    (owner, 2026-11-17, and 2026-12-23: "offical ats checks stay inside of members bonus"). No card says
    the wait for the rest (owner, 2026-12-23: "remove the older 'Every job within 3 days' and 7 days"), and
    nothing a plan lacks is said. Starter has no price here, so Member's card follows Free's."""
    http, *_ = api

    lines = http.get("/pricing").json()["lines"]

    assert lines["free"] == {
        "everything_in": None,
        "gives": [SHARE, *EVERY],
        "bonus": [], "adds": []}
    assert lines["starter"] == {
        "everything_in": "free",
        "gives": [SHARE, *said("alerts"), *said("covers")],
        "bonus": [],
        "adds": [SHARE, *said("alerts"), *said("covers")]}
    assert lines["member"] == {
        "everything_in": "free",
        "gives": [MOMENT, *said("alerts"), *said("match_scores"), *said("cvs"), *said("covers"),
                  *said("add_job")],
        "bonus": said("ats_checks"),
        "adds": [MOMENT, *said("alerts"), *said("match_scores"), *said("cvs"), *said("covers"),
                 *said("add_job"), *said("ats_checks")]}


def test_once_starter_is_sold_member_has_everything_in_it_and_says_only_what_it_adds(api, monkeypatch):
    """Owner, 2026-11-16: "the top of the starter and member has the 'Everything in Free/Starter plan' so
    people know what we are referring to", and Starter is sold."""
    from services.api import billing_routes
    from services.api.billing_routes import Plan

    http, *_ = api
    monkeypatch.setattr(billing_routes, "plan", lambda db, which="member": Plan(
        amount=299 if which == "starter" else 499, currency="gbp", interval="month", interval_count=1,
        trial_days=7))

    lines = http.get("/pricing").json()["lines"]

    assert (lines["starter"]["everything_in"], lines["member"]["everything_in"]) == ("free", "starter")
    assert lines["member"]["gives"] == [MOMENT, *said("match_scores"), *said("cvs"), *said("add_job")]
    assert lines["member"]["bonus"] == said("ats_checks")
    # A better plan never says fewer lines than the one before it (owner, 2026-12-23: "ideally the more on the
    # better plans"): Free once said seven against Starter's five.
    counts = [bool(card["everything_in"]) + len(card["gives"]) + len(card["bonus"])
              for card in (lines["free"], lines["starter"], lines["member"])]
    assert all(better >= before for before, better in pairwise(counts)), counts


def test_how_soon_each_card_says_follows_the_shares_and_waits_set_in_admin(api):
    """How many new jobs reach each plan at once, and whether it waits for the rest, are the operator's, and
    the cards say them as they are set: never typed into the words."""
    http, db, *_ = api

    settings.put(db, "free_one_in", 4)
    settings.put(db, "starter_one_in", 3)
    body = http.get("/pricing").json()
    lines = body["lines"]
    assert lines["free"]["gives"][0] == lines["starter"]["gives"][0] == SHARE
    assert body["shares"] == {"free": 4, "starter": 3, "member": 1}, "each card's own share, as set"
    assert lines["member"]["gives"][0] == MOMENT

    # A share of every new job, or no wait for the rest, is every job the moment it is found.
    settings.put(db, "starter_one_in", 1)
    assert http.get("/pricing").json()["lines"]["starter"]["gives"][0] == MOMENT
    # None at once: Free's card says nothing of how soon, rather than a share it does not get.
    settings.put(db, "free_one_in", 0)
    assert http.get("/pricing").json()["lines"]["free"]["gives"] == EVERY

    # Nobody waits: Free's card says every job comes the moment it is found, and the cards after it have it in
    # "Everything in" and do not say it again.
    settings.put(db, "starter_delay_hours", 0)
    settings.put(db, "free_delay_hours", 0)
    lines = http.get("/pricing").json()["lines"]
    assert lines["free"]["gives"][0] == MOMENT
    assert MOMENT not in lines["starter"]["gives"] + lines["member"]["gives"]


def test_the_member_card_promises_the_members_chat_only_while_it_has_a_link(api):
    """Owner, 2026-11-16: direct access to the people who build the site is a member's, and never promised
    while there is nothing to open."""
    http, db, *_ = api
    [chat] = said("team_access")
    said_now = http.get("/pricing").json()["lines"].values()
    assert not any(chat in lines["gives"] + lines["adds"] for lines in said_now)

    settings.put(db, "members_channel_url", "https://chat.example.com/mahoraga-members")
    lines = http.get("/pricing").json()["lines"]
    assert chat in lines["member"]["gives"]


def ticked(lines: dict, plan: str) -> list[str]:
    """Everything a card ticks, its bonus too, counting "Everything in" the card before it as that card's
    ticks."""
    before = lines[plan]["everything_in"]
    return [*(ticked(lines, before) if before else []), *lines[plan]["gives"], *lines[plan]["bonus"]]


# Each wait with Starter sold and not, which decide between them what a card says of how soon; the chat's link
# changes one line whatever they are, so it is set in half of them, once with each.
@pytest.mark.parametrize(("waits", "sold", "channel"), [
    ((168, 72), False, ""), ((168, 72), True, "https://chat.example.com/mahoraga-members"),
    ((120, 0), False, "https://chat.example.com/mahoraga-members"), ((120, 0), True, ""),
    ((0, 0), False, ""), ((0, 0), True, "https://chat.example.com/mahoraga-members")])
def test_what_each_card_promises_is_what_an_account_on_that_plan_gets(api, monkeypatch, channel, waits, sold):
    """The cards and the site ask the same plans: an account on each plan has every area its card ticks,
    "Everything in" and the bonus included, and every line of each, and nothing else; and it sees new jobs at
    once exactly when its card says so. A card that promised an area its plan does not give, or left out one
    it does, fails here."""
    from libs.membership import arrival_of, has
    from services.api import billing_routes
    from services.api.billing_routes import Plan

    http, db, *_ = api
    if sold:
        monkeypatch.setattr(billing_routes, "plan", lambda db, which="member": Plan(
            amount=299, currency="gbp", interval="month", interval_count=1, trial_days=7))
    settings.put(db, "members_channel_url", channel)
    settings.put(db, "free_delay_hours", waits[0])
    settings.put(db, "starter_delay_hours", waits[1])
    body = http.get("/pricing").json()
    lines = body["lines"]

    for plan in ("free", "starter", "member"):
        account, gives = on(db, plan), ticked(lines, plan)
        for area in AREAS:
            if area == "early_jobs":
                assert (MOMENT in gives) == (arrival_of(db, account.id).wait == 0), plan
                continue
            held = has(db, account.id, area)
            shown = area != "team_access" or bool(channel)
            for words in said(area):
                assert (words in gives) == (held and shown), (plan, area)
        assert all(line in gives for line in EVERY), f"every account has these, {plan} too"


@pytest.mark.parametrize("sold", [False, True])
@pytest.mark.parametrize("waits", [(168, 72), (120, 0), (0, 0)])
def test_what_moving_up_from_free_adds_is_what_that_plan_has_and_free_does_not(api, monkeypatch, waits, sold):
    """The upgrade page's list for a plan (`adds`): how soon it sees a new job, said once and only where it is
    sooner than Free's, then every line of what the plan has, each once, its bonus last. Put
    together from the cards, Member's ("Everything in Starter plan" once Starter is sold) said a member sees
    new jobs after 3 days, and right away (owner, 2026-11-22: "which is not true but it appears")."""
    from libs.membership import arrival_of, has
    from services.api import billing_routes
    from services.api.billing_routes import Plan

    http, db, *_ = api
    if sold:
        monkeypatch.setattr(billing_routes, "plan", lambda db, which="member": Plan(
            amount=299, currency="gbp", interval="month", interval_count=1, trial_days=7))
    settings.put(db, "members_channel_url", "")
    settings.put(db, "free_delay_hours", waits[0])
    settings.put(db, "starter_delay_hours", waits[1])
    body = http.get("/pricing").json()
    lines = body["lines"]

    assert lines["free"]["adds"] == [], "Free adds nothing to itself"
    for plan in ("starter", "member"):
        account, adds = on(db, plan), lines[plan]["adds"]
        wait = arrival_of(db, account.id).wait
        soon = [line for line in adds if line in (MOMENT, SHARE)]
        # One in two new jobs is more than Free's one in five; no wait is every one of them.
        assert soon == ([MOMENT if not wait else SHARE] if waits[0] else []), (plan, "once, or never")
        assert body["waits"][plan] == wait, (plan, "its own wait, never the one before's")
        held = [area for area in AREAS[1:] if area != "team_access" and has(db, account.id, area)]
        for area in AREAS[1:]:
            for words in said(area):
                assert adds.count(words) == (area in held), (plan, area)
        assert len(adds) == len(soon) + sum(len(said(area)) for area in held), (plan, "nothing else")
    assert lines["member"]["adds"][-len(said("ats_checks")):] == said("ats_checks"), "the bonus last"


def test_the_ats_check_is_promised_only_where_documents_are_made():
    """Owner, 2026-11-16: the ATS check is a line of its own, "because we do use them in the backend for cv
    and cover checks". Nothing asks for it by name: every CV and cover letter is checked as it is made
    (`services.docgen.pdf.inspect_pdf`). So no plan has it without making one, or a card would promise a check
    nobody gets. A plan may make one and not say it: Starter's letters (owner, 2026-12-23: "there is ATS check
    in there which is fine for now, but i won't say it")."""
    for plan, areas in PLANS.items():
        assert "ats_checks" not in areas or "cvs" in areas or "covers" in areas, plan


def test_nobody_else_can_change_it(api):
    http, _, _, ordinary, sign_in = api
    sign_in(http, ordinary)

    assert http.put("/admin/pricing", json=DEFAULTS).status_code == 404
    assert http.get("/admin/pricing").status_code == 404
    assert http.post("/admin/pricing/preview", json=DEFAULTS).status_code == 404


def test_saved_cards_that_no_longer_read_are_the_defaults_and_the_log_says_so(api, caplog):
    """Saved some other way: the page shows the defaults, never an error."""
    http, db, *_ = api
    settings.put(db, "pricing_cards", {"member": {"bonus": "not a list"}})

    with caplog.at_level(logging.WARNING, logger="services.api.pricing_routes"):
        body = http.get("/pricing").json()

    assert body["lines"]["member"]["bonus"] == said("ats_checks")
    assert "the saved cards do not read" in caplog.text


def test_cards_saved_before_keep_their_bonus_and_nothing_else_they_held_is_read(api):
    """Saved on the live site before 2026-12-05, a card held its words too (`name`, `button`, ...), typed in
    English in Admin, and before 2026-12-23 what it crossed out (`crossed`): its bonus stays the operator's,
    the words are the site's, in its reader's language, and nothing a plan lacks is said any more."""
    http, db, *_ = api
    worded = {"name": "Free", "highlight": "", "button": "Start free", "note": "No card needed."}
    settings.put(db, "pricing_cards", {"free": {**worded, "crossed": ["alerts"], "bonus": []},
                                       "member": {"crossed": [], "bonus": ["add_job"]}})

    body = http.get("/pricing").json()

    assert body["lines"]["member"]["bonus"] == said("add_job")
    assert all(set(lines) == {"everything_in", "gives", "bonus", "adds"} for lines in body["lines"].values())
    assert "cards" not in body and "Start free" not in str(body)


def test_the_price_is_the_one_the_payment_form_charges(api, monkeypatch):
    """Stripe's, through the function the form reads it with, never a number typed into the card."""
    from services.api import billing_routes
    from services.api.billing_routes import Plan

    http, *_ = api
    stripe = Plan(amount=499, currency="gbp", interval="month", interval_count=1, trial_days=7)
    monkeypatch.setattr(billing_routes, "plan",
                        lambda db, which="member": stripe if which == "member" else None)

    body = http.get("/pricing").json()
    assert body["plan"] == stripe.model_dump()
    assert body["starter"] is None, "no Starter plan to offer until it has a price at Stripe"


def test_each_price_is_shown_reduced_from_the_operators_figure_and_nothing_else(api):
    """Owner, 2026-11-16: the crossed-out price is the operator's figure, and anything saved there that is not
    a price shows none rather than breaking the page."""
    http, db, *_ = api
    figures = settings.DEFAULT_PRICE_WAS
    assert figures and http.get("/pricing").json()["was"] == figures

    settings.put(db, "price_was", {"member": 0, "starter": "a lot"})
    assert http.get("/pricing").json()["was"] == {}


def test_an_admin_picks_what_each_card_gives_as_a_bonus(api):
    """Owner, 2026-11-17: a bonus, "people tend to react to them great". Which it is is the operator's, in
    Admin; each is said by its area's own lines, in the order the cards always say them."""
    http, _, operator, _, sign_in = api
    sign_in(http, operator)
    picked = {**DEFAULTS, "member": {**DEFAULTS["member"], "bonus": ["add_job", "ats_checks"]}}

    assert http.put("/admin/pricing", json=picked).status_code == 200
    http.cookies.clear()
    lines = http.get("/pricing").json()["lines"]

    assert lines["member"]["bonus"] == [*said("ats_checks"), *said("add_job")]
    assert not set(lines["member"]["gives"]) & set(lines["member"]["bonus"]), "a bonus is not ticked again"


@pytest.mark.parametrize(("plan", "change"), [
    ("member", {"bonus": ["cvs", "covers", "add_job"]}),
    ("member", {"bonus": ["free_lunch"]}),
    ("member", {"bonus": ["cvs", "cvs"]}),
    ("starter", {"bonus": ["cvs"]}),
    ("member", {"bonus": ["early_jobs"]}),
    # Starter's letters are checked, but its card does not say so (owner, 2026-12-23: "i won't say it").
    ("starter", {"bonus": ["ats_checks"]}),
])
def test_a_card_that_would_say_what_its_plan_does_not_keep_is_refused_and_nothing_saved(api, plan, change):
    """At most two given apart, each a thing its plan has, once, and never how soon, which every card says by
    itself: or a card would give what an account on it does not get."""
    http, db, operator, _, sign_in = api
    sign_in(http, operator)

    unfit = {**DEFAULTS, plan: {**DEFAULTS[plan], **change}}
    assert http.put("/admin/pricing", json=unfit).status_code == 422
    assert settings.get(db, "pricing_cards") == DEFAULTS


def test_admin_shows_each_cards_choices_and_where_each_area_is_ticked(api):
    """Before anything is saved, Admin has every card's choices and says which plans tick each area."""
    http, _, operator, _, sign_in = api
    sign_in(http, operator)

    body = http.get("/admin/pricing").json()

    assert body["cards"] == DEFAULTS
    assert body["ticked_on"]["alerts"] == ["starter", "member"]
    assert body["ticked_on"]["ats_checks"] == ["member"]
    assert "early_jobs" not in body["ticked_on"], "said by the share and now lines"


def test_every_paid_area_is_said_by_lines_of_its_own():
    """A paid area with no line would be given by a plan and promised by no card."""
    assert set(AREA_LINES) == set(LINED_AREAS)
    assert all(AREA_LINES[area] for area in LINED_AREAS)


def test_the_preview_shows_the_choices_and_saves_nothing(api):
    http, db, operator, _, sign_in = api
    sign_in(http, operator)
    asked = {**DEFAULTS, "member": {**DEFAULTS["member"], "bonus": ["add_job"]}}

    preview = http.post("/admin/pricing/preview", json=asked).json()

    assert preview["lines"]["member"]["bonus"] == said("add_job")
    assert http.get("/pricing").json()["lines"]["member"]["bonus"] == said("ats_checks")
    assert settings.get(db, "pricing_cards") == DEFAULTS


