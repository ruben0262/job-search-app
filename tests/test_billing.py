"""The membership (owner, 2026-11-11 and 2026-11-12): what it adds over the free plan, and what Stripe's
answers do to that.

Stripe is faked at the network, under the real SDK, so what is asserted is what the site sends Stripe and
what it makes of Stripe's answers, in the shapes Stripe's API has now: a subscription's period end on its
item (2025-03-31), the `elements` form drawn by the site itself. Webhooks are signed as Stripe signs them,
with the endpoint's secret.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import time
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, parse_qsl, urlsplit

import httpx
import pytest

from libs import settings
from libs.db import get, insert, now
from libs.db.models import Alert, CorpusJob, QueueJob, User, UserConfig, UserNotification
from libs.db.models.tenant import record_state
from tests.conftest import agreed

stripe = pytest.importorskip("stripe")
pytest.importorskip("fastapi")

ADMIN = "operator@example.com"
SECRET = "whsec_test_endpoint"
DAY = 86_400


def price_of(price: str) -> dict:
    """A price as Stripe answers it, on the product named by its id's second word: "price_starter" and
    "price_starter_2027" are two prices of one product, as a plan's price is changed at Stripe. A price of
    2027 costs more."""
    return {"id": price, "object": "price", "product": f"prod_{price.split('_')[1]}",
            "unit_amount": 1299 if price.endswith("_2027") else 999,
            "currency": "eur", "recurring": {"interval": "month", "interval_count": 1}}


class FakeStripe(stripe.HTTPClient):
    """Stripe's API as this site uses it, in memory: everything it was sent, and answers in Stripe's
    shapes."""

    name = "fake-stripe"

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[tuple[str, str, dict]] = []
        self.customers: dict[str, dict] = {}
        self.subscriptions: list[dict] = []
        self.invoices: list[dict] = []
        self.sessions: dict[str, dict] = {}
        # Customers these keys never made: test mode's, asked with live keys.
        self.gone: set[str] = set()
        # Payment forms Stripe's list still says are open a moment after they ended.
        self.lagging: set[str] = set()
        self.down = False
        # Prices made through the API (any other id is `price_of`'s), and ids this account has no price for.
        self.prices: dict[str, dict] = {}
        self.missing: set[str] = set()
        self.products: list[dict] = []
        # The account's portal, activated at Stripe, as every portal page opens it: its features as last set.
        self.portal: dict | None = {"id": "bpc_1", "object": "billing_portal.configuration",
                                    "is_default": True}
        self.coupons: dict[str, dict] = {}
        self.codes: dict[str, dict] = {}
        self.refunds: list[dict] = []
        self.disputes: list[dict] = []
        # Codes Stripe refuses in a payment form, though its list has them: used up a moment ago.
        self.used_up: set[str] = set()

    def book(self, subscription: dict, price: str) -> None:
        """The switch Stripe's portal books for the end of the month: a schedule of two steps, the price now
        and then this one, on the subscription until that day (read in the sandbox, 2026-12-17)."""
        held = subscription["items"]["data"][0]
        ends = held["current_period_end"]
        subscription["schedule"] = {
            "id": f"sub_sched_{subscription['id']}", "object": "subscription_schedule", "status": "active",
            "end_behavior": "release", "phases": [
                {"start_date": subscription["created"], "end_date": ends,
                 "items": [{"price": held["price"]["id"]}]},
                {"start_date": ends, "end_date": ends, "items": [{"price": price}]}]}

    def subscribe(self, customer: str, status: str, *, period_end: int | None = None,
                  trial_end: int | None = None, cancel_at: int | None = None, ended_at: int | None = None,
                  invoice: dict | None = None, created: int | None = None,
                  price: str = "price_test") -> dict:
        """A subscription as Stripe holds it once a payment form has finished, for the plan of that price."""
        subscription = {
            "id": f"sub_{len(self.subscriptions) + 1}", "object": "subscription", "customer": customer,
            "status": status, "created": created or int(time.time()) + len(self.subscriptions),
            "currency": "eur",
            "trial_end": trial_end, "cancel_at": cancel_at, "cancel_at_period_end": cancel_at is not None,
            "ended_at": ended_at, "latest_invoice": invoice, "pause_collection": None, "metadata": {},
            "schedule": None,
            "items": {"object": "list", "url": "/v1/subscription_items", "has_more": False, "data": [
                {"id": "si_1", "object": "subscription_item", "current_period_end": period_end,
                 "price": price_of(price)}]},
        }
        self.subscriptions.append(subscription)
        return subscription

    def bill(self, subscription: dict, status: str = "open") -> dict:
        """An invoice of theirs: "open" is one Stripe is still trying to take."""
        invoice = {"id": f"in_{len(self.invoices) + 1}", "object": "invoice", "status": status,
                   "customer": subscription["customer"], "subscription": subscription["id"],
                   "amount_due": 999}
        self.invoices.append(invoice)
        return invoice

    def request(self, method, url, headers, post_data=None, *, _usage=None):  # noqa: PLR0911, PLR0912 - one per endpoint
        parts = urlsplit(url)
        params = dict(parse_qsl(post_data or parts.query, keep_blank_values=True))
        method, path = method.upper(), parts.path
        self.sent.append((method, path, params))
        if self.down:
            return _answer(500, {"error": {"type": "api_error", "message": "Stripe is having a moment"}})
        if params.get("customer") in self.gone:
            return _answer(400, {"error": {"type": "invalid_request_error", "code": "resource_missing",
                                           "param": "customer",
                                           "message": f"No such customer: '{params['customer']}'"}})
        if (method, path) == ("POST", "/v1/customers"):
            made = {"id": f"cus_{len(self.customers) + 1}", "object": "customer",
                    "email": params.get("email"), "metadata": _metadata({}, params)}
            self.customers[made["id"]] = made
            return _answer(200, made)
        if method == "POST" and (found := re.fullmatch(r"/v1/customers/(\w+)", path)):
            _metadata(self.customers[found[1]]["metadata"], params)
            return _answer(200, self.customers[found[1]])
        if method == "DELETE" and (found := re.fullmatch(r"/v1/customers/(\w+)", path)):
            if found[1] not in self.customers:
                return _answer(404, {"error": {"type": "invalid_request_error", "code": "resource_missing",
                                               "message": f"No such customer: '{found[1]}'"}})
            del self.customers[found[1]]
            for each in self.subscriptions:
                if each["customer"] == found[1] and each["status"] not in ("canceled", "incomplete_expired"):
                    each.update(status="canceled", ended_at=int(time.time()))
            return _answer(200, {"id": found[1], "object": "customer", "deleted": True})
        if (method, path) == ("GET", "/v1/subscriptions"):
            # A schedule whole only where it is asked for (`expand`), and its id otherwise, as Stripe does.
            whole = "data.schedule" in params.values()
            return _list("/v1/subscriptions", [
                each if whole else {**each, "schedule": each["schedule"] and each["schedule"]["id"]}
                for each in self.subscriptions if each["customer"] == params.get("customer")])
        if method == "GET" and (found := re.fullmatch(r"/v1/subscriptions/(\w+)", path)):
            [subscription] = [each for each in self.subscriptions if each["id"] == found[1]]
            return _answer(200, {**subscription,
                                 "schedule": subscription["schedule"] and subscription["schedule"]["id"]})
        if method == "POST" and (found := re.fullmatch(r"/v1/subscription_schedules/(\w+)/release", path)):
            [subscription] = [each for each in self.subscriptions
                              if each["schedule"] and each["schedule"]["id"] == found[1]]
            released, subscription["schedule"] = {**subscription["schedule"], "status": "released"}, None
            return _answer(200, released)
        if method == "POST" and (found := re.fullmatch(r"/v1/subscriptions/(\w+)", path)):
            [subscription] = [each for each in self.subscriptions if each["id"] == found[1]]
            # Stripe's own encoding: a nested value as `[behavior]`, and "" to unset it.
            if "pause_collection[behavior]" in params:
                subscription["pause_collection"] = {"behavior": params["pause_collection[behavior]"]}
            elif params.get("pause_collection") == "":
                subscription["pause_collection"] = None
            _metadata(subscription["metadata"], params)
            return _answer(200, subscription)
        if (method, path) == ("GET", "/v1/invoices"):
            if "subscription" not in params:
                return _list("/v1/invoices", [
                    each for each in self.invoices if each["status"] == params.get("status")
                    and int(params["created[gte]"]) <= each.get("created", 0) < int(params["created[lt]"])])
            return _list("/v1/invoices", [each for each in self.invoices
                                          if each["subscription"] == params.get("subscription")
                                          and each["status"] == params.get("status")])
        if method == "POST" and (found := re.fullmatch(r"/v1/invoices/(\w+)/void", path)):
            [invoice] = [each for each in self.invoices if each["id"] == found[1]]
            invoice["status"] = "void"
            return _answer(200, invoice)
        if (method, path) == ("GET", "/v1/checkout/sessions"):
            return _list("/v1/checkout/sessions", [
                each for each in self.sessions.values()
                if each["customer"] == params.get("customer")
                and (each["status"] == params.get("status") or each["id"] in self.lagging)])
        if method == "POST" and (found := re.fullmatch(r"/v1/checkout/sessions/(\w+)/expire", path)):
            if self.sessions[found[1]]["status"] != "open":
                return _answer(400, {"error": {"type": "invalid_request_error", "message": (
                    'Only Checkout Sessions with a status in ["open"] can be expired. This Checkout Session '
                    f"has a status of `{self.sessions[found[1]]['status']}`.")}})
            self.sessions[found[1]]["status"] = "expired"
            return _answer(200, self.sessions[found[1]])
        if (method, path) == ("POST", "/v1/checkout/sessions"):
            if params.get("discounts[0][promotion_code]") in self.used_up:
                return _answer(400, {"error": {"type": "invalid_request_error",
                                               "message": "This promotion code is inactive."}})
            if "discounts[0][promotion_code]" in params and "allow_promotion_codes" in params:
                return _answer(400, {"error": {"type": "invalid_request_error", "message": (
                    "You may only specify one of these parameters: allow_promotion_codes, discounts.")}})
            made = {"id": f"cs_{len(self.sessions) + 1}", "object": "checkout.session", "status": "open",
                    "customer": params.get("customer"), "ui_mode": params.get("ui_mode")}
            made["client_secret"] = f"{made['id']}_secret"
            self.sessions[made["id"]] = made
            return _answer(200, made)
        if (method, path) == ("POST", "/v1/billing_portal/sessions"):
            return _answer(200, {"id": "bps_1", "object": "billing_portal.session",
                                 "customer": params.get("customer"), "return_url": params.get("return_url"),
                                 "url": "https://billing.stripe.com/p/session/test_1"})
        if (answer := self._catalogue(method, path, params)) is not None:
            return answer
        raise AssertionError(f"the site asked Stripe for something this fake does not know: {method} {path}")

    def _catalogue(self, method: str, path: str, params: dict):  # noqa: PLR0911, PLR0912 - one per endpoint
        """Prices, products, the portal's settings, codes, refunds and disputes; None for anything else."""
        if method == "GET" and (found := re.fullmatch(r"/v1/prices/(\w+)", path)):
            if found[1] in self.missing:
                return _answer(404, {"error": {"type": "invalid_request_error", "code": "resource_missing",
                                               "message": f"No such price: '{found[1]}'"}})
            return _answer(200, self.prices.get(found[1]) or price_of(found[1]))
        if (method, path) == ("POST", "/v1/prices"):
            made = {"id": f"price_made_{len(self.prices) + 1}", "object": "price", "active": True,
                    "product": params["product"], "unit_amount": int(params["unit_amount"]),
                    "currency": params["currency"], "metadata": _metadata({}, params),
                    "recurring": {"interval": params["recurring[interval]"],
                                  "interval_count": int(params["recurring[interval_count]"])}}
            self.prices[made["id"]] = made
            return _answer(200, made)
        if method == "POST" and (found := re.fullmatch(r"/v1/prices/(\w+)", path)):
            held = self.prices.setdefault(found[1], price_of(found[1]))
            held["active"] = params.get("active") != "false"
            return _answer(200, held)
        if (method, path) == ("POST", "/v1/products"):
            made = {"id": f"prod_made_{len(self.products) + 1}", "object": "product", "name": params["name"],
                    "metadata": _metadata({}, params)}
            self.products.append(made)
            return _answer(200, made)
        if (method, path) == ("GET", "/v1/billing_portal/configurations"):
            return _list("/v1/billing_portal/configurations", [self.portal] if self.portal else [])
        if method == "POST" and self.portal and path.endswith(f"/configurations/{self.portal['id']}"):
            self.portal["features"] = {key: value for key, value in params.items()
                                       if key.startswith("features")}
            return _answer(200, self.portal)
        if (method, path) == ("POST", "/v1/coupons"):
            made = {"id": f"co_{len(self.coupons) + 1}", "object": "coupon", "name": params.get("name"),
                    "percent_off": float(params["percent_off"]), "duration": params["duration"],
                    "duration_in_months": int(params["duration_in_months"])
                    if "duration_in_months" in params else None,
                    "applies_to": {"products": [value for key, value in sorted(params.items())
                                                if key.startswith("applies_to[products]")]},
                    "metadata": _metadata({}, params)}
            self.coupons[made["id"]] = made
            return _answer(200, made)
        if (method, path) == ("POST", "/v1/promotion_codes"):
            if any(each["code"] == params["code"] and each["active"] for each in self.codes.values()):
                return _answer(400, {"error": {"type": "invalid_request_error", "message": (
                    "An active promotion code with `code: " + params["code"] + "` already exists.")}})
            made = {"id": f"promo_{len(self.codes) + 1}", "object": "promotion_code", "active": True,
                    "code": params["code"], "created": int(time.time()), "customer": None,
                    "expires_at": int(params["expires_at"]) if "expires_at" in params else None,
                    "max_redemptions": int(params["max_redemptions"])
                    if "max_redemptions" in params else None,
                    "metadata": _metadata({}, params), "times_redeemed": 0,
                    "promotion": {"type": "coupon", "coupon": self.coupons[params["promotion[coupon]"]]},
                    "restrictions": {"first_time_transaction":
                                     params.get("restrictions[first_time_transaction]") == "true"}}
            self.codes[made["id"]] = made
            return _answer(200, made)
        if (method, path) == ("GET", "/v1/promotion_codes"):
            return _list("/v1/promotion_codes", sorted(
                (each for each in self.codes.values() if params.get("code") in (None, each["code"])
                 and params.get("active") in (None, str(each["active"]).lower())),
                key=lambda each: each["id"], reverse=True))
        if method in ("GET", "POST") and (found := re.fullmatch(r"/v1/promotion_codes/(\w+)", path)):
            if "active" in params:
                self.codes[found[1]]["active"] = params["active"] == "true"
            return _answer(200, self.codes[found[1]])
        if (method, path) == ("GET", "/v1/refunds"):
            return _list("/v1/refunds", self.refunds)
        if (method, path) == ("GET", "/v1/disputes"):
            return _list("/v1/disputes", self.disputes)
        return None

    def close(self) -> None:
        pass

    def calls(self, method: str, path: str) -> list[dict]:
        return [params for sent_method, sent_path, params in self.sent
                if (sent_method, sent_path) == (method, path)]


