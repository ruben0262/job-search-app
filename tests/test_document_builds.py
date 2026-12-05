"""A CV or cover letter for a job: asked for on the site, built by the docgen worker, downloaded,
deleted. The real app and the real worker step share one test database; only Chrome and the AI
providers are stand-ins, and the providers are reached through their real adapters.

Every document is written by AI since the instant one, built by code, was removed (2026-11-08), and only
with the person's own AI account in use (2026-11-09), from what they uploaded (2026-11-10). The `ready`
fixture is an account that can have one: its uploads, consent, and its own Gemini key in use.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import pathlib
import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")
import httpx

PLATFORM_KEY = "AIzaPlatformKey-" + "p" * 24
OWN_KEY = "sk-proj-OwnKey-" + "o" * 30
OWN_GEMINI = "AIzaOwn-" + "g" * 30

CV_TEXT = """Alice Example
alice@example.com | Berlin, Germany

EXPERIENCE
Backend Engineer, Northwind    2021 - Present
- Built the billing service in Python and Postgres
- Cut checkout latency to 40ms at p99

EDUCATION
BSc Computer Science, TU Berlin    2017
"""

COVER_TEXT = "Dear hiring team, I build billing systems that do not page anyone at night. Alice Example"

# What the providers answer, a CV and a letter in their tags: each build keeps the one it asked for.
WRITTEN = """<cv><p class="profile">Backend engineer.</p>
<div class="section"><div class="section-title">Experience</div><ul><li>Built billing</li></ul></div></cv>
<letter><div class="letter"><p>Dear Hiring Manager,</p><p>I build billing systems.</p></div></letter>"""


@pytest.fixture()
def api(db, monkeypatch):
    from fastapi.testclient import TestClient

    from libs.db import insert
    from libs.db.models import CorpusJob, User, UserDocument
    from libs.secrets import KeyRing, SecretStore, generate_key
    from services.api.app import app
    from services.docgen import pdf
    from tests.conftest import access_cookie

    os.environ.setdefault("ACCESS_TOKEN_SECRET", "test-" + "x" * 40)
    kek = f"k1:{generate_key()}"
    monkeypatch.setenv("DISABLE_RATE_LIMIT", "1")
    monkeypatch.setenv("SECRETS_KEK", kek)
    monkeypatch.delenv("PLATFORM_AI_PROVIDER", raising=False)
    monkeypatch.delenv("PLATFORM_AI_KEY", raising=False)

    user = insert(db, User(email=f"{uuid.uuid4()}@example.com", password_hash="x",
                           subscription_status="active", status="active",
                           full_name="Alice Example"))
    # Their CV and a cover letter of theirs: what each is written from (`libs.documents.needs`).
    for kind, text in (("cv", CV_TEXT), ("cover_letter", COVER_TEXT)):
        insert(db, UserDocument(user_id=user.id, kind=kind, filename=f"{kind}.txt", text=text,
                                text_sha256=hashlib.sha256(text.encode()).hexdigest(), chars=len(text)))
    job = insert(db, CorpusJob(url=f"https://example.com/{uuid.uuid4()}", source="test",
                               title="Backend Engineer", company="Northwind",
                               description="Backend engineer. Python, Postgres, on-call."))

    # Chrome, as a function: what it was handed, and a PDF back.
    rendered: list[str] = []
    monkeypatch.setattr("services.docgen.run.pdf.render",
                        lambda html: rendered.append(html) or b"%PDF-1.4 test")
    monkeypatch.setattr("services.docgen.run.pdf.inspect_pdf",
                        lambda document, kind="cv", headings=(): pdf.PdfReport(pages=1, chars=900, issues=[]))
    # The posting's freshness check fetches the posting; nothing here may touch the network.
    monkeypatch.setattr("services.docgen.run.refresh_before_build", lambda *a, **k: {})

    with TestClient(app, base_url="https://testserver") as http:
        http.cookies.set("access_token", access_cookie(db, user.id), path="/")
        yield SimpleNamespace(http=http, db=db, user=user, job=job, rendered=rendered,
                              store=SecretStore(db, KeyRing.from_env({"SECRETS_KEK": kek})))


def _ask(api, kind="cv", mode="ai"):
    return api.http.post("/documents/build", json={"job_id": api.job.id, "kind": kind, "mode": mode})


def _work(api) -> bool:
    """One step of the real docgen worker: claim, handle, complete."""
    from libs.queue.worker import WorkerStats, run_once
    from services.docgen.__main__ import handle

    return run_once(api.db, "docgen", "test-docgen", handle, WorkerStats())


def _status(api, build_id: int) -> dict:
    return api.http.get(f"/documents/build/{build_id}").json()


def _platform(monkeypatch):
    monkeypatch.setenv("PLATFORM_AI_PROVIDER", "gemini")
    monkeypatch.setenv("PLATFORM_AI_KEY", PLATFORM_KEY)


def _own(api, kind="gemini_api", value=OWN_GEMINI) -> str:
    """Their own AI account, linked and in use, as Settings links one."""
    from libs.llm import accounts

    account = api.store.add(api.user.id, kind, value, label=accounts.KIND_NAMES[kind], validated=True)
    accounts.use(api.db, api.user.id, str(account))
    return str(account)


def _providers(monkeypatch) -> list[httpx.Request]:
    """Gemini and OpenAI as the real adapters over a mock transport: every request they make."""
    from libs.llm import providers
    from libs.llm.rest import GeminiClient, OpenAIClient

    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "generativelanguage" in str(request.url):
            return httpx.Response(200, json={"candidates": [{
                "content": {"parts": [{"text": WRITTEN}]}, "finishReason": "STOP"}]})
        return httpx.Response(200, json={"choices": [{
            "message": {"content": WRITTEN}, "finish_reason": "stop"}]})

    http = httpx.Client(transport=httpx.MockTransport(answer))
    monkeypatch.setattr(providers, "GeminiClient", lambda key: GeminiClient(key, http=http))
    monkeypatch.setattr(providers, "OpenAIClient", lambda key: OpenAIClient(key, http=http))
    return seen


@pytest.fixture()
def ready(api, monkeypatch):
    """An account that can have an AI document: its uploads, consent, its own Gemini key in use, and
    the providers answering with `WRITTEN`. What every request reached them with is `ready.sent`."""
    _own(api)
    api.sent = _providers(monkeypatch)
    return api


# ── asked for, made, downloaded ───────────────────────────────────────────────────────────────

def test_a_cv_is_asked_for_built_and_downloaded(ready):
    api = ready
    asked = _ask(api)
    assert asked.status_code == 202
    assert asked.json()["state"] == "queued"

    assert _work(api)

    status = _status(api, asked.json()["id"])
    assert status["state"] == "ready", status
    download = api.http.get(status["download_url"])
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/pdf"
    assert download.content.startswith(b"%PDF")
    assert 'filename="Alice_Example_CV.pdf"' in download.headers["content-disposition"]
    assert "Built billing" in api.rendered[0], "what the model wrote is what was rendered"


def test_the_look_picked_in_my_documents_is_the_look_the_next_document_is_made_in(ready):
    """The pick's producer and its consumer, end to end: saved by the API, read by the docgen worker."""
    from libs import templates

    api = ready
    assert api.http.put("/templates/cv", json={"id": "quill"}).status_code == 200
    assert api.http.put("/templates/cover", json={"id": "prism"}).status_code == 200

    for kind, look in (("cv", "quill"), ("cover", "prism")):
        assert _ask(api, kind).status_code == 202
        assert _work(api)
        assert templates.find(kind, look).style in api.rendered[-1], f"the {kind} was not made in {look}"



