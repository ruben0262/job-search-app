"""The emails to the list (owner, 2026-12-22): the daily email of the new jobs on every account's Jobs page,
free plan included, left in one tap from the email or with the switch in Settings; the request for a review,
once, three days after setting up, while Admin has it on; and Admin → Emails, which sends an admin a test of
each."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from libs.db import get, insert, now
from libs.secrets import generate_key
from tests.conftest import access_cookie, agreed, needs_db

ADMIN = "operator@example.com"


class Inbox:
    def __init__(self):
        self.sent: list[dict] = []

    def send(self, to, subject, body, *, reply_to=None, html=None, headers=None):
        self.sent.append({"to": to, "subject": subject, "body": body, "html": html, "headers": headers or {}})


@pytest.fixture(autouse=True)
def _keys(monkeypatch):
    """The platform key the links are signed with, and a site address to read them against."""
    monkeypatch.setenv("SECRETS_KEK", f"k1:{generate_key()}")
    monkeypatch.setenv("PUBLIC_URL", "https://jobs.example.com")


def _person(db, *, plan="member", **fields):
    """Somebody with one green word of their own, so no other test's posting is theirs: a member, or on the
    free plan."""
    from libs.corpus.terms import learn
    from libs.db.models import User, UserConfig

    word = f"wrangler{uuid.uuid4().hex[:8]}"
    paying = {"subscription_status": "active"} if plan == "member" else {"plan_chosen_at": now()}
    joined = now() - timedelta(days=30)
    user = insert(db, User(**{"email": f"{uuid.uuid4()}@example.com", "password_hash": "x",
                              "status": "active", "created_at": joined, "onboarding_completed_at": joined,
                              **agreed(), **paying, **fields}))
    insert(db, UserConfig(user_id=user.id, schema_version=2,
                          config={"sections": [{"platform": "all", "keywords": [word]}]}))
    learn(db, [word])
    return user, word


def _posting(db, title, *, hours_ago=1.0, lot=0.99):
    """A posting found and read `hours_ago`, its words found as its text was stored. `lot` is the number it
    was given then: in no plan's share of the new jobs (`libs.membership.Arrival`), unless a test gives it
    one that is."""
    from libs.corpus.words import terms_of
    from libs.db.models import CorpusJob, Word

    seen = now() - timedelta(hours=hours_ago)
    return insert(db, CorpusJob(url=f"https://jobs.example.com/{uuid.uuid4()}", source="test", title=title,
                                company="Acme", location="Berlin", description="Build APIs", is_remote=True,
                                posted_at=seen, first_seen_at=seen, described_at=seen, terms_at=seen, lot=lot,
                                **terms_of(title, "Build APIs", sorted(db[Word.COLLECTION].distinct("_id")))))


def _queued(db, kind="digest"):
    from libs.db.models import QueueJob

    return set(db[QueueJob.COLLECTION].distinct("user_id", {"lane": "notify", f"payload.{kind}": True}))


def _link(mail) -> dict[str, str]:
    """The account and tag in the email's "Stop these emails" link."""
    address = next(word for word in mail["body"].split() if "/unsubscribe#" in word)
    return {key: value[0] for key, value in parse_qs(urlparse(address).fragment).items()}


# ── who gets the daily email, and when ─────────────────────────────────────────────────────────

def test_it_is_due_after_the_hour_of_their_own_day_and_only_once_a_day():
    from libs.mail.daily import due

    nine_in_budapest = datetime(2026, 11, 2, 8, 0, tzinfo=UTC)
    seven_in_budapest = datetime(2026, 11, 2, 6, 0, tzinfo=UTC)

    assert due("Europe/Budapest", None, 8, moment=nine_in_budapest)
    assert not due("Europe/Budapest", None, 8, moment=seven_in_budapest), "before their morning"
    assert not due("Europe/Budapest", nine_in_budapest - timedelta(minutes=5), 8, moment=nine_in_budapest), \
        "already had today's"
    assert due("Europe/Budapest", nine_in_budapest - timedelta(days=1), 8, moment=nine_in_budapest)


@needs_db
def test_everybody_on_the_list_is_queued_whatever_their_plan_and_nobody_off_it(db):
    """The free plan too (owner, 2026-12-22: "even on the free plan"), which nothing emailed before; and
    nobody who left the list or has not confirmed their address."""
    from libs import settings
    from libs.mail import daily

    settings.put(db, "email_digest_hour", 0)
    member, _ = _person(db)
    free, _ = _person(db, plan="free")
    _person(db, unsubscribed_at=now())
    _person(db, status="pending_verification")

    assert daily.dispatch(db) == 2
    assert _queued(db) == {member.id, free.id}
    assert daily.dispatch(db) == 0, "one waiting each is enough"


