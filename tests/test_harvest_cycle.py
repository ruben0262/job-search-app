"""One harvest cycle, end to end, with fake sources."""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from libs.db import insert
from libs.db.models import CorpusJob, User
from libs.tenant.repository import TenantRepository
from services.harvester import cycle
from services.harvester.cycle import harvest_lock, run_cycle
from services.harvester.sources import JobLink


@pytest.fixture()
def ctx(db):
    return db


def _active_user(s, keywords=("python",), **fields) -> User:
    fields = {"status": "active", "active": True, **fields}
    u = insert(s, User(email=f"{uuid.uuid4()}@example.test", password_hash="x",
                       subscription_status="active", timezone="UTC", **fields))
    TenantRepository(s).save_config(u.id, {"keywords": list(keywords), "locations": ["london"]})
    return u


def _link(title="Backend Engineer", company=None, snippet="Go, gRPC. " * 30, **kw) -> JobLink:
    return JobLink(
        url=f"https://boards.greenhouse.io/acme/jobs/{uuid.uuid4().hex}",
        title=title, company=company or f"Acme{uuid.uuid4().hex[:8]}",
        location="London", source="greenhouse", snippet=snippet, **kw)


def _sources(**by_key):
    """Enable named sources; every other source stays disabled."""
    return {key: {"enabled": True, **cfg} for key, cfg in by_key.items()}


# ── the happy path ────────────────────────────────────────────────────────────────────────────

def test_a_cycle_ingests_and_dedups(ctx):
    """The whole loop: demand → sources → dedup → upsert. Nothing is embedded (ROADMAP Phase 8)."""
    s = ctx
    _active_user(s)
    found = [_link(), _link()]

    report = run_cycle(s, source_configs=_sources(himalayas={}),
                       run_source=lambda source, cfg, repo: [list(found)])

    assert report.links_found == 2
    assert report.new_jobs == 2
    assert s[CorpusJob.COLLECTION].distinct("url") == sorted(link.url for link in found)


def test_a_board_finds_the_tags_it_kept_for_its_files_on_the_next_run(ctx):
    """The tag a board keeps for a file it has read (Czechia's day files, Croatia's county feeds) is the one
    the next run hands it: asked with it, a file read already answers 304, and one published after the time
    it says it was written is still read once (2026-12-07: none was, asked as changed since our run)."""
    s = ctx
    _active_user(s)
    seen: list[dict] = []

    def board(source, cfg, repo):
        known, keep = cfg["validators"]
        seen.append(known())
        keep([("2026-12-04", '"a"', True)])
        return []

    for _ in range(2):
        run_cycle(s, source_configs=_sources(himalayas={}, remoteok={}), run_source=board)

    assert seen[:2] == [{}, {}], "nothing kept before"
    assert seen[2:] == [{"2026-12-04": '"a"'}] * 2, "each board its own, the next run"


def test_a_board_keeps_only_jobs_in_a_country_somebody_picked_and_any_it_cannot_place(ctx):
    """Nobody's search shows a job in a country nobody picked, so it is not stored (owner, 2026-11-04).
    One whose country cannot be told, "Remote", is kept, as the jobs page keeps it. Its country is read as
    it is stored, in the country its board says (`within`): Boston alone is American, and one listed in the
    United Kingdom is in Lincolnshire."""
    s = ctx
    _active_user(s)  # the United Kingdom
    found = [JobLink(url=f"https://boards.greenhouse.io/acme/jobs/{n}", title="Nurse", company=f"Acme {n}",
                     location=where, source="greenhouse", within=board)
             for n, (where, board) in enumerate([("London", None), ("Berlin, Germany", None),
                                                 ("Austin, TX", None), ("Remote", None), ("Boston", "GB")])]

    report = run_cycle(s, source_configs=_sources(himalayas={}), run_source=lambda *a: [list(found)])

    assert sorted(s[CorpusJob.COLLECTION].distinct("location")) == ["Boston", "London", "Remote"]
    assert (report.new_jobs, report.elsewhere) == (3, 2)


def test_jobs_outside_europe_are_read_by_no_board_until_admin_says_every_country(ctx, monkeypatch):
    """The owner, 2026-12-09: "give up on the us and canada jobs for now and focus only on europe ... limit
    the company boards also from the us and canada and leave it as an option to turn on in admin". One switch
    for LinkedIn and every board: a job in a country picked outside Europe is not kept, nor are its countries
    asked of Adzuna, until Admin says every country. What Adzuna is asked is what the run gives every board: a
    list of its own, built beside it, was replaced by the run's, and from 2026-12-13 it asked none."""
    import httpx

    from libs.settings import put
    from services.harvester.sources import http_apis

    s = ctx
    _active_user(s)  # the United Kingdom
    american = _active_user(s)
    TenantRepository(s).save_config(american.id, {"keywords": ["nurse"],
                                                  "locations": ["united_states", "canada"]})
    found = [JobLink(url=f"https://boards.greenhouse.io/acme/jobs/{n}", title="Nurse", company=f"Acme {n}",
                     location=where, source="greenhouse")
             for n, where in enumerate(["London", "Austin, TX", "Toronto, Canada"])]
    monkeypatch.setenv("ADZUNA_APP_ID", "x")
    monkeypatch.setenv("ADZUNA_APP_KEY", "y")
    asked: list[str] = []

    def adzuna(request):
        asked.append(request.url.path.split("/")[4])
        return httpx.Response(200, json={"results": []})

    monkeypatch.setattr(http_apis, "make_shared_client",
                        lambda **_: httpx.Client(transport=httpx.MockTransport(adzuna)))

    def board(source, cfg, ats):
        return cycle._run_source(source, cfg, ats) if source.key == "adzuna" else [list(found)]

    def run():
        asked.clear()
        run_cycle(s, source_configs=_sources(himalayas={}, adzuna={"max_queries": 9}), run_source=board)
        return sorted(s[CorpusJob.COLLECTION].distinct("location")), sorted(asked)

    assert run() == (["London"], ["gb"])
    put(s, "read_everywhere", 1)
    assert run() == (["Austin, TX", "London", "Toronto, Canada"], ["ca", "gb", "us"])


def test_a_job_its_board_says_was_withdrawn_is_closed_here(ctx):
    """NAV's feed reports a withdrawn ad, and its terms ask that it leave at once (2026-11-23): the job stored
    from it is closed, so it is shown to nobody, and a withdrawn ad never stored is not stored then."""
    from dataclasses import replace

    from libs.corpus.repository import CorpusRepository
    from libs.db.models import CorpusJob
    from services.harvester.cycle import CycleReport, _ingest

    corpus, report = CorpusRepository(ctx), CycleReport()
    live, never = _link(), _link()
    assert _ingest(corpus, [live], report) == 1

    assert _ingest(corpus, [replace(live, closed=True), replace(never, closed=True)], report) == 0
    assert ctx[CorpusJob.COLLECTION].find_one({"url": live.url})["closed_at"] is not None
    assert ctx[CorpusJob.COLLECTION].find_one({"url": never.url}) is None
    assert report.closed == 1



