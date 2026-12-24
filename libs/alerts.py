"""Alerts: named searches a person follows, each sending what it finds to the bell, their phone or Telegram
(owner, 2026-11-17). Starter and Member have them (`libs.membership`). The daily email is everybody's, of
their Jobs page (`libs.mail.daily`), and no alert's since 2026-12-22.

An alert is the person's Jobs list with words of its own, narrowed by the filters every list has (owner,
2026-12-08: "configured the same way as the filters are on the jobs page"): its words start as My search's
and change for that alert alone, and None keeps My search's as they are.

**One pass for everybody, not a query per person.** Every ten seconds (`route`, on the notifier's own clock)
the jobs that joined a list since the last pass are read once, with only what an alert looks at, and every
alert's words are looked up in the words each of them already carries (`Rule.catches`, `libs.corpus.terms`).
Nobody costs a query unless something of theirs got that far, and nothing reads what was sent before. What
did is asked of the database once for everybody: on the list with the alert's words and its filters
(`libs.matching.on_lists`, the Jobs page's own question and its own filters, so the alert and the page
cannot disagree), and a match score (`libs.fit`). On 500 accounts the per-account way it replaced spent
18.5 s a minute; see CHANGELOG 2026-11-17 for this one's number.

What was caught goes on the person's row for the job (`UserJobState.alerted_at`, `alerts`), once however many
of their alerts caught it, and the `notify` lane sends it (`services.notifier.deliver`).

**When a job reaches an alert** is when it joins the person's list (`libs.membership.Arrival`): as soon as its
whole text is read for a member, and for a plan that waits, then too for a job in its share and its wait
later for the rest (owner, 2026-11-17: Starter's alerts keep its three days; 2026-12-23: and its one in two
at once). So a pass reads once per wait, each from its own cursor (`AlertCursor`), and a job is heard in the
pass of the wait it has for that person.
"""
from __future__ import annotations

import logging
import uuid as _uuid
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import NamedTuple

from pymongo import UpdateOne
from pymongo.database import Database

from libs import fit
from libs.corpus.freshness import platform_windows, showable
from libs.corpus.geo import CITIES, COUNTRIES
from libs.corpus.repository import TYPED
from libs.corpus.terms import learn
from libs.corpus.texts import texts
from libs.corpus.words import norm, terms_of
from libs.db import find, insert, lease, next_ids, now
from libs.db.models import Alert, AlertCursor, CorpusJob, User, UserConfig, UserJobState, Word
from libs.matching import Ask, green_words, narrowing, on_lists
from libs.membership import STARTER, Arrival, arrival, having, starters, wait_hours
from libs.queue import enqueue_many

logger = logging.getLogger(__name__)

# The alert every account starts with: their Jobs list as it fills, what alerts were before 2026-11-17.
MY_SEARCH = "My search"
# How many new jobs one pass reads for one wait. Ten seconds bring a handful; a notifier back from a stop
# reads its backlog this many a pass rather than all at once.
PASS_JOBS = 2_000
# How long after a job's text is stamped it is read: the stamp and the write that stores it are a round trip
# apart, and a pass that read between the two would leave the job behind its cursor for good.
SETTLE = timedelta(seconds=10)
# How often a pass runs, on the notifier's own sweep (`services.notifier`): a job whose text is read now
# reaches a member's phone within about this long, `SETTLE` more, and the worker's idle wait at most:
# 10-25 s.
# Ten rather than sixty (2026-11-18, the owner: "speedy"): a pass with a handful of new jobs costs about
# what one with a minute's does, 380 ms against 813 ms for 500 broad accounts, so 2.3 s of work a minute
# against 0.8; one with nothing new, 47 ms.
EVERY_SECONDS = 10.0
# The most one pass holds the lease for: its own interval, so a process that stopped mid-pass lets the next
# one in when it is due, and no second clock decides it (CLAUDE.md §6).
LEASE_SECONDS = EVERY_SECONDS
# What a posting is read with: all an alert looks at before the database is asked.
_FIELDS = {"title": 1, "terms": 1, "terms_at": 1, "described_at": 1, "lot": 1}
# How a job reaches a member's list: at once, every one.
AT_ONCE = Arrival(1.0, 0)


