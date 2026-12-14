"""Postings that have aged out of the corpus: written to a file, then deleted.

The rule: **a posting leaves whole or it does not leave.** It is written to an append-only archive
file first, and only deleted if that write succeeded. A posting somebody **acted on** — applied or
built a cover letter — never leaves, and that is asked of `user_job_state` itself rather than read
from a flag, because a derived answer cannot drift from the thing it describes (CLAUDE.md §5).

A **skipped** posting ages out like any other (owner, 2026-11-02): skipping says "never show me this",
and a posting that is gone is never shown. It used to be kept forever, and Skip is the mark people
use most, so most of the corpus would have been.

**`user_job_state` is drained by the same pass, under one rule**: a person's row survives only while
its posting does, or because it records something that person did (`MARKED`, a skip too). Deleting
the posting takes its rows with it; `forget_stale_state` handles the other half — rows other accounts
hold against a posting kept for somebody *else's* action. Without it the collection grows with
accounts × kept postings and never shrinks.

On Atlas's free tier this pass is also what keeps the platform inside 0.5 GB (ROADMAP Phase 9).
"""
from __future__ import annotations

import gzip
import json
import logging
import lzma
import os
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from pymongo.database import Database

from libs import fit
from libs.corpus.texts import forget, texts
from libs.db import next_ids, now
from libs.db.models import CorpusJob, UserJobState
from libs.settings import archive_batch, corpus_retention_days

logger = logging.getLogger(__name__)

# Where the archive is written. An env var for the same reason `LOG_DIR` is one: the path differs
# between the box and a laptop, and nothing else about the behaviour does.
DEFAULT_ARCHIVE_DIR = Path(os.environ.get("ARCHIVE_DIR") or "archive")

@dataclass(frozen=True)
class ArchiveResult:
    """What one pass moved out."""

    jobs: int
    states: int
    path: Path | None


# A row whose posting is kept forever: the person applied, or built a cover letter for it.
ACTED_ON = {"$or": [{"applied_at": {"$ne": None}}, {"cover_built": True}]}
# A row recording something the person did, rather than something we worked out: kept while its posting
# is. A skip is one, so a posting kept for somebody else's application stays skipped for this person, and
# so is a bookmark. Neither keeps the posting itself: a bookmark goes when its job is archived.
MARKED = {"$or": [*ACTED_ON["$or"], {"dismissed_at": {"$ne": None}}, {"bookmarked_at": {"$ne": None}}]}


def _plain(value: object) -> object:
    """JSON cannot hold a datetime, a UUID or bytes, and an archive nobody can read is not one."""
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, bytes | bytearray | memoryview):
        return bytes(value).hex()
    raise TypeError(f"no archive representation for {type(value).__name__}")


def archive_expired(db: Database, *, retention_days: int | None = None,
                    directory: Path | None = None,
                    limit: int | None = None) -> ArchiveResult:
    """Move postings older than `retention_days` — the operator's setting unless given — out of the
    corpus and into the archive file, `limit` of them at most: the operator's `archive_batch` unless given.

    The order is deliberate: **write, then delete.** If the write raises, nothing is deleted and the
    next pass tries the same rows again. The archive is append-only and a crash between the write
    and the delete can repeat a row in it — a duplicate line is recoverable and a missing posting is
    not, so the trade is taken in that direction on purpose.
    """
    if retention_days is None:
        retention_days = corpus_retention_days(db)
    if limit is None:
        limit = archive_batch(db)
    cutoff = now() - timedelta(days=retention_days)
    kept = db[UserJobState.COLLECTION].distinct("job_id", ACTED_ON)
    rows = list(db[CorpusJob.COLLECTION].find(_due(cutoff, kept), sort=[("first_seen_at", 1)], limit=limit))
    ids = [row["_id"] for row in rows]

    path: Path | None = None
    states = 0
    if ids:
        # Each with its text and features, which are kept beside it (`libs.corpus.texts`, `libs.fit`) and go
        # with it.
        text, features = texts(db, ids), fit.features(db, ids)
        path = write_archive([{"id": row["_id"], **{k: v for k, v in row.items() if k != "_id"},
                               "description": text.get(row["_id"]), "fit": features.get(row["_id"])}
                              for row in rows], directory)
        # Nobody applied to these postings, so every state row for them goes with them: a skip too,
        # since there is nothing left to show.
        states = _remove(db, ids)

    states += forget_stale_state(db, cutoff=cutoff, kept=kept, limit=limit)
    if ids or states:
        logger.info("archive: %d posting(s) and %d user state row(s) removed, older than %d days%s",
                    len(ids), states, retention_days,
                    f", archived to {path.name}" if path else "")
    return ArchiveResult(len(ids), states, path)


def _remove(db: Database, ids: list[int]) -> int:
    """These postings deleted, with their texts, their features and every state row held against them; how
    many state rows."""
    states = db[UserJobState.COLLECTION].delete_many({"job_id": {"$in": ids}}).deleted_count
    db[CorpusJob.COLLECTION].delete_many({"_id": {"$in": ids}})
    forget(db, ids)
    fit.forget(db, ids)
    return states