def test_the_colour_picked_in_my_documents_is_the_colour_the_next_document_is_made_in(ready):
    """The colour's producer and its consumer, end to end: one pick, both kinds made in it."""
    from libs import templates

    api = ready
    assert api.http.put("/templates/colour", json={"id": "wine"}).status_code == 200
    wine = templates.COLOURS["wine"][1]
    for kind in ("cv", "cover"):
        assert _ask(api, kind).status_code == 202
        assert _work(api)
        assert wine in api.rendered[-1], f"the {kind} was not made in the colour picked"
        assert templates.find(kind, "meridian").accents[0] not in api.rendered[-1]

def test_making_a_document_is_not_applying(ready):
    """Only "Mark as applied" on the jobs page records an application."""
    from libs.db import find_one
    from libs.db.models import UserJobState

    api = ready
    _ask(api)
    assert _work(api)
    state = find_one(api.db, UserJobState, {"user_id": api.user.id, "job_id": api.job.id})
    assert state is None or state.applied_at is None


def test_the_document_built_is_the_kind_asked_for(ready):
    """A cover letter asked for must not come back as a CV: it is written from the letter's prompt, with
    their own letter in it."""
    api = ready
    build_id = _ask(api, kind="cover").json()["id"]
    _work(api)

    download = api.http.get(f"/documents/build/{build_id}/file")
    assert 'filename="Alice_Example_Cover.pdf"' in download.headers["content-disposition"]
    sent = api.sent[0].content.decode()
    assert "You are writing a cover letter" in sent and "do not page anyone at night" in sent
    assert "I build billing systems." in api.rendered[-1]