@dataclass(frozen=True)
class Rule:
    """An alert, made ready to test postings with: the words one of which a job must have, or None when a
    posting's words cannot say (no word asked for, or one not in the words index yet) and the database
    decides alone."""

    alert: Alert
    words: frozenset[str] | None

    def catches(self, job: dict) -> bool:
        """Whether a posting, as a pass reads it, may be one for this alert: a job with none of its words
        cannot be, so it stops here. The rest is asked of the database (`on_lists`)."""
        return self.words is None or not self.words.isdisjoint(job.get("terms") or ())

    def ask(self, jobs: list[int]) -> Ask:
        """The database's question about these jobs: on the list, with this alert's words and filters."""
        alert = self.alert
        return Ask(alert.user_id, jobs, alert.words, tuple(narrowing(
            remote=True if alert.remote else None, continent=alert.continent, country=alert.country or [],
            city=alert.city, source=alert.source, company=alert.company)), own_places=alert.own_places)


class Pass(NamedTuple):
    """What a pass did: the new jobs it read, and the (person, job) it caught."""

    read: int = 0
    caught: int = 0


def route(db: Database) -> Pass:
    """One pass: every job that joined somebody's list since the last pass against every alert that may hear
    of it. Whoever had one caught is queued to be sent it. Run by one notifier at a time."""
    with lease(db, "alerts.route", LEASE_SECONDS) as mine:
        if not mine:
            return Pass()
        accounts = db[User.COLLECTION].distinct("_id", {"$and": [{"status": "active"}, having("alerts")]})
        waiting = set(db[User.COLLECTION].distinct("_id", {"$and": [{"_id": {"$in": accounts}}, starters()]}))
        late = arrival(db, STARTER)
        plans = {account: late if account in waiting else AT_ONCE for account in accounts}
        # A pass for Starter's wait whether or not a job waits it now, so its cursor never falls behind: one
        # left standing while every job came at once would send days of old jobs when a share is set again.
        by_wait: dict[int, list[Alert]] = {0: [], wait_hours(db, STARTER): []}
        for alert in find(db, Alert, {"on": True, "user_id": {"$in": accounts}}):
            for wait in plans[alert.user_id].waits:
                by_wait[wait].append(alert)
        done = [_pass(db, wait, alerts, plans) for wait, alerts in by_wait.items()]
        return Pass(sum(each.read for each in done), sum(each.caught for each in done))


def _pass(db: Database, wait: int, alerts: list[Alert], plans: dict[_uuid.UUID, Arrival]) -> Pass:
    """The jobs whose text was read `wait` hours ago, since this wait's cursor, against these alerts: each
    hears of those that waited that long for its person (`plans`, how jobs reach each one's list)."""
    upto = now() - timedelta(hours=wait) - SETTLE
    cursor = db[AlertCursor.COLLECTION].find_one({"_id": str(wait)})
    # The first pass starts from now, alerts announce what is new, not what the Jobs page already shows, and
    # its empty read leaves the cursor there for the next. Returning here before writing it (`>=`) made every
    # pass the first, and no alert read a job on the live site (2026-11-18).
    since = cursor["at"] if cursor else upto
    if since > upto:
        return Pass()
    rows = _joined(db, since, upto, PASS_JOBS) if alerts else []
    reached = upto
    if len(rows) == PASS_JOBS:
        # Read up to the last whole moment; the jobs stamped with the one after are the next pass's.
        reached = rows[-1]["described_at"]
        rows = [row for row in rows if row["described_at"] < reached] or rows
        reached = rows[-1]["described_at"]

    caught = _caught(db, wait, alerts, _with_words(db, rows), plans) if rows else {}
    if caught:
        at = now()
        db[UserJobState.COLLECTION].bulk_write([UpdateOne(
            {"user_id": user_id, "job_id": job_id},
            # Once: a job caught again (a plan that changed its wait) keeps when it was first caught.
            [{"$set": {"alerted_at": {"$ifNull": ["$alerted_at", at]},
                       "alerts": {"$setUnion": [{"$ifNull": ["$alerts", []]}, sorted(ids)]},
                       "created_at": {"$ifNull": ["$created_at", at]}}}],
            upsert=True) for (user_id, job_id), ids in caught.items()], ordered=False)
        people = sorted({user_id for user_id, _ in caught})
        enqueue_many(db, "notify", people, dedup_key="due")
        logger.debug("alerts: %d new job(s) read for a %dh wait; %d caught for %d account(s)", len(rows),
                     wait, len(caught), len(people))
    db[AlertCursor.COLLECTION].update_one({"_id": str(wait)}, {"$set": {"at": reached}}, upsert=True)
    return Pass(len(rows), len(caught))