@needs_db
def test_the_sweep_queues_one_email_each_and_the_notifier_sends_it(db, monkeypatch):
    """No clock of its own: the notifier's sweep queues it and its lane sends it, once a day."""
    from libs import settings
    from libs.db.models import QueueJob
    from libs.mail import daily
    from services.notifier import __main__ as notifier

    settings.put(db, "email_digest_hour", 0)  # whatever the time now, it is past their hour
    user, word = _person(db)
    _posting(db, f"Senior {word}")
    inbox = Inbox()
    monkeypatch.setattr(notifier, "_mailer", lambda: inbox)

    assert daily.dispatch(db) == 1
    notifier.handle(db, QueueJob.from_doc(db[QueueJob.COLLECTION].find_one({"user_id": user.id})))

    [mail] = inbox.sent
    assert mail["to"] == user.email and f"Senior {word}" in mail["body"]
    db[QueueJob.COLLECTION].delete_many({})
    assert daily.dispatch(db) == 0, "sent today, so not again until tomorrow"


# ── what it says ──────────────────────────────────────────────────────────────────────────────

@needs_db
def test_a_free_account_is_emailed_what_reached_its_jobs_page_since_the_last_one(db):
    """What their Jobs page shows, never sooner. On the free plan that is the new job in its share
    (`free_one_in`; owner, 2026-12-23) and the one outside it whose week ended since yesterday's email
    (`free_delay_hours`): not the one a member has seen for an hour and their page does not have, nor one that
    reached their page before yesterday's email, at the end of its week or, in their share, a week ago as it
    was read."""
    from libs.mail import daily

    user, word = _person(db, plan="free", email_digest_at=now() - timedelta(days=1))
    arrived = _posting(db, f"Arrived {word}", hours_ago=7 * 24 + 1)
    shared = _posting(db, f"Shared {word}", hours_ago=1, lot=0.1)
    _posting(db, f"Members only {word}", hours_ago=1)
    _posting(db, f"Old news {word}", hours_ago=7 * 24 + 30)
    _posting(db, f"Had it then {word}", hours_ago=7 * 24 + 1, lot=0.1)
    inbox = Inbox()

    assert daily.send(db, inbox, user) == 2

    [mail] = inbox.sent
    assert f"Arrived {word} · Acme · Berlin" in mail["body"] and f"Shared {word}" in mail["body"]
    assert not any(left_out in mail["body"] for left_out in ("Members only", "Old news", "Had it then"))
    for job in (arrived, shared):
        assert f"https://jobs.example.com/jobs?job={job.id}" in mail["body"]
    assert "https://jobs.example.com/settings" in mail["body"], "and where to switch it off"


@needs_db
def test_its_designed_version_links_each_job_with_its_words_and_shows_markup_as_words(db):
    from libs.mail import daily

    user, word = _person(db)
    job = _posting(db, f"<b>Lead</b> {word}")
    inbox = Inbox()

    assert daily.send(db, inbox, user) == 1

    html = inbox.sent[0]["html"]
    assert f'href="https://jobs.example.com/jobs?job={job.id}"' in html
    assert f"&lt;b&gt;Lead&lt;/b&gt; {word}" in html and "<b>Lead</b>" not in html
    assert f">{word}</span>" in html, "the word of theirs that put it on their page"
    assert 'href="https://jobs.example.com/unsubscribe#u=' in html and ">Stop these emails</a>" in html


def test_every_email_shows_the_sites_icon_from_a_file_the_site_serves():
    """The icon at the top of each email (owner, 2026-12-22: "so they know what site its from") is one the
    site serves: renamed or gone, every email would show a broken picture and nothing else would fail."""
    import re
    from pathlib import Path

    from libs.mail import review_email, verification_email

    site = "https://jobs.example.com/"
    emails = (verification_email(f"{site}verify", timedelta(hours=24), "hu")[2],
              review_email(maker="M", listed_as="M", review="https://review.example.com",
                           unsubscribe=f"{site}unsubscribe", settings=f"{site}settings")[2])
    public = Path(__file__).resolve().parents[1] / "web" / "public"
    for html in emails:
        pictures = re.findall(r'<img src="([^"]+)"', html)
        assert pictures, "an email with no icon"
        for picture in pictures:
            assert picture.startswith(site) and (public / picture.removeprefix(site)).is_file(), picture


@needs_db
def test_nothing_new_sends_nothing_but_counts_as_today(db):
    from libs.db.models import User
    from libs.mail import daily

    user, _ = _person(db)
    inbox = Inbox()

    assert daily.send(db, inbox, user) == 0

    assert inbox.sent == [], "no 'no new jobs' email"
    assert get(db, User, user.id).email_digest_at is not None


# ── leaving the list ─────────────────────────────────────────────────────────────────────────