def test_every_board_stops_at_the_boards_share_of_the_run(ctx):
    """Every board a crawl lists (10,730 measured) took 23 minutes in one run on the laptop, past the run's
    budget, which kills it with nothing stored (2026-11-23). So a run gives the company boards a deadline,
    their share of its own budget from its start; and a list read back to its last full read, however many
    pages that is, the same one (2026-12-01)."""
    from time import monotonic

    from libs.settings import BOARDS_SHARE_OF_RUN, HARVEST_CYCLE_BUDGET_SECONDS

    _active_user(ctx)
    given: dict[str, dict] = {}

    def remember(source, cfg, _ats):
        given[source.key] = cfg
        return []

    before = monotonic()
    run_cycle(ctx, source_configs=_sources(himalayas={}, greenhouse={}), run_source=remember)
    after = monotonic()

    share = HARVEST_CYCLE_BUDGET_SECONDS * BOARDS_SHARE_OF_RUN
    assert before + share <= given["greenhouse"]["until"] <= after + share
    assert given["himalayas"]["until"] == given["greenhouse"]["until"]

def test_the_same_job_twice_is_ingested_once(ctx):
    """Two sources listing one posting is the normal case, not the exception."""
    s = ctx
    _active_user(s)
    link = _link()

    first = run_cycle(s, source_configs=_sources(himalayas={}), run_source=lambda *a: [[link]])
    second = run_cycle(s, source_configs=_sources(himalayas={}), run_source=lambda *a: [[link]])

    assert first.new_jobs == 1
    assert second.new_jobs == 0
    assert second.duplicates.get("url") == 1


def test_a_snippet_saves_the_description_fetch(ctx):
    """Sources that supply usable text save a whole fetch per job."""
    s = ctx
    _active_user(s)
    run_cycle(s, source_configs=_sources(himalayas={}),
              run_source=lambda *a: [[_link(snippet="A real description. " * 30)]])

    from libs.corpus.texts import texts

    job = s[CorpusJob.COLLECTION].find_one({})
    assert job is not None
    assert texts(s, [job["_id"]])[job["_id"]] == "A real description. " * 30, "the snippet is its text"


def test_a_job_stored_without_its_text_is_given_it_when_its_board_lists_it_with_it(ctx):
    """Workable's jobs were stored with their titles alone until its list was asked for their texts
    (2026-12-13). A run that lists one of them with its text gives it to the copy stored without, which is
    then shown; asked for only by its page, it never would be."""
    from dataclasses import replace

    from libs.corpus.repository import CorpusRepository
    from libs.corpus.texts import texts
    from services.harvester.cycle import CycleReport, _ingest

    corpus, bare = CorpusRepository(ctx), _link(snippet="")
    assert _ingest(corpus, [bare], CycleReport()) == 1

    assert _ingest(corpus, [replace(bare, snippet="A real description. " * 30)], CycleReport()) == 0

    job = ctx[CorpusJob.COLLECTION].find_one({"url": bare.url})
    assert job["described_at"] is not None
    assert texts(ctx, [job["_id"]])[job["_id"]] == "A real description. " * 30


# ── who is in the fold ────────────────────────────────────────────────────────────────────────

def test_a_job_another_board_gave_is_not_read_again_from_germanys_job_search(ctx, monkeypatch):
    """More than half of the newest hundred jobs on Germany's job search were held under their employer's own
    address (2026-12-27). Known by its address there alone, each was read whole again every run, some 1,400 a
    run, and no run reached the end of the list for six days. Only the one nobody gave is read."""
    import httpx

    from services.harvester.sources import http_apis

    s = ctx
    user = _active_user(s)
    TenantRepository(s).save_config(user.id, {"keywords": ["python"], "locations": ["germany"]})
    employers = _link()
    now = datetime.now(http_apis._BERLIN)
    listing = [{"referenznummer": ref, "stellenangebotsTitel": title, "firma": "Bau GmbH",
                "externeURL": apply,
                "aenderungsdatum": f"{now:%Y-%m-%dT%H:%M:%S}.000",
                "datumErsteVeroeffentlichung": f"{now:%Y-%m-%d}",
                "stellenlokationen": [{"adresse": {"ort": "Berlin", "land": "DEUTSCHLAND"}}]}
               for ref, title, apply in (("held-S", "Zimmerer", employers.url), ("new-S", "Maurer", None))]
    read: list[str] = []

    def api(request):
        if "/jobdetails/" in request.url.path:
            read.append(request.url.path)
            return httpx.Response(200, json={"stellenangebotsBeschreibung": "Sie bauen Mauern. " * 20})
        return httpx.Response(200, json={"ergebnisliste": listing})

    monkeypatch.setattr(http_apis, "make_shared_client",
                        lambda **_: httpx.Client(transport=httpx.MockTransport(api)))
    cycle.CorpusRepository(s).add(**employers.as_corpus_row())

    report = run_cycle(s, source_configs=_sources(arbeitsagentur={"max_age_hours": 48}))

    assert (len(read), report.new_jobs) == (1, 1)
    assert s[CorpusJob.COLLECTION].distinct("title", {"source": "arbeitsagentur"}) == ["Maurer"]


def test_only_active_accounts_countries_keep_jobs(ctx):
    """An account an operator has stopped, or a signup not yet verified, widens nothing: a job in only their
    country is not stored (TENANT_SAFETY §5: a signup flood must cost nothing)."""
    s = ctx
    _active_user(s)  # the United Kingdom
    for status in ("suspended", "pending_verification"):
        stopped = _active_user(s, status=status, active=False)
        TenantRepository(s).save_config(stopped.id, {"keywords": ["x"], "locations": ["germany"]})
    found = [JobLink(url=f"https://boards.greenhouse.io/acme/jobs/{n}", title="Nurse", company=f"Acme {n}",
                     location=where, source="greenhouse")
             for n, where in enumerate(["London", "Berlin, Germany"])]

    report = run_cycle(s, source_configs=_sources(himalayas={}), run_source=lambda *a: [list(found)])

    assert s[CorpusJob.COLLECTION].distinct("location") == ["London"]
    assert report.elsewhere == 1


# ── failure containment ───────────────────────────────────────────────────────────────────────

def test_one_dead_source_cannot_sink_the_cycle(ctx):
    """Sources break upstream constantly."""
    s = ctx
    _active_user(s)
    good = _link()

    def flaky(source, cfg, repo):
        if source.key == "himalayas":
            raise RuntimeError("upstream changed its JSON again")
        return [[good]]

    report = run_cycle(s, source_configs=_sources(himalayas={}, nofluffjobs={}),
                       run_source=flaky)

    assert "himalayas" in report.source_failures
    assert report.new_jobs == 1, "the healthy source still delivered"


# ── every board at once, stored as it reads, back to its last full read (2026-12-01) ───────────

def test_every_board_is_read_at_the_same_time_however_many_there_are(ctx):
    """Eight boards were read at a time, the company boards first in line, so the job boards waited for a slot
    while the company boards took minutes. Here twelve each wait for all the others to be under way."""
    import threading

    from services.harvester.sources import REGISTRY

    _active_user(ctx)
    names = sorted(REGISTRY)[:12]
    together = threading.Barrier(len(names), timeout=5)

    def board(source, cfg, repo):
        together.wait()
        return []

    report = run_cycle(ctx, source_configs=_sources(**{key: {} for key in names}), run_source=board)

    assert len(names) == 12 and not report.source_failures


