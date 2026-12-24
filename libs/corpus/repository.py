"""The shared corpus repository — the storage half of the `store.py` port."""
from __future__ import annotations

import random
import re
import secrets
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path

from pymongo import ReturnDocument, UpdateOne
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from libs import fit
from libs.corpus import employment, geo, langfilter, pay, titles, workfilter
from libs.corpus.freshness import DATE_ONLY, PlatformWindows, showable
from libs.corpus.geo import (
    PLACES_FILE,
    country_name,
    net_empregos_place,
    posting_place,
    read_country,
    workday_country,
)
from libs.corpus.keys import canonical_url, content_key
from libs.corpus.texts import store, texts, with_texts
from libs.corpus.words import terms_of
from libs.db import insert, next_ids, now
from libs.db.models import CorpusJob, CountryCount, Word
from libs.settings import PLATFORM_TICK_MIN

# Below this, stored text is a teaser rather than a description and the job is re-fetched from its own page.
MIN_DESCRIPTION = 200

# The most of a description kept, applied here because every description is stored here. 4,000 cut
# a third of postings mid-sentence (389 of 1,209 locally); the whole LinkedIn text of 24 of those,
# fetched 2026-11-02, was a median 5,831 characters and at most 10,260, so this keeps 23 of 24 whole.
MAX_DESCRIPTION = 12_000

# Addresses asked at once whether they are stored (`stored_urls`): each is asked by itself and by its
# canonical address, so 10,000 of 300 characters each come to 6.3 MB of the 16 MB a question may be.
STORED_ASKED_AT_ONCE = 10_000

# The source of a job somebody wrote in themselves (Add a job): theirs alone, never anybody else's match
# (owner, 2026-11-03). Read by `libs.tenant.filters.candidate_conditions`, which every match asks.
TYPED = "typed"
# The source of a job kept from a pasted link that is not LinkedIn's: shared, matched and alerted like any
# other, and applied to wherever its link goes (`libs.corpus.boards`).
LINK = "link"

# Consecutive failed reads before a posting is abandoned: never described, embedded or scored.
#
# Two, because the second attempt is already the evidence. The first failure can be a rate limit
# or a blip and deserves another IP; a second says the page has nothing to give. Every attempt on
# the LinkedIn tier is a user's own metered residential bandwidth, and before this rule the same
# ids were retried every fifteen minutes for a week.
#
# A constant rather than a platform setting on purpose — the owner asked for one simple rule. If
# an operator ever needs it different it belongs in `libs.limits` with the rest.
DESCRIBE_MAX_FAILURES = 2

# How long a job's page may give no answer at all (refused, a bot wall, a server down) before each such read
# counts against it as a failed one. No answer says nothing of the posting, and counted from the first it gave
# up on 1,398 live Workday jobs (2026-12-01); never counted, a job behind a bot wall waited for ever, six of
# them since 2026-12-03. Of 119,750 board texts read in four days, 6 came after a day (server_db, 2026-12-05).
UNANSWERED_FOR = timedelta(days=1)


def awaiting_description_conditions(windows: PlatformWindows | None = None) -> list[dict]:
    """Rows the describer will actually fetch text for, and so what every count of them counts.

    A closed posting is not worth a fetch: on the proxied tier that fetch is the user's own
    metered bandwidth, and nothing downstream will ever read the text.

    Neither is a posting nobody can be shown any more: past `windows`, judged by the Jobs page's own
    rule (`freshness.showable`), it leaves the queue and every count of it, and is never asked for.
    Measured 2026-08-08: the describer was retrying **212** thin LinkedIn rows every pass, **156 of them
    already past the age cutoff**. A rule of its own here disagreed with the page's: it read LinkedIn's
    date-only time as midnight, so a job listed at 23:50 left the queue ten minutes later (2026-11-05).

    Without its whole text is without `described_at`, which `set_description` sets the moment a job has
    `MIN_DESCRIPTION` characters of it, and nothing clears. The same jobs as measuring every text's
    length (2,482 of 24,452, none apart, 2026-11-05), read from an index (`text_queue`) rather than from
    every description: 30 ms against 160, and the admin's live view asks every second.

    `windows` is passed in rather than read here, because it is the operator's setting and this module
    is not where platform policy lives. `None` is every age.
    """
    conditions = [{"closed_at": None}, {"describe_failures": {"$lt": DESCRIBE_MAX_FAILURES}},
                  {"described_at": None}]
    if windows is not None:
        conditions.append(showable(windows))
    return conditions