@needs_db
def test_the_link_in_the_email_takes_them_off_the_list_without_signing_in(db, running, monkeypatch):
    from libs import settings
    from libs.db.models import QueueJob, User
    from libs.mail import daily

    monkeypatch.setenv("DISABLE_RATE_LIMIT", "1")
    settings.put(db, "email_digest_hour", 0)
    user, word = _person(db)
    _posting(db, f"Senior {word}")
    inbox = Inbox()
    daily.send(db, inbox, user)
    running.cookies.clear()

    answer = running.post("/unsubscribe", params=_link(inbox.sent[0]))

    assert answer.status_code == 200, answer.text
    assert get(db, User, user.id).unsubscribed_at is not None
    db[User.COLLECTION].update_one({"_id": user.id}, {"$set": {"email_digest_at": None}})
    db[QueueJob.COLLECTION].delete_many({})
    assert daily.dispatch(db) == 0, "no email for somebody off the list"


@needs_db
def test_a_mail_apps_own_unsubscribe_button_takes_them_off_in_one_post(db, running):
    """RFC 8058: the address in `List-Unsubscribe`, posted to with the body it names."""
    from libs.db.models import User
    from libs.mail import daily

    user, word = _person(db)
    _posting(db, f"Senior {word}")
    inbox = Inbox()
    daily.send(db, inbox, user)
    headers = inbox.sent[0]["headers"]
    assert headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    address = urlparse(headers["List-Unsubscribe"].strip("<>"))
    running.cookies.clear()

    answer = running.post(f"{address.path}?{address.query}", content="List-Unsubscribe=One-Click",
                          headers={"Content-Type": "application/x-www-form-urlencoded"})

    assert answer.status_code == 200, answer.text
    assert get(db, User, user.id).unsubscribed_at is not None


@needs_db
def test_a_link_made_for_another_account_or_made_up_does_nothing(db, running):
    from libs.db.models import User
    from libs.mail.unsubscribe import page_link

    mine, _ = _person(db)
    theirs, _ = _person(db)
    tag = parse_qs(urlparse(page_link(mine.id)).fragment)["t"][0]
    running.cookies.clear()

    for asked in ({"u": str(theirs.id), "t": tag}, {"u": str(theirs.id), "t": "k1.made-up"},
                  {"u": "not-an-account", "t": tag}):
        assert running.post("/unsubscribe", params=asked).status_code == 400

    assert get(db, User, theirs.id).unsubscribed_at is None


def test_a_link_still_works_after_the_platform_key_is_rotated_while_the_old_one_is_kept():
    from libs.secrets import KeyRing

    old, new = generate_key(), generate_key()
    tag = KeyRing.from_env({"SECRETS_KEK": f"k1:{old}"}).sign("unsubscribe:someone")

    assert KeyRing.from_env({"SECRETS_KEK": f"k2:{new},k1:{old}"}).signed("unsubscribe:someone", tag)
    assert not KeyRing.from_env({"SECRETS_KEK": f"k2:{new}"}).signed("unsubscribe:someone", tag)
    assert not KeyRing.from_env({"SECRETS_KEK": f"k1:{old}"}).signed("unsubscribe:somebody else", tag)


@needs_db
def test_the_switch_in_settings_turns_it_off_and_on_again(db, running, monkeypatch):
    from libs import settings
    from libs.db.models import QueueJob
    from libs.mail import daily

    monkeypatch.setenv("DISABLE_RATE_LIMIT", "1")
    settings.put(db, "email_digest_hour", 0)
    user, _ = _person(db)
    running.cookies.clear()
    running.cookies.set("access_token", access_cookie(db, user.id), path="/")

    assert running.get("/account").json()["daily_email"] is True
    assert running.put("/account/daily-email", json={"daily_email": False}).json() == {"daily_email": False}
    assert running.get("/account").json()["daily_email"] is False
    assert daily.dispatch(db) == 0

    running.put("/account/daily-email", json={"daily_email": True})
    assert running.get("/account").json()["daily_email"] is True
    assert daily.dispatch(db) == 1
    db[QueueJob.COLLECTION].delete_many({})


# ── the request for a review ────────────────────────────────────────────────────────────────────

