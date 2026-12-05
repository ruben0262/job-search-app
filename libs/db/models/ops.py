"""What the operator's Storage tab reads: the space taken each day, and each copy of the archive made."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from pymongo import DESCENDING, IndexModel

from libs.db import Document, now

COPY_KINDS = ("copy", "check")
COPY_OUTCOMES = ("running", "ok", "differs", "unreachable", "failed", "interrupted")


@dataclass(kw_only=True)
class StorageDay(Document):
    """The space taken on one day (UTC), as the last harvest run of the day measured it (`libs.ops.storage`).
    Days before the first measurement have only the archive's size, read from its files' own dates."""

    COLLECTION = "storage_days"
    OWNER = None

    id: str  # the day, YYYY-MM-DD
    # The jobs in the database: their rows, texts and features, data and indexes as stored, less the space
    # inside the files waiting to be reused.
    corpus_bytes: int | None = None
    corpus_jobs: int | None = None
    # The archive files on the server (`libs.corpus.archive`).
    archive_bytes: int = 0
    archive_files: int = 0


@dataclass(kw_only=True)
class ArchiveCopy(Document):
    """One copy of the archive to the machine on the network, or one check of it (`libs.ops.archive_copy`):
    who started it, what it moved and whether every file there matched the server's."""

    COLLECTION = "archive_copies"
    OWNER = None
    CHOICES = {"kind": COPY_KINDS, "outcome": COPY_OUTCOMES}  # noqa: RUF012
    INDEXES = (IndexModel([("started_at", DESCENDING)], name="newest"),)

    id: uuid.UUID = field(default_factory=uuid.uuid4)
    kind: str
    # The admin's address, or None for the nightly run.
    by: str | None = None
    # Where to, as it was when it started: user@host:folder.
    target: str
    started_at: datetime = field(default_factory=now)
    finished_at: datetime | None = None
    outcome: str = "running"
    # The archive files on the server it looked at; the day still being written is not one of them.
    files: int = 0
    sent_files: int = 0
    sent_bytes: int = 0
    # The files whose copy there is missing or differs, by name, after the check.
    differ: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass(kw_only=True)
class OpenAlert(Document):
    """A health alert that holds now (`libs.ops.alerts`), kept from the check that first saw it until one that
    does not: so the operators are told of it once, when it starts (`libs.ops.announce`)."""

    COLLECTION = "open_alerts"
    OWNER = None

    id: str  # the alert's key
    severity: str
    text: str
    since: datetime = field(default_factory=now)