def would_have_found(db: Database, alert: Alert, days: int) -> int:
    """How many jobs `alert` would have found in the last `days` days: said as it is made or changed, so an
    alert that will find nothing is seen to at once rather than after days of silence. Asked as a pass asks,
    of the jobs that joined their list in those days, each by the wait it had for them, so it cannot count by
    another rule than the one that sends. A week is about 9,000 postings, read in 0.2 s (2026-11-17)."""
    starter = db[User.COLLECTION].count_documents({"$and": [{"_id": alert.user_id}, starters()]}, limit=1)
    plan = arrival(db, STARTER) if starter else AT_ONCE
    # As if made before them: otherwise it hears only of what joins after it was made.
    made_before = replace(alert, created_at=now() - timedelta(days=days))
    found = 0
    for wait in plan.waits:
        upto = now() - timedelta(hours=wait)
        rows = _with_words(db, _joined(db, upto - timedelta(days=days), upto))
        found += len(_caught(db, wait, [made_before], rows, {alert.user_id: plan}))
    return found


def _joined(db: Database, since: datetime, upto: datetime, most: int = 0) -> list[dict]:
    """The postings whose text was read in `(since, upto]`, the oldest first, with what an alert looks at;
    `most` of them, or all."""
    return list(db[CorpusJob.COLLECTION].find(
        {"$and": [{"described_at": {"$gt": since, "$lte": upto}}, {"closed_at": None},
                  {"source": {"$ne": TYPED}}, showable(platform_windows(db))]},
        _FIELDS, sort=[("described_at", 1)], limit=most))


def _with_words(db: Database, rows: list[dict]) -> list[dict]:
    """Every posting with its words. Stored with its text (`CorpusRepository.set_description`), they are on
    the posting; one whose text was stored some other way is given them here, as they are found there
    (`libs.corpus.words.terms_of`), not passed over for a word it has."""
    if unsearched := [row["_id"] for row in rows if row.get("terms_at") is None]:
        vocabulary = sorted(db[Word.COLLECTION].distinct("_id"))
        text = texts(db, unsearched)
        for row in rows:
            if row["_id"] in text:
                row["terms"] = terms_of(row.get("title"), text[row["_id"]], vocabulary)["terms"]
    return rows