def test_asking_twice_while_it_waits_is_the_same_build(ready):
    assert _ask(ready).json()["id"] == _ask(ready).json()["id"]


def test_a_document_being_made_is_listed_for_its_job_until_it_is_ready_and_says_what_it_used(
        ready, monkeypatch):
    """Owner, 2026-11-19: a CV being made must not vanish when its card leaves the page or the page is
    refreshed. The server says which are still being made, and for which job; once ready it drops off, and
    says the tokens it used, which is what someone paying for their own key sees it cost."""
    from libs.llm import providers
    from libs.llm.rest import GeminiClient

    api = ready
    answer = {"candidates": [{"content": {"parts": [{"text": WRITTEN}]}, "finishReason": "STOP"}],
              "usageMetadata": {"promptTokenCount": 4200, "candidatesTokenCount": 900,
                                "thoughtsTokenCount": 300}}
    calls: list[httpx.Request] = []
    http = httpx.Client(transport=httpx.MockTransport(
        lambda request: calls.append(request) or httpx.Response(200, json=answer)))
    monkeypatch.setattr(providers, "GeminiClient", lambda key: GeminiClient(key, http=http))
    cover = _ask(api, kind="cover").json()["id"]

    making = api.http.get("/documents/builds").json()
    assert [(each["id"], each["job_id"], each["kind"], each["title"], each["state"]) for each in making] == [
        (cover, api.job.id, "cover", "Backend Engineer", "queued")]

    assert _work(api)

    assert api.http.get("/documents/builds").json() == []
    done = _status(api, cover)
    assert (done["state"], done["job_id"], done["kind"]) == ("ready", api.job.id, "cover")
    assert done["tokens"] == 5400 * len(calls), "every call it took, a letter asked again included"


def test_a_build_is_its_owners_alone(ready):
    from libs.db import insert
    from libs.db.models import User
    from tests.conftest import access_cookie

    api = ready
    build_id = _ask(api).json()["id"]
    _work(api)
    assert api.http.get(f"/documents/build/{build_id}/file").status_code == 200, "the premise"
    stranger = insert(api.db, User(email=f"{uuid.uuid4()}@example.com", password_hash="x",
                                   subscription_status="active", status="active"))
    api.http.cookies.set("access_token", access_cookie(api.db, stranger.id), path="/")

    assert api.http.get(f"/documents/build/{build_id}").status_code == 404
    assert api.http.get(f"/documents/build/{build_id}/file").status_code == 404
    api.http.cookies.set("access_token", access_cookie(api.db, api.user.id), path="/")
    _ask(api)
    assert len(api.http.get("/documents/builds").json()) == 1, "the premise: one being made"
    api.http.cookies.set("access_token", access_cookie(api.db, stranger.id), path="/")
    assert api.http.get("/documents/builds").json() == [], "nobody else's are listed"