def test_a_boards_jobs_are_stored_as_it_reads_them(ctx):
    """Nothing was stored until the slowest board was done, minutes into a run. A board hands its jobs over a
    page at a time, and each page is stored before the next is read."""
    _active_user(ctx)
    first, second = _link(), _link()
    stored_first: list[bool] = []

    def board(source, cfg, repo):
        yield [first]
        stored_first.append(ctx[CorpusJob.COLLECTION].find_one({"url": first.url}) is not None)
        yield [second]

    report = run_cycle(ctx, source_configs=_sources(himalayas={}), run_source=board)

    assert stored_first == [True], "the first page was in the corpus before the second was read"
    assert report.new_jobs == 2 and report.new_by_source == {"himalayas": 2}


def test_a_board_stores_its_jobs_while_another_writes_a_jobs_text(ctx, monkeypatch):
    """Every job's text was written with its insert, one board at a time, and it was 85% of storing it: every
    board waited for every other's, Arbeitsagentur's pages took 7.5 s where its site answers in 1.3, and its
    read never got to the end of a run's share (2026-12-16). Only finding a duplicate and inserting is one
    board at a time now. Here one board's text is written only once the other board has stored its job."""
    import threading

    from libs.corpus.repository import CorpusRepository

    _active_user(ctx)
    slow, quick = _link(snippet="Slow board. " * 30), _link()
    inserted = {slow.url: threading.Event(), quick.url: threading.Event()}
    add, write = CorpusRepository.add, CorpusRepository.set_description

    def add_and_say(self, **row):
        job_id = add(self, **row)
        inserted[row["url"]].set()
        return job_id

    def write_after_the_other(self, job_id, text):
        if text.startswith("Slow board."):
            assert inserted[quick.url].wait(5), "the other board could not store while this one wrote a text"
        return write(self, job_id, text)

    def board(source, cfg, repo):
        if source.key == "himalayas":
            yield [slow]
        else:
            assert inserted[slow.url].wait(5)
            yield [quick]

    monkeypatch.setattr(CorpusRepository, "add", add_and_say)
    monkeypatch.setattr(CorpusRepository, "set_description", write_after_the_other)
    report = run_cycle(ctx, source_configs=_sources(himalayas={}, remoteok={}), run_source=board)

    assert not report.source_failures
    assert (report.new_jobs, report.described) == (2, 2)


def test_a_board_is_read_back_to_its_last_full_read_and_a_failed_read_is_read_back_past(ctx, monkeypatch):
    """A board was read a number of pages a run, or its newest few, whatever had gone up since the run before:
    Profession's 15 newest were four minutes of a weekday morning (2026-12-01). Each list is now read back to
    its last read to the end, one run before it, as LinkedIn's places are; a read that failed leaves it there,
    and a long gap widens the window kept to it. The company boards, read whole each time they change, are
    not marked."""
    from datetime import UTC, datetime, timedelta

    from libs.db.models import SweptPlace
    from libs.settings import PLATFORM_TICK_MIN

    _active_user(ctx)
    given: dict[str, list[dict]] = {}
    failing = {"himalayas": False}

    def board(source, cfg, repo):
        given.setdefault(source.key, []).append(cfg)
        if failing.get(source.key):
            raise RuntimeError("a page failed")
        return []

    def run() -> None:
        run_cycle(ctx, source_configs=_sources(himalayas={"max_age_hours": 12}, greenhouse={}),
                  run_source=board)

    def mark() -> datetime:
        return ctx[SweptPlace.COLLECTION].find_one({"_id": "himalayas"})["swept_at"].replace(tzinfo=UTC)

    before = datetime.now(UTC)
    run()
    first = given["himalayas"][-1]
    assert abs(first["since"] - (before - timedelta(hours=12))) < timedelta(minutes=1), "never read: a window"
    read_to_end = mark()

    run()
    tick = timedelta(minutes=PLATFORM_TICK_MIN)
    assert abs(given["himalayas"][-1]["since"] - (read_to_end - tick)) < timedelta(seconds=1)

    failing["himalayas"], second = True, mark()
    run()
    failing["himalayas"] = False
    run()
    since = given["himalayas"][-1]["since"]
    assert mark() > second and abs(since - (second - tick)) < timedelta(seconds=1), \
        "the failed read did not move the mark, so the run after it read back past it"

    ctx[SweptPlace.COLLECTION].update_one({"_id": "himalayas"},
                                          {"$set": {"swept_at": datetime.now(UTC) - timedelta(days=2)}})
    run()
    assert given["himalayas"][-1]["max_age_hours"] >= 48, "two days unread: two days kept"
    assert all("since" not in cfg for cfg in given["greenhouse"])
    assert ctx[SweptPlace.COLLECTION].count_documents({"_id": "greenhouse"}) == 0


def test_why_a_boards_read_stopped_is_kept_for_admin_until_it_is_read_to_its_end_again(ctx, monkeypatch):
    """A board that found nothing gave no reason anywhere but the server's log: Reed stored nothing for eleven
    days from 2026-12-01, and nobody could say whether its key was not set or its read was failing. The
    reason is kept beside the board's mark, without what its address was asked with (Adzuna's key goes
    there), and Admin's sources carry it until the board is read to its end again. A board with no key says
    that; a company board that reads well still has no row. A board not read for its country, nobody having
    picked it, says so in place of the last thing said of it: Helplavoro and HZZ showed connections failed
    days before (2026-12-13)."""
    from libs.db.models import SweptPlace
    from libs.ops.pipeline import sources

    _active_user(ctx)  # the United Kingdom
    monkeypatch.delenv("FINDWORK_API_KEY", raising=False)
    ctx[SweptPlace.COLLECTION].insert_one({"_id": "helplavoro", "stopped": "ConnectError: Connection reset"})
    failing = {"himalayas": True}

    def board(source, cfg, repo):
        if failing.get(source.key):
            raise RuntimeError("503 for url 'https://himalayas.app/jobs/api?app_key=hunter2hunter2'\nmore")
        return []

    def said() -> dict:
        run_cycle(ctx, source_configs=_sources(himalayas={}, greenhouse={}), run_source=board)
        return {row["source"]: row["stopped"] for row in sources(ctx)}

    first = said()
    assert first["himalayas"] == "RuntimeError: 503 for url 'https://himalayas.app/jobs/api'"
    assert first["findwork"] == "not read: its key, FINDWORK_API_KEY, is not set"
    assert first["helplavoro"] == "not read: nobody has picked Italy"
    assert first["greenhouse"] is None
    assert ctx[SweptPlace.COLLECTION].count_documents({"_id": "greenhouse"}) == 0, "and no row made for it"

    failing["himalayas"] = False
    assert said()["himalayas"] is None, "read to its end again: nothing to say"


def test_the_completeness_check_counts_each_boards_jobs_of_the_window_against_what_is_held(ctx):
    """How many of the jobs each board listed from a moment on are held, the measure of every source being
    read whole (owner, 2026-12-01). Inside the window by the board's own date, in a country somebody picked;
    held under its address or as another board's; one listed in the last half hour is not counted yet."""
    from datetime import UTC, datetime, timedelta

    from libs.corpus.repository import CorpusRepository
    from services.harvester.coverage import coverage

    _active_user(ctx)  # the United Kingdom

    def job(n: int, minutes: float, where: str = "London", company: str = "Acme") -> JobLink:
        return JobLink(url=f"https://himalayas.app/jobs/{n}", title="Nurse", company=company, location=where,
                       source="himalayas",
                       date_posted=(datetime.now(UTC) - timedelta(minutes=minutes)).isoformat())

    held, elsewhere_board = job(1, 60), job(5, 60, company="Mercy")
    CorpusRepository(ctx).add(**held.as_corpus_row())
    CorpusRepository(ctx).add(**{**elsewhere_board.as_corpus_row(), "url": "https://boards.greenhouse.io/m/jobs/5"})
    listed = [held, elsewhere_board, job(2, 90, company="Bupa"), job(3, 10),
              job(4, 60, where="Berlin, Germany"), job(6, 300)]

    (result,) = coverage(ctx, _sources(himalayas={}), hours=2, read=lambda *_: listed)

    assert (result.listed, result.held, result.missing) == (3, 2, ["https://himalayas.app/jobs/2"])


