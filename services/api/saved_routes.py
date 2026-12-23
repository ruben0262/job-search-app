"""The CVs and cover letters a person has kept: listed with the room they take, deleted one by one or
several at once. Made by the docgen worker (`libs.documents.saved.keep`); downloaded from
`/documents/build/{id}/file`, like a document just made.

And each one as its page (owner, 2026-12-09: "view and edit cv and cover letters before they download"):
the page its PDF was printed from, which the site draws on any screen, and which its owner changes there. A
change is sent back as the page's body and printed again by the docgen worker, on a lane of its own
(`render`), so the PDF and the page are always the same document."""
from __future__ import annotations

import logging
import uuid as _uuid
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from pymongo.database import Database

from libs import templates
from libs.db import find_one, get, now
from libs.db.models import BuiltDocument, CorpusJob, QueueJob, User
from libs.documents.saved import MAX_BODY_CHARS, NO_FILES, allowance_bytes, download_url, used_bytes
from libs.obs import audit
from libs.ops.health import EXPECTED_WAIT_MIN
from libs.queue import enqueue
from services.api.deps import current_user, get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/saved", tags=["documents"])


class JobDocument(BaseModel):
    """One document for one job, as a job card offers it."""
    id: int
    kind: Literal["cv", "cover"]
    mode: Literal["instant", "ai"]
    # False when it did not fit and is only waiting for its download.
    saved: bool
    download_url: str
    created_at: datetime


class SavedDocument(JobDocument):
    job_id: int
    job_title: str | None
    company: str | None
    size: int


class SavedDocuments(BaseModel):
    used_bytes: int
    # None is unlimited.
    allowance_bytes: int | None
    documents: list[SavedDocument]


def job_document(row: dict) -> JobDocument:
    return JobDocument(id=row["_id"], kind=row["kind"], mode=row["mode"], saved=row["saved"],
                       download_url=download_url(row["_id"]), created_at=row["created_at"])


@router.get("")
def saved(db: Database = Depends(get_db), user_id: _uuid.UUID = Depends(current_user)) -> SavedDocuments:
    """Every kept document, newest first, and how full the storage is."""
    rows = list(db[BuiltDocument.COLLECTION].find({"user_id": user_id, "saved": True}, NO_FILES,
                                                  sort=[("created_at", -1)]))
    jobs = {doc["_id"]: doc for doc in db[CorpusJob.COLLECTION].find(
        {"_id": {"$in": [row["job_id"] for row in rows]}}, {"title": 1, "company": 1})}
    return SavedDocuments(
        used_bytes=used_bytes(db, user_id), allowance_bytes=allowance_bytes(get(db, User, user_id)),
        documents=[SavedDocument(**job_document(row).model_dump(), job_id=row["job_id"], size=row["size"],
                                 job_title=jobs.get(row["job_id"], {}).get("title"),
                                 company=jobs.get(row["job_id"], {}).get("company"))
                   for row in rows])


class DocumentPage(BaseModel):
    """A made document as the site shows it."""
    # The whole page its PDF was printed from. None for one made before pages were kept (2026-12-09): it
    # downloads, and cannot be shown or changed.
    html: str | None
    # The margins of its printed page (its own `@page` rule), which a screen has not: the site pads the page
    # by them, so a line breaks on the screen where it breaks in the PDF.
    margin: str
    # How many pages of A4 the PDF is.
    pages: int | None
    # Its PDF.
    download_url: str


class PageEdit(BaseModel):
    # Everything inside the page's <body>, as their browser holds it after they changed it.
    body: str = Field(min_length=1, max_length=MAX_BODY_CHARS)


class EditStatus(BaseModel):
    id: int
    state: Literal["saving", "saved", "failed"]
    # Why it was not saved, written for the person, where there is a reason to give.
    detail: str | None = None


def _page_of(db: Database, user_id: _uuid.UUID, document_id: int) -> dict:
    """The page of one of the caller's documents and its length, without its PDF. An id from another account
    finds nothing."""
    document = db[BuiltDocument.COLLECTION].find_one({"_id": document_id, "user_id": user_id},
                                                     {"html": 1, "pages": 1})
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No such document.")
    return document


