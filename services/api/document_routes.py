"""A person's own documents: uploading them, and the CVs and cover letters built from them."""
from __future__ import annotations

import logging
import mimetypes
import uuid as _uuid
from dataclasses import replace
from typing import Literal
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from pydantic import BaseModel
from pymongo.database import Database

from libs import limits, notify, suggestions
from libs.db import find, find_one, get, insert, now
from libs.db.models import BuiltDocument, CorpusJob, QueueJob, UploadedFile, User, UserDocument
from libs.db.models.document import DOCUMENT_KINDS
from libs.documents import (
    MAX_FILE_BYTES,
    MAX_TEXT_CHARS,
    SUPPORTED,
    UnsupportedDocument,
    extract_text,
    needs,
    remake,
)
from libs.documents.saved import download_url
from libs.llm import own
from libs.membership import has
from libs.obs import audit
from libs.queue import enqueue
from libs.tenant.filters import theirs_now
from services.api.deps import current_user, get_db, rate_limit

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["documents"])


class StoredDocument(BaseModel):
    status: str
    id: int
    chars: int
    truncated: bool
    # Set when the file was longer than we keep, written for the person who uploaded it.
    note: str | None


class DocumentRow(BaseModel):
    id: int
    kind: str
    filename: str
    chars: int
    preview: str
    in_use: bool
    uploaded_at: str | None


class DocumentList(BaseModel):
    documents: list[DocumentRow]
    supported: list[str]


class DocumentUse(BaseModel):
    in_use: bool


def _stored(status_word: str, document_id: int, extracted) -> dict:
    """One upload's answer, with the warning written for the person rather than for the model.

    A file longer than the ceiling is kept, not refused: the user decides whether to shorten it and
    upload again. But they have to be told, at the moment they can act on it — the previous
    behaviour reported the truncation into the setup agent's tool result, where the only reader was
    the model, and the person went on believing the whole file had been read.
    """
    note = None
    if extracted.truncated:
        note = (f"This file is longer than we read. We kept the first {MAX_TEXT_CHARS:,} characters "
                f"and everything after that was not stored. You can carry on, or shorten the file "
                f"to the parts that matter most and upload it again.")
    return {"status": status_word, "id": document_id, "chars": extracted.chars,
            "truncated": extracted.truncated, "note": note}


def _keep_file(db: Database, document_id: int, user_id: _uuid.UUID, data: bytes) -> None:
    """The file as it was uploaded, to download again. Uploading a document again replaces its file."""
    kept = UploadedFile(id=document_id, user_id=user_id, content=data)
    db[UploadedFile.COLLECTION].replace_one({"_id": document_id}, kept.to_doc(), upsert=True)


def _documents_changed(db: Database, user_id: _uuid.UUID) -> None:
    """Mark the document set as changed, and work their suggested words out again from it."""
    db[User.COLLECTION].update_one({"_id": user_id}, {"$set": {"documents_changed_at": now()}})
    suggestions.refresh(db, user_id)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=StoredDocument)