def _metadata(held: dict, params: dict) -> dict:
    """Metadata as Stripe takes it, `metadata[key]=value`, with "" taking a key off: `held` changed by it."""
    for key, value in params.items():
        if key.startswith("metadata[") and key.endswith("]"):
            if value == "":
                held.pop(key[len("metadata["):-1], None)
            else:
                held[key[len("metadata["):-1]] = value
    return held


def _answer(code: int, body: dict):
    return json.dumps(body), code, {"request-id": "req_test"}


def _list(url: str, rows: list[dict]):
    return _answer(200, {"object": "list", "url": url, "has_more": False, "data": rows})


def paid(amount: int, at: int) -> dict:
    """A subscription's latest invoice, paid."""
    return {"id": f"in_{at}", "object": "invoice", "status": "paid", "amount_paid": amount, "currency": "eur",
            "status_transitions": {"paid_at": at, "finalized_at": at}}


@pytest.fixture()
def fake(db, monkeypatch):
    """Stripe faked, the membership sold at "price_test" and Starter not sold, as Admin keeps the prices."""
    from services.api import billing_routes

    fake = FakeStripe()
    client = stripe.StripeClient("sk_test_fake", http_client=fake, max_network_retries=0)
    monkeypatch.setattr(billing_routes, "_stripe", lambda: client)
    billing_routes._price.cache_clear()
    for name, value in {"STRIPE_SECRET_KEY": "sk_test_fake", "STRIPE_PUBLISHABLE_KEY": "pk_test_fake",
                        "STRIPE_WEBHOOK_SECRET": SECRET}.items():
        monkeypatch.setenv(name, value)
    sell(db, member="price_test")
    yield fake
    billing_routes._price.cache_clear()


def sell(db, **prices: str | None) -> None:
    """The plans sold at these prices, as Admin keeps them: None stops selling one."""
    held = {**(settings.get(db, "stripe_prices") or {}), **prices}
    settings.put(db, "stripe_prices", {plan: price for plan, price in held.items() if price})


@pytest.fixture()
def http(db, fake, running, monkeypatch):
    monkeypatch.setenv("DISABLE_RATE_LIMIT", "1")
    monkeypatch.setenv("ADMIN_EMAILS", ADMIN)
    monkeypatch.setenv("PUBLIC_URL", "https://jobs.example")
    # Nobody signed in, as a browser that has just opened the site: the test before may have left one.
    running.cookies.clear()
    return running


def person(db, **fields) -> User:
    """Somebody who signed up and confirmed their email: no membership unless one is given."""
    return insert(db, User(email=fields.pop("email", f"{uuid.uuid4().hex[:12]}@example.com"),
                           password_hash=fields.pop("password_hash", "x"),
                           status=fields.pop("status", "active"), active=True, **{**agreed(), **fields}))


def sign_in(http, user: User) -> None:
    from libs.db import database
    from tests.conftest import access_cookie
    http.cookies.set("access_token", access_cookie(database(), user.id), path="/")


def deliver(http, kind: str, obj: dict, *, secret: str = SECRET, at: int | None = None):
    """An event as Stripe sends one: signed over the timestamp and the exact body, with the endpoint's
    secret."""
    body = json.dumps({"id": f"evt_{uuid.uuid4().hex[:12]}", "object": "event", "type": kind,
                       "api_version": "2026-10-28.endive", "created": int(time.time()), "livemode": False,
                       "data": {"object": obj}, "pending_webhooks": 1})
    stamp = at or int(time.time())
    signature = hmac.new(secret.encode(), f"{stamp}.{body}".encode(), hashlib.sha256).hexdigest()
    return http.post("/billing/webhook", content=body,
                     headers={"Stripe-Signature": f"t={stamp},v1={signature}",
                              "Content-Type": "application/json"})


# A stored config as accounts have them: their words, and a country, which a posting naming none passes.
CONFIG = {"sections": [{"platform": "all", "keywords": ["backend engineer", "golang", "postgres"],
                        "locations": ["germany"]}], "languages": ["en"]}


def searching(db, **fields) -> User:
    """Somebody whose search is set up, so the Jobs page lists their jobs."""
    user = person(db, full_name="Alice Example", onboarding_completed_at=now(), **fields)
    insert(db, UserConfig(user_id=user.id, config=CONFIG, schema_version=2))
    return user


def posting(days_ago: float, lot: float | None = 0.99) -> CorpusJob:
    """A job for those words, found and read that long ago. `lot` is the number it was given as it was stored,
    which says whose share of the new jobs it is in (`libs.membership.Arrival`): in no plan's, unless a test
    gives it one that is (under a fifth for Free's, under a half for Starter's), or none, as a job stored
    before the shares has."""
    at = now() - timedelta(days=days_ago)
    return CorpusJob(url=f"https://example.com/{uuid.uuid4()}", source="test", title="Backend Engineer",
                     description="we build things", first_seen_at=at, described_at=at, lot=lot)


def listed(http, query: str = "") -> set[int]:
    return {job["id"] for job in http.get(f"/feed{query}").json()["jobs"]}


def is_member(http) -> bool:
    return http.get("/billing").json()["member"]


# What turns an alert on: Telegram's three steps and a browser's subscription, and a test of each (the daily
# email is a field of `PATCH /account`, asked below). Each is a plan's with alerts; turning one off is
# anybody's.
ALERTS_ON = {"PUT /telegram/bot", "POST /telegram/check", "POST /telegram/test", "POST /push/subscribe",
             "POST /push/test", "POST /alerts"}


def test_a_free_account_reaches_every_page_of_the_site(db, http, monkeypatch):
    """The site is everybody's (owner, 2026-11-12: "users get to see the whole site for free"), checked
    across the whole API: no page answers a free account 402 but what turns an alert on, which is Starter's
    and a member's (owner, 2026-11-16), and making a document and bringing a job in by its link, which need a
    body to be asked at all and are asked in the tests below."""
    from libs.secrets import generate_key
    from services.api.app import app

    # The pages that hold a credential build their store first, and it needs the platform key.
    monkeypatch.setenv("SECRETS_KEK", generate_key())
    sign_in(http, searching(db))
    asked, closed = 0, set()
    for path, operations in app.openapi()["paths"].items():
        # Signing in and out would end the session the walk is made in.
        if path.startswith("/auth/"):
            continue
        concrete = re.sub(r"\{(\w+)\}", lambda name: str(uuid.uuid4()) if "user" in name[1]
                          else {"kind": "cv", "mark": "applied"}.get(name[1], "1"), path)
        for method in operations:
            asked += 1
            if http.request(method.upper(), concrete).status_code == 402:
                closed.add(f"{method.upper()} {path}")
    assert closed == ALERTS_ON, f"closed to a free account: {closed}"
    # The walk reached the site, not a handful of it.
    assert asked >= 60


def test_a_free_account_makes_no_documents_and_is_told_where_the_membership_is(db, http):
    """Owner, 2026-11-12: "no option to make a cv or cover either". The bell says it too, linking to the
    membership; a member's press goes on to the document's own checks."""
    job = insert(db, posting(8))
    free = searching(db)
    sign_in(http, free)

    answer = http.post("/documents/build", json={"job_id": job.id, "kind": "cv", "mode": "ai"})
    assert answer.status_code == 402
    [note] = db[UserNotification.COLLECTION].find({"user_id": free.id})
    assert (note["event"], note["url"]) == ("document.needs_membership", "/upgrade")

    sign_in(http, searching(db, subscription_status="trialing"))
    pressed = http.post("/documents/build", json={"job_id": job.id, "kind": "cv", "mode": "ai"})
    assert pressed.status_code != 402


STARTER_PRICE = "price_starter"


def on_starter(db, **fields) -> User:
    """Somebody paying for the Starter plan, their search set up."""
    return searching(db, subscription_status="active", subscription_plan="starter", **fields)


CHAT = "https://chat.example.com/mahoraga-members"
EVERYTHING = ["early_jobs", "alerts", "match_scores", "cvs", "covers", "ats_checks", "add_job", "team_access"]


def test_each_plan_gives_what_it_includes_and_refuses_the_rest(db, http, monkeypatch):
    """Owner, 2026-11-16, the three plans "from now on", and 2026-12-23, a share of the new jobs at once.
    Free: one new job in five at once and the rest once 7 days old, and the rest of the site. Starter:
    everything in Free, one new job in two at once and the rest once 3 days old, alerts, match scores and
    cover letters. Member: everything in Starter, each job the moment it is found, CVs, a job added by its
    link and the members' chat. Every page and route gives a plan exactly that, and refuses the rest."""
    from libs.membership import has
    from libs.secrets import generate_key

    monkeypatch.setenv("SECRETS_KEK", generate_key())
    settings.put(db, "members_channel_url", CHAT)
    # Three found yesterday, in Free's share, in Starter's and in nobody's, and two older in nobody's.
    found = {name: insert(db, posting(days, lot)).id for name, days, lot in (
        ("one in five", 1, 0.1), ("one in two", 1, 0.3), ("new", 1, 0.9), ("three days", 3.2, 0.9),
        ("week", 8, 0.9))}

    def jobs_seen() -> set[str]:
        shown = listed(http)
        return {name for name, job in found.items() if job in shown}

    def made(kind: str) -> int:
        asked = {"job_id": found["week"], "kind": kind, "mode": "ai"}
        return http.post("/documents/build", json=asked).status_code

    def gave(answer: int) -> bool:
        """Whether a route went on to its own work: anything but the refusal of a plan without it."""
        return answer != 402

    member_plan = searching(db, subscription_status="active", subscription_plan="member")
    for account, plan, jobs, wait, areas in (
            (searching(db), "free", {"one in five", "week"}, 168, []),
            (on_starter(db), "starter", {"one in five", "one in two", "three days", "week"}, 72,
             ["alerts", "covers"]),
            (member_plan, "member", set(found), 0, EVERYTHING)):
        sign_in(http, account)
        member = plan == "member"
        assert http.get("/billing").json()["tier"] == plan
        assert http.get("/dashboard").json()["areas"] == areas
        # A new job in a plan's share is on its list at once, and the rest once they are as old as its wait.
        assert (jobs_seen(), http.get("/dashboard").json()["wait_hours"]) == (jobs, wait), plan
        # A cover letter for each job is Starter's too, a CV the membership's (owner, 2026-12-23).
        assert [gave(made(kind)) for kind in ("cv", "cover")] == [member, plan != "free"], plan
        assert gave(http.post("/jobs/link", json={"url": "not a link"}).status_code) is member, plan
        # Alerts: one made, and Telegram past its plan check to its own (no bot yet).
        alert = {"name": "Python", "words": ["python"]}
        assert gave(http.post("/alerts", json=alert).status_code) is (plan != "free"), plan
        assert http.post("/telegram/check").status_code == (402 if plan == "free" else 409), plan
        mine = insert(db, Alert(user_id=account.id, name="My search"))
        switched = http.put(f"/alerts/{mine.id}", json={**alert, "on": True}).status_code
        assert gave(switched) is (plan != "free"), plan
        off = http.put(f"/alerts/{mine.id}", json={**alert, "on": False}).status_code
        assert off == 200, "off is anybody's"
        assert has(db, account.id, "match_scores") is member, plan
        assert http.get("/contact/address").json()["channel"] == (CHAT if member else None), plan

    # The membership is everything, however it is had: paid for, in its trial, given by an admin over a
    # Starter subscription, or an admin's.
    for whole in (searching(db, subscription_status="trialing"), on_starter(db, free_access_at=now()),
                  searching(db, is_admin=True)):
        sign_in(http, whole)
        assert http.get("/billing").json()["tier"] == "member"
        assert http.get("/dashboard").json()["areas"] == EVERYTHING
        assert jobs_seen() == set(found) and gave(made("cover"))


def test_the_members_chat_is_shown_to_members_only_while_it_has_a_link(db, http):
    """Owner, 2026-11-16: a members-only link to the owner's chat, on the Help page; nothing while it is
    unset, and only a web address is kept, since a link that opens nothing is worse than none."""
    member, starter = searching(db, subscription_status="active"), on_starter(db)
    admin = person(db, email=ADMIN)
    sign_in(http, member)
    assert http.get("/contact/address").json()["channel"] is None, "nothing to open yet"

    sign_in(http, admin)
    for wrong in ("t.me/mahoraga", "http://chat.example.com/members", "javascript:alert(1)"):
        refused = http.put("/admin/settings/members_channel_url", json={"value": wrong})
        assert refused.status_code == 400, wrong
    assert http.put("/admin/settings/members_channel_url", json={"value": CHAT}).status_code == 200

    sign_in(http, member)
    assert http.get("/contact/address").json()["channel"] == CHAT
    sign_in(http, starter)
    assert http.get("/contact/address").json()["channel"] is None

    sign_in(http, admin)
    assert http.put("/admin/settings/members_channel_url", json={"value": ""}).status_code == 200
    sign_in(http, member)
    assert http.get("/contact/address").json()["channel"] is None