def test_a_refusal_says_what_to_do_and_is_not_a_dead_letter(ready):
    """A dead letter pages the operator; a posting whose text is gone is not an incident."""
    from libs.db import get
    from libs.db.models import QueueJob

    api = ready
    build_id = _ask(api).json()["id"]
    from libs.corpus.texts import store

    store(api.db, api.job.id, "")
    _work(api)

    status = _status(api, build_id)
    assert status["state"] == "failed"
    assert "no description" in status["detail"]
    assert get(api.db, QueueJob, build_id).state == "done"


def test_a_build_from_a_telegram_tap_is_refused_rather_than_lost(api):
    """Taps queued before documents moved onto the site carry no mode, and nowhere to send to."""
    from libs.db import get
    from libs.db.models import QueueJob
    from libs.queue import enqueue

    build_id = enqueue(api.db, "docgen", api.user.id, payload={"job_id": api.job.id})
    _work(api)

    assert get(api.db, QueueJob, build_id).payload["refused"].startswith("documents are built")


def _big_pdfs(api, monkeypatch, kilobytes: int = 700) -> None:
    """Chrome handing back PDFs this size, and an account allowed to keep 1 MB of them."""
    from libs.db.models import User

    monkeypatch.setattr("services.docgen.run.pdf.render", lambda html: b"%PDF-1.4 " + b"x" * kilobytes * 1024)
    api.db[User.COLLECTION].update_one({"_id": api.user.id}, {"$set": {"limits": {"document_storage_mb": 1}}})


def _make(api, kind="cv") -> dict:
    """One document, asked for and made: on an account `ready` for it."""
    build_id = _ask(api, kind=kind).json()["id"]
    _work(api)
    return _status(api, build_id)


def test_a_made_document_is_kept_to_download_again_and_shows_on_the_jobs_it_was_for(ready):
    """After a refresh, from the Applied list, or from My documents: the same PDF, not a new one. The room
    it is kept in is the catalogue's, for an account nobody set an allowance of its own for."""
    from libs.limits import BY_KEY

    api = ready
    made = _make(api)
    assert (made["state"], made["saved"]) == ("ready", True)

    api.http.put(f"/jobs/{api.job.id}/applied")
    (applied,) = api.http.get("/applied").json()["jobs"]
    (document,) = applied["documents"]
    assert (document["kind"], document["download_url"]) == ("cv", made["download_url"])
    assert api.http.get(document["download_url"]).content.startswith(b"%PDF")

    kept = api.http.get("/saved").json()
    assert [(each["kind"], each["job_title"]) for each in kept["documents"]] == [("cv", "Backend Engineer")]
    assert kept["used_bytes"] == kept["documents"][0]["size"] > 0
    assert kept["allowance_bytes"] == BY_KEY["document_storage_mb"].default * 1024 * 1024


def test_a_cover_letter_built_keeps_its_posting_and_every_document_its_ats_verdict(ready):
    """Retention keeps a posting somebody wrote a cover letter for (`ACTED_ON`), but nothing said they
    had until 2026-11-03. And each document keeps whether it passed the ATS check, so outcomes can say
    whether passing it helps people hear back, and the wording and model that wrote it, so they can say
    which wording does."""
    from libs import prompts
    from libs.db import find_one
    from libs.db.models import BuiltDocument, UserJobState

    api = ready
    _make(api)
    before = find_one(api.db, UserJobState, {"user_id": api.user.id, "job_id": api.job.id})
    assert before is None or before.cover_built is False, "a CV alone is not a cover letter"

    _make(api, kind="cover")

    state = find_one(api.db, UserJobState, {"user_id": api.user.id, "job_id": api.job.id})
    assert state.cover_built is True
    documents = list(api.db[BuiltDocument.COLLECTION].find({"user_id": api.user.id}))
    assert {document["ats_ok"] for document in documents} == {True}
    assert {document["kind"]: document["prompt_version"] for document in documents} == {
        "cv": prompts.version("write_cv.md"), "cover": prompts.version("write_cover.md")}
    assert all(document["model"] for document in documents)