def _caught(db: Database, wait: int, alerts: list[Alert], rows: list[dict],
            plans: dict[_uuid.UUID, Arrival]) -> dict[tuple, set[int]]:
    """Which of these postings each person's alerts caught: `(user, job) -> alert ids`. Only one that waited
    `wait` hours for that person (`plans`): a job in a plan's share is heard as its text is read and not
    again when the rest arrive, and the rest not before."""
    following = sorted({alert.user_id for alert in alerts if alert.words is None})
    configs = db[UserConfig.COLLECTION].find({"user_id": {"$in": following}}, {"user_id": 1, "config": 1})
    greens = {row["user_id"]: frozenset(green_words(row.get("config"))) for row in configs}
    # A word the postings are not searched for cannot be read off them: learnt now, for every later posting.
    known = set(db[Word.COLLECTION].distinct("_id"))
    learn(db, sorted({word for words in greens.values() for word in words} - known))
    rules = []
    for alert in alerts:
        words = frozenset(alert.looks_for(greens.get(alert.user_id, ())))
        rules.append(Rule(alert, words if words and not words - known else None))
    hits: dict[int, list[int]] = defaultdict(list)
    for row in rows:
        joined = row["described_at"] + timedelta(hours=wait)
        for rule in rules:
            if (plans[rule.alert.user_id].wait_for(row.get("lot")) == wait
                    and rule.alert.created_at <= joined and rule.catches(row)):
                hits[rule.alert.id].append(row["_id"])
    if not hits:
        return {}

    # The rest asks the database once for everybody, of only what got that far for each alert: on its
    # person's list (less a job they skipped or applied to), with its words and its filters.
    listed = on_lists(db, {rule.alert.id: rule.ask(hits[rule.alert.id]) for rule in rules
                           if rule.alert.id in hits})
    by_id = {alert.id: alert for alert in alerts}
    scored = sorted({by_id[key].user_id for key, jobs in listed.items() if jobs and by_id[key].min_fit})
    jobs_of: dict[_uuid.UUID, set[int]] = defaultdict(set)
    for key, jobs in listed.items():
        jobs_of[by_id[key].user_id] |= jobs
    scores = _scores(db, find(db, User, {"_id": {"$in": scored}}), jobs_of)

    caught: dict[tuple, set[int]] = defaultdict(set)
    for key, jobs in listed.items():
        alert = by_id[key]
        for job_id in jobs:
            if alert.min_fit is None or scores.get(alert.user_id, {}).get(job_id, 0) >= alert.min_fit:
                caught[alert.user_id, job_id].add(alert.id)
    return dict(caught)


def _scores(db: Database, users: list[User], jobs_of: dict[_uuid.UUID, set[int]]) -> dict[_uuid.UUID, dict]:
    """These people's match scores for the jobs caught for them, as a card shows them (`libs.fit.shown`), in
    one query: a facet each. Nothing for somebody without the documents a score is made from: an alert asking
    for one then catches nothing, and the Alerts page says why."""
    facets = {}
    for user in users:
        if (made := fit.profile(db, user)) is not None:
            ids = {"$in": sorted(jobs_of[user.id])}
            facets[str(user.id)] = [{"$match": {"_id": ids, "fit_version": fit.VERSION}}, *fit.JOINED,
                                    {"$project": {"s": fit.expression(made)}}]
    if not facets:
        return {}
    every = sorted({job for user in users for job in jobs_of[user.id]})
    [made] = db[CorpusJob.COLLECTION].aggregate([{"$match": {"_id": {"$in": every}}}, {"$facet": facets}])
    return {_uuid.UUID(person): {row["_id"]: fit.shown(row["s"]) for row in rows if row.get("s") is not None}
            for person, rows in made.items()}


# ── what an alert may hold ────────────────────────────────────────────────────────────────────────

def tidy_words(words: list[str]) -> list[str]:
    """Each word as words are compared (`libs.corpus.words.norm`), once, in the order given."""
    return list(dict.fromkeys(cleaned for word in words if (cleaned := norm(word.strip()))))


def tidy_names(names: list[str]) -> list[str]:
    """Each name trimmed, once whatever its case, in the order given."""
    kept: dict[str, str] = {}
    for name in names:
        if cleaned := " ".join(name.split()):
            kept.setdefault(cleaned.casefold(), cleaned)
    return list(kept.values())


