"""The document worker, one lane a container (`deploy/compose.yml`): `docgen`, one CV or cover letter per job,
kept for download; or, started with the word `render`, a person's change to a document of theirs, printed
again. Never both: a document takes a minute or two to write, and a person saving a changed word is at the
button."""
from __future__ import annotations

import logging
import os
import socket
import sys
from contextlib import contextmanager

import httpx
from pymongo.errors import PyMongoError

import libs.notify as notifylib
from libs import limits, settings
from libs.corpus.postings import PAGE_HEADERS
from libs.db import database, ensure_schema, find_one, get
from libs.db.models import BuiltDocument, QueueJob, User
from libs.db.models.tenant import record_state
from libs.documents import needs
from libs.documents.saved import edited, keep, purge_unsaved
from libs.llm import LlmError, paying_client
from libs.obs import audit, configure
from libs.proxy import site_proxy
from libs.queue.worker import INTERACTIVE_IDLE_SLEEP_SEC, Terminal, run_worker
from libs.secrets import SecretStore, install, redacting
from libs.secrets.process import keep_to_itself
from services.docgen import pages, pdf, run
from services.docgen.run import NotBuildable

logger = logging.getLogger(__name__)


def handle(db, job: QueueJob) -> None:
    """Build the document this job asks for, and keep it for the person to download."""
    payload = job.payload or {}
    job_id = payload.get("job_id")
    if not isinstance(job_id, int):
        raise Terminal(f"docgen job {job.id} carries no corpus job id")
    kind, mode = payload.get("kind") or "cv", payload.get("mode")

    try:
        if kind not in ("cv", "cover"):
            raise NotBuildable(f"unknown document kind {kind!r}")
        if mode == "ai":
            built = _with_ai(db, job, job_id=job_id, kind=kind, payer=payload.get("payer"))
        elif mode == "instant":
            # Asked for before the instant document was removed (2026-11-08), and still queued.
            raise NotBuildable("making CVs and cover letters is paused while we rebuild it")
        else:
            # A Telegram tap from before documents moved onto the site: no way to hand it over.
            raise NotBuildable("documents are built on the site now — open the job there")
    except NotBuildable as exc:
        # Not a failure, and it must not be recorded as one: the reason is the page's answer.
        db[QueueJob.COLLECTION].update_one({"_id": job.id},
                                           {"$set": {"payload": {**payload, "refused": str(exc)}}})
        notifylib.notify(db, job.user_id, notifylib.DOCUMENT_NOT_READY, str(exc))
        logger.info("docgen: %s cannot build yet — %s", job.user_id, exc)
        return
    keep(db, build_id=job.id, user_id=job.user_id, job_id=job_id, kind=kind, mode=mode,
         filename=built.filename, pdf=built.pdf, html=built.html, pages=built.pages, ats_ok=built.ats_ok,
         prompt_version=built.prompt_version, model=built.model, tokens=built.tokens)
    if kind == "cover":
        # What retention keeps a posting for (`libs.corpus.archive.ACTED_ON`). Nothing set it before
        # 2026-11-03, so a posting somebody wrote a cover letter for aged out like any other.
        record_state(db, job.user_id, job_id, cover_built=True)


def render(db, job: QueueJob) -> None:
    """The `render` lane: a document its owner changed on the site (`POST /saved/{id}/page`), printed again
    and kept in place of what it was. The person is at the button, so nothing here is left for a later try:
    what cannot be done is their answer at once (`refused`), and anything that fails (a browser that will not
    print, most likely) is a dead letter, for them a "try again" with their change still in front of them
    and for an operator a thing to look at. However it ends, their text leaves the queue."""
    document_id = (job.payload or {}).get("document")
    done = {"document": document_id}
    try:
        kept = find_one(db, BuiltDocument, {"_id": document_id, "user_id": job.user_id})
        if kept is None or not kept.html:
            raise NotBuildable("This document is not here any more. Make it again from its job.")
        body = (job.payload or {}).get("body") or ""
        most = limits.resolve(get(db, User, job.user_id), "words_per_change")
        # The account's own ceiling on what one change brings in (Admin). `None` is an account with no
        # ceiling, and `run.edit` then refuses nothing for its size.
        page, document, report, added = run.edit(kept.html, kept.kind, body, most=most)
        if not edited(db, kept.id, html=page, pdf=document, pages=report.pages, ats_ok=report.ats_ok):
            raise NotBuildable("This document was made again while you were changing it. Open the new one.")
    except NotBuildable as exc:
        done["refused"] = str(exc)
        logger.info("docgen: %s's change to document %s was not saved: %s", job.user_id, document_id, exc)
    except Exception as exc:
        raise Terminal(f"edited document {document_id} was not printed: {type(exc).__name__}: {exc}") from exc
    else:
        if not report.ats_ok:
            logger.warning("docgen: ATS check flagged %s's edited document %s: %s", job.user_id, document_id,
                           report.issues)
        audit(logger, "docgen.edited", user=job.user_id, document=document_id, kind=kept.kind,
              pages=report.pages, ats_ok=report.ats_ok, chars=report.chars, words_added=added)
    finally:
        db[QueueJob.COLLECTION].update_one({"_id": job.id}, {"$set": {"payload": done}})