def upload(request: Request, kind: str = Form(...), file: UploadFile = File(...),
           db: Database = Depends(get_db),
           user_id: _uuid.UUID = Depends(current_user)) -> dict:
    """Store one document: the text read out of it, and the file to download again. Not `async`: reading a
    file and the database are work that waits, and on the event loop everybody that worker serves waited
    with it (350 ms for an ordinary CV, 2026-11-20)."""
    if kind not in DOCUMENT_KINDS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            detail=f"unknown document kind {kind!r}")
    rate_limit(request, f"upload:{user_id}", limit=60, per_seconds=3600)

    data = file.file.read(MAX_FILE_BYTES + 1)
    try:
        extracted = extract_text(file.filename or "upload", data)
    except UnsupportedDocument as exc:
        # 422: the request was well-formed, the file was not.
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    documents = db[UserDocument.COLLECTION]
    stored = find_one(db, UserDocument, {"user_id": user_id, "text_sha256": extracted.sha256})
    if stored is not None:
        # Uploading it again is wanting it, so a copy switched off is switched back on.
        documents.update_one({"_id": stored.id}, {"$set": {"kind": kind, "in_use": True,
                                                           "filename": file.filename or stored.filename}})
        _keep_file(db, stored.id, user_id, data)
        _documents_changed(db, user_id)
        audit(logger, "document.replaced", user=user_id, kind=kind, chars=extracted.chars,
              truncated=extracted.truncated)
        return _stored("replaced", stored.id, extracted)

    if kind == "history":
        # The history is one document, always (owner, 2026-07-30).
        existing = find_one(db, UserDocument, {"user_id": user_id, "kind": "history"})
        if existing is not None:
            documents.update_one({"_id": existing.id}, {"$set": {
                "filename": file.filename or existing.filename, "text": extracted.text,
                "text_sha256": extracted.sha256, "chars": extracted.chars}})
            _keep_file(db, existing.id, user_id, data)
            _documents_changed(db, user_id)
            audit(logger, "document.replaced", user=user_id, kind=kind, chars=extracted.chars,
                  truncated=extracted.truncated)
            return _stored("replaced", existing.id, extracted)

    total = documents.count_documents({"user_id": user_id})
    # The operator's ceiling.
    ceiling = limits.resolve(get(db, User, user_id), "documents")
    if ceiling is not None and total >= ceiling:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail=f"You have {total} documents and the limit is {ceiling}. "
                   "Remove one first.")

    document = insert(db, UserDocument(user_id=user_id, kind=kind, filename=file.filename or "upload",
                                       text=extracted.text, text_sha256=extracted.sha256,
                                       chars=extracted.chars))
    _keep_file(db, document.id, user_id, data)
    _documents_changed(db, user_id)
    audit(logger, "document.uploaded", user=user_id, kind=kind, chars=extracted.chars,
          truncated=extracted.truncated)
    return _stored("stored", document.id, extracted)


@router.get("", response_model=DocumentList)
def list_documents(db: Database = Depends(get_db),
                   user_id: _uuid.UUID = Depends(current_user)) -> dict:
    """What the user has uploaded."""
    rows = find(db, UserDocument, {"user_id": user_id}, sort=[("uploaded_at", 1), ("_id", 1)])
    return {"documents": [_row(row) for row in rows], "supported": list(SUPPORTED)}


@router.patch("/{document_id}", response_model=DocumentRow)
def use_document(document_id: int, body: DocumentUse, db: Database = Depends(get_db),
                 user_id: _uuid.UUID = Depends(current_user)) -> dict:
    """Switch one document on or off: off, it is kept but nothing is made or suggested from it."""
    document = find_one(db, UserDocument, {"_id": document_id, "user_id": user_id})
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No such document.")
    db[UserDocument.COLLECTION].update_one({"_id": document.id}, {"$set": {"in_use": body.in_use}})
    _documents_changed(db, user_id)
    audit(logger, "document.switched", user=user_id, kind=document.kind, in_use=body.in_use)
    return _row(replace(document, in_use=body.in_use))


def _row(row: UserDocument) -> dict:
    return {"id": row.id, "kind": row.kind, "filename": row.filename, "chars": row.chars,
            "preview": row.text[:200], "in_use": row.in_use,
            "uploaded_at": row.uploaded_at.isoformat() if row.uploaded_at else None}


@router.get("/{document_id}/file", response_class=Response,
            responses={200: {"content": {"application/octet-stream": {}}, "description": "The file."}})
def document_file(document_id: int, db: Database = Depends(get_db),
                  user_id: _uuid.UUID = Depends(current_user)) -> Response:
    """A file they uploaded, in the format they uploaded it (owner, 2026-11-10): the file itself, or, one
    from before files were kept, a file of its type written from the text read out of it
    (`libs.documents.remake`). Scoped to the caller."""
    document = find_one(db, UserDocument, {"_id": document_id, "user_id": user_id})
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No such document.")
    kept = find_one(db, UploadedFile, {"_id": document_id, "user_id": user_id})
    content = kept.content if kept is not None else remake.as_file(document.filename, document.text)
    media = mimetypes.guess_type(document.filename)[0] or "application/octet-stream"
    # Always a download, never opened in the site's own pages; the name as they gave it, encoded.
    return Response(content, media_type=media, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(document.filename)}",
        "X-Content-Type-Options": "nosniff"})