def first_alert(db: Database, user_id: _uuid.UUID, channels: list[str] | None = None) -> None:
    """"My search" for an account that has no alert yet: what every account starts with."""
    if not db[Alert.COLLECTION].count_documents({"user_id": user_id}, limit=1):
        insert(db, Alert(user_id=user_id, name=MY_SEARCH,
                         **({"channels": channels} if channels is not None else {})))


def paused_for_existing(db: Database) -> int:
    """Every alert off for an account that had paused them all, once ever (its counter, `next_ids`, says so
    after): the pause went on 2026-11-19 (owner), each alert's switch is the only one now, and somebody who
    paused must not start hearing because the pause is gone. Run by the deploy's schema step. How many
    accounts."""
    if next_ids(db, "alerts.paused_for_existing")[0] != 1:
        return 0
    paused = db[User.COLLECTION].distinct("_id", {"status": "active", "active": False})
    if paused:
        db[Alert.COLLECTION].update_many({"user_id": {"$in": paused}}, {"$set": {"on": False}})
    return len(paused)


def alerts_for_existing(db: Database) -> int:
    """"My search" for every account from before alerts were named, once ever (its counter, `next_ids`, says
    so after), so nobody's alerts stop. How many were made."""
    if next_ids(db, "alerts.for_existing")[0] != 1:
        return 0
    made = 0
    for user_id in db[User.COLLECTION].distinct("_id"):
        if not db[Alert.COLLECTION].count_documents({"user_id": user_id}, limit=1):
            first_alert(db, user_id)
            made += 1
    return made


def no_email_channel(db: Database) -> int:
    """The daily email taken off every alert that sent to it (owner, 2026-12-22): it is everybody's now, with
    the new jobs on their Jobs page (`libs.mail.daily`), and switched off in Settings. Run by the deploy's
    schema step; how many alerts."""
    return db[Alert.COLLECTION].update_many({"channels": "email"},
                                            {"$pull": {"channels": "email"}}).modified_count


def reshaped(db: Database) -> int:
    """Every alert stored before 2026-12-08 in the shape the filters of a list have (owner, 2026-12-08), each
    finding what it found as nearly as that shape can say: its typed words its own words (they were looked for
    anywhere, now on the person's list with every one of My search's other conditions); following My search
    with none, My search's words as they are (None); following nothing, no word asked for. Its places are its
    own: a country of My search's names is its countries, a city its town ("DK/Copenhagen"), and a city inside
    a country also picked is left out, as the whole country was wanted and a town picked inside it now narrows
    it; with none, following My search kept My search's countries (None) and following nothing was everywhere
    (none of its own). Job sites and companies are renamed. Run by the deploy's schema step, before the prune
    that would drop the old fields; an alert in the new shape is left alone. How many."""
    old = Alert.RETIRED
    done = 0
    for row in db[Alert.COLLECTION].find({"$or": [{name: {"$exists": True}} for name in old]}):
        places = row.get("places") or []
        countries = sorted({code for slug in places if slug in COUNTRIES
                            for code in COUNTRIES[slug].countries})
        towns = sorted({f"{code}/{CITIES[slug].label}" for slug in places if slug in CITIES
                        for code in CITIES[slug].countries if code not in countries})
        keywords = row.get("keywords") or []
        words = keywords if keywords else None if row.get("search") else []
        mine = row.get("search") and not places
        db[Alert.COLLECTION].update_one({"_id": row["_id"]}, {
            "$set": {"words": words, "country": None if mine else countries, "city": towns,
                     "source": row.get("sources") or row.get("source") or [],
                     "company": row.get("companies") or row.get("company") or []},
            "$unset": dict.fromkeys(old, "")})
        done += 1
    return done


def last_read(db: Database) -> datetime | None:
    """When the alerts last read new jobs for a member: what the Alerts page says it checked."""
    cursor = db[AlertCursor.COLLECTION].find_one({"_id": "0"})
    return cursor["at"] if cursor else None