def test_the_completeness_check_reads_a_sitemaps_address_as_a_run_does_before_calling_it_missing(
        ctx, monkeypatch):
    """A sitemap lists addresses, not jobs, and an employer who lists an ad again gives it a new one: by
    address the check said production held 94.3% of a day of Profession's ads, where 57 of the 69 not held
    were jobs held under their old number (2026-12-12). An address not held is read as a run reads it: gone
    is no job to miss, the same company, title and town as a job held is held."""
    import json
    from datetime import UTC, datetime, timedelta

    import httpx

    from libs.corpus.repository import CorpusRepository
    from services.harvester import coverage as check

    user = _active_user(ctx)
    TenantRepository(ctx).save_config(user.id, {"keywords": ["x"], "locations": ["hungary"]})
    site = "https://www.profession.hu/allas"
    CorpusRepository(ctx).add(**JobLink(url=f"{site}/apolo-korhaz-gyor-100", title="Ápoló", company="Kórház",
                                        location="Győr, Hungary", source="profession").as_corpus_row())
    pages = {"apolo-korhaz-gyor-200": ("Ápoló", "Kórház"), "hegeszto-vasmu-gyor-300": ("Hegesztő", "Vasmű")}

    def answer(request):
        name = request.url.path.rsplit("/", 1)[1]
        if name not in pages:
            return httpx.Response(302, headers={"location": "/allasok"})
        title, company = pages[name]
        posting = {"@type": "JobPosting", "title": title, "hiringOrganization": {"name": company},
                   "jobLocation": {"address": {"addressLocality": "Győr"}}, "description": "Munka. " * 40}
        return httpx.Response(200, text=f'<script type="application/ld+json">{json.dumps(posting)}</script>')

    monkeypatch.setattr(check, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(answer)))
    hour_ago = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    listed = [JobLink(url=f"{site}/{name}", location="Hungary", source="profession", date_posted=hour_ago)
              for name in ("apolo-korhaz-gyor-200", "hegeszto-vasmu-gyor-300", "gone-400")]

    (result,) = check.coverage(ctx, _sources(profession={}), hours=2, read=lambda *_: listed)

    assert (result.listed, result.held, result.missing) == (2, 1, [f"{site}/hegeszto-vasmu-gyor-300"])


# ── the budget ────────────────────────────────────────────────────────────────────────────────

def _cycle_lasting(monkeypatch, seconds: float) -> None:
    """Make the cycle's own clock report `seconds` between its first and last read."""
    reads = iter([0.0])
    monkeypatch.setattr(cycle, "monotonic", lambda: next(reads, seconds))


def test_a_cycle_close_to_its_budget_says_so_while_there_is_still_margin(ctx, monkeypatch, caplog):
    """A cycle that overruns is killed with the stages behind it skipped, and nothing says why.

    The margin has to be reported while it still exists. 8.4 minutes of an 11-minute budget is the
    peak that was actually measured on 2026-08-10, and the only evidence it happened was a corpus
    that grew.
    """
    s = ctx
    _active_user(s)
    _cycle_lasting(monkeypatch, 8.4 * 60)

    with caplog.at_level("WARNING", logger="services.harvester.cycle"):
        run_cycle(s, source_configs=_sources(himalayas={}),
                  run_source=lambda source, cfg, repo: [[_link()]])

    warned = [r.getMessage() for r in caplog.records
              if r.levelname == "WARNING" and "budget" in r.getMessage()]
    assert warned, "a cycle at 76% of its budget passed without a word"
    assert "8.4" in warned[0], f"the warning has to carry how long it took: {warned[0]}"


def test_an_ordinary_cycle_is_not_warned_about(ctx, monkeypatch, caplog):
    """A warning that fires on the routine case is one an operator learns to skip past."""
    s = ctx
    _active_user(s)
    _cycle_lasting(monkeypatch, 30.7)

    with caplog.at_level("WARNING", logger="services.harvester.cycle"):
        run_cycle(s, source_configs=_sources(himalayas={}),
                  run_source=lambda source, cfg, repo: [[_link()]])

    assert not [r for r in caplog.records
                if r.levelname == "WARNING" and "budget" in r.getMessage()]


# ── overlap ───────────────────────────────────────────────────────────────────────────────────

def test_two_cycles_cannot_run_at_once(ctx):
    """A timer firing while the previous run is still going must SKIP, not queue."""
    s = ctx
    _active_user(s)

    with harvest_lock(s) as held:
        assert held, "the fixture failed to take the lease"
        report = run_cycle(s, source_configs={}, run_source=lambda *a: [])

    assert report.skipped_locked is True
    assert report.links_found == 0


def test_the_lock_is_released_after_a_cycle(ctx):
    """Otherwise the first run wedges every subsequent one and harvesting stops silently."""
    s = ctx
    run_cycle(s, source_configs={}, run_source=lambda *a: [])

    with harvest_lock(s) as held:
        assert held, "the lease was not released"


def test_a_lease_let_go_is_free_in_the_same_millisecond(ctx, monkeypatch):
    """Dates are kept to the millisecond. A run that started in the millisecond the last one let go
    found the lease still held, so this file failed one run in three."""
    import libs.db

    instant = libs.db.now()
    monkeypatch.setattr(libs.db, "now", lambda: instant)
    with harvest_lock(ctx) as held:
        assert held
    with harvest_lock(ctx) as held:
        assert held, "let go, and still refused"


def test_a_cycle_that_died_holding_the_lock_does_not_stop_the_next_one(ctx):
    """A killed cycle cannot let go, so its lease runs out instead — after one cycle's budget."""
    from libs.db import now
    from libs.settings import HARVEST_CYCLE_BUDGET_SECONDS

    s = ctx
    with harvest_lock(s) as held:
        assert held
        lease = s.locks.find_one({"_id": "harvest"})
        assert lease["until"] - now() > timedelta(seconds=HARVEST_CYCLE_BUDGET_SECONDS - 5), \
            "held for as long as a cycle may run, so a slow live cycle is never overtaken"
    # What a killed holder leaves behind: a lease that was never ended, now past its time.
    s.locks.update_one({"_id": "harvest"}, {"$set": {"until": now() - timedelta(seconds=1),
                                                    "holder": "a cycle that was killed"}})

    report = run_cycle(s, source_configs={}, run_source=lambda *a: [])

    assert report.skipped_locked is False


# ── de-personalised source config ─────────────────────────────────────────────────────────────

def test_the_filter_reads_the_sections_a_real_config_actually_stores():
    """Every test here wrote a flat config and every real one stores sections."""
    from services.harvester.source_config import union_locations

    sectioned = {
        uuid.uuid4(): {"sections": [{"keywords": ["Rust", "golang"],
                                     "locations": ["Budapest"], "platform": "all"}]},
    }
    assert union_locations(sectioned) == ["hungary"], "a city stored before is read as its country"

    both = {uuid.uuid4(): {"locations": ["germany"], "sections": [{"locations": ["france"]}]}}
    assert union_locations(both) == ["france", "germany"], "neither shape may shadow the other"