def test_a_free_account_adds_no_job_by_its_link_and_keeps_the_ones_it_added(db, http):
    """Owner, 2026-11-16: bringing a job in by its link is a membership's. One added before stays listed."""
    job = insert(db, posting(8))
    free = searching(db)
    record_state(db, free.id, job.id, added_at=now())
    sign_in(http, free)

    assert http.post("/jobs/link", json={"url": job.url}).status_code == 402
    assert [row["id"] for row in http.get("/jobs/added").json()["jobs"]] == [job.id]

    sign_in(http, searching(db, subscription_status="active"))
    assert http.post("/jobs/link", json={"url": job.url}).json()["outcome"] == "known"


def test_the_form_is_for_the_plan_asked_and_stripes_price_says_which_plan(db, http, fake):
    """Two prices at Stripe, one a plan. The form opens for the one asked, and takes a discount code; which
    plan a subscription is for is read off its price, never taken from the page; and a price on neither plan's
    product is the plan the site sold it as, or the membership's, as every subscription was before there were
    two."""
    newcomer = person(db)
    sign_in(http, newcomer)
    assert http.post("/billing/checkout?plan=starter").status_code == 404, "no Starter plan without its price"
    assert http.get("/billing").json()["starter"] is None

    sell(db, starter=STARTER_PRICE)
    assert http.get("/billing").json()["starter"]["amount"] == 999
    assert http.post("/billing/checkout?plan=starter").status_code == 200
    form = fake.calls("POST", "/v1/checkout/sessions")[-1]
    assert form["line_items[0][price]"] == STARTER_PRICE
    assert form["subscription_data[metadata][plan]"] == "starter"
    assert "subscription_data[trial_period_days]" not in form, "Starter has no free trial"
    assert form["allow_promotion_codes"] == "true", "a box for a code in Stripe's form"
    assert http.post("/billing/checkout").status_code == 200
    assert fake.calls("POST", "/v1/checkout/sessions")[-1]["line_items[0][price]"] == "price_test"

    customer = get(db, User, newcomer.id).stripe_customer_id
    bought = fake.subscribe(customer, "trialing", price=STARTER_PRICE)
    http.post("/billing/refresh")
    assert get(db, User, newcomer.id).subscription_plan == "starter"
    assert http.get("/billing").json()["tier"] == "starter"

    # Changed for the membership at Stripe's portal: the same subscription, the other price.
    bought["items"]["data"][0]["price"] = price_of("price_test")
    http.post("/billing/refresh")
    assert get(db, User, newcomer.id).subscription_plan == "member"
    assert http.get("/billing").json()["tier"] == "member"
    bought["items"]["data"][0]["price"] = price_of("price_elsewhere")
    http.post("/billing/refresh")
    assert http.get("/billing").json()["tier"] == "member"
    # A price on a product made by hand beside the plan's, as prices were changed before Admin did it: the
    # plan the site wrote on it when it sold it.
    bought["metadata"]["plan"] = "starter"
    http.post("/billing/refresh")
    assert http.get("/billing").json()["tier"] == "starter"


def test_a_new_price_is_for_people_joining_and_people_paying_keep_their_plan(db, http, fake):
    """Owner, 2026-12-17: a plan's price changes for people who join after, never for people paying already
    (the cards' "Price locked for life", Terms 8.4), and "Admin does it all": the price typed there is made at
    Stripe on the plan's own product, is the price a switch at Stripe's portal goes to, is sold from then on,
    and the old one is archived. Somebody on Starter's old price is on Starter still, not made a member with
    CVs and letters by the change, and is told the price they pay and not the new one."""
    fake.prices[STARTER_PRICE] = {**price_of(STARTER_PRICE), "unit_amount": 299}
    fake.prices["price_test"] = {**price_of("price_test"), "unit_amount": 499}
    sell(db, starter=STARTER_PRICE)
    early = person(db)
    sign_in(http, early)
    assert http.post("/billing/checkout?plan=starter").status_code == 200
    fake.subscribe(get(db, User, early.id).stripe_customer_id, "active", price=STARTER_PRICE)

    sign_in(http, person(db, email=ADMIN))
    answer = http.post("/admin/prices/starter", json={"amount": 349})
    assert answer.status_code == 200, answer.text
    assert answer.json()["starter"]["amount"] == 349, "the cards' price, as visitors see it now"
    [made] = fake.calls("POST", "/v1/prices")
    assert (made["product"], made["unit_amount"], made["currency"]) == ("prod_starter", "349", "eur")
    assert (made["recurring[interval]"], made["recurring[interval_count]"]) == ("month", "1")
    [new] = [price for price, held in fake.prices.items() if held["unit_amount"] == 349]
    portal = fake.portal["features"]
    assert portal["features[subscription_update][enabled]"] == "true"
    switched_to = {value for key, value in portal.items() if key.endswith("[prices][0]")}
    assert switched_to == {"price_test", new}, "a switch at the portal is to each plan's price of today"
    # As the Terms say (8.8, 9.1; owner, 2026-12-17: "charge the account when upgrading straight away, no
    # difference in price ... when downgrading we let the month ride it out").
    assert portal["features[subscription_update][billing_cycle_anchor]"] == "now", "a new month that day"
    assert portal["features[subscription_update][proration_behavior]"] == "none", "in full, nothing taken off"
    assert portal["features[subscription_update][schedule_at_period_end][conditions][0][type]"] == (
        "decreasing_item_amount"), "a cheaper plan waits for the end of the month"
    assert portal["features[subscription_cancel][mode]"] == "at_period_end"
    assert fake.prices[STARTER_PRICE]["active"] is False, "archived: nobody joins at it"

    sign_in(http, early)
    http.post("/billing/refresh")
    assert get(db, User, early.id).subscription_plan == "starter"
    told = http.get("/billing").json()
    assert told["tier"] == "starter"
    assert (told["paying"]["amount"], told["starter"]["amount"]) == (299, 349), "theirs, and the new one"

    sign_in(http, person(db))
    assert http.post("/billing/checkout?plan=starter").status_code == 200
    assert fake.calls("POST", "/v1/checkout/sessions")[-1]["line_items[0][price]"] == new


def test_a_price_that_must_not_be_set_is_refused_and_nothing_is_made_at_stripe(db, http, fake):
    """What a typo or an old habit would get wrong is refused with the reason, before anything is made at
    Stripe: the price it has, Starter not cheaper than Member, a crossed-out price not above the new one, a
    portal never activated, a price kept by the settings route (which nothing makes at Stripe), and anybody
    but an operator."""
    fake.prices[STARTER_PRICE] = {**price_of(STARTER_PRICE), "unit_amount": 299}
    fake.prices["price_test"] = {**price_of("price_test"), "unit_amount": 499}
    sell(db, starter=STARTER_PRICE)
    sign_in(http, person(db))
    assert http.post("/admin/prices/member", json={"amount": 599}).status_code == 404
    sign_in(http, person(db, email=ADMIN))

    for which, amount in (("member", 499), ("member", 299), ("starter", 499), ("member", 2999)):
        answer = http.post(f"/admin/prices/{which}", json={"amount": amount})
        assert answer.status_code == 400 and answer.json()["detail"], (which, amount)
    fake.portal = None
    assert http.post("/admin/prices/member", json={"amount": 599}).status_code == 409
    typed = {"value": {"member": "price_typed"}}
    assert http.put("/admin/settings/stripe_prices", json=typed).status_code == 400
    assert fake.calls("POST", "/v1/prices") == []
    assert settings.get(db, "stripe_prices") == {"member": "price_test", "starter": STARTER_PRICE}


def test_a_plans_first_price_is_made_on_a_product_of_its_own(db, http, fake):
    """A plan with no price, or with one these keys' Stripe has never had (test mode's, after the keys became
    live ones), gets a product of its own and its first price, in the currency picked; the other plan's then
    follows that currency; and the portal switches between the two only once both are sold."""
    fake.missing.add("price_test")
    sign_in(http, person(db, email=ADMIN))
    assert http.post("/admin/prices/member", json={"amount": 499}).status_code == 400, "no currency yet"

    assert http.post("/admin/prices/member", json={"amount": 499, "currency": "gbp"}).status_code == 200
    assert len(fake.calls("POST", "/v1/products")) == 1
    [member] = fake.calls("POST", "/v1/prices")
    assert (member["product"], member["currency"]) == (fake.products[0]["id"], "gbp")
    assert fake.portal["features"]["features[subscription_update][enabled]"] == "false"
    assert fake.calls("POST", "/v1/prices/price_test") == [], "nothing to archive of a price it never had"

    assert http.post("/admin/prices/starter", json={"amount": 299, "currency": "usd"}).status_code == 200
    starter = fake.calls("POST", "/v1/prices")[-1]
    assert starter["currency"] == "gbp", "the currency the plans are sold in"
    assert fake.portal["features"]["features[subscription_update][enabled]"] == "true"
    assert set(settings.get(db, "stripe_prices")) == {"member", "starter"}
    assert http.get("/pricing").json()["starter"]["amount"] == 299


def test_the_prices_in_server_env_move_into_admin_once_and_never_over_one_set_there(db, monkeypatch):
    """The deploy's schema step moves the prices kept in server.env until 2026-12-17 into Admin, each only
    where Admin has none: a price changed in Admin since is never put back by a line left in the file."""
    from libs.membership import prices_from_environment

    monkeypatch.setenv("STRIPE_PRICE_ID", "price_env_member")
    monkeypatch.setenv("STRIPE_STARTER_PRICE_ID", "price_env_starter")
    assert prices_from_environment(db) == 2
    assert settings.get(db, "stripe_prices") == {"member": "price_env_member", "starter": "price_env_starter"}

    settings.put(db, "stripe_prices", {"member": "price_from_admin", "starter": "price_env_starter"})
    assert prices_from_environment(db) == 0
    assert settings.get(db, "stripe_prices")["member"] == "price_from_admin"


def test_a_switch_to_starter_waits_for_the_end_of_the_month_and_can_be_called_off_until_then(db, http, fake):
    """Owner, 2026-12-17: "when downgrading we let the month ride it out ... and enjoy members role still". A
    member who booked Starter at Stripe is a member until that day, and is told what they go to and what it
    costs, not that Member's price comes next. Called off on the site, as Stripe's portal has no button for
    it, they stay at the price they have."""
    fake.prices[STARTER_PRICE] = {**price_of(STARTER_PRICE), "unit_amount": 299}
    sell(db, starter=STARTER_PRICE)
    member = person(db, stripe_customer_id="cus_5")
    running = fake.subscribe("cus_5", "active", period_end=int(time.time()) + 20 * DAY)
    sign_in(http, member)
    assert http.post("/billing/refresh").json()["next"] is None
    assert http.post("/billing/stay").status_code == 409, "nothing booked to call off"

    fake.book(running, STARTER_PRICE)
    deliver(http, "customer.subscription.updated",
            {"object": "subscription", "id": running["id"], "customer": "cus_5"})
    told = http.get("/billing").json()
    assert (told["tier"], told["paying"]["amount"], told["next"]["amount"]) == ("member", 999, 299)

    stayed = http.post("/billing/stay")
    assert stayed.status_code == 200, stayed.text
    assert (stayed.json()["tier"], stayed.json()["next"]) == ("member", None)
    assert running["schedule"] is None and running["items"]["data"][0]["price"]["id"] == "price_test"


def affiliate_of(db, **fields) -> User:
    """Somebody an admin made an affiliate."""
    return person(db, affiliate_at=now(), **fields)


def anna20(whose: User) -> dict:
    """An affiliate's code, as Admin's form sends it."""
    return {"code": " anna20 ", "percent_off": 20, "duration": "repeating", "months": 3, "plans": ["member"],
            "max_uses": 50, "first_time_only": True, "affiliate": str(whose.id), "commission_percent": 30,
            "commission_months": 2}


# The same, as a plain discount of nobody's.
PLAIN = {"code": "PLAIN10", "affiliate": None, "commission_percent": None, "commission_months": None}


def test_admin_makes_a_code_at_stripe_for_the_plans_it_names_and_ends_it(db, http, fake):
    """Owner, 2026-12-17: codes are made in Admin, and Stripe is told every part of one: what it takes off,
    for how long, on which plans only, how often and by whom, and for an affiliate's, whose it is and what
    they earn. A code made at Stripe by hand is not the site's and is not listed. One that cannot be what it
    says is refused, and one ended can no longer be used, nor made again for somebody else: its link and the
    people it brought stay its affiliate's. Only an account Admin made an affiliate has one."""
    admin, anna = person(db, email=ADMIN), affiliate_of(db)
    code_of_hers = anna20(anna)
    sign_in(http, admin)
    unsold = http.post("/admin/codes", json={**code_of_hers, "plans": ["starter"]})
    assert unsold.status_code == 400, "no Starter price to take it off"
    assert http.post("/admin/codes", json=anna20(person(db))).status_code == 400, "not an affiliate"
    for wrong in ({"months": None}, {"duration": "once"}, {"commission_percent": None},
                  {"last_day": "2020-01-01"}, {"code": "a b"}, {"percent_off": 101}):
        assert http.post("/admin/codes", json={**code_of_hers, **wrong}).status_code == 422, wrong
    assert fake.calls("POST", "/v1/coupons") == []

    made = http.post("/admin/codes", json=code_of_hers)
    assert made.status_code == 200, made.text
    code = made.json()
    assert (code["code"], code["affiliate"], code["commission_percent"], code["active"]) == (
        "ANNA20", anna.email, 30, True)
    assert code["link"] == "https://jobs.example/?code=ANNA20"
    [coupon] = fake.calls("POST", "/v1/coupons")
    assert (coupon["percent_off"], coupon["duration"], coupon["duration_in_months"]) == (
        "20", "repeating", "3")
    assert [value for key, value in coupon.items() if key.startswith("applies_to")] == ["prod_test"]
    [promo] = fake.calls("POST", "/v1/promotion_codes")
    assert (promo["code"], promo["max_redemptions"], promo["restrictions[first_time_transaction]"]) == (
        "ANNA20", "50", "true")
    assert promo["metadata[commission_months]"] == "2"
    assert promo["metadata[affiliate]"] == str(anna.id), "whose, by their account and never a name or address"

    fake.codes["promo_by_hand"] = {**fake.codes[code["id"]], "id": "promo_by_hand", "metadata": {}}
    listed = http.get("/admin/codes").json()
    assert [each["id"] for each in listed["codes"]] == [code["id"]]
    assert listed["affiliates"] == [{"id": str(anna.id), "email": anna.email}]
    ended = http.post(f"/admin/codes/{code['id']}/end")
    assert ended.status_code == 200 and ended.json()["active"] is False
    assert http.post("/admin/codes/sub_1/end").status_code == 422, "only a code"
    assert http.post("/admin/codes", json=anna20(affiliate_of(db))).status_code == 400, "made before"
    sign_in(http, person(db))
    assert http.get("/admin/codes").status_code == 404


