"""How much room the jobs take: in the database, inside the keep and past it, and on the server's disk, the
archive they go to after it (owner, 2026-12-02: "how much space the app takes up at the moment with active
jobs in the corpus ... and how much space the archive takes up").

Measured on each harvest run, after the archive pass, and kept a row a day (`StorageDay`): a day's number is
its last run's. The archive's days before the first measurement are read from its files, each named by the
day it was written (`libs.corpus.archive.write_archive`), so its line reaches back to the first one.

A job's room in the database is its row, its text and its features (`CorpusJob`, `CorpusText`, `CorpusFit`),
each as stored, compressed, with its indexes. MongoDB does not hand back to the disk the room a deleted row
leaves: it keeps it inside the collection's file for the next rows, so that room is said apart (`free`).
"""
from __future__ import annotations

import logging
import re
import shutil
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from pymongo.database import Database

from libs.corpus.archive import ACTED_ON
from libs.db import now
from libs.db.models import CorpusFit, CorpusJob, CorpusText, StorageDay, UserJobState
from libs.settings import corpus_retention_days

logger = logging.getLogger(__name__)

CORPUS = (CorpusJob.COLLECTION, CorpusText.COLLECTION, CorpusFit.COLLECTION)
# An archive file and its day: `.gz` before 2026-11-04, `.xz` since.
ARCHIVE_FILE = re.compile(r"corpus-(\d{4}-\d{2}-\d{2})\.jsonl\.(?:xz|gz)$")


@dataclass(frozen=True)
class Storage:
    """The room taken now, in bytes."""

    corpus_bytes: int
    # Inside the corpus collections' files, left by rows deleted, waiting for new ones.
    corpus_free_bytes: int
    jobs: int
    keep_days: int
    # Found before the keep began and still here: waiting for the archive pass, or kept because somebody
    # applied to it or wrote it a cover letter (`archive.ACTED_ON`).
    past_keep: int
    kept: int
    # This platform's database, every collection, as stored.
    database_bytes: int
    archive_bytes: int
    archive_files: int
    # The disk the archive is on: the server's. None where the archive folder is not there to ask.
    disk_total_bytes: int | None
    disk_free_bytes: int | None


def corpus_room(db: Database) -> tuple[int, int]:
    """The corpus collections' room in use, data and indexes, and the room free inside their files."""
    used = free = 0
    for name in CORPUS:
        stats = db.command("collStats", name)
        blocks = stats.get("wiredTiger", {}).get("block-manager", {})
        spare = int(blocks.get("file bytes available for reuse", 0))
        used += int(stats.get("storageSize", 0)) - spare + int(stats.get("totalIndexSize", 0))
        free += spare
    return used, free


def archive_files(directory: Path) -> list[tuple[str, int]]:
    """Each archive file's day and size, the oldest first; none where the folder is not there."""
    if not directory.is_dir():
        return []
    return sorted((match.group(1), path.stat().st_size) for path in directory.iterdir()
                  if (match := ARCHIVE_FILE.match(path.name)))


def measure(db: Database, directory: Path) -> Storage:
    """The room taken now. Counting the jobs past the keep reads the index from the oldest to the keep's
    start, so it costs what the archive pass has left to move."""
    used, free = corpus_room(db)
    days = corpus_retention_days(db)
    cutoff = now() - timedelta(days=days)
    acted = db[UserJobState.COLLECTION].distinct("job_id", ACTED_ON)
    files = archive_files(directory)
    disk = shutil.disk_usage(directory) if directory.is_dir() else None
    stats = db.command("dbStats")
    corpus = db[CorpusJob.COLLECTION]
    return Storage(
        corpus_bytes=used, corpus_free_bytes=free, jobs=corpus.estimated_document_count(), keep_days=days,
        past_keep=corpus.count_documents({"first_seen_at": {"$lt": cutoff}}),
        kept=corpus.count_documents({"_id": {"$in": acted}, "first_seen_at": {"$lt": cutoff}}),
        database_bytes=int(stats.get("storageSize", 0) + stats.get("indexSize", 0)),
        archive_bytes=sum(size for _, size in files), archive_files=len(files),
        disk_total_bytes=disk.total if disk else None, disk_free_bytes=disk.free if disk else None)


def record(db: Database, directory: Path) -> None:
    """Today's row, and the archive's days before the first row, from its files."""
    files = archive_files(directory)
    used, _free = corpus_room(db)
    today = f"{now():%Y-%m-%d}"
    db[StorageDay.COLLECTION].replace_one({"_id": today}, StorageDay(
        id=today, corpus_bytes=used, corpus_jobs=db[CorpusJob.COLLECTION].estimated_document_count(),
        archive_bytes=sum(size for _, size in files), archive_files=len(files)).to_doc(), upsert=True)
    first = db[StorageDay.COLLECTION].find_one({}, {"_id": 1}, sort=[("_id", 1)])["_id"]
    earlier = sorted({day for day, _ in files if day < first})
    if earlier:
        db[StorageDay.COLLECTION].insert_many([StorageDay(
            id=day, archive_bytes=sum(size for each, size in files if each <= day),
            archive_files=sum(1 for each, _ in files if each <= day)).to_doc() for day in earlier])
        logger.info("storage: the archive's %d day(s) before the first measurement read from its files",
                    len(earlier))


def history(db: Database) -> list[StorageDay]:
    """Every day measured, the oldest first."""
    return [StorageDay.from_doc(row) for row in db[StorageDay.COLLECTION].find(sort=[("_id", 1)])]