def test_a_job_a_board_returned_survives_every_enabled_source_s_own_filtering():
    """The hole the ATS incident went through, closed for every source at once."""
    from services.harvester.source_config import build_source_configs
    from services.harvester.sources.ats import gather_ats

    class Boards:
        def live_tokens(self, _ats):
            return ["acme"]

        def etags(self, _ats):
            return {}

        def names(self, _ats):
            return {}

        def record_polls(self, *_args, **_kwargs):
            pass

        def record_asked(self, *_args, **_kwargs):
            pass

    # A job the platform exists to catch and no keyword list would name.
    ordinary = JobLink(
        url="https://boards.greenhouse.io/acme/jobs/1",
        title="Vehicle Dynamics Specialist",
        company="Acme", location="Berlin, Germany", source="greenhouse",
        date_posted=(datetime.now(UTC) - timedelta(hours=2)).date().isoformat())

    built = build_source_configs(
        {uuid.uuid4(): {"sections": [
            {"keywords": ["software engineer"], "locations": ["europe"]}]}},
        env={})

    # Only the sources that route through `JobFilter` — the ATS family.
    routed = [name for name in built if name in
              {"greenhouse", "ashby", "lever", "smartrecruiters", "recruitee",
               "breezy", "workday", "personio", "workable"}]
    assert routed, "the ATS family should be enabled; this test is empty without it"

    rejected = [name for name in routed if not gather_ats(
        built[name], logging.getLogger("test"), ats=name, repo=Boards(),
        fetch_company=lambda _token, _etag, within=None: ([ordinary], None))]
    assert not rejected, (
        f"{rejected} would drop a real posting before it ever reached the corpus — the shape of "
        "the incident that zeroed eleven sources")


def test_no_board_is_handed_anybodys_words_to_ask_for_or_to_keep_jobs_by():
    """Every board is read whole and the words matched on what is stored (owner, 2026-11-04). Hiring Cafe
    could only be asked for words, and was removed with the query set on 2026-11-06. Handed everybody's
    words to keep jobs by, boards threw away what they were sent: six hours of zero ingestion from eleven
    sources."""
    from services.harvester.source_config import build_source_configs

    built = build_source_configs(
        {uuid.uuid4(): {"sections": [
            {"keywords": ["software engineer"], "locations": ["europe"]}]}},
        env={"ADZUNA_APP_ID": "x", "FINDWORK_API_KEY": "x"})

    handed = {name for name, cfg in built.items() if "keywords" in cfg or "location_keywords" in cfg}
    assert handed == set(), f"{handed} would keep only the jobs somebody's words name"
    assert [name for name, cfg in built.items() if "queries" in cfg] == [], "nobody's words are asked for"


def test_a_source_whose_window_an_operator_narrowed_actually_narrows():
    """A setting that reaches nothing is worse than no setting, because it looks answered."""
    from services.harvester.source_config import build_source_configs

    default = build_source_configs({}, env={})
    narrowed = build_source_configs({}, env={}, freshness={"greenhouse": 3})

    assert narrowed["greenhouse"]["max_age_hours"] == 3
    # `posted_within_hours` is what `ats.JobFilter` prefers.
    assert narrowed["greenhouse"]["posted_within_hours"] == 3
    # One source only. Narrowing Greenhouse must not quietly narrow everything else.
    assert narrowed["ashby"]["max_age_hours"] == default["ashby"]["max_age_hours"]


def test_key_gated_sources_stay_off_without_their_credential():
    """A source that 401s every cycle is a failure count that means nothing and drowns real ones."""
    from services.harvester.source_config import build_source_configs

    assert "adzuna" not in build_source_configs({}, env={})
    assert "adzuna" in build_source_configs(
        {}, env={"ADZUNA_APP_ID": "x", "ADZUNA_APP_KEY": "y"})


def test_the_recency_window_is_the_widest_any_user_asked_for(ctx):
    """Same rule as the query-set fold: fetch once at the coarsest demand, filter down locally."""
    from services.harvester.source_config import (
        DEFAULT_HARVEST_WINDOW_HOURS,
        build_source_configs,
    )

    s = ctx
    # No operator freshness passed, so the fallback ladder ends at the module default.
    assert build_source_configs({}, env={})["lever"]["max_age_hours"] == DEFAULT_HARVEST_WINDOW_HOURS

    a = _active_user(s)
    b = _active_user(s)
    t = TenantRepository(s)
    t.save_config(a.id, {"keywords": ["x"], "posted_within_hours": 24})
    t.save_config(b.id, {"keywords": ["y"], "posted_within_hours": 168})

    built = build_source_configs(t.active_configs(), env={})
    assert built["himalayas"]["max_age_hours"] == 168


# ── the age window actually reaching the sources ──────────────────────────────────────────────

def test_every_board_is_given_the_age_window_the_accounts_asked_for():
    """The bug that put month-old, already-closed postings into live feeds."""
    from services.harvester.source_config import build_source_configs

    configs = build_source_configs({
        "user-1": {"sections": [{"keywords": ["python"], "posted_within_hours": 4}]}})

    assert configs, "no sources enabled — the assertion below would pass vacuously"
    for source, cfg in configs.items():
        # The number the user asked for, not merely a number.
        assert cfg["max_age_hours"] == 4, f"{source} ignored the window the user asked for"


def test_the_window_is_the_widest_any_active_account_asked_for():
    """The corpus is shared, so one fetch serves everyone and it has to be the most generous ask."""
    from services.harvester.source_config import build_source_configs

    configs = build_source_configs({
        "tight": {"sections": [{"keywords": ["python"], "posted_within_hours": 2}]},
        "wide": {"sections": [{"keywords": ["python"], "posted_within_hours": 72}]}})

    assert all(cfg["max_age_hours"] == 72 for cfg in configs.values()), "the tighter ask won"


def test_an_account_may_ask_for_a_window_as_tight_as_the_reference_watcher():
    """The reference's frequent loop runs at two hours."""
    from libs.contracts.config import SearchSection

    section = SearchSection(keywords=["python"], locations=["germany"], posted_within_hours=2)
    assert section.posted_within_hours == 2


def test_the_operators_result_ceilings_reach_the_adapters():
    """Every adapter spells "how many" differently, and a value under the wrong key is silent."""
    from services.harvester.source_config import RESULT_KEYS, build_source_configs

    built = build_source_configs({}, env={}, results={"jobicy": 25, "justjoinit": 40})

    assert built["jobicy"]["count"] == 25
    assert built["justjoinit"]["per_page"] == 40

    # A source with no result key must not silently acquire one.
    assert "himalayas" not in RESULT_KEYS
    assert "workingnomads" not in RESULT_KEYS


def test_a_removed_source_cannot_be_quietly_switched_back_on():
    """`DEFERRED_SOURCES` records what was removed and why."""
    from libs.settings import HARVEST_SOURCES
    from services.harvester.source_config import DEFERRED_SOURCES, build_source_configs

    deferred = set(DEFERRED_SOURCES)
    assert deferred & set(build_source_configs({}, env={})) == set()
    assert deferred & set(HARVEST_SOURCES) == set(), "the admin panel would offer it a control"