@router.delete("/{document_id}")
def delete_document(document_id: int, db: Database = Depends(get_db),
                    user_id: _uuid.UUID = Depends(current_user)) -> dict:
    """Remove one document. Scoped to the caller, so an id from another account finds nothing."""
    document = find_one(db, UserDocument, {"_id": document_id, "user_id": user_id})
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No such document.")
    db[UserDocument.COLLECTION].delete_one({"_id": document.id})
    db[UploadedFile.COLLECTION].delete_one({"_id": document.id})
    _documents_changed(db, user_id)
    audit(logger, "document.deleted", user=user_id, kind=document.kind)
    return {"status": "deleted"}


# ── a CV or cover letter for one job ──────────────────────────────────────────────────────────
#
# Downloaded here, rather than sent to Telegram. **The build is the docgen queue row**: its id is the
# build's id and its state is the build's state, so there is no second record to disagree with the
# first. The PDF is kept in `built_documents` within the person's storage allowance, or waits only for
# its download (`document_keep_hours`, D9) when there is no room (`libs.documents.saved`).


class BuildRequest(BaseModel):
    job_id: int
    kind: Literal["cv", "cover"]
    # Written by a model on a key that pays. "instant", built by code, was removed on 2026-11-08.
    mode: Literal["ai"]


class BuildStatus(BaseModel):
    id: int
    state: Literal["queued", "building", "ready", "failed", "expired"]
    # What it is for, so any page can say it is being made, after a refresh too (owner, 2026-11-19).
    job_id: int | None
    kind: Literal["cv", "cover"]
    title: str | None = None
    # Why it failed or was refused, written for the person.
    detail: str | None = None
    # Set once `state` is "ready".
    download_url: str | None = None
    # Once ready: whether it is kept, or only waits for its download because the storage is full.
    saved: bool | None = None
    # Once ready: the tokens its calls used, None where the account's tool does not count them.
    tokens: int | None = None


@router.post("/build", status_code=status.HTTP_202_ACCEPTED, response_model=BuildStatus)
def build_document(body: BuildRequest, db: Database = Depends(get_db),
                   user_id: _uuid.UUID = Depends(current_user)) -> BuildStatus:
    """Queue one CV or cover letter for one job.

    Asked again while it waits, it is the same build, answered before any check: a second click must
    not be refused for the allowance its own first click used. Only a membership makes them (owner,
    2026-11-12 and 2026-11-16) and, since 2026-12-23, a cover letter Starter too: 402, and the bell says where
    the membership is.
    """
    if not has(db, user_id, "cvs" if body.kind == "cv" else "covers"):
        notify.notify(db, user_id, notify.NEEDS_MEMBERSHIP)
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, detail=(
            "Making a CV for each job comes with the membership." if body.kind == "cv"
            else "Making cover letters comes with Starter and the membership."))
    # Only for a job their list has: a letter is written from the whole of its text, which a plan that
    # waits is not shown before the job is on its list (`theirs_now`).
    if body.job_id not in theirs_now(db, user_id, [body.job_id]):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="That job is no longer here.")
    key = f"{body.mode}:{body.kind}:{body.job_id}"
    build_id = _waiting(db, user_id, key)
    if build_id is None:
        user = get(db, User, user_id)
        allowed = limits.resolve(user, "cv_builds_per_day")
        if allowed is not None and _documents_today(db, user_id) >= allowed:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                detail=f"You have made your {allowed} documents for today. The "
                                       "count starts again at midnight.")
        payload = {"job_id": body.job_id, "kind": body.kind, "mode": body.mode}
        if body.mode == "ai":
            payload["payer"] = _ai_payer(db, user, body.kind)
        queued = enqueue(db, "docgen", user_id, payload=payload, dedup_key=key)
        # `None` from `enqueue` is a twin request that won the race, or an operator's pause.
        build_id = queued or _waiting(db, user_id, key)
        if build_id is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                                detail="Making documents is paused for a moment. Try again soon.")
        audit(logger, "documents.build_requested", user=user_id, job=body.job_id,
              kind=body.kind, mode=body.mode, payer=payload.get("payer"))
    return _status(db, get(db, QueueJob, build_id))