# The boards whose jobs' texts are answered only in the session their list opened, and so are read with their
# lists (`services.harvester.sources.ats.fetch_workday`), never by the describer: Workday's.
IN_ITS_LISTS_SESSION = ("workday",)


def _awaiting(linkedin: bool | None, windows: PlatformWindows | None) -> dict:
    """`awaiting_description`'s question, which its count asks too: LinkedIn's postings, the others', or
    both, none of a board whose texts come with its list (`IN_ITS_LISTS_SESSION`)."""
    where = [*awaiting_description_conditions(windows), {"source": {"$nin": list(IN_ITS_LISTS_SESSION)}}]
    if linkedin is True:
        where.append({"url": {"$regex": "/jobs/view/"}})
    elif linkedin is False:
        where.append({"url": {"$not": {"$regex": "/jobs/view/"}}})
    return {"$and": where}


@dataclass(frozen=True)
class DuplicateMatch:
    """Why a candidate was considered already known — the layer that matched, and the row."""

    job_id: int
    matched_on: str      # "url" | "canonical_url" | "content_key"


class CorpusRepository:
    """Reads and writes the shared corpus."""

    def __init__(self, db: Database):
        self._db = db
        self._corpus = db[CorpusJob.COLLECTION]

    def _first(self, where: dict) -> int | None:
        row = self._corpus.find_one(where, {"_id": 1})
        return row["_id"] if row else None

    # ── dedup ────────────────────────────────────────────────────────────────────────────────

    def stored_urls(self, urls: Iterable[str]) -> set[str]:
        """Which of these addresses a posting is already stored under, as itself or as its canonical
        address: the first two of `find_duplicate`'s four questions, asked once for all of a run's links. Most
        of a run's links are ones the last run stored (824 of 972 in the log), and each was asked about on its
        own: 744 ms a thousand against 12 (2026-11-20). Asked `STORED_ASKED_AT_ONCE` at a time: Jobbird dated
        some 90,000 of its listings anew in a morning, and one question for every one was 17.6 MB, past the
        16 MB a question to MongoDB may be, so its every read stopped there (2026-12-16)."""
        asked = list(dict.fromkeys(url for url in urls if url))
        found = set()
        for start in range(0, len(asked), STORED_ASKED_AT_ONCE):
            part = asked[start:start + STORED_ASKED_AT_ONCE]
            by_canon = {canon: url for url in part if (canon := canonical_url(url))}
            either = {"$or": [{"url": {"$in": part}}, {"canonical_url": {"$in": list(by_canon)}}]}
            for row in self._corpus.find(either, {"_id": 0, "url": 1, "canonical_url": 1}):
                found |= {row["url"], by_canon.get(row.get("canonical_url"), row["url"])}
        return found & set(asked)

    def textless(self, urls: Iterable[str]) -> dict[str, int]:
        """Which of these addresses a job is stored under without its whole text, with its id."""
        if not (asked := list(dict.fromkeys(urls))):
            return {}
        return {row["url"]: row["_id"] for row in self._corpus.find(
            {"url": {"$in": asked}, "described_at": None}, {"url": 1})}

    def find_duplicate(self, url: str, title: str = "", company: str = "", location: str = "",
                       application_url: str | None = None) -> DuplicateMatch | None:
        """The four-layer check, narrowing, in the order the harvest loop applies it."""
        exact = self._first({"url": url})
        if exact is not None:
            return DuplicateMatch(exact, "url")

        canon = canonical_url(url)
        if canon is not None:
            hit = self._first({"canonical_url": canon})
            if hit is not None:
                return DuplicateMatch(hit, "canonical_url")

        hit = self._apply_url_match(canon, application_url)
        if hit is not None:
            return hit

        key = content_key(title, company, location)
        if key is not None:
            hit = self._first({"content_key": key})
            if hit is not None:
                return DuplicateMatch(hit, "content_key")

        return None

    def _apply_url_match(self, canon: str | None,
                         application_url: str | None) -> DuplicateMatch | None:
        """Match through the resolved Apply target."""
        app_canon = canonical_url(application_url or "")

        if app_canon is not None:
            hit = self._first({"$or": [{"canonical_url": app_canon},
                                       {"application_canonical_url": app_canon}]})
            if hit is not None:
                return DuplicateMatch(hit, "application_url")

        if canon is not None:
            hit = self._first({"application_canonical_url": canon})
            if hit is not None:
                return DuplicateMatch(hit, "application_url")

        return None

    def set_application_url(self, job_id: int, application_url: str) -> None:
        """Record the resolved Apply target, discovered during description fetch."""
        self._corpus.update_one({"_id": job_id}, {"$set": {
            "application_url": application_url,
            "application_canonical_url": canonical_url(application_url)}})

    # ── ingest ───────────────────────────────────────────────────────────────────────────────

    def place_board(self, address: str, country: str, name: str) -> int:
        """Every stored job of the board at `address` that is not in `country`, the one country the board
        lists jobs in, put there; how many. `name`, the country's, is added to its place, as a job of the
        board is stored with it (`sources.ats.fetch_workday`): read again by a later reader, a place naming
        nowhere ("2 Locations") or somewhere else ("ADVENTHEALTH LAKE WALES") would leave it again. 3 to 8 ms
        for each of server_db's three largest Workday companies, the largest 3,355 jobs (2026-12-14)."""
        writes = []
        where = {"url": {"$regex": f"^{re.escape(address)}/"}, "country": {"$ne": country}}
        for row in self._corpus.find(where, {"location": 1, "title": 1}):
            location = f"{row['location']}, {name}" if row.get("location") else name
            found, city = posting_place(location, title=row.get("title"), within=country)
            if found == country:
                writes.append(UpdateOne({"_id": row["_id"]},
                                        {"$set": {"location": location, "country": country, "city": city}}))
        return self._corpus.bulk_write(writes, ordered=False).modified_count if writes else 0

    def add(self, *, url: str, source: str, title: str, company: str = "", location: str = "",
            is_remote: bool | None = None, posted_at: datetime | None = None,
            easy_apply: bool | None = None, applicants: int | None = None,
            reposted: bool | None = None, workplace: str | None = None,
            fetched_at: datetime | None = None,
            discovered_via: str | None = None, within: str | None = None,
            employment_stated: str | None = None) -> int | None:
        """Insert if absent: the new id, or `None` when the URL is already stored. `within` is the country the
        board listed it in, where it lists a country at a time (`geo.posting_place`); `employment_stated` what
        the board says of its hours and term, in its words."""
        # Read once here, for everyone, rather than per user per query.
        country, city = posting_place(location, title=title, within=within)
        job = CorpusJob(
            url=url,
            canonical_url=canonical_url(url),
            content_key=content_key(title, company, location),
            source=source,
            title=title,
            company=company or None,
            location=location or None,
            country=country,
            city=city,
            is_remote=is_remote,
            posted_at=posted_at,
            # When the fetch found this row, so our latency is separable from the board's.
            fetched_at=fetched_at,
            # What the feed card reads.
            easy_apply=easy_apply,
            applicants=applicants,
            reposted=reposted,
            workplace=workplace,
            # Full-time, part-time, a contract: read again as its text arrives (`set_description`).
            employment_stated=employment_stated,
            employment=employment.read(employment_stated, title, None),
            # How the row got here.
            discovered_via=discovered_via,
            lot=draw(),
        )
        try:
            job_id = insert(self._db, job).id
        except DuplicateKeyError:
            return None
        # One more in its run, country and source, for the admin's chart (`libs.ops.countries`): jobs arrive
        # a run at a time, every `PLATFORM_TICK_MIN`. Per hour before 2026-11-05, under ids without the
        # minutes, and without the source before 2026-11-10 (`libs.ops.countries.split_by_source`).
        found = job.first_seen_at.replace(second=0, microsecond=0)
        run = found.replace(minute=found.minute - found.minute % PLATFORM_TICK_MIN)
        self._db[CountryCount.COLLECTION].update_one(
            {"_id": f"{run:%Y-%m-%dT%H:%M}|{job.country or ''}|{job.source}"},
            {"$inc": {"jobs": 1},
             "$setOnInsert": {"hour": run, "country": job.country, "source": job.source}}, upsert=True)
        return job_id

    def add_typed(self, *, url: str, title: str, company: str, location: str, description: str) -> int:
        """A job a person wrote in, kept for them alone: their own mark on it (`added_at`) is the only way
        to it. Not a public posting, so nothing about it may stand in for one:
        - no dedup key, or the harvest would take the real posting for it and never store it;
        - its own address, as an address is stored once and the real posting may come to have this one.
          The page's address with `#typed-…` after it, which still opens the page;
        - no candidate for anybody's words, alerts included (`TYPED`).
        It holds nobody's name: whose it is lives on their own row (TENANT_SAFETY §1, rule 2)."""
        country, city = posting_place(location, title=title)
        job = CorpusJob(url=f"{url.split('#', 1)[0]}#typed-{secrets.token_hex(6)}", source=TYPED, title=title,
                        company=company or None, location=location or None, country=country, city=city,
                        discovered_via=TYPED, lot=draw())
        job_id = insert(self._db, job).id
        self.set_description(job_id, description)
        return job_id

    def set_description(self, job_id: int, description: str) -> bool:
        """Attach fetched description text, up to `MAX_DESCRIPTION` of it, and which of everyone's words the
        job has (`libs.corpus.terms`), in the same write: a job's words are found the moment its text is."""
        description = description[:MAX_DESCRIPTION]
        row = self._corpus.find_one({"_id": job_id}, {"title": 1, "location": 1, "is_remote": 1,
                                                      "workplace": 1, "described_at": 1,
                                                      "employment_stated": 1})
        if row is None:
            return False
        if texts(self._db, [job_id]).get(job_id) == description:
            self._corpus.update_one({"_id": job_id}, {"$set": {"description_fetched_at": now()}})
            return False

        vocabulary = self._vocabulary()
        language = langfilter.detect_language(description)
        changes = {"description_fetched_at": now(),
                   # Read once here rather than per reader per pass: the language is a fact about the posting,
                   # and so is the pay it states, which a minimum salary is compared with (`libs.corpus.pay`).
                   "language": language,
                   "salary_top_eur": pay.top_eur(description),
                   **terms_of(row["title"], description, vocabulary), "terms_at": now(),
                   # What the fit score reads of it (`libs.fit`), read from the text and kept beside it.
                   "fit_version": fit.VERSION,
                   "employment": employment.read(row.get("employment_stated"), row["title"], description)}
        if len(description) >= MIN_DESCRIPTION and not row.get("described_at"):
            # A whole job from now: alerts wait for this, not for the posting to be found.
            changes["described_at"] = now()
        # Classify the working arrangement now the text exists, if nothing authoritative has.
        if row["workplace"] is None:
            changes["workplace"] = workfilter.classify(
                row["title"], row["location"] or "", description, row["is_remote"])
        # The text and features first: a posting that reads as described has them to read
        # (`libs.corpus.texts`, `libs.fit.store`).
        store(self._db, job_id, description)
        fit.store(self._db, job_id, fit.job(row["title"], description, language))
        self._corpus.update_one({"_id": job_id}, {"$set": changes, "$unset": {"fit": ""}})
        # A word that joined the vocabulary while this was written: `terms.catch_up` looks for a new word only
        # in postings that already have their words, and this one may not have had them yet when it looked.
        if late := sorted(set(self._vocabulary()) - set(vocabulary)):
            found = terms_of(row["title"], description, late)
            self._corpus.update_one({"_id": job_id}, {"$addToSet": {
                "terms": {"$each": found["terms"]}, "title_terms": {"$each": found["title_terms"]}}})
        return True

    def _vocabulary(self) -> list[str]:
        """Every green word anybody has, as `libs.corpus.terms.catch_up` keeps them."""
        return self._db[Word.COLLECTION].distinct("_id")

    # ── what each stage is still waiting for ──────────────────────────────────────────────────
    #
    # Defined here, beside the workers that consume them, and imported by the operator dashboard
    # rather than restated there. The dashboard used to ask a different question from the workers, so
    # a **closed** posting with text and no vector counted as waiting to be embedded forever: the
    # embedder skips closed rows on purpose, so the backlog could never drain. Two rows sat there
    # for 25 hours reading as a stuck pipeline, and nothing was stuck.

    def awaiting_description(self, *, limit: int = 200, linkedin: bool | None = None,
                             windows: PlatformWindows | None = None) -> list[CorpusJob]:
        """Jobs whose stored text is too thin to match words against: the ones an admin asked to be read next
        first (`libs.ops.pipeline.read_next`), the longest asked first, then the newest. A `limit` of 0 is
        every one of them."""
        where = _awaiting(linkedin, windows)
        first = self._corpus.find({"$and": [where, {"read_next_at": {"$type": "date"}}]},
                                  sort=[("read_next_at", 1)], limit=limit)
        asked = [CorpusJob.from_doc(row) for row in first]
        if limit and len(asked) >= limit:
            return with_texts(self._db, asked)
        rest = {"$and": [where, {"_id": {"$nin": [job.id for job in asked]}}]} if asked else where
        return with_texts(self._db, [*asked, *(CorpusJob.from_doc(row) for row in self._corpus.find(
            rest, sort=[("first_seen_at", -1)], limit=limit - len(asked) if limit else 0))])

    def count_awaiting_description(self, *, linkedin: bool | None = None,
                                   windows: PlatformWindows | None = None) -> int:
        """How many `awaiting_description` would return with no limit: a backlog that grows run after run
        is a pass that cannot keep up."""
        return self._corpus.count_documents(_awaiting(linkedin, windows))

    def record_describe_failure(self, job_id: int) -> int:
        """One more failed read. Returns the new count, so the caller can log the abandonment."""
        row = self._corpus.find_one_and_update({"_id": job_id}, {"$inc": {"describe_failures": 1}},
                                               {"describe_failures": 1},
                                               return_document=ReturnDocument.AFTER)
        return row["describe_failures"] if row else 0

    def clear_describe_failures(self, job_id: int) -> None:
        """A read that worked. Consecutive means consecutive."""
        self._corpus.update_one({"_id": job_id, "describe_failures": {"$gt": 0}},
                                {"$set": {"describe_failures": 0}})

    def mark_closed(self, job_id: int) -> None:
        """Record that the posting is no longer accepting applications."""
        self._corpus.update_one({"_id": job_id, "closed_at": None}, {"$set": {"closed_at": now()}})

    def set_posting_metadata(self, job_id: int, *, applicants: int | None = None,
                             applicants_caption: str | None = None,
                             easy_apply: bool | None = None, reposted: bool | None = None,
                             workplace: str | None = None,
                             posted_at: datetime | None = None,
                             employment_stated: str | None = None, country: str | None = None) -> bool:
        """Record what the posting's own page said. True if that changed anything stored. Its `country` puts
        a posting stored in none there: Workday's details name it where its list and address do not."""
        values = {name: value for name, value in (
            ("applicants", applicants), ("applicants_caption", applicants_caption),
            ("easy_apply", easy_apply), ("reposted", reposted),
            ("workplace", workplace)) if value is not None}
        unplaced = {"_id": job_id, "country": None}
        if country and (row := self._corpus.find_one(unplaced, {"location": 1, "title": 1})):
            values |= in_country(row, country)
        if employment_stated and (row := self._corpus.find_one({"_id": job_id}, {"title": 1})):
            # What the page says of its hours and term decides what it says of them, over its title and text.
            values["employment_stated"] = employment_stated
            values["employment"] = employment.read(employment_stated, row["title"],
                                                   texts(self._db, [job_id]).get(job_id))
        changed = bool(values) and self._corpus.update_one(
            {"_id": job_id}, {"$set": values}).modified_count > 0
        if posted_at is not None:
            changed = self._set_posted_at(job_id, posted_at) or changed
        return changed

    def _set_posted_at(self, job_id: int, posted_at: datetime) -> bool:
        """Record when a posting went up: the earliest of what LinkedIn said and when we first saw it. Its
        "N ago" is never earlier than the truth (`postings.posted_from`), so the earliest is the nearest:
        the list's "39 minutes ago" when it was found, not the page's "2 hours ago" read later. A stored
        date with no time says less than either, and gives way."""
        stored = {"$cond": [DATE_ONLY, posted_at, "$posted_at"]}
        return self._corpus.update_one(
            {"_id": job_id},
            [{"$set": {"posted_at": {"$min": [posted_at, stored, "$first_seen_at"]}}}]).modified_count > 0

    # Retention lives in `libs.corpus.archive`. `trim_cold` and `pin` were removed on 2026-08-11:
    # trimming nulled the description and vector in place, which dropped the row out of every future
    # training set without raising, and `pinned` was a denormalised copy of "somebody labelled or
    # acted on this" that two of the three label writers never set.