def test_the_boards_a_run_reads_are_the_boards_admin_lists():
    """One list (`HARVEST_SOURCES`), which Admin's per-source controls read: the run reads every board on it
    but LinkedIn, a pass of its own. A second, hand-kept list in the harvester agreed with it only by care
    until 2026-11-06, and a board on one list and not the other got controls that changed nothing."""
    from libs.settings import HARVEST_SOURCES
    from services.harvester.source_config import KEY_GATED, build_source_configs

    # Every board's key set, from the one map of them: two named here left Reed out when it came (2026-11-23).
    built = build_source_configs({}, env=dict.fromkeys(KEY_GATED, "x"))

    assert list(built) == [name for name in HARVEST_SOURCES if name != "linkedin"]


def test_a_board_taken_off_the_list_stops_even_holding_its_key(monkeypatch):
    """Taken off the one list, a board is not read: a board needing a key was read whenever its key was
    set, which kept Jooble running after its block until the key map was edited too (2026-08)."""
    from libs import settings
    from services.harvester.source_config import build_source_configs

    listed = tuple(name for name in settings.HARVEST_SOURCES if name not in ("himalayas", "adzuna"))
    monkeypatch.setattr(settings, "HARVEST_SOURCES", listed)

    built = build_source_configs({}, env={"ADZUNA_APP_ID": "x", "FINDWORK_API_KEY": "x"})

    assert {"himalayas", "adzuna"} & set(built) == set()
    assert "findwork" in built, "and the rest are read as before"


# ── a company's Workday board read to its window's edge (2026-12-01) ──────────────────────────

def test_a_workday_board_is_read_to_its_windows_edge_however_many_pages_that_is():
    """Five pages a board were a run's most: Circle K listed 630 jobs in four days and Hitachi 212, and a run
    read 100 of each (2026-12-01). A board is read to the first page reaching past its window, and a page the
    same as the one before ends it rather than going round for ever."""
    from services.harvester.sources import ats

    seen: list[int] = []

    def page(offset: int) -> dict:
        posted = "Posted Today" if offset < 140 else "Posted 30+ Days Ago"
        return {"jobPostings": [{"externalPath": f"/job/{offset + n}", "title": f"Cashier {offset + n}",
                                 "postedOn": posted, "locationsText": "Dallas"} for n in range(20)]}

    class _Response:
        def __init__(self, body: dict):
            self.status_code, self._body = 200, body

        def json(self) -> dict:
            return self._body

    class _Client:
        def __init__(self, same_from: int | None = None):
            self.same_from = same_from

        def post(self, _url, json=None, **_kw):
            seen.append(json["offset"])
            offset = min(json["offset"], self.same_from) if self.same_from is not None else json["offset"]
            return _Response(page(offset))

    original = ats._http
    try:
        ats._http = _Client
        jobs, _ = ats.fetch_workday("circlek:wd3:circlekstorejobs", within=96)
        assert len(jobs) == 140 and seen == list(range(0, 160, 20)), "seven pages of today's, and the eighth"
        seen.clear()
        ats._http = lambda: _Client(same_from=40)
        jobs, _ = ats.fetch_workday("circlek:wd3:circlekstorejobs", within=96)
        assert seen == [0, 20, 40, 60] and len(jobs) == 60, "the third page again: the end"
    finally:
        ats._http = original


# ── LinkedIn beside the boards, and no proxy (ROADMAP Phase 8) ──────────────────────────────

def test_linkedin_is_read_beside_the_boards_and_the_words_found_after_both(ctx, monkeypatch):
    """LinkedIn goes out through the site proxy and the boards go direct: read one after the other, a
    long LinkedIn pass pushed the boards and the words past the tick (`TimeoutStartSec`)."""
    import threading

    from services.harvester import __main__ as entry

    monkeypatch.setattr(entry, "database", lambda: ctx)
    monkeypatch.setattr(entry, "ensure_schema", lambda *a: None)
    monkeypatch.setattr(entry, "_configure_logging", lambda verbose: None)
    order: list[str] = []
    linkedin_started, boards_done = threading.Event(), threading.Event()

    def linkedin_pass():
        linkedin_started.set()
        boards_done.wait(5)
        order.append("linkedin")

    def boards(db, **kwargs):
        assert linkedin_started.wait(5), "the boards waited for LinkedIn to finish"
        order.append("boards")
        boards_done.set()
        return cycle.CycleReport()

    monkeypatch.setattr(entry, "_run_linkedin_pass", linkedin_pass)
    monkeypatch.setattr(entry, "run_cycle", boards)
    monkeypatch.setattr(entry, "_find_words", lambda: order.append("words"))

    assert entry.main([]) == 0
    assert order == ["boards", "linkedin", "words"]


def test_the_company_boards_of_different_sites_are_read_at_the_same_time(ctx):
    """The nine ATS families were read one after another, before any other board began, though each asks a
    site of its own (owner, 2026-11-21: "resolve the company boards reads so it's better"). Two of them
    here each wait for the other to be under way: read one after the other, the first waits alone until it
    gives up, and is counted as a board that failed."""
    import threading

    _active_user(ctx, keywords=["welder"])
    together = threading.Barrier(2, timeout=3)

    def board(source, cfg, repo):
        together.wait()
        return []

    report = run_cycle(ctx, source_configs=_sources(greenhouse={}, lever={}), run_source=board)

    assert set(report.links_by_source) | set(report.source_failures) == {"greenhouse", "lever"}, "both asked"
    assert not report.source_failures


def test_with_no_site_proxy_every_board_but_linkedin_is_harvested(ctx, monkeypatch):
    """The site proxy is what LinkedIn needs and nothing else does: unset, LinkedIn is skipped and no
    other board loses anything."""
    from services.harvester import linkedin
    from services.harvester.sources import REGISTRY

    monkeypatch.delenv("HARVEST_PROXY", raising=False)
    s = ctx
    _active_user(s, keywords=["welder"])
    shared = set(REGISTRY)
    asked: set[str] = set()

    def board(source, cfg, repo):
        asked.add(source.key)
        return [[_link(title="Welder")]] if source.key == "himalayas" else []

    report = run_cycle(s, source_configs=_sources(**{key: {} for key in shared}),
                       run_source=board)

    assert asked == shared, "every shared board was asked"
    assert report.new_jobs == 1

    def no_request(*args, **kwargs):
        raise AssertionError("LinkedIn was fetched with no proxy to fetch it through")

    passed = linkedin.run_pass(s, sweep=no_request)
    assert (passed.swept_places, passed.swept) == (0, 0)


# ── Workday's texts, read with its lists (2026-12-16) ────────────────────────────────────────────

def _acme() -> dict:
    """The run's sources: Workday alone, with one company to read, Acme's."""
    return _sources(workday={"companies": ["acme:wd3:careers"], "use_harvested": False})