def test_a_subscription_started_with_a_code_is_marked_with_it_after_its_discount_has_gone(db, http, fake):
    """What an affiliate earns is counted from the subscription their code started (Affiliate Terms): the
    subscription is marked with the code and when it started, once, while Stripe still shows the discount,
    here a once-only one on the latest invoice, so every invoice after carries it."""
    started = int(time.time()) - 40 * DAY
    user = person(db, stripe_customer_id="cus_9")
    running = fake.subscribe("cus_9", "active", invoice={
        **paid(499, started + 7 * DAY),
        "discounts": [{"id": "di_1", "object": "discount", "promotion_code": "promo_7", "start": started}]})
    running["start_date"] = started
    sign_in(http, user)
    http.post("/billing/refresh")
    assert running["metadata"] == {"promotion_code": "promo_7", "promotion_code_since": str(started)}

    told = len(fake.calls("POST", f"/v1/subscriptions/{running['id']}"))
    running["latest_invoice"] = paid(499, started + 37 * DAY)
    http.post("/billing/refresh")
    assert running["metadata"]["promotion_code"] == "promo_7", "kept after the discount has gone"
    assert len(fake.calls("POST", f"/v1/subscriptions/{running['id']}")) == told, "told once"


def test_an_affiliates_link_puts_their_code_in_the_first_payment_form(db, http, fake):
    """Owner, 2026-12-17: somebody who signed up through an affiliate's link does not have to know the code:
    their first payment form has it, for a plan it is for. Otherwise the form keeps Stripe's box to type one
    in: the other plan, a subscription they had before, a code ended or used up. A code never stops a payment
    form from opening."""
    sell(db, starter=STARTER_PRICE)
    anna = affiliate_of(db)
    sign_in(http, person(db, email=ADMIN))
    code = http.post("/admin/codes", json=anna20(anna)).json()["id"]

    def form(user: User, plan: str = "member") -> tuple[str | None, str | None]:
        sign_in(http, user)
        answer = http.post(f"/billing/checkout?plan={plan}")
        assert answer.status_code == 200, answer.text
        made = next(params for params in reversed(fake.calls("POST", "/v1/checkout/sessions"))
                    if params.get("discounts[0][promotion_code]") not in fake.used_up)
        return made.get("discounts[0][promotion_code]"), made.get("allow_promotion_codes")

    came = person(db, joined_with="ANNA20")
    assert form(came) == (code, None)
    assert form(came, "starter") == (None, "true"), "the code is Member's only"
    assert form(person(db)) == (None, "true")
    fake.customers["cus_old"] = {"id": "cus_old", "object": "customer"}
    ended = fake.subscribe("cus_old", "canceled", ended_at=int(time.time()) - DAY)
    assert form(person(db, joined_with="ANNA20", stripe_customer_id="cus_old", subscription_id=ended["id"],
                       subscription_status="canceled")) == (None, "true"), "their first only"
    fake.used_up.add(code)
    assert form(came) == (None, "true"), "refused by Stripe, and the form opens without it"
    fake.used_up.clear()
    fake.codes[code]["active"] = False
    assert form(came) == (None, "true")


def invoiced(fake, at: datetime, amount: int, *, code: str | None = None, since: datetime | None = None,
             discount: str | None = None, tax: int = 0, customer: str = "cus_1") -> str:
    """A paid invoice of a subscription, as the statement reads it: the marks its subscription had then, the
    discounts it had, its tax; and the payment it was paid with, whose id is returned."""
    stamp, intent = int(at.timestamp()), f"pi_{len(fake.invoices) + 1}"
    marks = {"promotion_code": code, "promotion_code_since": str(int(since.timestamp()))} if code else {}
    fake.invoices.append({
        "id": f"in_{len(fake.invoices) + 1}", "object": "invoice", "status": "paid", "customer": customer,
        "subscription": "sub_1", "created": stamp, "amount_paid": amount, "currency": "gbp",
        "status_transitions": {"paid_at": stamp},
        "parent": {"type": "subscription_details",
                   "subscription_details": {"subscription": "sub_1", "metadata": marks}},
        "discounts": [{"id": f"di_{stamp}", "object": "discount", "promotion_code": discount}]
        if discount else [],
        "total_taxes": [{"amount": tax, "tax_behavior": "inclusive"}] if tax else [],
        "payments": {"object": "list", "url": "/v1/invoice_payments", "has_more": False, "data": [
            {"id": f"inpay_{stamp}", "object": "invoice_payment",
             "payment": {"type": "payment_intent", "payment_intent": intent}}]}})
    return intent


def test_an_affiliate_earns_on_each_payment_their_code_brought_once_it_has_stood_thirty_days(
        db, http, fake, monkeypatch):
    """Owner, 2026-12-17: recurring commission, "30 days later, if kept". Of the payments made in a month, an
    affiliate earns their rate on each made by a subscription their code started, less its tax, within the
    months their commission lasts: counted once it has stood 30 days without a refund or a dispute, waiting
    until then, and never if one came inside them, nor on a subscription of their own. The month is final 30
    days after it ends. Their own page says the same as Admin's, theirs alone, and that it was paid once an
    admin says so, which only a final month can be."""
    from services.api import codes_routes

    def on(day: str) -> datetime:
        return datetime.fromisoformat(day).replace(tzinfo=UTC)

    monkeypatch.setattr(codes_routes, "now", lambda: on("2027-01-05"))
    admin = person(db, email=ADMIN)
    earner, other = affiliate_of(db, stripe_customer_id="cus_anna"), affiliate_of(db)
    sign_in(http, admin)
    anna = http.post("/admin/codes", json=anna20(earner)).json()["id"]
    assert http.post("/admin/codes", json={**anna20(earner), **PLAIN}).status_code == 200
    joined = on("2027-01-10")
    invoiced(fake, on("2027-02-05"), 1000, code=anna, since=joined, tax=200)        # 800 earns 240
    invoiced(fake, on("2027-02-03"), 299, discount=anna)                            # first, before marked: 90
    late = invoiced(fake, on("2027-02-25"), 1000, code=anna, since=joined)          # waiting: 300
    refunded = invoiced(fake, on("2027-02-10"), 1000, code=anna, since=joined)      # refunded inside 30 days
    invoiced(fake, on("2027-02-12"), 1000)                                          # no code
    invoiced(fake, on("2027-02-13"), 1000, code=anna, since=joined, customer="cus_anna")  # her own
    invoiced(fake, on("2027-02-15"), 1000, code=anna, since=on("2026-12-01"))       # after its two months
    invoiced(fake, on("2027-01-31"), 1000, code=anna, since=joined)                 # another month
    fake.refunds += [{"id": "re_1", "object": "refund", "payment_intent": refunded,
                      "created": int(on("2027-02-20").timestamp())},
                     {"id": "re_2", "object": "refund", "payment_intent": late,
                      "created": int(on("2027-04-10").timestamp())}]

    monkeypatch.setattr(codes_routes, "now", lambda: on("2027-03-20"))
    month = http.get("/admin/codes/statement?month=2027-02").json()
    assert (month["final"], month["final_on"]) == (False, "2027-03-31")
    [owed] = month["owed"]
    assert (owed["affiliate"], owed["code"], owed["currency"]) == (earner.email, "ANNA20", "gbp")
    assert (owed["payments"], owed["paid"], owed["commission"]) == (2, 1099, 330)
    assert (owed["waiting"], owed["waiting_commission"], owed["undone"]) == (1, 300, 1)
    sent = {"code_id": anna, "month": "2027-02", "currency": "gbp", "on": True}
    assert http.put("/admin/codes/paid", json=sent).status_code == 400, "not final yet"

    monkeypatch.setattr(codes_routes, "now", lambda: on("2027-04-01"))
    month = http.get("/admin/codes/statement?month=2027-02").json()
    assert month["final"] is True
    [owed] = month["owed"]
    assert (owed["payments"], owed["commission"], owed["waiting"]) == (3, 630, 0), "a refund after 30 days"
    assert http.get("/admin/codes/statement?month=2027-13").status_code == 422

    sign_in(http, earner)
    assert http.get("/affiliate/statement?month=2027-02").json() == month, "hers is Admin's"
    assert owed["paid_out"] is None
    sign_in(http, admin)
    for _twice in range(2):
        [paid] = http.put("/admin/codes/paid", json=sent).json()["owed"]
        assert paid["paid_out"] == 630
    assert http.put("/admin/codes/paid", json={**sent, "month": "2027-01"}).status_code == 200
    assert http.put("/admin/codes/paid", json={**sent, "month": "2026-12"}).status_code == 400, "nothing owed"
    sign_in(http, earner)
    [hers] = http.get("/affiliate/statement?month=2027-02").json()["owed"]
    assert hers["paid_out"] == 630 and hers["paid_out_at"] is not None
    sign_in(http, other)
    assert http.get("/affiliate/statement?month=2027-02").json()["owed"] == []
    sign_in(http, admin)
    [not_paid] = http.put("/admin/codes/paid", json={**sent, "on": False}).json()["owed"]
    assert not_paid["paid_out_at"] is None


def test_an_affiliate_sees_their_link_and_how_many_it_brought_and_nobody_else_has_the_page(db, http, fake):
    """Owner, 2026-12-17: "users that we give permissions to be able to be an affiliate can see how many
    people signed up on their links". The switch is an admin's and puts the page in their menu. Counted are
    the people who confirmed their email, as a number and never who they are."""
    admin, anna = person(db, email=ADMIN), searching(db)
    sign_in(http, anna)
    assert http.get("/dashboard").json()["affiliate"] is False
    assert http.get("/affiliate").status_code == 403
    assert http.get("/affiliate/statement?month=2027-02").status_code == 403
    assert http.put(f"/admin/users/{anna.id}/affiliate", json={"on": True}).status_code == 404

    sign_in(http, admin)
    assert http.put(f"/admin/users/{anna.id}/affiliate", json={"on": True}).status_code == 200
    code = http.post("/admin/codes", json=anna20(anna)).json()["id"]
    assert http.post("/admin/codes", json={**anna20(affiliate_of(db)), "code": "BEN15"}).status_code == 200
    came = [person(db, joined_with="ANNA20", email_verified_at=now()) for _ in range(2)]
    person(db, joined_with="ANNA20", status="pending_verification")
    person(db, joined_with="BEN15", email_verified_at=now())
    fake.codes[code]["times_redeemed"] = 1

    sign_in(http, anna)
    assert http.get("/dashboard").json()["affiliate"] is True
    answer = http.get("/affiliate")
    [link] = answer.json()
    assert (link["link"], link["joined"], link["uses"]) == ("https://jobs.example/?code=ANNA20", 2, 1)
    assert (link["percent_off"], link["commission_percent"], link["commission_months"]) == (20, 30, 2)
    assert not any(each.email in answer.text or str(each.id) in answer.text for each in came)

    sign_in(http, admin)
    http.put(f"/admin/users/{anna.id}/affiliate", json={"on": False})
    sign_in(http, anna)
    assert http.get("/affiliate").status_code == 403


def test_the_key_check_names_each_permission_the_stripe_key_lacks(monkeypatch):
    """Owner, 2026-12-17: "how to create the key permissions exactly in stripe". A key made without one of
    them works until somebody needs it, then fails for them: the check says which are missing, by Stripe's own
    names, and changes nothing at Stripe. Every part of Stripe the site uses is asked about."""
    from pathlib import Path

    from services.api import billing_routes

    class Limited(FakeStripe):
        lacking: tuple[str, ...] = ()

        def request(self, method, url, headers, post_data=None, *, _usage=None):
            path = urlsplit(url).path
            self.sent.append((method.upper(), path, {}))
            for part in self.lacking:
                if path.startswith(f"/v1/{part}"):
                    return _answer(403, {"error": {"type": "invalid_request_error", "message": (
                        "The provided key does not have the required permissions for this endpoint. Having "
                        f"the 'rak_{part[:-1]}_write' permission would allow this request to continue.")}})
            return _answer(404, {"error": {"type": "invalid_request_error", "code": "resource_missing",
                                           "message": "No such thing"}})

    limited = Limited()
    client = stripe.StripeClient("rk_test_fake", http_client=limited, max_network_retries=0)
    monkeypatch.setattr(billing_routes, "_stripe", lambda: client)
    assert billing_routes.key_problems() == []
    asked = {path.split("/")[2] for _, path, _ in limited.sent}
    used = {found for file in Path("services").rglob("*.py")
            for found in re.findall(r"\.v1\.(\w+)\.", file.read_text())}
    # A schedule is read and released with Subscriptions' own permission (Stripe's permissions reference).
    assert used - {"subscription_schedules"} <= asked, "a permission the check does not ask about"

    limited.lacking = ("coupons", "promotion_codes")
    missing = billing_routes.key_problems()
    assert len(missing) == 2 and "coupon_write" in missing[0] and "promotion_code_write" in missing[1]