def draw() -> float:
    """A job's number, from 0 up to 1 (`CorpusJob.lot`): drawn once, as it is stored."""
    return random.random()  # noqa: S311 - which jobs a plan sees at once, not a secret


# How many job numbers one question of `draw_lots` covers: a few seconds of writing each, far inside the time
# a connection waits for an answer (`libs.db.database`), which one question for every stored job is not.
LOTS_AT_ONCE = 100_000


def draw_lots(db: Database) -> int:
    """Every stored job with no number of its own given one (`CorpusJob.lot`), and how many: all of them the
    first time, and after that the few stored by the code before, which runs until the deploy restarts it.
    Drawn by the database for each (`$rand`), so none is read here."""
    corpus = db[CorpusJob.COLLECTION]
    ends = [row["_id"] for row in (corpus.find_one({}, {"_id": 1}, sort=[("_id", way)]) for way in (1, -1))
            if row]
    drawn = 0
    for start in range(ends[0], ends[-1] + 1, LOTS_AT_ONCE) if ends else ():
        drawn += corpus.update_many({"_id": {"$gte": start, "$lt": start + LOTS_AT_ONCE}, "lot": None},
                                    [{"$set": {"lot": {"$rand": {}}}}]).modified_count
    return drawn


def canonical_once(db: Database) -> int:
    """The canonical address of every stored Profession.hu and Reed posting made its number, once ever, as
    `keys.canonical_url` makes it now (2026-12-01): stored under the words of an address that has changed
    since, each would be stored a second time from the address it has now. How many changed."""
    if next_ids(db, "corpus.canonical_once")[0] != 1:
        return 0
    corpus, writes, changed = db[CorpusJob.COLLECTION], [], 0
    for row in corpus.find({"url": {"$regex": r"^https://www\.(profession\.hu/allas/|reed\.co\.uk/jobs/)"}},
                           {"url": 1, "canonical_url": 1}):
        if (canon := canonical_url(row["url"])) != row.get("canonical_url"):
            writes.append(UpdateOne({"_id": row["_id"]}, {"$set": {"canonical_url": canon}}))
        if len(writes) == 1_000:
            changed += corpus.bulk_write(writes, ordered=False).modified_count
            writes = []
    return changed + (corpus.bulk_write(writes, ordered=False).modified_count if writes else 0)