def _workday(lists, **details):
    """A Workday server for the run's company boards (`ats._CLIENT`): `lists` answers a list, which is asked
    for by a POST, and a job's details, asked for by a GET, are a text, with `details` beside it."""
    import httpx

    def answer(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return lists(request)
        return httpx.Response(200, json={"jobPostingInfo": {
            "jobDescription": "<p>Pick the orders, pack them and see them out.</p>" * 10, **details}})

    return httpx.Client(transport=httpx.MockTransport(answer))


def test_no_workday_text_is_asked_for_once_the_runs_share_is_spent(monkeypatch):
    """A company's jobs' texts are read in the run's share for the company boards, and not after it: read with
    no bound of their own, two hundred at their 25 s each were 83 minutes, past the 14 the run is killed at,
    with every stage after them never run (2026-11-20). The company is the next run's first."""
    import httpx

    from services.harvester.sources import ats
    from services.harvester.sources.base import Unfinished

    asked = []

    def workday(request: httpx.Request) -> httpx.Response:
        asked.append(request.method)
        return httpx.Response(200, json={"total": 1, "facets": [], "jobPostings": [
            {"title": "Picker", "externalPath": "/job/Oslo/Picker_R1", "postedOn": "Posted Today"}]})

    monkeypatch.setattr(ats, "_CLIENT", httpx.Client(transport=httpx.MockTransport(workday)))

    with pytest.raises(Unfinished, match="time"):
        ats.fetch_workday("acme:wd3:careers", until=0.0, untexted=set)

    assert asked == ["POST"], "the list, and no job's text"


def test_the_describer_reads_every_boards_texts_but_workdays(db, monkeypatch):
    """Workday answers a job's details only in the session its list opened, and so its jobs' texts are read
    with its lists; every other board's are read all the time by the describer, beside the run (owner,
    2026-12-13: "we should start it as soon as possible, without limits"), which asking Workday would only
    have refused."""
    from libs.corpus.repository import CorpusRepository
    from services.harvester import describer
    from tests.test_describe import JD, FakeClient

    corpus = CorpusRepository(db)
    corpus.add(url="https://acme.wd3.myworkdayjobs.com/careers/job/Oslo/Picker_R1", source="workday",
               title="Picker", company="Acme")
    corpus.add(url="https://boards.greenhouse.io/bolt/jobs/1", source="greenhouse", title="Engineer",
               company="Bolt")

    class Pages(FakeClient):
        def __enter__(self):
            return self

        def __exit__(self, *_failure):
            return False

    boards = Pages(JD)
    monkeypatch.setattr(describer, "make_shared_client", lambda **_session: boards)

    assert describer.read_boards(db, set()).described == 1
    assert [url.split("/")[2] for url in boards.requested] == ["boards.greenhouse.io"]


def test_a_workday_jobs_text_is_asked_for_in_the_session_its_companys_list_opened(ctx, monkeypatch):
    """Workday answers a job's details to the session its list opened, and a Cloudflare challenge (429) to a
    client with none. The run read the lists with one client and asked for the texts with another: of the 635
    Workday jobs it found in a day, none had its text read (server_db, 2026-12-09). Asked here, 23 of 24
    details with no session were refused, and none of 538 after the company's list on the same client."""
    import httpx

    from services.harvester.sources import ats

    _active_user(ctx)  # the United Kingdom

    def workday(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            listed = {"title": "Store Manager", "externalPath": "/job/London/Store-Manager_R1",
                      "postedOn": "Posted Today", "locationsText": "London"}
            return httpx.Response(200, headers={"set-cookie": "session=opened; Path=/"},
                                  json={"jobPostings": [listed]})
        if "session=opened" not in request.headers.get("cookie", ""):
            return httpx.Response(429, text="<html>Just a moment...</html>")
        return httpx.Response(200, json={"jobPostingInfo": {
            "jobDescription": "<p>Run the store, its stock and its people.</p>" * 10}})

    monkeypatch.setattr(ats, "_CLIENT", httpx.Client(transport=httpx.MockTransport(workday)))

    report = run_cycle(ctx, source_configs=_acme())

    assert (report.new_jobs, report.described) == (1, 1)
    assert ctx[CorpusJob.COLLECTION].find_one({"source": "workday"})["described_at"] is not None


def test_a_workday_job_is_stored_with_its_text_or_not_at_all(ctx, monkeypatch):
    """A job whose text Workday would not give was stored without it, and asked for in a later run, in a
    session opened again for it, which Workday refused as well: 85 jobs waited two to ten hours, every text on
    the platform waiting past the hour, all of them Workday's (server_db, 2026-12-16; owner: "make sure all
    jobs get their text read, and if its impossible to read the text then we can just leave that out"). Now
    one that does not come is left out, and its company is the first the next run asks, to read it then."""
    import httpx

    from libs.corpus.ats import AtsRepository
    from libs.db.models import AtsToken
    from services.harvester.sources import ats

    _active_user(ctx)  # the United Kingdom
    AtsRepository(ctx).add_tokens([("workday", "acme:wd3:careers")])
    listed = [{"title": title, "externalPath": f"/job/London/{title}", "postedOn": "Posted Today",
               "locationsText": "London"} for title in ("Picker_R1", "Porter_R2")]

    def workday(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"total": 2, "facets": [], "jobPostings": listed})
        if request.url.path.endswith("Porter_R2"):
            return httpx.Response(429, text="<html>Just a moment...</html>")
        return httpx.Response(200, json={"jobPostingInfo": {
            "jobDescription": "<p>Pick the orders, pack them and see them out.</p>" * 10}})

    monkeypatch.setattr(ats, "_CLIENT", httpx.Client(transport=httpx.MockTransport(workday)))

    run_cycle(ctx, source_configs=_sources(workday={}))

    stored = {row["title"]: row.get("described_at") is not None
              for row in ctx[CorpusJob.COLLECTION].find({"source": "workday"})}
    assert stored == {"Picker_R1": True}
    assert ctx[AtsToken.COLLECTION].find_one({"token": "acme:wd3:careers"}).get("polled_at") is None


def test_a_stored_workday_job_without_text_is_given_it_and_placed_on_its_companys_next_read(ctx, monkeypatch):
    """A job stored before its text was read with its list waits for it, and is given it the next time its
    company's list is read. Its details name its country where its place and address do not: 10,299 of
    Workday's open jobs were in none, shown to everyone (server_db, 2026-12-15)."""
    import httpx

    from libs.corpus.repository import CorpusRepository
    from services.harvester.sources import ats

    _active_user(ctx)  # the United Kingdom
    job = CorpusRepository(ctx).add(url="https://acme.wd3.myworkdayjobs.com/careers/job/Main-Campus/Porter_R1",
                                    source="workday", title="Porter", company="Acme", location="2 Locations")
    listed = {"total": 1, "facets": [], "jobPostings": [
        {"title": "Porter", "externalPath": "/job/Main-Campus/Porter_R1", "postedOn": "Posted Today",
         "locationsText": "2 Locations"}]}
    monkeypatch.setattr(ats, "_CLIENT", _workday(
        lambda _request: httpx.Response(200, json=listed),
        country={"descriptor": "United Kingdom", "id": "29247e57dbaf46fb855b224e03170bc7"}))

    report = run_cycle(ctx, source_configs=_acme())

    row = ctx[CorpusJob.COLLECTION].find_one({"_id": job})
    assert report.described == 1 and row["described_at"] is not None
    assert (row["country"], row["location"]) == ("GB", "2 Locations, United Kingdom")


def test_a_workday_list_is_asked_for_the_countries_people_picked_and_each_job_is_in_its_own(ctx, monkeypatch):
    """Workday names a place the run cannot read ("2 Locations", "Store 4707062 Eliot ME": two in three of the
    dev copy's), and a job in no readable country is kept and shown to everyone: of the 22,475 jobs waiting
    for their texts, 21,317 were Workday's, most in the United States (production, 2026-12-13). Its list is
    asked for the countries people picked, and each job is stored in the country it was listed under (owner,
    2026-12-13: "yes ask workday per country"). A country whose name does not read is asked too, its jobs
    placed by what they say, so none in Europe is lost to a name."""
    import json

    import httpx

    from services.harvester.sources import ats

    _active_user(ctx)  # the United Kingdom
    countries = [{"descriptor": "United Kingdom", "id": "uk", "count": 1},
                 {"descriptor": "United States of America", "id": "us", "count": 1},
                 {"descriptor": "Hong Kong", "id": "hk", "count": 1}]
    facets = [{"facetParameter": "locationMainGroup",
               "values": [{"facetParameter": "locationCountry", "values": countries}]}]
    by_country = {"uk": ("2 Locations", "/job/Leeds/Picker_R1"),
                  "us": ("Store 4707062 Eliot ME", "/job/Eliot/Clerk_R2"),
                  "hk": ("Kowloon Bay", "/job/Kowloon/Analyst_R3")}
    asked = []

    def workday(request: httpx.Request) -> httpx.Response:
        applied = json.loads(request.content)["appliedFacets"]
        asked.append(applied)
        ids = applied.get("locationCountry") or list(by_country)
        postings = [{"title": path.split("/")[-1], "externalPath": path, "postedOn": "Posted Today",
                     "locationsText": place} for each in ids for place, path in [by_country[each]]]
        return httpx.Response(200, json={"total": len(postings), "facets": facets, "jobPostings": postings})

    monkeypatch.setattr(ats, "_CLIENT", _workday(workday))

    run_cycle(ctx, source_configs=_acme())

    rows = ctx[CorpusJob.COLLECTION].find({"source": "workday"})
    assert {row["title"]: row.get("country") for row in rows} == {"Picker_R1": "GB"}
    ids = [each for applied in asked for each in applied.get("locationCountry", [])]
    assert "us" not in ids, "the country nobody picked is not asked for"
    assert "hk" in ids, "a name that does not read is asked, placed by its jobs'"


def test_the_jobs_of_a_workday_company_that_lists_one_country_are_put_there(ctx, monkeypatch):
    """Workday's own list of a company's countries says where its jobs are where their places do not: a
    hospital ("ADVENTHEALTH LAKE WALES"), or a town another country has (MUSC's "Florence", read as Italy).
    Read whole before Workday was asked by country, 7,338 of its jobs in no country were shown to everyone and
    445 of 13 American employers' were placed in Europe (server_db, 2026-12-14; owner: "find out in another
    way which country its from"). Those stored are put there, and those found now; another company's stay."""
    import httpx

    from libs.corpus.repository import CorpusRepository
    from services.harvester.sources import ats

    _active_user(ctx)  # the United Kingdom
    corpus = CorpusRepository(ctx)
    american = [corpus.add(url=f"https://musc.wd1.myworkdayjobs.com/musc/job/{n}/Nurse_R{n}",
                           source="workday", title="Nurse", company="Musc", location=place)
                for n, place in enumerate(["2 Locations", "Florence", "ADVENTHEALTH LAKE WALES"])]
    elsewhere = corpus.add(url="https://mango.wd3.myworkdayjobs.com/mango/job/Florence/Seller_R1",
                           source="workday", title="Seller", company="Mango", location="Florence")
    only = {"musc": ("United States of America", []),
            "kent": ("United Kingdom", [{"title": "Porter", "externalPath": "/job/Florence/Porter_R1",
                                         "postedOn": "Posted Today", "locationsText": "Florence"}])}

    def workday(request: httpx.Request) -> httpx.Response:
        name, postings = only[request.url.host.split(".")[0]]
        facets = [{"facetParameter": "locationCountry",
                   "values": [{"descriptor": name, "id": "x", "count": 1}]}]
        return httpx.Response(200, json={"total": len(postings), "facets": facets, "jobPostings": postings})

    monkeypatch.setattr(ats, "_CLIENT", _workday(workday))

    report = run_cycle(ctx, source_configs=_sources(
        workday={"companies": ["musc:wd1:musc", "kent:wd3:careers"], "use_harvested": False}))

    country = {row["_id"]: row.get("country")
               for row in ctx[CorpusJob.COLLECTION].find({"source": "workday"})}
    assert [country[job] for job in american] == ["US", "US", "US"] and report.placed == 3
    assert country[elsewhere] == "IT", "a company not asked is left as it was read"
    found = ctx[CorpusJob.COLLECTION].find_one({"title": "Porter"})
    assert (found["country"], found["location"]) == ("GB", "Florence, United Kingdom")


def test_a_workday_job_whose_list_names_no_country_is_put_in_the_one_its_address_names(ctx, monkeypatch):
    """A company whose list cannot be asked by country is read whole, and a place its list gives as "2
    Locations", a building or a hospital names no country: 18,830 of Workday's open jobs were in none, so
    shown to everyone, P&G's "CAIRO BUSINESS OFFICE" and "BOX ELDER PLANT" among them (server_db,
    2026-12-15). Its address names its first place ("/job/Arnstadt-Thringen-Germany/"): where both name one,
    the same 10,386 times in 10,622 there. One in a country nobody picked is not stored; one whose address
    names none is kept as before."""
    import httpx

    from services.harvester.sources import ats

    _active_user(ctx)  # the United Kingdom
    postings = [{"title": title, "externalPath": path, "postedOn": "Posted Today", "locationsText": place}
                for title, path, place in [("Picker", "/job/London/Picker_R1", "2 Locations"),
                                           ("Scientist", "/job/Cambridge-MA/Scientist_R2", "Headquarters"),
                                           ("Porter", "/job/Main-Campus/Porter_R3", "Main Campus")]]
    listed = {"total": len(postings), "facets": [], "jobPostings": postings}
    monkeypatch.setattr(ats, "_CLIENT", _workday(lambda _request: httpx.Response(200, json=listed)))

    run_cycle(ctx, source_configs=_acme())

    rows = {row["title"]: (row.get("country"), row["location"])
            for row in ctx[CorpusJob.COLLECTION].find({"source": "workday"})}
    assert rows == {"Picker": ("GB", "2 Locations, United Kingdom"), "Porter": (None, "Main Campus")}


def test_links_the_last_run_stored_are_found_in_one_question_not_one_each(db):
    """**A relationship, not a stopwatch.** Most of a run's links are ones the run before stored (824 of 972
    in the log), and each was asked about on its own: 744 ms for a thousand against 12 for all of them at
    once (2026-11-20). However many of a run's links are stored already, the database is asked the same
    number of times."""
    from libs.corpus.repository import CorpusRepository
    from services.harvester.cycle import CycleReport, _ingest

    class Counted:
        """The corpus's collection, counting every question put to it."""

        def __init__(self, collection):
            self.collection, self.asked = collection, 0

        def __getattr__(self, method):
            self.asked += 1
            return getattr(self.collection, method)

    def asked_for(stored: int) -> int:
        links = [_link() for _ in range(stored)]
        assert _ingest(CorpusRepository(db), links, CycleReport()) == stored, "the premise: all new"
        corpus = CorpusRepository(db)
        corpus._corpus = Counted(corpus._corpus)
        report = CycleReport()
        assert _ingest(corpus, links, report) == 0 and report.duplicates == {"url": stored}
        return corpus._corpus.asked

    assert asked_for(3) == asked_for(30)