@router.get("/{document_id}/page")
def page(document_id: int, db: Database = Depends(get_db),
         user_id: _uuid.UUID = Depends(current_user)) -> DocumentPage:
    """One of their documents as its page. Scoped to the caller, like everything here."""
    document = _page_of(db, user_id, document_id)
    html = document.get("html")
    return DocumentPage(html=html, pages=document.get("pages"), download_url=download_url(document_id),
                        margin=templates.page_margin(html or "") or templates.NO_PAGE_MARGIN)


@router.post("/{document_id}/page", status_code=status.HTTP_202_ACCEPTED)
def change_page(document_id: int, body: PageEdit, db: Database = Depends(get_db),
                user_id: _uuid.UUID = Depends(current_user)) -> EditStatus:
    """Their change to a document they made, to be printed again: answered at once with where it is
    (`edit_status` says when it is saved). Nothing is kept here: the worker cleans what they sent and writes
    the page and its PDF together (`services.docgen.__main__.render`), or neither."""
    if not _page_of(db, user_id, document_id).get("html"):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail="This one was made before documents could be changed here. Make it again "
                                   "from its job, and the new one can be.")
    # No ceiling on how often (owner, 2026-12-09: "120 changes per person per hour should not be a limit"):
    # one change to a document at a time (the key below), each no bigger than the worker lets one be
    # (`words_per_change`).
    key = f"edit:{document_id}"
    edit_id = enqueue(db, "render", user_id, payload={"document": document_id, "body": body.body},
                      dedup_key=key)
    if edit_id is None:
        # The same document's last change, still being printed, or an operator's pause.
        waiting = db[QueueJob.COLLECTION].find_one(
            {"lane": "render", "user_id": user_id, "dedup_key": key, "state": {"$in": ["ready", "claimed"]}},
            {"_id": 1})
        if waiting is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                                detail="Saving changes is paused for a moment. Try again soon.")
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail="Your last change is still being saved. Try again in a moment.")
    audit(logger, "documents.edit_requested", user=user_id, document=document_id, chars=len(body.body))
    return EditStatus(id=edit_id, state="saving")


@router.get("/edits/{edit_id}")
def edit_status(edit_id: int, db: Database = Depends(get_db),
                user_id: _uuid.UUID = Depends(current_user)) -> EditStatus:
    """Where one change is: the page asks until it is saved or was not. One no worker has taken in the time
    its lane is given is given up here, so "Saving…" has an end and the person can save again: the same
    clock that tells an admin the lane has stalled (`libs.ops.health`), not one of its own."""
    edit = find_one(db, QueueJob, {"_id": edit_id, "user_id": user_id, "lane": "render"})
    if edit is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No such change.")
    late = now() - timedelta(minutes=EXPECTED_WAIT_MIN["render"])
    # Only while it is still waiting: one a worker took in this same moment is being printed, and stays.
    if edit.state == "ready" and edit.created_at < late and db[QueueJob.COLLECTION].update_one(
            {"_id": edit.id, "state": "ready"},
            {"$set": {"state": "dead", "finished_at": now(), "last_error": "no worker took it in time",
                      "payload": {"document": (edit.payload or {}).get("document")}}}).modified_count:
        logger.error("documents: a change to document %s of %s waited %d min for a worker and was given up; "
                     "is a render worker running?", (edit.payload or {}).get("document"), user_id,
                     EXPECTED_WAIT_MIN["render"])
        return EditStatus(id=edit.id, state="failed")
    refused = (edit.payload or {}).get("refused")
    if edit.state == "dead" or refused:
        return EditStatus(id=edit.id, state="failed", detail=refused)
    return EditStatus(id=edit.id, state="saved" if edit.state == "done" else "saving")


@router.delete("")
def delete_many(ids: list[int] = Query(min_length=1), db: Database = Depends(get_db),
                user_id: _uuid.UUID = Depends(current_user)) -> SavedDocuments:
    """Delete the kept documents My documents names: one by its bin, or the ones it shows, to make room (the
    older ones, the ones a search found, or all of them). Named one by one, so a call that names none deletes
    nothing. The one way a document is deleted: the route for one alone went as its button came to ask first,
    as the button for several does (2026-12-09)."""
    gone = db[BuiltDocument.COLLECTION].delete_many({"user_id": user_id, "_id": {"$in": ids}}).deleted_count
    audit(logger, "documents.cleared", user=user_id, count=gone)
    return saved(db, user_id)