# The country Profession.hu's reader added to every place before 2026-12-14, whatever its page said.
_ADDED_HUNGARY = re.compile(r", Hungary(?=(?: \(Hybrid\))?$)")


def profession_abroad_once(db: Database) -> int:
    """Every stored Profession.hu posting abroad put in its country, once ever, and how many: its reader added
    Hungary to every place until 2026-12-14, so "Svájc, Hungary" and "1130 Wien, Hietzinger Kai 131.,
    Hungary" were in Hungary, 74 of them on server_db that day. Its page is not kept, so its place is read
    again without that "Hungary", and kept so where it names another country and nowhere in Hungary (148,
    the rest of them in their country already, Zürich's offices most)."""
    if next_ids(db, "corpus.profession_abroad_once")[0] != 1:
        return 0
    corpus, writes = db[CorpusJob.COLLECTION], []
    for row in corpus.find({"source": "profession"}, {"location": 1}):
        location = _ADDED_HUNGARY.sub("", row.get("location") or "")
        if location == row.get("location") or read_country(location) in (None, "HU"):
            continue
        country, city = posting_place(location, within="HU")
        if country not in (None, "HU"):
            writes.append(UpdateOne({"_id": row["_id"]},
                                    {"$set": {"location": location, "country": country, "city": city}}))
    return corpus.bulk_write(writes, ordered=False).modified_count if writes else 0