def test_starter_is_alerted_of_a_job_when_its_own_list_has_it(db):
    """Owner, 2026-11-16: alerts are Starter's too (who else's: the test of the lanes, below); 2026-11-17: and
    keep its three days; 2026-12-23: and its one new job in two at once. What an alert catches is what
    reached the person's own list, so Starter hears of a job in its share when a member does and of the rest
    three days after, each once; and never of one its list had before the alert was made, which the rest
    arriving three days later would otherwise bring up again."""
    from libs.alerts import route
    from libs.db.models import AlertCursor, UserJobState

    joined = {"telegram_status": "connected", "created_at": now() - timedelta(days=10)}
    starter, member = on_starter(db, **joined), searching(db, subscription_status="active", **joined)
    lately = on_starter(db, **{**joined, "created_at": now() - timedelta(days=2)})
    for user in (starter, member, lately):
        insert(db, Alert(user_id=user.id, name="My search", created_at=user.created_at))
    shared, yesterday, four_days, shared_then = (insert(db, posting(days, lot)).id for days, lot in (
        (1, 0.3), (1, 0.9), (4, 0.9), (4, 0.3)))
    for wait in ("0", "72"):
        db[AlertCursor.COLLECTION].insert_one({"_id": wait, "at": now() - timedelta(days=5)})
    caught = route(db).caught

    def heard(user: User) -> set[int]:
        return set(db[UserJobState.COLLECTION].distinct(
            "job_id", {"user_id": user.id, "alerted_at": {"$ne": None}}))

    assert heard(member) == {shared, yesterday, four_days, shared_then}
    assert heard(starter) == {shared, four_days, shared_then}, "its share, and what is three days old"
    assert heard(lately) == {shared, four_days}, "not the one its list had two days before the alert"
    assert caught == 4 + 3 + 2, "each of them once"


def test_a_free_account_sees_one_new_job_in_five_at_once_and_the_rest_a_week_late(db, http):
    """Owner, 2026-11-12: "only jobs that have passed the 7 day mark should appear for them", and jobs stay
    30 days for everybody; 2026-12-23: one new job in five is theirs at once, and the week is for the rest.
    A newer job outside their share is not theirs yet, its text or its marks either, asked by its number."""
    shared, new, week_old, month_old, gone = (insert(db, posting(days, lot)).id for days, lot in (
        (0.1, 0.1), (0.1, 0.9), (8, 0.9), (29, 0.9), (31, 0.1)))
    ours = {shared, new, week_old, month_old, gone}

    sign_in(http, searching(db, subscription_status="active"))
    body = http.get("/feed").json()
    assert (body["delay_hours"], body["shelf_longest_hours"]) == (0, 720)
    assert listed(http) & ours == ours - {gone}

    sign_in(http, searching(db))
    assert listed(http) & ours == {shared, week_old, month_old}
    # "Posted" is theirs as it is a member's (owner, 2026-12-24: "add the filters to free and starter too so
    # we have 24 hour filters as well and users can see those jobs coming in"): the last day is their share of
    # the new jobs, and a longer time takes in what has waited. Every time is offered them.
    assert listed(http, "?since_hours=24") & ours == {shared}
    assert listed(http, "?since_hours=336") & ours == {shared, week_old}
    assert http.get("/feed").json()["delay_hours"] == 0
    # How late the rest are, for the way up on every page, and no banner of its own on the Jobs page
    # (2026-11-23).
    front = http.get("/dashboard").json()
    assert (front["wait_hours"], front["banners"]) == (168, [])
    for job, answer in ((new, 404), (shared, 200), (week_old, 200)):
        assert http.get(f"/jobs/{job}/description").status_code == answer
        assert http.put(f"/jobs/{job}/applied").status_code == answer


def test_starter_sees_one_new_job_in_two_at_once_and_the_rest_three_days_late_as_the_operator_sets(db, http):
    """Owner, 2026-11-16: Starter "sees jobs once they are 3 days old", `starter_delay_hours` in Admin;
    2026-12-23: one new job in two at once. A job its list does not have yet is not its to read, to mark or
    to have a cover letter written for either, asked by its number: a letter is written from the whole of a
    job's text."""
    shared, yesterday, three_days = (insert(db, posting(days, lot)).id for days, lot in (
        (1, 0.3), (1, 0.9), (3.2, 0.9)))
    ours = {shared, yesterday, three_days}
    sign_in(http, on_starter(db))

    def letter(job: int) -> int:
        return http.post("/documents/build", json={"job_id": job, "kind": "cover", "mode": "ai"}).status_code

    assert listed(http) & ours == {shared, three_days}
    assert (http.get(f"/jobs/{yesterday}/description").status_code,
            http.put(f"/jobs/{yesterday}/bookmarked").status_code, letter(yesterday)) == (404, 404, 404)
    for job in (shared, three_days):
        assert http.get(f"/jobs/{job}/description").status_code == 200
        assert letter(job) not in (402, 404), "theirs to write for: on to the letter's own checks"
    assert http.get("/dashboard").json()["wait_hours"] == 72, "the way up says Starter's own wait"

    settings.put(db, "starter_delay_hours", 12)
    assert listed(http) & ours == ours
    assert http.get("/dashboard").json()["wait_hours"] == 12


def test_a_plan_sees_its_share_of_the_new_jobs_at_once_and_the_same_ones_every_time(db, http):
    """Owner, 2026-12-23: Free sees one new job in five at once and Starter one in two, "picked at random,
    never by fit". Each job is given a number as it is stored, by nothing about it, and a plan's share is the
    jobs whose number is under it: so of many new jobs Free has about a fifth and Starter about a half, the
    same ones on every read and for every account of the plan, Free's among Starter's, and a member all of
    them; and every one of them reaches a plan once its wait is over. The bounds are five standard deviations
    either side: a red by chance under once in a million runs.

    Asked as the Jobs page opens for everybody, on the last 24 hours (owner, 2026-12-24: "so we have 24 hour
    filters as well and users can see those jobs coming in"; a plan that waits was given all of its list
    for that time, until then). And a job of a plan's share is every such account's to keep by its number,
    and no other new job is."""
    from libs.corpus.repository import CorpusRepository

    store, corpus = CorpusRepository(db), db[CorpusJob.COLLECTION]
    new = {store.add(url=f"https://example.com/{uuid.uuid4()}", source="test", title="Backend Engineer")
           for _ in range(400)}
    corpus.update_many({"_id": {"$in": sorted(new)}}, {"$set": {"described_at": now()}})

    def has(account: User, posted: str = "since_hours=24") -> set[int]:
        """Their Jobs list for that time, every page of it."""
        sign_in(http, account)
        pages = [http.get(f"/feed?{posted}&limit=100&offset={offset}").json()["jobs"]
                 for offset in range(0, len(new), 100)]
        return {job["id"] for jobs in pages for job in jobs}

    def keeps(account: User, job: int) -> bool:
        sign_in(http, account)
        return http.put(f"/jobs/{job}/bookmarked").status_code == 200

    free, another, starter = searching(db), searching(db), on_starter(db)
    member = searching(db, subscription_status="active")
    fifth, half = has(free), has(starter)
    assert 40 <= len(fifth) <= 120 and 150 <= len(half) <= 250, (len(fifth), len(half))
    assert fifth < half < new and has(member) == new
    assert (has(free), has(another), has(starter)) == (fifth, fifth, half), "the same, whoever asks"
    for account, theirs in ((free, fifth), (another, fifth), (starter, half)):
        assert keeps(account, min(theirs)) and not keeps(account, min(new - theirs))
    assert keeps(member, min(new - half))

    week_ago = now() - timedelta(days=8)
    corpus.update_many({"_id": {"$in": sorted(new)}},
                       {"$set": {"described_at": week_ago, "first_seen_at": week_ago}})
    assert has(free, "") == has(starter, "") == new, "every one of them, once the wait is over"


def test_a_job_is_new_to_a_plan_when_it_reaches_its_list_not_when_a_member_got_it(db, http):
    """The Jobs page counts the jobs that reached the list since it was read (`found_after`), marks those New
    (`reached_at`) and lists the last to arrive first when asked (`sort=arrived`). On a plan that waits a job
    reaches the list as its text is read if it is in the plan's share, and the plan's wait after that if not:
    so the job whose three days ended an hour ago is new to Starter, and came after the one of its share read
    yesterday, though a member has had it for three days."""
    waited, shared, before = (insert(db, posting(days, lot)).id for days, lot in (
        (3 + 1 / 24, 0.9), (1, 0.3), (5, 0.9)))
    asked = {"found_after": (now() - timedelta(hours=2)).isoformat(), "sort": "arrived"}

    def arrived() -> tuple[int, list[int], list[datetime]]:
        body = http.get("/feed", params=asked).json()
        return (body["arrived"], [job["id"] for job in body["jobs"]],
                [datetime.fromisoformat(job["reached_at"]).replace(tzinfo=UTC) for job in body["jobs"]])

    sign_in(http, on_starter(db))
    new, order, reached = arrived()
    assert (new, order) == (1, [waited, shared, before])
    assert now() - timedelta(hours=2) < reached[0] <= now(), "an hour ago, when its three days ended"
    assert reached == sorted(reached, reverse=True)

    sign_in(http, searching(db, subscription_status="active"))
    assert arrived()[:2] == (0, [shared, waited, before]), "a member's, as each was read"


def test_the_operator_sets_how_many_of_the_new_jobs_a_plan_sees_at_once(db, http):
    """`free_one_in` and `starter_one_in`, in Admin (owner, 2026-12-23): one in so many of the new jobs at
    once. 1 is every one of them, so the plan waits for nothing; 0 is none, each job after the plan's wait and
    not before, as it was before the shares."""
    new = [insert(db, posting(0.1, lot)).id for lot in (0.05, 0.3, 0.6, 0.95)]
    week_old = insert(db, posting(8)).id
    sign_in(http, searching(db))

    def seen() -> tuple[list[bool], int, int]:
        """Which of the new jobs are listed, how long the rest wait, and how many do."""
        shown = listed(http)
        return ([job in shown for job in new], http.get("/dashboard").json()["wait_hours"],
                http.get("/feed/waiting").json()["jobs"])

    assert seen() == ([True, False, False, False], 168, 3)
    settings.put(db, "free_one_in", 3)
    assert seen() == ([True, True, False, False], 168, 2)
    settings.put(db, "free_one_in", 1)
    assert seen() == ([True, True, True, True], 0, 0)
    settings.put(db, "free_one_in", 0)
    assert seen() == ([False, False, False, False], 168, 4) and week_old in listed(http)
    # With no share nothing is on their list inside the wait: "Posted" offers no time that short
    # (`delay_hours`), and one kept from before is all of their list, not an empty page.
    assert http.get("/feed").json()["delay_hours"] == 168 and week_old in listed(http, "?since_hours=24")


def test_a_job_stored_before_the_shares_is_in_none_until_it_is_given_its_number(db):
    """A job stored by the code before has no number: it is in no plan's share and reaches each after its
    wait, as every job did then. The deploy's schema step gives each of them one (`draw_lots`), drawn by the
    database for every job apart, and leaves a job that has one with it."""
    from libs.corpus.repository import draw_lots
    from libs.matching import their_jobs

    kept = insert(db, posting(0.1, 0.1)).id
    before = {insert(db, posting(0.1, None)).id for _ in range(200)}
    starter = on_starter(db)

    def has() -> set[int]:
        return {match.job.id for match in their_jobs(db, starter)}

    assert has() == {kept}
    assert draw_lots(db) == 200
    lots = {row["_id"]: row["lot"] for row in db[CorpusJob.COLLECTION].find({}, {"lot": 1})}
    assert lots.pop(kept) == 0.1 and all(0 <= lot < 1 for lot in lots.values())
    assert len(set(lots.values())) == 200, "a number of its own each, not one for them all"
    assert 65 <= len(has() & before) <= 135, "about half of them now, as of any new jobs"
    assert draw_lots(db) == 0


def test_a_plan_that_waits_is_told_how_many_new_jobs_of_the_last_day_members_see_now(db, http):
    """Owner, 2026-11-23: "they are seeing x old posts but if they upgrade they get to see it instantly"; and
    2026-12-22: "a 24h mark on it ... to see how many new jobs in the last 24h". The count is of the jobs a
    member with the same search got in the last day and their list does not have yet, the ones outside their
    plan's share (2026-12-23): more of them for Free than for Starter; of the whole wait where an operator
    makes it shorter than that; none for a member, who waits for nothing. Counted by the Jobs list's own read
    as a member's, so it is exactly what moving up adds to their list."""
    hour, half_day, two_days, nine_days = (insert(db, posting(days)).id for days in (0.04, 0.5, 2, 9))
    fifth, half = (insert(db, posting(0.2, lot)).id for lot in (0.1, 0.3))
    ours = {hour, half_day, two_days, nine_days, fifth, half}

    sign_in(http, searching(db))
    assert http.get("/feed/waiting").json() == {"jobs": 3, "hours": 24}, "of the last day, not of the week"
    assert listed(http) & ours == {fifth, nine_days}, "not the three it counts"
    sign_in(http, on_starter(db))
    assert http.get("/feed/waiting").json() == {"jobs": 2, "hours": 24}, "less the one in Starter's share"
    assert listed(http) & ours == {fifth, half, nine_days}
    settings.put(db, "starter_delay_hours", 6)
    assert http.get("/feed/waiting").json() == {"jobs": 1, "hours": 6}, "what a member has and their list not"
    sign_in(http, searching(db, subscription_status="active"))
    assert http.get("/feed/waiting").json() == {"jobs": 0, "hours": 0}


def test_the_operator_sets_how_far_behind_a_free_account_is(db, http):
    """`free_delay_hours`, in Admin: 0 shows a free account every job at once; the documents stay members'."""
    new = insert(db, posting(0.1)).id
    sign_in(http, searching(db))
    assert new not in listed(http)
    settings.put(db, "free_delay_hours", 0)
    assert new in listed(http)
    assert http.get("/dashboard").json()["wait_hours"] == 0, "the bar at the top says no wait, only the rest"