def test_a_new_one_for_the_same_job_and_kind_replaces_the_old(ready):
    api = ready
    first, second = _make(api), _make(api)
    assert first["id"] != second["id"]
    assert [each["id"] for each in api.http.get("/saved").json()["documents"]] == [second["id"]]
    assert api.http.get(first["download_url"]).status_code == 404


def test_a_full_storage_keeps_nothing_new_but_it_still_downloads_and_the_person_is_told(ready, monkeypatch):
    """Their own allowance (`document_storage_mb`): what does not fit waits only for its download, as
    every document used to (D9), and deleting one makes room again."""
    from libs.db import now
    from libs.db.models import BuiltDocument
    from libs.notify import STORAGE_FULL
    from services.docgen.__main__ import purge

    api = ready
    _big_pdfs(api, monkeypatch)
    cv = _make(api)
    cover = _make(api, kind="cover")

    assert cv["saved"] is True and cover["saved"] is False
    assert api.http.get(cover["download_url"]).status_code == 200, "made now, so it can be had now"
    told = api.http.get("/notifications").json()["notifications"]
    assert any(each["event"] == STORAGE_FULL.slug for each in told)
    assert [each["kind"] for each in api.http.get("/saved").json()["documents"]] == ["cv"]

    api.db[BuiltDocument.COLLECTION].update_many({}, {"$set": {"created_at": now() - timedelta(hours=2)}})
    purge(api.db)
    assert _status(api, cover["id"])["state"] == "expired", "not kept, so gone after its hour"
    assert api.http.get(cv["download_url"]).status_code == 200, "kept, so still there"

    api.http.delete(f"/saved/{cv['id']}")
    assert _make(api, kind="cover")["saved"] is True, "deleting one made room"


def test_clearing_all_empties_the_storage(ready, monkeypatch):
    api = ready
    _big_pdfs(api, monkeypatch, kilobytes=300)
    made = [_make(api)["id"], _make(api, kind="cover")["id"]]

    assert api.http.delete("/saved").status_code == 422, "naming none deletes nothing"
    cleared = api.http.delete("/saved", params={"ids": made}).json()

    assert (cleared["documents"], cleared["used_bytes"]) == ([], 0)


def test_the_ones_picked_out_are_deleted_and_the_rest_kept(ready):
    """My documents deletes what it shows: the older ones, or the ones a search found."""
    api = ready
    cv, cover = _make(api), _make(api, kind="cover")

    left = api.http.delete("/saved", params={"ids": [cv["id"]]}).json()

    assert [each["id"] for each in left["documents"]] == [cover["id"]]
    assert api.http.get(cv["download_url"]).status_code == 404


def test_a_kept_document_is_its_owners_alone(ready):
    api = ready
    from libs.db import insert
    from libs.db.models import User
    from tests.conftest import access_cookie

    made = _make(api)
    stranger = insert(api.db, User(email=f"{uuid.uuid4()}@example.com", password_hash="x",
                                   subscription_status="active", status="active"))
    api.http.cookies.set("access_token", access_cookie(api.db, stranger.id), path="/")

    assert api.http.get(made["download_url"]).status_code == 404
    assert api.http.delete(f"/saved/{made['id']}").status_code == 404
    api.http.delete("/saved", params={"ids": [made["id"]]})
    assert api.http.get("/saved").json()["documents"] == []
    api.http.cookies.set("access_token", access_cookie(api.db, api.user.id), path="/")
    assert api.http.get(made["download_url"]).status_code == 200, "a stranger's pick deletes nothing"


def _backup():
    spec = importlib.util.spec_from_file_location(
        "backup", pathlib.Path(__file__).resolve().parents[1] / "deploy" / "scripts" / "backup.py")
    backup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(backup)
    return backup