def net_empregos_abroad_once(db: Database) -> int:
    """Every stored Net-Empregos job abroad put in the country its zone or title names (`net_empregos_place`),
    once ever, and how many: its reader put every job in Portugal until 2026-12-14, "Outros Locais -
    Estrangeiro" with "Operador de Produção - Holanda" too. 429 of 545 abroad on server_db that day, 167 of
    them in the Netherlands; the other 116 name no other country."""
    if next_ids(db, "corpus.net_empregos_abroad_once")[0] != 1:
        return 0
    corpus, writes = db[CorpusJob.COLLECTION], []
    for row in corpus.find({"source": "netempregos", "location": {"$regex": "Estrangeiro"}},
                           {"location": 1, "title": 1}):
        location = net_empregos_place(row["location"].removesuffix(", Portugal"), row.get("title") or "")
        if location != row["location"]:
            country, city = posting_place(location)
            writes.append(UpdateOne({"_id": row["_id"]},
                                    {"$set": {"location": location, "country": country, "city": city}}))
    return corpus.bulk_write(writes, ordered=False).modified_count if writes else 0


def workday_addresses_once(db: Database) -> int:
    """Every stored Workday job in no country put in the one its address names (`geo.workday_country`), once
    ever, and how many. 18,830 open ones were in none, shown to everyone, from companies whose lists cannot be
    asked by country: the address placed 8,853 of them, 1,290 in a country somebody picked and 7,563
    elsewhere, 6,677 in the United States (server_db, 2026-12-15)."""
    if next_ids(db, "corpus.workday_addresses_once")[0] != 1:
        return 0
    corpus, writes = db[CorpusJob.COLLECTION], []
    for row in corpus.find({"source": "workday", "country": None}, {"url": 1, "location": 1, "title": 1}):
        if code := workday_country(row["url"]):
            writes.append(UpdateOne({"_id": row["_id"]}, {"$set": in_country(row, code)}))
    return corpus.bulk_write(writes, ordered=False).modified_count if writes else 0