def test_a_shelf_no_longer_than_a_plans_wait_is_refused_and_starter_never_waits_longer_than_free(db, http):
    """An account on a plan that waits sees a job from that wait until it leaves everybody's list at the job
    shelf life, so a shelf no longer than the wait lists nothing for any of them, and nothing said so: the
    server kept 11-07's week while free accounts waited a week, and a new free account saw "0 jobs"
    (2026-11-13). Starter has everything Free has, so it never waits the longer (owner, 2026-11-16)."""
    sign_in(http, admin := person(db, email=ADMIN))
    for key, value in (("job_max_age_hours", 168), ("job_max_age_hours", 96), ("free_delay_hours", 720)):
        refused = http.put(f"/admin/settings/{key}", json={"value": value})
        assert refused.status_code == 400, (key, value)
        assert "Free accounts would see no jobs" in refused.json()["detail"]
    for key, value, said in (("starter_delay_hours", 192, "Starter would see jobs after Free does"),
                             ("free_delay_hours", 48, "Starter would see jobs after Free does")):
        refused = http.put(f"/admin/settings/{key}", json={"value": value})
        assert (refused.status_code, said in refused.json()["detail"]) == (400, True), (key, value)
    kept = ("job_max_age_hours", "free_delay_hours", "starter_delay_hours")
    assert [settings.get(db, key) for key in kept] == [720, 168, 72]

    # Either way round, a wait shorter than the shelf is saved, and accounts see jobs in between.
    assert http.put("/admin/settings/free_delay_hours", json={"value": 72}).status_code == 200
    assert http.put("/admin/settings/job_max_age_hours", json={"value": 168}).status_code == 200
    week_old, older = (insert(db, posting(days)).id for days in (5, 8))
    sign_in(http, searching(db))
    assert listed(http) & {week_old, older} == {week_old}

    sign_in(http, admin)
    assert http.put("/admin/settings/starter_delay_hours", json={"value": 24}).status_code == 200


def test_admin_counts_a_free_accounts_jobs_as_its_jobs_page_lists_them(db, http):
    """One answer to "which jobs are theirs": Admin's account page counted a member's list for a free account,
    so a free list nothing could fill still read as full there. My search's suggestions and the help chat
    ask the same question (`libs.matching.matching_jobs`)."""
    new, week_old = (insert(db, posting(days)).id for days in (0.1, 8))
    free = searching(db)
    sign_in(http, free)
    assert listed(http) & {new, week_old} == {week_old}

    sign_in(http, person(db, email=ADMIN))
    assert http.get(f"/admin/users/{free.id}").json()["usage"]["jobs"] == 1


def test_a_new_account_picks_its_plan_first_and_free_asks_for_no_card(db, http):
    """Owner, 2026-11-12: after the email link and before setting up, the plan, "not during the initial
    signup"; free goes on to setting up "without having to give their details", and the trial comes with the
    membership."""
    newcomer = person(db)
    sign_in(http, newcomer)

    board = http.get("/dashboard").json()
    assert (board["stage"], board["member"]) == ("plan", False)
    assert http.post("/billing/free").status_code == 200
    board = http.get("/dashboard").json()
    assert (board["stage"], board["member"]) == ("onboarding", False)
    assert get(db, User, newcomer.id).plan_chosen_at is not None
    membership = http.get("/billing").json()
    assert membership["member"] is False and membership["can_start"] is True and membership["trial_days"] == 7
    assert membership["publishable_key"] == "pk_test_fake"
    assert http.get("/billing/plan").json() == {"amount": 999, "currency": "eur", "interval": "month",
                                                "interval_count": 1, "trial_days": 7}


def test_only_a_new_account_is_asked_for_its_plan(db, http):
    """Asked once, before setting up: not a member already (free access, an admin), not somebody whose
    membership ended (free without asking again), and not an account set up before the choice began."""
    asked = {}
    for name, fields in (("new", {}), ("member", {"subscription_status": "trialing"}),
                         ("lapsed", {"subscription_status": "canceled"}),
                         ("free access", {"free_access_at": now()}), ("admin", {"is_admin": True}),
                         ("set up", {"onboarding_completed_at": now()}),
                         ("picked free", {"plan_chosen_at": now()})):
        sign_in(http, person(db, **fields))
        asked[name] = http.get("/dashboard").json()["stage"] == "plan"

    assert asked == {"new": True, "member": False, "lapsed": False, "free access": False, "admin": False,
                     "set up": False, "picked free": False}


def test_only_the_membership_starts_with_free_days_as_many_as_admin_sets(db, http, fake):
    """Owner, 2026-11-17: "we do not offer a 7 day free trial on the starter plan". The membership's
    payment form starts with its free days, as many as Admin sets; Starter's never does, however many that
    is; and each place that names a plan's free days says the plan's own: its price, the account's page and
    the landing page's."""
    sell(db, starter=STARTER_PRICE)
    settings.put(db, "trial_days", 14)
    sign_in(http, person(db))

    for page in ("/billing", "/pricing"):
        body = http.get(page).json()
        free_days = (body["trial_days"], body["plan"]["trial_days"], body["starter"]["trial_days"])
        assert free_days == (14, 14, 0), page
    assert http.post("/billing/checkout?plan=starter").status_code == 200
    assert "subscription_data[trial_period_days]" not in fake.calls("POST", "/v1/checkout/sessions")[-1]
    assert http.post("/billing/checkout").status_code == 200
    assert fake.calls("POST", "/v1/checkout/sessions")[-1]["subscription_data[trial_period_days]"] == "14"


def test_the_form_starts_the_trial_with_a_card_and_only_for_somebody_who_never_had_one(db, http, fake):
    newcomer = person(db)
    sign_in(http, newcomer)

    answer = http.post("/billing/checkout")
    assert answer.status_code == 200 and answer.json()["client_secret"] == "cs_1_secret"
    [customer] = fake.calls("POST", "/v1/customers")
    assert customer["email"] == newcomer.email and customer["metadata[user_id]"] == str(newcomer.id)
    assert get(db, User, newcomer.id).stripe_customer_id == "cus_1"
    [form] = fake.calls("POST", "/v1/checkout/sessions")
    # Stripe's own checkout inside the page (owner, 2026-11-12: "it needs to be stripes payment page"), a card
    # finishing there and only a bank's page coming back by the address.
    assert form["mode"] == "subscription" and form["ui_mode"] == "embedded_page"
    assert form["redirect_on_completion"] == "if_required"
    assert form["customer"] == "cus_1" and form["line_items[0][price]"] == "price_test"
    assert form["subscription_data[trial_period_days]"] == "7"
    # A card even for the free trial, so the first payment is taken by itself when it ends.
    assert form["payment_method_collection"] == "always"
    assert form["return_url"] == "https://jobs.example/?stripe=back"

    # Somebody whose membership ended: the same form, at the price, without a second free trial.
    fake.customers["cus_old"] = {"id": "cus_old", "object": "customer"}
    ended = fake.subscribe("cus_old", "canceled", ended_at=int(time.time()) - DAY)
    returning = person(db, stripe_customer_id="cus_old", subscription_id=ended["id"],
                       subscription_status="canceled")
    sign_in(http, returning)
    assert http.get("/billing").json()["trial_days"] == 0
    assert http.post("/billing/checkout").status_code == 200
    form = fake.calls("POST", "/v1/checkout/sessions")[-1]
    assert form["customer"] == "cus_old"
    assert "subscription_data[trial_period_days]" not in form
    assert len(fake.calls("POST", "/v1/customers")) == 1, "a returning member keeps their one customer"


def test_no_free_trial_when_the_operator_turns_it_off(db, http, fake):
    settings.put(db, "trial_days", 0)
    sign_in(http, person(db))
    assert http.get("/billing/plan").json()["trial_days"] == 0
    assert http.post("/billing/checkout").status_code == 200
    assert "subscription_data[trial_period_days]" not in fake.calls("POST", "/v1/checkout/sessions")[0]


def test_opening_the_form_again_ends_the_one_opened_before(db, http, fake):
    """Two tabs must not become two memberships, each billed."""
    sign_in(http, person(db))
    http.post("/billing/checkout")
    http.post("/billing/checkout")
    assert fake.sessions["cs_1"]["status"] == "expired"
    assert fake.sessions["cs_2"]["status"] == "open"


def test_a_form_ended_a_moment_ago_does_not_stop_the_next_one(db, http, fake):
    """A plan switched quickly on the upgrade page opens forms close together, and Stripe's list can still
    say a form is open that the one before has just ended. Ending it again is refused at Stripe; the new form
    opens all the same (2026-12-11, in the sandbox: Starter's form never came)."""
    sign_in(http, person(db))
    http.post("/billing/checkout")
    http.post("/billing/checkout?plan=member")
    fake.lagging.add("cs_1")
    assert http.post("/billing/checkout").status_code == 200
    assert fake.sessions["cs_3"]["status"] == "open"


def test_somebody_with_a_running_membership_is_not_sold_a_second(db, http, fake):
    owing = person(db, stripe_customer_id="cus_9")
    fake.subscribe("cus_9", "past_due", period_end=int(time.time()) + 20 * DAY)
    sign_in(http, owing)

    answer = http.post("/billing/checkout")
    assert answer.status_code == 409
    assert not fake.calls("POST", "/v1/checkout/sessions")
    membership = http.get("/billing").json()
    assert membership["can_start"] is False and membership["status"] == "past_due"
    assert membership["member"] is False, "an unpaid membership gives nothing more than the free plan"


def test_coming_back_from_the_form_is_a_member_at_once(db, http, fake):
    """Before Stripe's webhook gets here: the person is read from Stripe the moment they are back, and the
    sign-up page's Member choice goes on to set up the search as a member."""
    newcomer = person(db)
    sign_in(http, newcomer)
    http.post("/billing/checkout")
    trial_end = int(time.time()) + 7 * DAY
    fake.subscribe("cus_1", "trialing", trial_end=trial_end, period_end=trial_end,
                   invoice=paid(0, int(time.time())))

    assert is_member(http) is False
    membership = http.post("/billing/refresh").json()
    assert membership["member"] is True and membership["status"] == "trialing"
    assert http.get("/dashboard").json() | {"onboarding": None} == {
        "stage": "onboarding", "is_admin": False, "member": True, "onboarding": None,
        "areas": EVERYTHING}
    stored = get(db, User, newcomer.id)
    assert stored.trial_ends_at.timestamp() == trial_end
    # Read off the subscription's item, where Stripe's API keeps it since 2025-03-31.
    assert stored.period_ends_at.timestamp() == trial_end
    # A trial's 0 is not a payment.
    assert stored.last_paid_at is None


def test_stripe_says_paid_failed_and_paid_again_and_the_membership_comes_goes_and_comes_back(db, http, fake):
    """A failed payment ends what the membership gives at once (owner, 2026-11-11): the free plan, until it
    is paid."""
    member = searching(db, stripe_customer_id="cus_5")
    fake.customers["cus_5"] = {"id": "cus_5", "object": "customer"}
    sign_in(http, member)
    period_end = int(time.time()) + 30 * DAY
    subscription = fake.subscribe("cus_5", "active", period_end=period_end,
                                  invoice=paid(999, int(time.time()) - 60))

    assert deliver(http, "invoice.paid", {"object": "invoice", "id": "in_1", "customer": "cus_5"}).json() == \
        {"status": "ok"}
    assert is_member(http) and http.get("/dashboard").json()["wait_hours"] == 0
    first = get(db, User, member.id)
    assert (first.subscription_status, first.last_paid_amount, first.currency) == ("active", 999, "eur")

    # The renewal's payment fails: closed at once.
    subscription.update(status="past_due",
                        latest_invoice={**paid(999, 0), "status": "open", "amount_paid": 0})
    deliver(http, "invoice.payment_failed", {"object": "invoice", "id": "in_2", "customer": "cus_5"})
    assert not is_member(http) and http.get("/dashboard").json()["wait_hours"] == 168
    assert get(db, User, member.id).last_paid_at == first.last_paid_at, "a failed payment is not a payment"

    # Paid at Stripe's portal: open again, and the payment is the last one.
    paid_at = int(time.time())
    subscription.update(status="active", latest_invoice=paid(999, paid_at))
    deliver(http, "invoice.paid", {"object": "invoice", "id": "in_2", "customer": "cus_5"})
    assert is_member(http)
    assert get(db, User, member.id).last_paid_at.timestamp() == paid_at


def test_what_stripe_has_now_wins_over_what_an_event_says(db, http, fake):
    """An old event arriving late, or twice, cannot open an ended membership: the event only says whose
    membership to read again (leadops wrote an older event over a newer one)."""
    member = person(db, stripe_customer_id="cus_7", subscription_status="active", subscription_id="sub_1")
    fake.subscribe("cus_7", "canceled", ended_at=int(time.time()) - 60)
    stale = {"object": "subscription", "id": "sub_1", "customer": "cus_7", "status": "active"}
    for _ in range(2):
        assert deliver(http, "customer.subscription.updated", stale).status_code == 200
    stored = get(db, User, member.id)
    assert stored.subscription_status == "canceled"
    sign_in(http, member)
    assert is_member(http) is False


def test_an_older_read_of_stripe_is_never_written_over_a_newer_one(db, fake):
    """Stripe sends the last failed payment and the cancel within a second (2026-11-11, test clock), and two
    syncs at once may finish in either order: the one that read Stripe first must not write last."""
    from datetime import timedelta

    from services.api.billing_routes import sync

    member = person(db, stripe_customer_id="cus_13", subscription_status="canceled",
                    billing_synced_at=now() + timedelta(seconds=5))
    fake.subscribe("cus_13", "past_due", period_end=int(time.time()) + DAY)

    assert sync(db, get(db, User, member.id)).subscription_status == "canceled"
    db[User.COLLECTION].update_one({"_id": member.id},
                                   {"$set": {"billing_synced_at": now() - timedelta(seconds=5)}})
    assert sync(db, get(db, User, member.id)).subscription_status == "past_due", "a newer read writes"