def test_the_nightly_backup_does_not_keep_built_documents():
    """Both halves of one rule: the collection says its PDFs are made again in seconds, and the backup
    skips such collections. A CV a person deleted must not live on for thirty days in a backup."""
    from libs.db.models import BuiltDocument, User

    kept = _backup().kept()
    assert BuiltDocument.BACKED_UP is False
    assert BuiltDocument.COLLECTION not in kept
    assert User.COLLECTION in kept, "the list is the backup's, not an empty one"


def test_a_written_backup_holds_no_built_document(ready, tmp_path):
    """The same rule, on the file the backup actually writes, with a built CV in the database."""
    from libs.db.models import BuiltDocument, User

    api = ready
    backup = _backup()
    build_id = _ask(api).json()["id"]
    _work(api)
    assert api.db[BuiltDocument.COLLECTION].count_documents({"_id": build_id}) == 1, "the premise"

    target = tmp_path / "backup.jsonl.gz"
    counts = backup.write(api.db, target)

    assert counts.get(User.COLLECTION), "the backup holds the accounts, so it is a real one"
    assert BuiltDocument.COLLECTION not in counts
    assert not [doc for name, doc in backup.read(target) if name == BuiltDocument.COLLECTION]
    assert backup.verify(target)


# ── the AI one ────────────────────────────────────────────────────────────────────────────────

def test_an_account_that_agreed_to_older_terms_still_gets_its_ai_document(api, monkeypatch):
    """The terms are agreed to once, at sign-up, and never asked for again inside the site (owner,
    2026-11-18): an account that signed up under older ones, or before the box, is written for like any
    other."""
    from libs.db.models import User

    _own(api)
    sent = _providers(monkeypatch)
    for version in ("2020-01-01", None):
        api.db[User.COLLECTION].update_one({"_id": api.user.id},
                                           {"$set": {"processing_consent_version": version}})
        build_id = _ask(api, mode="ai").json()["id"]
        _work(api)
        assert _status(api, build_id)["state"] == "ready", version
    assert len(sent) >= 2


def test_an_ai_document_on_their_own_account_writes_with_the_operators_model(api, monkeypatch):
    """Their account in use, the model chosen in the panel, the provider asked, a PDF back; and the
    platform's key, configured and with its allowance left, neither asked nor counted."""
    from libs import settings
    from libs.llm import ai_requests_today

    _platform(monkeypatch)
    _own(api)
    settings.put(api.db, "document_models", {"cv": {"gemini": "gemini-chosen-in-the-panel"}})
    sent = _providers(monkeypatch)

    build_id = _ask(api, mode="ai").json()["id"]
    _work(api)

    assert _status(api, build_id)["state"] == "ready"
    assert "models/gemini-chosen-in-the-panel:generateContent" in str(sent[0].url)
    assert sent[0].headers["x-goog-api-key"] == OWN_GEMINI
    assert OWN_GEMINI not in str(sent[0].url), "a key in the URL ends up in every error message"
    assert ai_requests_today(api.db, api.user.id) == 0, "the help chat's allowance, not a document's"


def test_a_cv_and_a_letter_are_each_written_with_the_model_and_effort_admin_set_for_it(api, monkeypatch):
    """Owner, 2026-11-30: "add models for both the cv and the cover to switch if needed and set the effort of
    the models too". One model a provider wrote both before, at one effort fixed in the code, so a letter
    could not go to a bigger model or think harder without every CV going with it. Every call a document
    takes, a second one included, is asked the same way."""
    from libs import settings
    from libs.llm import providers

    asked: list[tuple[str, str]] = []

    class Claude:
        def __init__(self, key):
            pass

        def complete_text(self, *, model, effort=None, **_):
            asked.append((model, effort))
            return WRITTEN

    monkeypatch.setattr(providers, "AnthropicClient", Claude)
    _own(api, "claude_api", "sk-ant-api03-" + "c" * 40)
    settings.put(api.db, "document_models", {"cv": {"anthropic": "claude-for-cvs"},
                                             "cover": {"anthropic": "claude-for-letters"}})
    settings.put(api.db, "claude_effort", {"cv": "low", "cover": "high"})

    cv = _ask(api).json()["id"]
    _work(api)
    written_cv, asked[:] = list(asked), []
    letter = _ask(api, kind="cover").json()["id"]
    _work(api)

    assert _status(api, cv)["state"] == _status(api, letter)["state"] == "ready"
    assert written_cv and set(written_cv) == {("claude-for-cvs", "low")}
    assert asked and set(asked) == {("claude-for-letters", "high")}