def in_country(row: dict, code: str) -> dict:
    """A stored posting's place, country and town once put in `code`'s country: its name added to its place,
    as a job is stored with the country its board listed it in, read as storing reads it (`posting_place`)."""
    location = ", ".join(part for part in (row.get("location"), country_name(code)) if part)
    country, city = posting_place(location, title=row.get("title"), within=code)
    return {"location": location, "country": country, "city": city}


def read_places(db: Database) -> int:
    """Every stored posting's country and town read again by `posting_place`, once for each reader: once ever
    until the file it reads by (`places.tsv.gz`) or its code (`geo.py`) changes (a counter of `next_ids` for
    each), and how many changed. A place is read as a posting is stored, so a better reader reached only the
    postings stored after it, and for the shelf life the map and the filters read two readers at once.

    Before 2026-11-24 a posting's town was one of 43 cities or none, so 23,146 of 44,006 open jobs on the dev
    copy had none, and a town of 5,000 to 15,000 people gave no country either: 20,860 had a town before,
    37,094 after, and 119 more a country. On 2026-12-05 towns of 1,000 people: 882 more of 43,429 open jobs
    had their town. Read again in the country it was stored in, as the country a board listed it in
    (`within`): a sweep of Serbia's "Nis Metropolitan Area" is Niš, and stays so. 73,556 postings in 1.1 s."""
    reader = sha256(PLACES_FILE.read_bytes() + Path(geo.__file__).read_bytes()).hexdigest()[:16]
    if next_ids(db, f"corpus.read_places.{reader}")[0] != 1:
        return 0
    corpus, writes, changed = db[CorpusJob.COLLECTION], [], 0
    for row in corpus.find({}, {"location": 1, "title": 1, "country": 1, "city": 1}):
        place = posting_place(row.get("location"), title=row.get("title"), within=row.get("country"))
        if place != (row.get("country"), row.get("city")):
            writes.append(UpdateOne({"_id": row["_id"]}, {"$set": {"country": place[0], "city": place[1]}}))
        if len(writes) == 1_000:
            changed += corpus.bulk_write(writes, ordered=False).modified_count
            writes = []
    return changed + (corpus.bulk_write(writes, ordered=False).modified_count if writes else 0)