def test_a_cancelled_membership_runs_to_the_end_of_what_was_paid(db, http, fake):
    member = person(db, stripe_customer_id="cus_8")
    ends = int(time.time()) + 10 * DAY
    fake.subscribe("cus_8", "active", period_end=ends, cancel_at=ends)
    deliver(http, "customer.subscription.updated",
            {"object": "subscription", "id": "sub_1", "customer": "cus_8"})
    sign_in(http, member)
    membership = http.get("/billing").json()
    assert membership["member"] is True
    assert membership["cancels_at"] is not None and membership["status"] == "active"
    assert get(db, User, member.id).cancels_at.timestamp() == ends


def test_a_webhook_not_signed_with_the_endpoints_secret_changes_nothing(db, http, fake):
    member = person(db, stripe_customer_id="cus_3")
    fake.subscribe("cus_3", "active", period_end=int(time.time()) + DAY)
    event = {"object": "invoice", "id": "in_1", "customer": "cus_3"}

    assert deliver(http, "invoice.paid", event, secret="whsec_somebody_else").status_code == 400
    # A signature replayed from long ago.
    assert deliver(http, "invoice.paid", event, at=int(time.time()) - 3600).status_code == 400
    assert http.post("/billing/webhook", content=b"{}").status_code == 400
    assert get(db, User, member.id).subscription_status is None
    assert not fake.calls("GET", "/v1/subscriptions"), "nothing unsigned makes the site read Stripe"


def test_events_the_site_does_not_use_or_customers_it_does_not_know_are_acknowledged(db, http, fake):
    """Answered 200, so Stripe does not send them again for three days."""
    ignored = deliver(http, "customer.updated", {"object": "customer", "id": "cus_x"})
    assert ignored.json() == {"status": "ignored"}
    stranger = deliver(http, "invoice.paid", {"object": "invoice", "id": "in_1", "customer": "cus_nobody"})
    assert stranger.json() == {"status": "unknown customer"}


def test_stripe_down_says_try_again_and_a_webhook_is_sent_again(db, http, fake):
    member = person(db, stripe_customer_id="cus_4")
    sign_in(http, member)
    fake.down = True
    answer = http.post("/billing/checkout")
    assert answer.status_code == 503 and "Try again" in answer.json()["detail"]
    assert http.post("/billing/refresh").status_code == 503
    # 503: Stripe delivers it again later, when it can be read back.
    again = deliver(http, "invoice.paid", {"object": "invoice", "id": "in_1", "customer": "cus_4"})
    assert again.status_code == 503


def test_settings_say_when_they_last_paid_and_when_the_next_payment_is(db, http, fake):
    member = person(db, stripe_customer_id="cus_6")
    next_payment, paid_at = int(time.time()) + 20 * DAY, int(time.time()) - 10 * DAY
    fake.subscribe("cus_6", "active", period_end=next_payment, invoice=paid(1250, paid_at))
    sign_in(http, member)
    http.post("/billing/refresh")

    membership = http.get("/billing").json()
    assert membership["status"] == "active" and membership["member"] is True
    assert membership["last_paid_amount"] == 1250 and membership["currency"] == "eur"
    assert membership["period_ends_at"].startswith(time.strftime("%Y-%m-%d", time.gmtime(next_payment)))
    assert membership["last_paid_at"].startswith(time.strftime("%Y-%m-%d", time.gmtime(paid_at)))
    assert membership["can_manage"] is True


def test_the_portal_is_their_own_and_comes_back_to_settings(db, http, fake):
    member = person(db, stripe_customer_id="cus_2")
    sign_in(http, member)
    assert http.post("/billing/portal").json() == {"url": "https://billing.stripe.com/p/session/test_1"}
    [portal] = fake.calls("POST", "/v1/billing_portal/sessions")
    assert portal["customer"] == "cus_2"
    assert portal["return_url"] == "https://jobs.example/settings?stripe=back"
    assert "configuration" not in portal, "the account's own portal, as saved at Stripe"

    sign_in(http, person(db))
    assert http.post("/billing/portal").status_code == 409


def test_a_plan_is_switched_or_cancelled_on_stripes_own_confirm_screen(db, http, fake):
    """Owner, 2026-12-11: somebody paying picks the other plan, or Free, on the upgrade page and lands on
    Stripe's confirm screen for that one change, already filled in, never on the portal's front page."""
    sell(db, starter=STARTER_PRICE)
    starter = person(db, stripe_customer_id="cus_7")
    running = fake.subscribe("cus_7", "active", price=STARTER_PRICE)
    sign_in(http, starter)

    assert http.post("/billing/portal?flow=member").status_code == 200
    switch = fake.calls("POST", "/v1/billing_portal/sessions")[-1]
    assert switch["flow_data[type]"] == "subscription_update_confirm"
    assert switch["flow_data[subscription_update_confirm][subscription]"] == running["id"]
    assert switch["flow_data[subscription_update_confirm][items][0][id]"] == "si_1", "its own item"
    assert switch["flow_data[subscription_update_confirm][items][0][price]"] == "price_test"
    assert switch["flow_data[after_completion][redirect][return_url]"] == "https://jobs.example/upgrade?stripe=back"

    assert http.post("/billing/portal?flow=cancel").status_code == 200
    cancel = fake.calls("POST", "/v1/billing_portal/sessions")[-1]
    assert cancel["flow_data[type]"] == "subscription_cancel"
    assert cancel["flow_data[subscription_cancel][subscription]"] == running["id"]
    assert cancel["flow_data[after_completion][redirect][return_url]"] == "https://jobs.example/settings?stripe=back"

    running["status"] = "canceled"
    assert http.post("/billing/portal?flow=starter").status_code == 409, "nothing running to switch"
    assert http.post("/billing/portal").status_code == 200, "the portal itself still opens, for invoices"
    sell(db, starter=None)
    assert http.post("/billing/portal?flow=starter").status_code == 404



def test_free_access_from_an_admin_gives_the_membership_whatever_stripe_says(db, http, fake):
    """Somebody with no membership, or one whose payment failed, is let in by the switch, and back to the
    free plan when it is off. Nothing to pause at Stripe for them: no payment is being taken."""
    operator = person(db, email=ADMIN)
    newcomer = person(db)

    sign_in(http, operator)
    assert http.put(f"/admin/users/{newcomer.id}/free-access", json={"on": True}).status_code == 200
    detail = http.get(f"/admin/users/{newcomer.id}").json()["user"]
    assert detail["member"] is True and detail["free_access_at"] is not None
    sign_in(http, newcomer)
    assert is_member(http) and http.get("/billing").json()["free_access"] is True

    sign_in(http, operator)
    http.put(f"/admin/users/{newcomer.id}/free-access", json={"on": False})
    sign_in(http, newcomer)
    assert is_member(http) is False
    assert {method for method, _path, _params in fake.sent} <= {"GET"}, "nothing at Stripe to change"


def test_free_access_holds_what_stripe_charges_and_ending_it_starts_it_again(db, http, fake):
    """Owner, 2026-11-12: "turn it on, make it free, and then turn it off and its activated again, and this
    can be in cycles". On: their membership's payments are paused at Stripe with each invoice voided, and one
    already owed voided too, which Stripe would otherwise keep trying to take. Off: they start again from the
    next one. Each asked twice, as a double click does."""
    operator = person(db, email=ADMIN)
    fake.customers["cus_10"] = {"id": "cus_10", "object": "customer"}
    subscription = fake.subscribe("cus_10", "past_due", period_end=int(time.time()) + 20 * DAY)
    owed = fake.bill(subscription)
    let_in = person(db, stripe_customer_id="cus_10")
    sign_in(http, operator)

    for cycle in range(2):
        for _ in range(2):
            assert http.put(f"/admin/users/{let_in.id}/free-access", json={"on": True}).status_code == 200
        assert subscription["pause_collection"] == {"behavior": "void"}
        assert owed["status"] == "void", "what was owed is not taken later either"
        assert get(db, User, let_in.id).free_access_at is not None
        for _ in range(2):
            assert http.put(f"/admin/users/{let_in.id}/free-access", json={"on": False}).status_code == 200
        assert subscription["pause_collection"] is None, f"cycle {cycle}: payments start again"
        assert get(db, User, let_in.id).free_access_at is None
        owed = fake.bill(subscription)

    # Stripe down: the switch does not move, so the account is never free while Stripe still charges it.
    fake.down = True
    answer = http.put(f"/admin/users/{let_in.id}/free-access", json={"on": True})
    assert answer.status_code == 503 and "Try again" in answer.json()["detail"]
    assert get(db, User, let_in.id).free_access_at is None


def test_free_access_keeps_the_day_it_was_first_given(db, http, fake):
    operator = person(db, email=ADMIN)
    let_in = person(db)
    sign_in(http, operator)
    http.put(f"/admin/users/{let_in.id}/free-access", json={"on": True})
    first = get(db, User, let_in.id).free_access_at
    http.put(f"/admin/users/{let_in.id}/free-access", json={"on": True})
    assert get(db, User, let_in.id).free_access_at == first


def test_an_admin_needs_no_membership_and_nobody_else_may_give_free_access(db, http):
    sign_in(http, person(db, email=ADMIN))
    assert is_member(http)
    member = person(db, subscription_status="active")
    sign_in(http, member)
    assert http.put(f"/admin/users/{member.id}/free-access", json={"on": True}).status_code == 404


def test_the_account_list_says_where_each_membership_stands(db, http):
    person(db, email="trial@example.com", subscription_status="trialing")
    person(db, email="free@example.com", free_access_at=now())
    sign_in(http, person(db, email=ADMIN))
    rows = {row["email"]: row for row in http.get("/admin/users?show=all").json()["users"]}
    assert rows["trial@example.com"]["membership"] == "trialing"
    assert rows["free@example.com"]["free_access"] is True


def test_deleting_an_account_ends_its_membership_at_stripe_first(db, http, fake):
    """An account deleted while Stripe still bills it is a charge nobody can stop."""
    from libs.auth import hash_password

    member = person(db, stripe_customer_id="cus_11", subscription_status="active",
                    password_hash=hash_password("a long enough password"))
    fake.customers["cus_11"] = {"id": "cus_11", "object": "customer"}
    fake.subscribe("cus_11", "active", period_end=int(time.time()) + DAY)
    sign_in(http, member)

    fake.down = True
    answer = http.request("DELETE", "/account", json={"password": "a long enough password"})
    assert answer.status_code == 503
    assert get(db, User, member.id) is not None, "not deleted while its membership could not be ended"

    fake.down = False
    assert http.request("DELETE", "/account", json={"password": "a long enough password"}).status_code == 200
    assert "cus_11" not in fake.customers
    assert fake.subscriptions[0]["status"] == "canceled"
    assert get(db, User, member.id) is None


def test_an_admin_deleting_an_account_ends_its_membership_too(db, http, fake):
    doomed = person(db, stripe_customer_id="cus_12", subscription_status="active")
    fake.customers["cus_12"] = {"id": "cus_12", "object": "customer"}
    sign_in(http, person(db, email=ADMIN))
    answer = http.request("DELETE", f"/admin/users/{doomed.id}", json={"email": doomed.email})
    assert answer.status_code == 200
    assert "cus_12" not in fake.customers
    # A customer Stripe no longer has (deleted there by hand, or made with other keys) does not stop it.
    gone = person(db, stripe_customer_id="cus_nowhere")
    assert http.request("DELETE", f"/admin/users/{gone.id}", json={"email": gone.email}).status_code == 200
    assert get(db, User, gone.id) is None


def test_alerts_are_members_and_the_daily_email_and_the_harvest_everybodys(db, monkeypatch):
    """Alerts come with a membership (owner, 2026-11-12: "no alerts on free") and with Starter (2026-11-16); a
    free account's words are still searched for, or its list a week behind would have nothing in it, and it
    gets the daily email like everybody (owner, 2026-12-22)."""
    from libs.alerts import route
    from libs.corpus.terms import learn
    from libs.db.models import AlertCursor
    from libs.mail import daily
    from libs.tenant.repository import TenantRepository

    monkeypatch.setenv("ADMIN_EMAILS", ADMIN)
    alerts = {"telegram_status": "connected", "timezone": "UTC", "email_digest_at": None,
              "created_at": now() - timedelta(days=10)}
    paying = person(db, subscription_status="active", **alerts)
    starter = person(db, subscription_status="active", subscription_plan="starter", **alerts)
    lapsed = person(db, subscription_status="past_due", **alerts)
    let_in = person(db, free_access_at=now(), **alerts)
    operator = person(db, email=ADMIN, **alerts)
    for each in (paying, starter, lapsed, let_in, operator):
        insert(db, UserConfig(user_id=each.id, config={"sections": []}))
        insert(db, Alert(user_id=each.id, name="Engineers", words=["engineer"], created_at=each.created_at,
                         channels=["bell", "telegram"]))
    learn(db, ["engineer"])
    # Something new for those words, read before Starter's three days, so every plan with alerts hears of it.
    read = now() - timedelta(days=4)
    insert(db, CorpusJob(title="Engineer", company="Acme", url="https://example.com/1", source="greenhouse",
                         description="We build things.", first_seen_at=read, described_at=read))
    for wait in ("0", "72"):
        db[AlertCursor.COLLECTION].insert_one({"_id": wait, "at": read - timedelta(minutes=1)})

    route(db)
    notified = set(db[QueueJob.COLLECTION].distinct(
        "user_id", {"lane": "notify", "payload.digest": {"$ne": True}}))
    assert notified == {paying.id, starter.id, let_in.id, operator.id}

    monkeypatch.setattr("libs.mail.daily.due", lambda *_args, **_kwargs: True)
    daily.dispatch(db)
    emailed = set(db[QueueJob.COLLECTION].distinct("user_id", {"lane": "notify", "payload.digest": True}))
    assert emailed == {paying.id, starter.id, lapsed.id, let_in.id, operator.id}

    assert set(TenantRepository(db).active_configs()) == {paying.id, starter.id, lapsed.id, let_in.id,
                                                          operator.id}