@needs_db
def test_the_review_request_goes_once_three_days_after_setup_and_only_while_switched_on(db, monkeypatch):
    from libs import settings
    from libs.db.models import QueueJob, User
    from libs.mail import review
    from services.notifier import __main__ as notifier

    ready = now() - timedelta(days=3, hours=1)
    asked, _ = _person(db, onboarding_completed_at=ready)
    _person(db, onboarding_completed_at=now() - timedelta(days=2), plan="free")
    _person(db, onboarding_completed_at=ready, unsubscribed_at=now())
    inbox = Inbox()
    monkeypatch.setattr(notifier, "_mailer", lambda: inbox)

    assert review.dispatch(db) == 0, "off until the owner switches it on"
    settings.put(db, "review_email", 1)
    assert review.dispatch(db) == 1
    assert _queued(db, "review") == {asked.id}
    notifier.handle(db, QueueJob.from_doc(db[QueueJob.COLLECTION].find_one({"user_id": asked.id})))

    [mail] = inbox.sent
    assert mail["to"] == asked.email
    assert review.REVIEW_URL in mail["body"] and f'href="{review.REVIEW_URL}"' in mail["html"]
    assert review.LISTED_AS in mail["body"] and "honest review" in mail["body"]
    assert mail["headers"]["List-Unsubscribe"].startswith("<https://jobs.example.com/unsubscribe?u=")
    assert get(db, User, asked.id).review_asked_at is not None
    db[QueueJob.COLLECTION].delete_many({})
    assert review.dispatch(db) == 0, "asked once"


# ── the cap ───────────────────────────────────────────────────────────────────────────────────

@needs_db
def test_the_list_stops_short_of_the_cap_and_a_confirmation_link_still_goes(db, monkeypatch):
    """However long the list grows, somebody signing up still gets their link."""
    from libs.db.models import MailSend
    from libs.mail import MailCapReached, send_within_cap
    from libs.mail.quota import KEPT_FOR_ACCOUNTS

    monkeypatch.setenv("MAIL_DAILY_CAP", str(KEPT_FOR_ACCOUNTS + 1))
    insert(db, MailSend(purpose="digest"))
    inbox = Inbox()

    with pytest.raises(MailCapReached):
        send_within_cap(db, inbox, "someone@example.com", "New jobs", "…", purpose="digest")
    send_within_cap(db, inbox, "new@example.com", "Confirm your email", "…", purpose="verify_email")

    assert [mail["to"] for mail in inbox.sent] == ["new@example.com"]


# ── alerts ────────────────────────────────────────────────────────────────────────────────────

@needs_db
def test_no_alert_sends_to_the_email_now_and_the_deploy_takes_it_off_those_that_did(db, running, monkeypatch):
    """The daily email is everybody's, of their Jobs page (owner, 2026-12-22: the alerts' tick "remove
    it")."""
    from libs.alerts import no_email_channel
    from libs.db.models import Alert

    monkeypatch.setenv("DISABLE_RATE_LIMIT", "1")
    user, _ = _person(db)
    old = insert(db, Alert(user_id=user.id, name="My search", channels=["bell", "email"]))
    running.cookies.clear()
    running.cookies.set("access_token", access_cookie(db, user.id), path="/")

    assert [each["channels"] for each in running.get("/alerts").json()["alerts"]] == [["bell"]], \
        "not said while it is still stored"
    assert no_email_channel(db) == 1
    assert get(db, Alert, old.id).channels == ["bell"]
    assert running.post("/alerts", json={"name": "Mail", "channels": ["email"]}).status_code == 422


# ── Admin → Emails ───────────────────────────────────────────────────────────────────────────

@needs_db
def test_an_admin_is_sent_a_test_of_each_email_and_only_to_themselves(db, running, monkeypatch):
    from libs.db.models import User
    from libs.mail.catalogue import EMAILS
    from services.api import deps
    from services.api.app import app

    monkeypatch.setenv("DISABLE_RATE_LIMIT", "1")
    monkeypatch.setenv("ADMIN_EMAILS", ADMIN)
    inbox = Inbox()
    app.dependency_overrides[deps.get_mailer] = lambda: inbox
    operator = insert(db, User(email=ADMIN, password_hash="x", status="active", email_verified_at=now(),
                               **agreed()))
    running.cookies.clear()
    running.cookies.set("access_token", access_cookie(db, operator.id), path="/")
    try:
        listed = running.get("/admin/emails").json()
        assert [row["key"] for row in listed] == [email.key for email in EMAILS]
        for key in ("verify", "existing", "reset", "receipt", "review"):
            assert running.post(f"/admin/emails/{key}/test").json() == {"to": ADMIN}, key
        assert running.post("/admin/emails/daily/test").status_code == 409, "nothing new on their Jobs page"
        assert running.post("/admin/emails/nothing/test").status_code == 404

        someone, _ = _person(db)
        running.cookies.set("access_token", access_cookie(db, someone.id), path="/")
        assert running.post("/admin/emails/review/test").status_code == 404
    finally:
        app.dependency_overrides.clear()

    assert len(inbox.sent) == 5 and {mail["to"] for mail in inbox.sent} == {ADMIN}
    assert all(mail["subject"].startswith("[Test] ") for mail in inbox.sent)
    assert get(db, User, operator.id).review_asked_at is None, "a test asks nobody for anything"