def test_a_chatgpt_sign_in_thinks_as_hard_as_admin_set_for_each_document(api, monkeypatch):
    """Owner, 2026-12-05: "options ... for how hard claude or gpt thinks". Left at "" it thinks at Codex's own
    setting, as every ChatGPT document was written before."""
    from libs import settings
    from libs.llm import cli

    asked: list[str | None] = []

    def complete_text(self, **_):
        asked.append(self.codex_effort)
        return WRITTEN

    monkeypatch.setattr(cli.CliClient, "complete_text", complete_text)
    _own(api, "codex_login", json.dumps({"auth.json": json.dumps({"token": "t"})}))
    settings.put(api.db, "gpt_effort", {"cv": "", "cover": "high"})

    cv = _ask(api).json()["id"]
    _work(api)
    written_cv, asked[:] = list(asked), []
    letter = _ask(api, kind="cover").json()["id"]
    _work(api)

    assert _status(api, cv)["state"] == _status(api, letter)["state"] == "ready"
    assert written_cv and set(written_cv) == {None}
    assert asked and set(asked) == {"high"}


def test_their_own_key_pays_and_is_never_counted_against_the_allowance(api, monkeypatch):
    from libs.llm import ai_requests_today

    _platform(monkeypatch)
    _own(api, "openai_api", OWN_KEY)
    sent = _providers(monkeypatch)

    build_id = _ask(api, mode="ai").json()["id"]
    _work(api)

    assert _status(api, build_id)["state"] == "ready"
    assert sent[0].headers["authorization"] == f"Bearer {OWN_KEY}"
    assert ai_requests_today(api.db, api.user.id) == 0


def test_without_an_account_of_their_own_they_are_told_so_and_nothing_is_made(api, monkeypatch):
    """However much of the platform's allowance is left: it is the help chat's (owner, 2026-11-09). And
    no document by other means (2026-11-08). The page is told what is missing, to say where to add it."""
    _platform(monkeypatch)

    refused = _ask(api, mode="ai")

    detail = refused.json()["detail"]
    assert refused.status_code == 409 and detail["missing"] == ["account"]
    assert "Settings" in detail["message"], "in words too, with where it is added"
    assert _ask(api, mode="instant").status_code == 422, "there is no other way to make one"


def test_a_cv_is_made_from_their_cv_and_a_cover_letter_from_a_cover_letter_of_theirs(api):
    """Each from the upload it is written from (owner, 2026-11-10). Without it the page is told which to
    add and where, with anything else missing, in one answer."""
    from libs.db.models import UserDocument

    api.db[UserDocument.COLLECTION].delete_many({"user_id": api.user.id, "kind": "cover_letter"})

    both = _ask(api, kind="cover").json()["detail"]
    _own(api)
    cover = _ask(api, kind="cover")

    assert both["missing"] == ["account", "cover_letter"]
    assert "Settings" in both["message"] and "My documents" in both["message"], "where each is added"
    assert cover.status_code == 409 and cover.json()["detail"]["missing"] == ["cover_letter"]
    assert _ask(api, kind="cv").status_code == 202, "their CV is there"


