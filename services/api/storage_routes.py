"""Admin → Storage: the room the jobs take, day by day, and the archive's copy on a machine on the network
(owner, 2026-12-02)."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from pymongo.database import Database

from libs.corpus.archive import DEFAULT_ARCHIVE_DIR
from libs.db import held
from libs.db.models import ArchiveCopy, User
from libs.obs import audit
from libs.ops import archive_copy, storage
from libs.settings import get
from services.api.admin_routes import require_admin
from services.api.deps import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin/storage", tags=["admin"])


class StoragePart(BaseModel):
    """One part of the database's files (`libs.ops.storage.parts`)."""
    part: Literal["texts", "features", "rows", "indexes", "free", "other"]
    bytes: int


class StorageNow(BaseModel):
    """`libs.ops.storage.Storage`, in bytes."""
    corpus_bytes: int
    jobs: int
    keep_days: int
    past_keep: int
    kept: int
    parts: list[StoragePart]
    archive_bytes: int
    archive_files: int
    disk_total_bytes: int | None
    disk_free_bytes: int | None


class StoragePoint(BaseModel):
    day: str
    # None on a day before the corpus was first measured.
    corpus_bytes: int | None
    corpus_jobs: int | None
    archive_bytes: int


class CopyRow(BaseModel):
    """One copy or check of the archive (`ArchiveCopy`)."""
    id: str
    kind: Literal["copy", "check"]
    by: str | None
    target: str
    started_at: datetime
    finished_at: datetime | None
    outcome: Literal["running", "ok", "differs", "unreachable", "failed", "interrupted"]
    files: int
    sent_files: int
    sent_bytes: int
    differ: list[str]
    error: str | None


class CopyMachine(BaseModel):
    host: str
    user: str
    port: int
    folder: str
    # Days apart the nightly backup copies by itself; 0 never.
    every_days: int
    # Whether the server holds the key that signs in to it (`archive_copy.SSH_DIR`).
    key: bool


class StorageReport(BaseModel):
    now: StorageNow
    days: list[StoragePoint]
    machine: CopyMachine
    running: bool
    last_good: datetime | None
    copies: list[CopyRow]


def _now(measured: storage.Storage) -> StorageNow:
    return StorageNow(**{**vars(measured), "parts": [StoragePart(part=part, bytes=size)
                                                     for part, size in measured.parts]})


def _copy(row: ArchiveCopy) -> CopyRow:
    return CopyRow(**{**vars(row), "id": str(row.id)})


@router.get("")
def storage_report(db: Database = Depends(get_db), admin: User = Depends(require_admin)) -> StorageReport:
    """The room taken now and each day, where the archive is copied to, and every copy and check made."""
    aim = archive_copy.target(db)
    good = archive_copy.last_good(db)
    return StorageReport(
        now=_now(storage.measure(db, DEFAULT_ARCHIVE_DIR)),
        days=[StoragePoint(day=row.id, corpus_bytes=row.corpus_bytes, corpus_jobs=row.corpus_jobs,
                           archive_bytes=row.archive_bytes) for row in storage.history(db)],
        machine=CopyMachine(host=aim.host, user=aim.user, port=aim.port, folder=aim.folder,
                            every_days=int(get(db, "archive_copy_every_days")),
                            key=(archive_copy.SSH_DIR / "id_ed25519").is_file()),
        running=held(db, archive_copy.COPY_LEASE), last_good=good.started_at if good else None,
        copies=[_copy(row) for row in archive_copy.sessions(db)])


class MachineAnswer(BaseModel):
    # None: it answered, and its folder can be written to.
    problem: str | None


@router.get("/machine")
async def machine(db: Database = Depends(get_db), admin: User = Depends(require_admin)) -> MachineAnswer:
    """Whether the machine is on and its folder there: asked apart from the report, since a machine that is
    off takes SSH's ten seconds to say so."""
    return MachineAnswer(problem=await run_in_threadpool(archive_copy.reachable, db))


@router.post("/{kind}", status_code=status.HTTP_202_ACCEPTED)
def start_copy(kind: Literal["copy", "check"], db: Database = Depends(get_db),
               admin: User = Depends(require_admin)) -> CopyRow:
    """A copy (what the machine has not got the same of, then a check of every file) or a check alone,
    begun now and run behind this answer; its row says how it goes."""
    if not archive_copy.target(db).ready:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            detail="Set the machine first: its host, user and folder.")
    row = archive_copy.start(db, kind, by=admin.email, source=DEFAULT_ARCHIVE_DIR)
    if row is None:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail="A copy or check is running. Its row says how it goes.")
    audit(logger, "admin.archive_copy", user=admin.id, kind=kind)
    return _copy(row)