# When Workday's lists began to be asked for the countries people picked (`sources.ats.fetch_workday`) on the
# server: its first job placed by the country it was asked in (server_db).
WORKDAY_BY_COUNTRY = datetime(2026, 12, 13, 19, 45, tzinfo=UTC)


def workday_elsewhere_once(db: Database) -> int:
    """Workday's jobs in no country and without their text, stored from its whole lists before they were
    asked by country, deleted once ever; how many. Deleted, not archived: the deploy that runs this cannot
    write the archive, and none was ever shown, so nobody holds one.

    One hour of 2026-12-13 stored 8,835 Workday jobs, 7,338 of them in no country, from employers in the
    United States (Northwell, MultiCare, Memorial Healthcare, Dollar Tree). They were the whole queue of texts
    and its hours: 8,986 waiting, the oldest 18 hours, each read only when its board was asked again, and
    shown to everyone once read (server_db, 2026-12-14). The owner: "discard them for now". Asked by country,
    none would be stored, and one in a picked country is stored again while its ask still lists it."""
    if next_ids(db, "corpus.workday_elsewhere_once")[0] != 1:
        return 0
    ids = db[CorpusJob.COLLECTION].distinct("_id", {
        "source": "workday", "country": None, "described_at": None,
        "first_seen_at": {"$lt": WORKDAY_BY_COUNTRY}})
    if ids:
        _remove(db, ids)
    return len(ids)


def _due(cutoff: datetime, kept: list[int]) -> dict:
    """The postings the pass moves: found before `cutoff`, and nobody applied to them or wrote them a
    cover letter."""
    return {"first_seen_at": {"$lt": cutoff}, "_id": {"$nin": kept}}


def overdue(db: Database) -> int:
    """Postings still here a day after the pass should have moved them: it is behind, or failing. A
    pass a tick moves up to `archive_batch`, so a working one leaves none this old."""
    cutoff = now() - timedelta(days=corpus_retention_days(db) + 1)
    return db[CorpusJob.COLLECTION].count_documents(
        _due(cutoff, db[UserJobState.COLLECTION].distinct("job_id", ACTED_ON)))


def forget_stale_state(db: Database, *, cutoff: datetime, kept: list[int] | None = None,
                       limit: int | None = None) -> int:
    """Drop the rows other accounts hold against old postings kept for somebody else's action.

    A posting one account applied to stays in the corpus, correctly. Every *other* account's row for
    it only says we sent it, and those rows would never have a reason to leave. Bounded like the rest
    of the pass, so it cannot be the stage that overruns the harvest tick.
    """
    kept = db[UserJobState.COLLECTION].distinct("job_id", ACTED_ON) if kept is None else kept
    limit = archive_batch(db) if limit is None else limit
    old = db[CorpusJob.COLLECTION].distinct("_id", {"_id": {"$in": kept}, "first_seen_at": {"$lt": cutoff}})
    stale = [row["_id"] for row in db[UserJobState.COLLECTION].find(
        {"job_id": {"$in": old}, "$nor": [MARKED]}, {"_id": 1}, limit=limit)] if old else []
    if not stale:
        return 0
    # Asked again on delete: a person who acted between the read and the delete keeps their row.
    return db[UserJobState.COLLECTION].delete_many({"_id": {"$in": stale}, "$nor": [MARKED]}).deleted_count


# How hard the archive is compressed. Measured 2026-11-04 on 1,000 LinkedIn postings (5.1 MB as JSON):
# gzip at its best, 1.45 MB in 0.6 s; xz at 6, 0.95 MB in 5 s, once a tick; xz at its best, 0.94 MB in
# 6 s. The archive is kept forever (owner), and is ~70,000 postings a day once every country is read.
ARCHIVE_PRESET = 6
# A day's file: every pass of that day adds to it. Copied once the day ends (`libs.ops.archive_copy`).
ARCHIVE_FILE_NAME = "corpus-{day}.jsonl.xz"


def write_archive(rows: list, directory: Path | None = None) -> Path:
    """Append rows to today's archive file, one JSON object per line, xz-compressed."""
    target = Path(directory) if directory is not None else DEFAULT_ARCHIVE_DIR
    target.mkdir(parents=True, exist_ok=True)
    path = target / ARCHIVE_FILE_NAME.format(day=f"{datetime.now(UTC):%Y-%m-%d}")

    # Append rather than replace: a second pass on the same day adds a stream to the same file, and
    # readers see the streams as one.
    with lzma.open(path, "at", encoding="utf-8", preset=ARCHIVE_PRESET) as handle:
        for row in rows:
            handle.write(json.dumps(dict(row), default=_plain, ensure_ascii=False) + "\n")
    return path


def read_archive(path: Path) -> list[dict]:
    """Read one archive file back. The proof that what was written can be recovered. Files written
    before 2026-11-04 are gzip (`.gz`)."""
    opener = gzip.open if Path(path).suffix == ".gz" else lzma.open
    with opener(path, "rt", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]