def test_what_is_missing_reaches_the_bell_too_once_however_often_it_is_pressed(api):
    """The page's notice leaves after a few seconds; the bell keeps it, pointing at the first step
    (owner, 2026-11-10)."""
    from libs.db.models import UserDocument, UserNotification

    account = _ask(api).json()["detail"]["message"]
    _ask(api)
    _own(api)
    api.db[UserDocument.COLLECTION].delete_many({"user_id": api.user.id, "kind": "cover_letter"})
    upload = _ask(api, kind="cover").json()["detail"]["message"]
    assert account and upload and account != upload, "the premise: the page was told each, in words"

    rows = list(api.db[UserNotification.COLLECTION].find({"user_id": api.user.id}))
    assert len(rows) == 2, "one for each thing missing, though the first was pressed twice"
    bell = {row["event"]: row for row in rows}
    assert (bell["document.needs_ai_account"]["url"], bell["document.needs_ai_account"]["body"]) == (
        "/settings", account)
    assert (bell["document.needs_upload"]["url"], bell["document.needs_upload"]["body"]) == (
        "/documents", upload)


def test_a_cv_switched_off_is_said_as_one_to_switch_on(api):
    from libs.db.models import UserDocument

    _own(api)
    api.db[UserDocument.COLLECTION].update_many({"user_id": api.user.id, "kind": "cv"},
                                                {"$set": {"in_use": False}})

    refused = _ask(api)

    detail = refused.json()["detail"]
    assert refused.status_code == 409 and detail["missing"] == ["cv"]
    assert "switch" in detail["message"] and "upload" not in detail["message"]


def test_a_cv_removed_after_it_was_asked_for_stops_the_build_before_any_text_leaves(ready):
    """The worker asks again where text leaves the server, as it does for consent."""
    from libs.db.models import UserDocument

    build_id = _ask(ready).json()["id"]
    ready.db[UserDocument.COLLECTION].delete_many({"user_id": ready.user.id, "kind": "cv"})
    _work(ready)

    status = _status(ready, build_id)
    assert status["state"] == "failed" and "upload your CV in My documents" in status["detail"]
    assert ready.sent == [], "nothing went to the provider"


def test_a_document_never_spends_the_help_chats_allowance(api, monkeypatch):
    """The platform's allowance is the chat's alone: a document used up in it is still made, on their own
    account, and leaves the count where it was."""
    from libs.limits import set_limit
    from libs.llm import ai_requests_today, record_ai_request

    _platform(monkeypatch)
    _own(api)
    set_limit(api.db, api.user.id, "ai_platform_requests_per_day", 1)
    record_ai_request(api.db, api.user.id)          # what the chat does for one reply: the allowance gone

    assert _ask(api, kind="cv", mode="ai").status_code == 202
    assert _ask(api, kind="cover", mode="ai").status_code == 202
    assert ai_requests_today(api.db, api.user.id) == 1


def test_the_daily_ceiling_counts_every_document_where_they_are_asked_for(api):
    """`cv_builds_per_day` is the one ceiling on documents, at the one place they are asked for, and
    their own key does not lift it."""
    from libs.db import insert
    from libs.db.models import CorpusJob
    from libs.limits import set_limit

    _own(api)
    set_limit(api.db, api.user.id, "cv_builds_per_day", 2)
    other = insert(api.db, CorpusJob(url=f"https://example.com/{uuid.uuid4()}", source="test",
                                     title="Data Engineer", company="Contoso", description="Python."))

    assert _ask(api, kind="cv").status_code == 202
    assert _ask(api, kind="cover").status_code == 202
    refused = api.http.post("/documents/build", json={"job_id": other.id, "kind": "cv", "mode": "ai"})
    assert refused.status_code == 429
    assert "2 documents" in refused.json()["detail"]


def test_an_account_with_only_its_uploads_has_its_cv_written_from_them(api, monkeypatch):
    """No setup, no writing profile (owner, 2026-11-10): their CV, the posting and the prompt are the call.
    Until this day such an account was refused, and every account made on the site was one."""
    _own(api)
    sent = _providers(monkeypatch)

    build_id = _ask(api).json()["id"]
    _work(api)

    assert _status(api, build_id)["state"] == "ready"
    prompt = sent[0].content.decode()
    assert "You are writing a CV" in prompt
    assert "Built the billing service in Python and Postgres" in prompt
    assert "Backend engineer. Python, Postgres, on-call." in prompt
