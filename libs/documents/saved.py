"""The CVs and cover letters a person keeps: within their storage allowance, until they delete them.

One answer to "is there room", read by the docgen worker that keeps a document and by the page that
shows how full the storage is.
"""
from __future__ import annotations

import logging
import uuid as _uuid
from datetime import timedelta

from pymongo.database import Database

from libs import limits, notify
from libs.db import get, insert, now
from libs.db.models import BuiltDocument, User

logger = logging.getLogger(__name__)

# What a list of documents leaves unread: the PDF and its page, each of which one request asks for by itself.
NO_FILES = {"content": 0, "html": 0}
# The longest body of a page an edit may send back. A whole page, stylesheet and all, is about 7,000
# characters (eight looks measured, 2026-12-09) and its body less: this is over ten times any document made
# here, and still one print.
MAX_BODY_CHARS = 100_000


def download_url(document_id: int) -> str:
    """Where a made document's PDF is asked for (`document_routes.build_file`): said by the server wherever
    it names a document, so the site never writes the address itself."""
    return f"/documents/build/{document_id}/file"


def room_of(pdf: bytes, html: str | None) -> int:
    """What one kept document takes of its owner's storage: its PDF and the page it is printed from, as
    both are stored (owner, 2026-12-09: "every document that the user generates is counted as the storage for
    them even after editing"). One sum, for a document as it is made and as it is changed."""
    return len(pdf) + len((html or "").encode())


def allowance_bytes(user: User) -> int | None:
    """How much this person may keep; None is unlimited."""
    megabytes = limits.resolve(user, "document_storage_mb")
    return None if megabytes is None else megabytes * 1024 * 1024


def used_bytes(db: Database, user_id: _uuid.UUID) -> int:
    """What their kept documents take up."""
    total = list(db[BuiltDocument.COLLECTION].aggregate([
        {"$match": {"user_id": user_id, "saved": True}},
        {"$group": {"_id": None, "bytes": {"$sum": "$size"}}}]))
    return total[0]["bytes"] if total else 0


def keep(db: Database, *, build_id: int, user_id: _uuid.UUID, job_id: int, kind: str, mode: str,
         filename: str, pdf: bytes, html: str | None = None, pages: int | None = None,
         ats_ok: bool | None = None, prompt_version: str | None = None,
         model: str | None = None, tokens: int | None = None) -> bool:
    """Store a finished document, kept if it fits, and say whether it was. A newer one for the same job
    and kind replaces the older, so the room it frees counts. When it does not fit, it waits for its
    download as every document used to, and the person is told their storage is full."""
    replaced = db[BuiltDocument.COLLECTION].find(
        {"user_id": user_id, "job_id": job_id, "kind": kind, "saved": True}, {"size": 1})
    freed = sum(row["size"] for row in replaced)
    allowance = allowance_bytes(get(db, User, user_id))
    size = room_of(pdf, html)
    saved = allowance is None or used_bytes(db, user_id) - freed + size <= allowance
    if saved:
        db[BuiltDocument.COLLECTION].delete_many({"user_id": user_id, "job_id": job_id, "kind": kind})
    else:
        logger.info("documents: %s's storage is full; document %s was not kept", user_id, build_id)
        notify.notify(db, user_id, notify.STORAGE_FULL,
                      "New CVs and cover letters are not being kept. Delete some in My documents to "
                      "make room; until then each one can be downloaded for a short while after it is made.")
    insert(db, BuiltDocument(id=build_id, user_id=user_id, job_id=job_id, kind=kind, mode=mode,
                             filename=filename, content=pdf, size=size, saved=saved, html=html,
                             pages=pages, ats_ok=ats_ok, prompt_version=prompt_version, model=model,
                             tokens=tokens))
    return saved


def edited(db: Database, document_id: int, *, html: str, pdf: bytes, pages: int | None,
           ats_ok: bool | None) -> bool:
    """A document its owner changed, in place of what it was: the page and the PDF printed from it in one
    write, so the two never say different things. False when it has gone meanwhile (deleted, or made
    again), and nothing is written. What wrote it first (`prompt_version`, `model`) stays: it began there.
    It takes of their storage what it is now. A change is never refused for room: it is a few words, and
    what they would be left with is the document they meant to replace."""
    return db[BuiltDocument.COLLECTION].update_one(
        {"_id": document_id},
        {"$set": {"html": html, "content": pdf, "size": room_of(pdf, html), "pages": pages,
                  "ats_ok": ats_ok}},
    ).matched_count == 1


def purge_unsaved(db: Database, hours: int) -> int:
    """D9 for what was not kept: deleted once it is `hours` old, downloaded or not."""
    return db[BuiltDocument.COLLECTION].delete_many(
        {"saved": False, "created_at": {"$lt": now() - timedelta(hours=hours)}}).deleted_count


def for_jobs(db: Database, user_id: _uuid.UUID, job_ids: list[int]) -> dict[int, list[dict]]:
    """The documents this person has for each of these jobs, newest first: what a job card offers to
    download again. Without the PDFs themselves."""
    found: dict[int, list[dict]] = {}
    for row in db[BuiltDocument.COLLECTION].find(
            {"user_id": user_id, "job_id": {"$in": job_ids}}, NO_FILES, sort=[("created_at", -1)]):
        found.setdefault(row["job_id"], []).append(row)
    return found