def _with_ai(db, job: QueueJob, *, job_id: int, kind: str, payer: str | None):
    """The model's version: this is where their text leaves the server."""
    # Their CV, or cover letter, removed or switched off since they asked.
    lacking = needs.missing(db, job.user_id, kind, account=True)
    if lacking is not None:
        raise NotBuildable(lacking["message"])
    store = SecretStore(db)
    with paying_client(store, job.user_id, payer or "") as paid, \
            _http_for() as http:
        if paid is None:
            raise NotBuildable("the key that was to pay for this has been removed — add one in "
                               "settings")
        client, provider = paid
        if provider == "codex":
            # How hard ChatGPT thinks (`settings.gpt_effort`): "" leaves Codex's own, as before 2026-12-05.
            client.codex_effort = settings.gpt_effort(db, kind) or None
        try:
            return run.run_ai(db, job.user_id, job_id, client=client, kind=kind, http=http, provider=provider,
                              model=settings.document_model(db, provider, kind),
                              effort=settings.claude_effort(db, kind))
        except LlmError as exc:
            # Their own account: a sign-in that expired or a plan used up for now is theirs to fix, not an
            # operator's, so it is said to them as a refusal rather than paged as a dead letter.
            logger.warning("docgen: %s's AI account could not write job %s: %s", job.user_id, job_id, exc)
            raise NotBuildable(str(exc)) from exc


@contextmanager
def _http_for():
    """An HTTP client for the pre-build freshness check: through the site proxy when there is one, as
    the boards that refuse a server's address are what it most often checks."""
    proxy = site_proxy()
    with redacting(proxy or ""), httpx.Client(headers=PAGE_HEADERS, timeout=25, follow_redirects=True,
                                              proxy=proxy) as client:
        yield client


def purge(db) -> None:
    """D9 for a document that was not kept: deleted once it is `document_keep_hours` old."""
    hours = settings.document_keep_hours(db)
    gone = purge_unsaved(db, hours)
    if gone:
        logger.info("docgen: deleted %d unkept document(s) older than %d hour(s)", gone, hours)


def sweep(db) -> None:
    """Between documents: the purge, then one of the site's public pages drawn if one is due."""
    purge(db)
    try:
        pages.draw_due(db)
    except (httpx.HTTPError, pdf.CompileFailed, PyMongoError) as exc:
        # The API restarting with a deploy, most often: tried again at the next pass.
        logger.warning("docgen: could not draw a public page (%s: %s); tried again next pass",
                       type(exc).__name__, exc)


# What each lane this program works is worked with, and what it does between jobs. A container works one,
# named by the word it is started with (`deploy/compose.yml`), so a lane here with no container is a queue
# that only fills (`tests/test_deploy_config.py`).
WORK = {"docgen": (handle, sweep), "render": (render, None)}


def main(lane: str = "docgen") -> int:
    does, between = WORK[lane]
    configure(lane)
    install()
    # Before anything is started from here: the AI tools and the browser are other people's programs.
    keep_to_itself()
    ensure_schema()
    # Launched now, so the first person after a restart does not wait for it.
    pdf.browser()
    if between and not pages.INSIDE:
        logger.warning("docgen: SITE_INSIDE_URL is not set; the public pages are not drawn, and crawlers "
                       "get the empty file")
    # Several containers may work one lane (`render` has more than one): each is told apart by its own name.
    name = os.environ.get("WORKER_NAME") or f"{lane}-{socket.gethostname()}"
    run_worker(database(), lane, name, does, idle_sleep=INTERACTIVE_IDLE_SLEEP_SEC, periodic=between)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:2]))