def test_setup_problems_are_named(monkeypatch):
    from services.api.billing_routes import setup_problems

    for name in ("STRIPE_SECRET_KEY", "STRIPE_PUBLISHABLE_KEY", "STRIPE_PRICE_ID", "STRIPE_STARTER_PRICE_ID",
                 "STRIPE_WEBHOOK_SECRET"):
        monkeypatch.delenv(name, raising=False)
    assert len(setup_problems()) == 3
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_x")
    monkeypatch.setenv("STRIPE_PUBLISHABLE_KEY", "pk_test_x")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_x")
    [mixed] = setup_problems()
    assert "STRIPE_SECRET_KEY" in mixed and "STRIPE_PUBLISHABLE_KEY" in mixed, "a live key beside a test one"
    monkeypatch.setenv("STRIPE_PRICE_ID", "price_x")
    assert any("STRIPE_PRICE_ID" in problem for problem in setup_problems()), "a price nothing sells at"


def test_without_stripe_the_payment_form_says_so_and_no_price_is_made_up(db, monkeypatch):
    os.environ.setdefault("ACCESS_TOKEN_SECRET", "test-" + "x" * 40)
    monkeypatch.setenv("DISABLE_RATE_LIMIT", "1")
    for name in ("STRIPE_SECRET_KEY", "STRIPE_PUBLISHABLE_KEY", "STRIPE_PRICE_ID", "STRIPE_WEBHOOK_SECRET"):
        monkeypatch.delenv(name, raising=False)
    from fastapi.testclient import TestClient

    from services.api import billing_routes
    from services.api.app import app
    billing_routes._stripe.cache_clear()
    with TestClient(app, base_url="https://testserver") as http:
        sign_in(http, person(db))
        assert http.get("/billing/plan").json() is None
        membership = http.get("/billing").json()
        assert membership["plan"] is None and membership["publishable_key"] is None
        answer = http.post("/billing/checkout")
        assert answer.status_code == 503 and "aren't set up" in answer.json()["detail"]


def test_a_customer_stripe_does_not_have_is_forgotten_and_a_real_one_made(db, http, fake):
    """Test mode's customer, asked with live keys: what was read of it opens nothing, and the payment form
    makes a real customer rather than failing for good."""
    tested = person(db, stripe_customer_id="cus_testmode", subscription_id="sub_testmode",
                    subscription_status="trialing")
    fake.gone.add("cus_testmode")
    sign_in(http, tested)
    assert is_member(http), "a member until Stripe is asked"

    answer = http.post("/billing/checkout")
    assert answer.status_code == 200
    stored = get(db, User, tested.id)
    assert stored.stripe_customer_id == "cus_1" and stored.subscription_status is None
    form = fake.calls("POST", "/v1/checkout/sessions")[-1]
    assert form["customer"] == "cus_1"
    assert form["subscription_data[trial_period_days]"] == "7", "a trial in test mode was no trial"
    assert is_member(http) is False


def test_after_the_keys_change_every_account_is_read_again(db, fake):
    """`python -m services.api.billing_routes`, run once after moving between test and live keys."""
    from services.api.billing_routes import reread_all

    tested = person(db, stripe_customer_id="cus_testmode", subscription_status="active")
    paying = person(db, stripe_customer_id="cus_live")
    person(db)
    fake.gone.add("cus_testmode")
    fake.subscribe("cus_live", "active", period_end=int(time.time()) + DAY)

    assert reread_all(db) == {"none": 1, "active": 1}
    assert get(db, User, tested.id).subscription_status is None
    assert get(db, User, tested.id).stripe_customer_id is None
    assert get(db, User, paying.id).subscription_status == "active"


def test_the_deploy_lets_in_every_account_there_was_before_memberships_once(db, capsys):
    """Owner, 2026-11-11: "existing accounts get free access right now all of them". The deploy's schema
    step does it, and only the first time, or an admin's later Off would be undone and the next signup let
    in."""
    from libs.db.__main__ import main
    from libs.membership import is_member

    there = [person(db), person(db, subscription_status="past_due"),
             person(db, status="pending_verification")]
    main()
    assert "3 account(s) from before memberships given free access" in capsys.readouterr().out
    assert all(is_member(db, each.id) for each in there)

    later = person(db)
    db[User.COLLECTION].update_one({"_id": there[0].id}, {"$set": {"free_access_at": None}})
    main()
    assert "free access" not in capsys.readouterr().out
    assert not is_member(db, later.id), "an account made afterwards pays"
    assert not is_member(db, there[0].id), "an admin's Off stays off"


# ── a Discord account, linked for RoleLogic ─────────────────────────────────────────────────────────────
# Owner, 2026-11-19: "link their discord first through the app, and then they can join the group after, so
# we can assign proper roles for them". Discord's page says yes, the site reads the account, and Stripe
# carries its id as `discord_user_id` on the customer and the running subscription, where RoleLogic reads it
# to give the Starter or Member role (`services/api/discord_routes.py`).

CLIENT = ("discord-client-1", "discord-secret-1")
BASIC = "Basic " + base64.b64encode(":".join(CLIENT).encode()).decode()
JORDAN = {"id": "111111111111111111", "username": "jordan_e", "global_name": "Jordan E"}
SAM = {"id": "222222222222222222", "username": "sam", "global_name": None}


@pytest.fixture()
def discord(monkeypatch):
    """Discord's API in memory: a code for each account that said yes, refused for anything else, and the
    exact request the site has to send for it."""
    from services.api import discord_routes

    monkeypatch.setenv("DISCORD_CLIENT_ID", CLIENT[0])
    monkeypatch.setenv("DISCORD_CLIENT_SECRET", CLIENT[1])
    accounts = {"code-jordan": JORDAN, "code-sam": SAM}

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v10/oauth2/token":
            form = {key: value for key, [value] in parse_qs(request.content.decode()).items()}
            assert request.headers["authorization"] == BASIC
            assert form["grant_type"] == "authorization_code"
            assert form["redirect_uri"] == "https://jobs.example/discord/callback"
            if form["code"] not in accounts:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": f"token-{form['code']}",
                                             "token_type": "Bearer"})
        if request.url.path == "/api/v10/users/@me":
            code = request.headers["authorization"].removeprefix("Bearer token-")
            return httpx.Response(200, json=accounts[code])
        return httpx.Response(404)

    monkeypatch.setattr(discord_routes, "_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(answer)))


def _link(http, code: str, **change) -> httpx.Response:
    """Settings' "Link my Discord", Discord's page, and Discord sending them back with `code`."""
    page = urlsplit(http.post("/discord/link").json()["url"])
    asked = {key: value for key, [value] in parse_qs(page.query).items()}
    assert (page.netloc, page.path) == ("discord.com", "/oauth2/authorize")
    assert asked["client_id"] == CLIENT[0] and asked["scope"] == "identify"
    assert asked["redirect_uri"] == "https://jobs.example/discord/callback"
    return http.get("/discord/callback", params={"code": code, "state": asked["state"], **change},
                    follow_redirects=False)


def _member(db, fake) -> tuple[User, dict]:
    """A Member, paying, as Stripe and the account both hold it."""
    customer = f"cus_{uuid.uuid4().hex[:6]}"
    fake.customers[customer] = {"id": customer, "object": "customer", "email": "m@example.com",
                                "metadata": {}}
    subscription = fake.subscribe(customer, "active")
    return person(db, stripe_customer_id=customer, subscription_id=subscription["id"],
                  subscription_status="active", subscription_plan="member"), subscription


def test_a_member_links_their_discord_and_stripe_carries_it_for_rolelogic(db, http, fake, discord):
    member, subscription = _member(db, fake)
    sign_in(http, member)
    assert http.get("/discord").json() == {"available": True, "name": None}

    back = _link(http, "code-jordan")
    assert (back.status_code, back.headers["location"]) == (303, "https://jobs.example/help?discord=linked")
    assert http.get("/discord").json() == {"available": True, "name": "Jordan E"}
    assert get(db, User, member.id).discord_id == JORDAN["id"]
    assert fake.customers[member.stripe_customer_id]["metadata"]["discord_user_id"] == JORDAN["id"]
    assert subscription["metadata"]["discord_user_id"] == JORDAN["id"]

    # Unlinked: gone here and at Stripe, so RoleLogic takes the role away.
    assert http.delete("/discord").json() == {"available": True, "name": None}
    assert get(db, User, member.id).discord_id is None
    assert "discord_user_id" not in fake.customers[member.stripe_customer_id]["metadata"]
    assert "discord_user_id" not in subscription["metadata"]


def test_a_discord_linked_before_paying_reaches_the_customer_and_subscription_stripe_makes(db, http, fake,
                                                                                           discord):
    """Linked on the free plan, nothing is sent to Stripe: there is nothing there yet. The payment form then
    makes the customer and the subscription with it; and a subscription from a form opened before linking is
    told at the next read."""
    newcomer = person(db)
    sign_in(http, newcomer)
    assert _link(http, "code-sam").headers["location"].endswith("/help?discord=linked")
    assert fake.sent == [], "no customer at Stripe yet, so nothing to tell it"
    assert http.get("/discord").json()["name"] == "sam", "no display name: the user name"

    assert http.post("/billing/checkout").status_code == 200
    [made] = fake.customers.values()
    assert made["metadata"] == {"user_id": str(newcomer.id), "discord_user_id": SAM["id"]}
    form = fake.calls("POST", "/v1/checkout/sessions")[-1]
    assert form["subscription_data[metadata][discord_user_id]"] == SAM["id"]

    older = fake.subscribe(made["id"], "active")
    assert "discord_user_id" not in older["metadata"]
    assert http.post("/billing/refresh").status_code == 200
    assert older["metadata"]["discord_user_id"] == SAM["id"]


def test_a_return_from_discord_counts_only_with_a_state_this_site_signed_for_linking(db, http, discord):
    from libs.auth.access import sign_for
    from tests.conftest import access_cookie

    someone = person(db)
    sign_in(http, someone)
    cookie = http.cookies.get("access_token")
    for state in ("", "not-a-token", cookie, sign_for(someone.id, "password-reset", timedelta(minutes=5)),
                  sign_for(someone.id, "discord-link", timedelta(seconds=-1))):
        back = http.get("/discord/callback", params={"code": "code-jordan", "state": state},
                        follow_redirects=False)
        assert back.headers["location"].endswith("/help?discord=failed"), state
    assert get(db, User, someone.id).discord_id is None

    assert _link(http, "code-nobody").headers["location"].endswith("/help?discord=failed")
    assert _link(http, "code-jordan", error="access_denied").headers["location"].endswith(
        "/help?discord=cancelled")
    assert get(db, User, someone.id).discord_id is None

    # A link's state is no access token: as a cookie it signs nobody in.
    http.cookies.set("access_token", sign_for(someone.id, "discord-link", timedelta(minutes=5)), path="/")
    assert http.get("/discord").status_code == 401
    http.cookies.set("access_token", access_cookie(db, someone.id), path="/")
    assert http.get("/discord").status_code == 200


def test_a_link_one_person_asked_for_links_nothing_in_another_persons_browser(db, http, discord):
    """The return from Discord named its account by the state alone. So a link one person asked for and sent
    to another, opened in that one's browser, put their Discord account on the first person's account and
    took it, and their plan's role, off their own (2026-11-20). The browser that comes back is the one that
    asked."""
    asker, opener = person(db), person(db)
    sign_in(http, asker)
    page = urlsplit(http.post("/discord/link").json()["url"])
    state = parse_qs(page.query)["state"][0]

    sign_in(http, opener)
    back = http.get("/discord/callback", params={"code": "code-jordan", "state": state},
                    follow_redirects=False)

    assert back.headers["location"].endswith("/help?discord=failed")
    assert (get(db, User, asker.id).discord_id, get(db, User, opener.id).discord_id) == (None, None)


def test_a_discord_account_is_one_persons(db, http, fake, discord):
    """Linked again from another account, it leaves the first, at Stripe too: a plan's role goes with one
    account only."""
    first, subscription = _member(db, fake)
    sign_in(http, first)
    _link(http, "code-jordan")
    second = person(db)
    sign_in(http, second)
    _link(http, "code-jordan")
    assert (get(db, User, first.id).discord_id, get(db, User, second.id).discord_id) == (None, JORDAN["id"])
    assert "discord_user_id" not in subscription["metadata"]


def test_without_the_discord_application_only_joining_is_offered(db, http, monkeypatch):
    for name in ("DISCORD_CLIENT_ID", "DISCORD_CLIENT_SECRET"):
        monkeypatch.delenv(name, raising=False)
    sign_in(http, person(db))
    assert http.get("/discord").json() == {"available": False, "name": None}
    assert http.post("/discord/link").status_code == 503


def test_the_operators_are_told_when_a_membership_starts_is_paid_fails_and_ends(db, http, fake):
    """Owner, 2026-12-05: "a notification system for admins, for when new subs arrive". Told once a change,
    however many of Stripe's events carry it."""
    from libs.db.models import UserNotification

    operator = person(db, email=ADMIN)
    member = person(db, stripe_customer_id="cus_9")
    fake.customers["cus_9"] = {"id": "cus_9", "object": "customer"}
    subscription = fake.subscribe("cus_9", "trialing", trial_end=int(time.time()) + 7 * DAY)
    event = {"object": "subscription", "id": "sub_1", "customer": "cus_9"}

    for status in ("trialing", "trialing", "active", "past_due", "canceled"):
        subscription.update(status=status)
        deliver(http, "customer.subscription.updated", event)

    told = [(row["event"], row["body"]) for row in
            db[UserNotification.COLLECTION].find({"user_id": operator.id}).sort("created_at", 1)]
    assert told == [("admin.new_member", f"{member.email}, Member, trial started"),
                    ("admin.new_member", f"{member.email}, Member, trial ended, now paying"),
                    ("admin.payment_failed", f"{member.email}, Member"),
                    ("admin.member_left", f"{member.email}, Member")]
    assert not db[UserNotification.COLLECTION].count_documents({"user_id": member.id})