def read_employment(db: Database) -> int:
    """Every stored posting's hours and term (`libs.corpus.employment`) read again, once for each version
    of its reader (a counter of `next_ids` for each), and how many changed: a posting is read as it is stored
    and as its text and page arrive, so a better reader would reach only the postings stored after it. And
    every time, those with no reading: stored by the code before, which runs until the deploy restarts it.
    A posting stored before 2026-12-09 has no words of its board's for it, and is read from its title and
    text alone: 60,877 in 28 s on the dev copy."""
    reader = sha256(Path(employment.__file__).read_bytes()).hexdigest()[:16]
    every = next_ids(db, f"corpus.read_employment.{reader}")[0] == 1
    corpus, changed = db[CorpusJob.COLLECTION], 0
    rows = corpus.find({} if every else {"employment": None},
                       {"title": 1, "employment_stated": 1, "employment": 1}).batch_size(1_000)
    while batch := [row for _, row in zip(range(1_000), rows, strict=False)]:
        written = texts(db, (row["_id"] for row in batch))
        writes = [UpdateOne({"_id": row["_id"]}, {"$set": {"employment": kinds}}) for row in batch
                  if (kinds := employment.read(row.get("employment_stated"), row.get("title") or "",
                                               written.get(row["_id"]))) != row.get("employment")]
        if writes:
            changed += corpus.bulk_write(writes, ordered=False).modified_count
    return changed


def read_titles(db: Database) -> int:
    """Every stored posting's title keys (`libs.corpus.titles.keys`) made again, once for each version of
    their maker (a counter of `next_ids` for each), and how many changed: a posting is given them as it is
    written, so a new maker would reach only the postings written after it. And every time, the open postings
    with none: written by the code before, which runs until the deploy restarts it, and found by the keys'
    own index. 2,100,000 postings in 236 s on a production-size copy (2026-12-12)."""
    maker = sha256(Path(titles.__file__).read_bytes()).hexdigest()[:16]
    every = next_ids(db, f"corpus.read_titles.{maker}")[0] == 1
    corpus, changed = db[CorpusJob.COLLECTION], 0
    rows = corpus.find({} if every else {"title_keys": None, "closed_at": None},
                       {"title": 1, "title_keys": 1}).batch_size(1_000)
    while batch := [row for _, row in zip(range(1_000), rows, strict=False)]:
        writes = [UpdateOne({"_id": row["_id"]}, {"$set": {"title_keys": made}}) for row in batch
                  if (made := titles.keys(row.get("title"))) != row.get("title_keys")]
        if writes:
            changed += corpus.bulk_write(writes, ordered=False).modified_count
    return changed