@router.get("/builds", response_model=list[BuildStatus])
def builds_in_progress(db: Database = Depends(get_db),
                       user_id: _uuid.UUID = Depends(current_user)) -> list[BuildStatus]:
    """Their documents still being made, oldest first: what the site shows as being made wherever they are,
    and after a refresh, until each is ready (owner, 2026-11-19: "it doesn't just disappear")."""
    return [_status(db, build) for build in find(
        db, QueueJob, {"lane": "docgen", "user_id": user_id, "state": {"$in": ["ready", "claimed"]}},
        sort=[("_id", 1)])]


@router.get("/build/{build_id}", response_model=BuildStatus)
def build_status(build_id: int, db: Database = Depends(get_db),
                 user_id: _uuid.UUID = Depends(current_user)) -> BuildStatus:
    """Where one build is. The page asks until it is ready or has failed."""
    build = find_one(db, QueueJob, {"_id": build_id, "user_id": user_id, "lane": "docgen"})
    if build is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No such build.")
    return _status(db, build)


@router.get("/build/{build_id}/file", response_class=Response,
            responses={200: {"content": {"application/pdf": {}}, "description": "The PDF."}})
def build_file(build_id: int, db: Database = Depends(get_db),
               user_id: _uuid.UUID = Depends(current_user)) -> Response:
    """The finished PDF, while it is kept. Scoped to the caller, like everything here."""
    built = find_one(db, BuiltDocument, {"_id": build_id, "user_id": user_id})
    if built is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            detail="This document is not ready, or was deleted. Make it again.")
    return Response(built.content, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{built.filename}"'})


def _documents_today(db: Database, user_id: _uuid.UUID) -> int:
    """Every document asked for since their midnight, whatever became of it."""
    return db[QueueJob.COLLECTION].count_documents(
        {"lane": "docgen", "user_id": user_id, "created_at": {"$gte": limits.their_midnight(db, user_id)}})


def _waiting(db: Database, user_id: _uuid.UUID, key: str) -> int | None:
    """The same build, asked for before and not yet finished."""
    found = db[QueueJob.COLLECTION].find_one(
        {"lane": "docgen", "user_id": user_id, "dedup_key": key, "state": {"$in": ["ready", "claimed"]}},
        {"_id": 1})
    return found["_id"] if found else None


def _ai_payer(db: Database, user: User, kind: str) -> str:
    """The AI account a document is written with: the one they have in use (owner, 2026-11-09).

    Refused here rather than queued and refused there: the worker asks again before any text leaves
    the server, but the person should not wait for a queue to hear "no". What is missing comes back as
    a list with its words (`libs.documents.needs`), so the page can say where each is added.
    """
    payer = own(db, user)
    lacking = needs.missing(db, user.id, kind, account=payer is not None)
    if payer is None or lacking is not None:
        # In the bell too (owner, 2026-11-10), where the page's notice has gone by the time they look.
        event = notify.NEEDS_AI_ACCOUNT if payer is None else notify.NEEDS_UPLOAD
        notify.notify(db, user.id, event, lacking["message"] if lacking else "")
        raise HTTPException(status.HTTP_409_CONFLICT, detail=lacking)
    return payer.kind


def _status(db: Database, build: QueueJob) -> BuildStatus:
    """The queue row, said the way the page shows it."""
    payload = build.payload or {}
    job = db[CorpusJob.COLLECTION].find_one({"_id": payload.get("job_id")}, {"title": 1})
    said = {"id": build.id, "job_id": payload.get("job_id"), "kind": payload.get("kind") or "cv",
            "title": job.get("title") if job else None}
    refused = payload.get("refused")
    if build.state == "dead" or refused:
        return BuildStatus(**said, state="failed", detail=refused or build.last_error)
    if build.state != "done":
        return BuildStatus(**said, state="building" if build.state == "claimed" else "queued")
    kept = db[BuiltDocument.COLLECTION].find_one({"_id": build.id}, {"saved": 1, "tokens": 1})
    if kept is None:
        return BuildStatus(**said, state="expired", detail="This document was deleted. Make it again.")
    return BuildStatus(**said, state="ready", download_url=download_url(build.id),
                       saved=kept["saved"], tokens=kept.get("tokens"))
