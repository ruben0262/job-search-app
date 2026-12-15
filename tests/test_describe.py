"""The description pass: which rows it picks up, what it writes, and what it refuses to erase."""
from __future__ import annotations

import uuid

import pytest

from libs.corpus import postings
from libs.corpus.repository import CorpusRepository
from libs.db import get
from libs.db.models import CorpusJob
from services.harvester.describe import describe_pending

JD = ('<div class="show-more-less-html__markup">' + "A real description. " * 30 + "</div>")


@pytest.fixture(autouse=True)
def _no_backoff(monkeypatch):
    """LinkedIn's retry loop sleeps two seconds six times. Its own wait is set to nothing, not `time.sleep`
    made to do nothing: that is the whole process's, and the database client's threads, which wait with it,
    then spin for as long as the test runs (4 to 7 s for the first test to store a text, 2026-11-26)."""
    monkeypatch.setattr(postings, "LINKEDIN_BACKOFF", 0)


@pytest.fixture()
def repo(db):
    return CorpusRepository(db), db


class FakeResponse:
    def __init__(self, text: str = "", status_code: int = 200):
        self.text = text
        self.status_code = status_code
        self.url = "https://example.com"


class FakeClient:
    def __init__(self, text: str = JD, status_code: int = 200):
        self.text, self.status_code = text, status_code
        self.requested: list[str] = []
        self.posted: list[str] = []

    def get(self, url: str, **_: object) -> FakeResponse:
        self.requested.append(url)
        return FakeResponse(self.text, self.status_code)

    def post(self, url: str, **_: object) -> FakeResponse:
        """A list asked for, which opens a Workday company's session (`ats.open_sessions`)."""
        self.posted.append(url)
        return FakeResponse("{}")


def _linkedin(repo: CorpusRepository, **kwargs) -> int:
    return repo.add(url=f"https://www.linkedin.com/jobs/view/{uuid.uuid4().int % 10**9}",
                    source="linkedin", title="Engineer", company="Acme", **kwargs)


def _board(repo: CorpusRepository, **kwargs) -> int:
    return repo.add(url=f"https://boards.greenhouse.io/acme/jobs/{uuid.uuid4().int % 10**9}",
                    source="greenhouse", title="Backend Engineer", company="Acme", **kwargs)


# ── which rows are picked up ──────────────────────────────────────────────────────────────────


def _text(session, job_id: int) -> str | None:
    """A posting's text, where it is kept (`libs.corpus.texts`)."""
    from libs.corpus.texts import texts

    return texts(session, [job_id]).get(job_id)

def test_a_row_with_no_description_is_awaiting_one(repo):
    corpus, _session = repo
    job_id = _board(corpus)
    assert job_id in [job.id for job in corpus.awaiting_description()]


def test_a_row_whose_snippet_is_a_teaser_is_picked_up_again(repo):
    """The case the platform was silently getting wrong."""
    corpus, _session = repo
    job_id = _board(corpus)
    corpus.set_description(job_id, "Join our fast-growing team! " * 5)
    assert job_id in [job.id for job in corpus.awaiting_description()]


def test_a_row_with_a_real_description_is_left_alone(repo):
    corpus, _session = repo
    job_id = _board(corpus)
    corpus.set_description(job_id, "A genuine job description. " * 40)
    assert job_id not in [job.id for job in corpus.awaiting_description()]


# A trimmed row used to be excluded here, because retention nulled a description in place and the
# describer would otherwise fetch it again forever. Retention deletes the row now, so there is no
# trimmed state for this pass to skip.


def test_the_two_passes_do_not_take_each_other_s_work(repo):
    """LinkedIn rows can only be filled by a caller holding a proxy lease."""
    corpus, _session = repo
    linkedin_id, board_id = _linkedin(corpus), _board(corpus)

    free = [job.id for job in corpus.awaiting_description(linkedin=False)]
    proxied = [job.id for job in corpus.awaiting_description(linkedin=True)]

    assert board_id in free and linkedin_id not in free
    assert linkedin_id in proxied and board_id not in proxied


# ── what the pass writes ──────────────────────────────────────────────────────────────────────

def test_a_fetched_description_replaces_the_teaser(repo):
    corpus, session = repo
    job_id = _board(corpus)
    corpus.set_description(job_id, "teaser")

    report = describe_pending(corpus, FakeClient(), linkedin=False)

    assert report.described == 1
    assert "A real description." in _text(session, job_id)


def test_a_job_a_newer_deploy_wrote_is_still_read_and_its_new_field_is_said(repo, caplog):
    """While a deploy runs, the code it replaces reads what the new code writes. Refused, the job type's two
    fields stopped LinkedIn's texts and every alert for nine hours (2026-12-09)."""
    corpus, session = repo
    job_id = _linkedin(corpus)
    session[CorpusJob.COLLECTION].update_one({"_id": job_id}, {"$set": {"written_by_a_newer_deploy": "x"}})

    report = describe_pending(corpus, FakeClient(), linkedin=True)

    assert report.described == 1
    assert "A real description." in _text(session, job_id)
    assert "written_by_a_newer_deploy" in caplog.text


def test_a_fetch_that_returns_nothing_leaves_the_row_for_the_next_pass(repo):
    corpus, session = repo
    job_id = _board(corpus)
    corpus.set_description(job_id, "teaser")

    report = describe_pending(corpus, FakeClient("", 200), linkedin=False)

    assert report.described == 0 and report.still_thin == 1
    assert _text(session, job_id) == "teaser"
    assert job_id in [job.id for job in corpus.awaiting_description(linkedin=False)]


def test_the_outcome_tally_says_why_a_pass_found_nothing(repo):
    """A run that fell back to snippets for everything looks identical from outside to one that worked."""
    corpus, _session = repo
    _board(corpus)

    report = describe_pending(corpus, FakeClient("", 403), linkedin=False)
    assert report.outcomes.get("generic_http_403") == 1


# ── the rule about not erasing ────────────────────────────────────────────────────────────────

def test_a_none_never_overwrites_a_known_value(repo):
    """Pages answer inconsistently — the guest fragment has the applicant count."""
    corpus, session = repo
    job_id = _board(corpus, workplace="onsite", applicants=42)

    corpus.set_posting_metadata(job_id, workplace=None, applicants=None, reposted=True)

    job = get(session, CorpusJob, job_id)
    assert (job.workplace, job.applicants, job.reposted) == ("onsite", 42, True)


def test_metadata_is_kept_even_when_the_description_came_back_thin(repo):
    """An applicant count and a workplace tag are what the card and the filter read."""
    corpus, session = repo
    job_id = _linkedin(corpus)

    fragment = ('<span class="num-applicants__caption"> 12 applicants </span>'
                '<h1>Engineer (Hybrid)</h1>'
                '<h3 class="description__job-criteria-subheader">Employment type</h3>'
                '<span class="description__job-criteria-text">Contract</span>')
    describe_pending(corpus, FakeClient(fragment), linkedin=True)

    job = get(session, CorpusJob, job_id)
    assert (job.applicants, job.workplace) == (12, "hybrid")
    assert job.employment == ["full_time", "contract"], "its page's word for its hours and term"


def _posting(repo):
    """One LinkedIn row to refresh."""
    corpus, session = repo
    return session, get(session, CorpusJob, _linkedin(corpus))



# ── the freshness check ───────────────────────────────────────────────────────────────────────

class FakeMetaResponse:
    def __init__(self, text: str = "", status_code: int = 200):
        self.text, self.status_code = text, status_code
        self.url = "https://www.linkedin.com/jobs/view/1"


class FakeMetaClient:
    """Answers every request with the same page, and records that it was asked."""

    def __init__(self, text: str, status_code: int = 200):
        self.text, self.status_code = text, status_code
        self.requested: list[str] = []

    def get(self, url, **_):
        self.requested.append(url)
        return FakeMetaResponse(self.text, self.status_code)

    def stream(self, _method, url, **_):
        from contextlib import nullcontext
        self.requested.append(url)

        class Streamed(FakeMetaResponse):
            def iter_bytes(inner):
                yield inner.text.encode()

        return nullcontext(Streamed(self.text, self.status_code))


OPEN_POSTING = ('<span class="num-applicants__caption"> 12 applicants </span>'
                '<span class="posted-time-ago__text"> 3 hours ago </span>' + "x" * 300)
CLOSED_POSTING = "<p>No longer accepting applications</p>" + "x" * 300


def test_a_closed_posting_stops_the_build_before_anything_is_spent(repo):
    """The most annoying possible failure is the one where everything succeeds."""
    from services.docgen.refresh import PostingClosed, refresh_before_build

    session, job = _posting(repo)
    with pytest.raises(PostingClosed):
        refresh_before_build(session, job, FakeMetaClient(CLOSED_POSTING))


def test_a_live_posting_lets_the_build_proceed(repo):
    from services.docgen.refresh import refresh_before_build

    session, job = _posting(repo)
    meta = refresh_before_build(session, job, FakeMetaClient(OPEN_POSTING))
    assert meta["accepting"] is True


def test_a_failed_fetch_never_reads_as_a_closed_job(repo):
    """A proxy hiccup must not present to the user as "that job is gone"."""
    from services.docgen.refresh import refresh_before_build

    session, job = _posting(repo)
    assert refresh_before_build(session, job, FakeMetaClient("", 429))["accepting"] is None


@pytest.mark.parametrize("gone", [404, 410, 400])
def test_a_posting_that_is_gone_stops_the_build_at_its_first_answer(repo, gone):
    """LinkedIn's answer for a job that is not there, which the harvest's own read takes as final. The check
    before a document asked six times, two seconds apart, with the person waiting, read no answer as "open
    as far as we know", and the CV was written for a job that was gone (2026-11-20)."""
    from services.docgen.refresh import PostingClosed, refresh_before_build

    session, job = _posting(repo)
    asked = FakeMetaClient("", gone)

    with pytest.raises(PostingClosed):
        refresh_before_build(session, job, asked)
    assert len(asked.requested) == 1


def test_the_refreshed_metadata_goes_back_to_the_shared_corpus(repo):
    """The user paid for the request. Everyone gets the applicant count."""
    from services.docgen.refresh import refresh_before_build

    session, job = _posting(repo)
    refresh_before_build(session, job, FakeMetaClient(OPEN_POSTING))
    assert get(session, CorpusJob, job.id).applicants == 12


# ── a closed posting must not reach a feed ────────────────────────────────────────────────────

CLOSED_GUEST = ('<p>No longer accepting applications</p>'
                '<span class="posted-time-ago__text"> 1 month ago </span>' + "x" * 300)


def test_a_closed_posting_is_marked_and_leaves_the_queue(repo):
    """The failure the user saw."""
    corpus, session = repo
    job_id = _linkedin(corpus)

    report = describe_pending(corpus, FakeClient(CLOSED_GUEST), linkedin=True)

    assert report.closed == 1
    assert get(session, CorpusJob, job_id).closed_at is not None
    assert job_id not in [job.id for job in corpus.awaiting_description(linkedin=True)]


def test_marking_closed_keeps_the_row_and_its_description(repo):
    """Not a deletion and not a trim."""
    corpus, session = repo
    job_id = _linkedin(corpus)
    corpus.set_description(job_id, "A genuine job description. " * 40)

    corpus.mark_closed(job_id)

    job = get(session, CorpusJob, job_id)
    assert job.closed_at is not None
    assert _text(session, job_id), "closing a posting must not touch the text somebody may still read"


def test_closing_twice_does_not_move_the_timestamp(repo):
    """A listing that reopens is rare; a timestamp that drifts is worse than a stale one."""
    corpus, session = repo
    job_id = _linkedin(corpus)

    corpus.mark_closed(job_id)
    first = get(session, CorpusJob, job_id).closed_at

    corpus.mark_closed(job_id)
    assert get(session, CorpusJob, job_id).closed_at == first


def test_the_pass_stops_when_it_runs_out_of_time(repo, monkeypatch):
    """A run that outlives its timer stops the next one starting."""
    from services.harvester import describe as describe_module

    corpus, _session = repo
    for _ in range(8):
        corpus.add(url=f"https://www.linkedin.com/jobs/view/{uuid.uuid4().int % 10**9}",
                   source="linkedin", title="Engineer", company="Acme")

    # A clock that advances a second per reading: the budget below is spent after two fetches.
    ticks = iter(range(0, 1000))
    monkeypatch.setattr(describe_module, "monotonic", lambda: float(next(ticks)))

    class Fetcher:
        def get(self, url, **_kwargs):
            return FakeResponse("<div>" + "x" * 400 + "</div>")

    report = describe_pending(corpus, Fetcher(), linkedin=True, limit=8, budget_seconds=2.5)

    assert report.attempted < 8, "the pass must stop rather than outlive its timer"
    # And nothing was lost: whatever was not described is still waiting for the next pass.
    assert len(corpus.awaiting_description(limit=20, linkedin=True)) == 8 - report.described


def test_a_throttled_page_is_not_a_failed_read_and_is_asked_again(repo):
    """Six 429s say LinkedIn was busy, not that the posting has nothing. Two such passes used to
    abandon a live job for good."""
    corpus, session = repo
    job_id = _linkedin(corpus)

    for _ in range(3):
        report = describe_pending(corpus, FakeClient("", 429), linkedin=True)
        assert (report.throttled, report.still_thin, report.abandoned) == (1, 0, 0)

    assert get(session, CorpusJob, job_id).describe_failures == 0
    assert job_id in [job.id for job in corpus.awaiting_description(linkedin=True)]


def test_the_pass_stops_when_a_whole_round_of_readers_is_refused(repo):
    """Each refused page was asked six times, each from another address: asking on spends the
    allowance the next pass needs. What is left waits, and nothing is counted against it."""
    corpus, session = repo
    ids = [_linkedin(corpus) for _ in range(10)]

    report = describe_pending(corpus, FakeClient("", 429), linkedin=True, workers=2)

    assert report.throttled <= 3, "stopped after two in a row, give or take the one in flight"
    assert sorted(job.id for job in corpus.awaiting_description(linkedin=True)) == sorted(ids)
    assert all(get(session, CorpusJob, i).describe_failures == 0 for i in ids)


def test_a_board_that_refuses_is_asked_once_a_pass_and_the_others_are_all_read(repo):
    """Workday's wall refused every waiting Workday job every run, each in turn (2026-12-07). A board that
    refuses a page is not asked for its others in the pass; another board's jobs are all read."""
    corpus, session = repo
    walled = [corpus.add(url=f"https://acme.wd3.myworkdayjobs.com/careers/job/Oslo/Picker_R{n}",
                         source="workday", title="Picker", company="Acme") for n in range(5)]
    read = [_board(corpus) for _ in range(3)]

    class Walled(FakeClient):
        def get(self, url, **kwargs):
            self.requested.append(url)
            return FakeResponse("", 429) if "myworkdayjobs" in url else FakeResponse(JD, 200)

    client = Walled()
    report = describe_pending(corpus, client, linkedin=False)

    assert sum("myworkdayjobs" in url for url in client.requested) == 1, "asked once, refused, left"
    assert report.described == 3 and all("A real description." in _text(session, i) for i in read)
    waiting = [job.id for job in corpus.awaiting_description(linkedin=False)]
    assert sorted(waiting) == sorted(walled), "the walled ones wait for the next pass, nothing counted"
    assert all(get(session, CorpusJob, i).describe_failures == 0 for i in walled)


def test_one_company_refusing_does_not_end_the_pass_for_the_other_companies_of_its_ats(repo):
    """Every Workday company has a site and a wall of its own. Taken as one board, the first to refuse ended
    the pass for every other, the ones answering among them: 44 of the 692 Workday jobs found in a day had
    their text read and 458 were given up, where 371 of 390 were read before (server_db, 2026-12-09)."""
    import json
    from datetime import timedelta

    from libs.db import now

    corpus, session = repo
    answering = [corpus.add(url=f"https://bolt.wd3.myworkdayjobs.com/careers/job/Oslo/Driver_R{n}",
                            source="workday", title="Driver", company="Bolt") for n in range(3)]
    # Found before the walled company's, so asked after them: newest first.
    session[CorpusJob.COLLECTION].update_many({"_id": {"$in": answering}},
                                              {"$set": {"first_seen_at": now() - timedelta(hours=1)}})
    walled = [corpus.add(url=f"https://acme.wd1.myworkdayjobs.com/careers/job/Oslo/Picker_R{n}",
                         source="workday", title="Picker", company="Acme") for n in range(3)]
    details = json.dumps({"jobPostingInfo": {"jobDescription": "<p>Drive the van, keep its log.</p>" * 10}})

    class OneWalled(FakeClient):
        def get(self, url, **kwargs):
            self.requested.append(url)
            return FakeResponse("", 429) if "//acme." in url else FakeResponse(details, 200)

    client = OneWalled()
    report = describe_pending(corpus, client, linkedin=False)

    assert report.described == 3 and all("Drive the van" in _text(session, i) for i in answering)
    assert sum("//acme." in url for url in client.requested) == 1, "the one refusing: asked once, and left"
    assert sorted(job.id for job in corpus.awaiting_description(linkedin=False)) == sorted(walled)
    assert all(get(session, CorpusJob, i).describe_failures == 0 for i in walled)


def _unreadable_where(monkeypatch, marks: set[str]) -> type[FakeClient]:
    """A client whose pages for the jobs numbered in `marks` the reader cannot read, as one with a control
    character could not (netempregos, 2026-12-14); every other page a real description."""
    real = postings.strip_html

    def strip_html(text, *args):
        if "UNREADABLE" in text:
            raise ValueError("All strings must be XML compatible")
        return real(text, *args)

    monkeypatch.setattr(postings, "strip_html", strip_html)

    class Client(FakeClient):
        def get(self, url, **kwargs):
            self.requested.append(url)
            return FakeResponse(JD + ("UNREADABLE" if any(mark in url for mark in marks) else ""), 200)

    return Client


@pytest.mark.parametrize("add, linkedin", [(_linkedin, True), (_board, False)], ids=["linkedin", "board"])
def test_a_page_that_cannot_be_read_fails_alone_and_waits(repo, monkeypatch, caplog, add, linkedin):
    """A page the reader raised on lost the pass: every page read after it was thrown away, and LinkedIn's
    newest page, read first, would have failed every round after it (2026-12-14). It fails alone, said once a
    pass, and waits: counted against its job only a day after it was found, as no answer is."""
    from datetime import timedelta

    from libs.db import now

    corpus, session = repo
    read = [add(corpus) for _ in range(3)]
    old, broken = add(corpus), add(corpus)
    found = now() - timedelta(days=2)
    session[CorpusJob.COLLECTION].update_one({"_id": old}, {"$set": {"first_seen_at": found}})
    client = _unreadable_where(monkeypatch, {get(session, CorpusJob, i).url.rsplit("/", 1)[1]
                                             for i in (old, broken)})

    report = describe_pending(corpus, client(), linkedin=linkedin)

    assert report.described == 3 and all("A real description." in _text(session, i) for i in read)
    assert report.outcomes["unreadable"] == 2
    assert [r.message for r in caplog.records if "could not be read" in r.message] == [
        f"describe: {get(session, CorpusJob, broken).url} could not be read, left for the next pass"]
    assert broken in [job.id for job in corpus.awaiting_description(linkedin=linkedin)]
    assert get(session, CorpusJob, broken).describe_failures == 0
    assert get(session, CorpusJob, old).describe_failures == 1, "a day on, a failed read"


def test_a_company_page_that_cannot_be_read_is_not_the_site_refusing_us(repo, monkeypatch):
    """Any error reading a company's page or its API's answer was taken for the site refusing us, unsaid: its
    other jobs were left for the pass, and every one given up a day on (2026-12-14)."""
    import json

    corpus, session = repo
    page_site = [_board(corpus) for _ in range(3)]
    broken_page = _board(corpus)
    api_site = [corpus.add(url=f"https://bolt.wd3.myworkdayjobs.com/careers/job/Oslo/Driver_R{n}",
                           source="workday", title="Driver", company="Bolt") for n in range(3)]
    broken_api = corpus.add(url="https://bolt.wd3.myworkdayjobs.com/careers/job/Oslo/Driver_R9",
                            source="workday", title="Driver", company="Bolt")
    details = json.dumps({"jobPostingInfo": {"jobDescription": "<p>Drive the van, keep its log.</p>" * 10}})
    Page = _unreadable_where(monkeypatch, {get(session, CorpusJob, broken_page).url.rsplit("/", 1)[1]})

    class Client(Page):
        def get(self, url, **kwargs):
            if "myworkdayjobs" not in url:
                return super().get(url, **kwargs)
            self.requested.append(url)
            # The broken one's answer is not an object, which Workday's reader cannot read.
            return FakeResponse("[]" if url.endswith("Driver_R9") else details, 200)

    report = describe_pending(corpus, Client(), linkedin=False)

    assert report.described == 6, "every other job of both sites read"
    assert all(_text(session, i) for i in [*page_site, *api_site])
    assert report.outcomes["unreadable"] == 2 and report.throttled == 0
    waiting = sorted(job.id for job in corpus.awaiting_description(linkedin=False))
    assert waiting == sorted([broken_page, broken_api])


def test_pages_are_fetched_several_at_a_time_and_every_one_is_stored(repo):
    """Each page is a second or more through the proxy, so four go at once."""
    import threading

    corpus, session = repo
    ids = [_linkedin(corpus) for _ in range(8)]
    together = threading.Barrier(4, timeout=10)

    class Concurrent(FakeClient):
        def get(self, url, **kwargs):
            # Returns only once four requests are in flight together: one at a time never gets here.
            together.wait()
            return super().get(url, **kwargs)

    report = describe_pending(corpus, Concurrent(), linkedin=True, workers=4)

    assert report.described == 8
    assert all("A real description." in _text(session, i) for i in ids)


def test_the_describer_reads_several_sites_texts_at_once_and_one_page_of_a_site_at_a_time(repo, monkeypatch):
    """The run read every board's texts one page after another, after its boards' half (2026-12-13). The
    describer reads several sites at once; one site still one page at a time, so no site is asked for more at
    once than it was."""
    import threading

    from services.harvester import describer

    corpus, session = repo
    sites = ("acme.example", "bolt.example", "cobalt.example")
    for site in sites:
        for n in range(2):
            corpus.add(url=f"https://{site}/jobs/{n}", source="greenhouse", title="Engineer", company=site)
    # Answers only once a page of every site is being read together: one page at a time never gets past it.
    together, lock, reading, most = threading.Barrier(len(sites), timeout=10), threading.Lock(), {}, [0]

    class Pages(FakeClient):
        def __enter__(self):
            return self

        def __exit__(self, *_failure):
            return False

        def get(self, url, **kwargs):
            site = url.split("/")[2]
            with lock:
                first, reading[site] = site not in reading, reading.get(site, 0) + 1
                most[0] = max(most[0], reading[site])
            if first:
                together.wait()
            try:
                return super().get(url, **kwargs)
            finally:
                with lock:
                    reading[site] -= 1

    monkeypatch.setattr(describer, "make_shared_client", lambda **_session: Pages())

    assert describer.read_boards(session, set()).described == 6
    assert most[0] == 1, "two pages of one site at once"


def test_a_site_that_refused_is_left_alone_by_the_describer_until_the_next_tick(repo, monkeypatch):
    """The describer reads the boards' texts round after round, where the run read them once a run. A site
    that refused us is asked again after a tick, as it was once a run: asked each round, the wall would be
    kept up (2026-12-07). Asked again it is, or it would never be read."""
    import time

    from libs.settings import PLATFORM_TICK_MIN
    from services.harvester import describer

    corpus, session = repo
    for n in range(3):
        corpus.add(url=f"https://walled.example/jobs/{n}", source="greenhouse", title="Picker",
                   company="Walled")

    class Walled(FakeClient):
        def __enter__(self):
            return self

        def __exit__(self, *_failure):
            return False

        def get(self, url, **kwargs):
            self.requested.append(url)
            return FakeResponse("", 429)

    within_a_tick = Walled()
    monkeypatch.setattr(describer, "make_shared_client", lambda **_session: within_a_tick)
    describer.run(session, rounds=3, boards=True, sleep=lambda _seconds: None)
    assert len(within_a_tick.requested) == 1, "asked once, refused, left for the tick"

    a_tick_each = Walled()
    monkeypatch.setattr(describer, "make_shared_client", lambda **_session: a_tick_each)
    monkeypatch.setattr(describer, "monotonic", lambda: time.monotonic() + PLATFORM_TICK_MIN * 60)
    describer.run(session, rounds=3, boards=True, sleep=lambda _seconds: None)
    assert len(a_tick_each.requested) == 3, "asked again each tick"


def test_a_description_is_kept_whole_up_to_the_ceiling(repo):
    """4,000 characters cut a third of postings mid-sentence; the ceiling is where it is stored."""
    from libs.corpus.repository import MAX_DESCRIPTION

    corpus, session = repo
    whole, long = "word " * 1_800, "word " * 5_000
    kept, cut = _board(corpus), _board(corpus)
    corpus.set_description(kept, whole)
    corpus.set_description(cut, long)

    assert _text(session, kept) == whole
    assert _text(session, cut) == long[:MAX_DESCRIPTION]


# ── a dead posting stops costing us anything (2026-08-07) ─────────────────────────────────────

GONE_BOARD = "<html><body>This job is no longer accepting applications.</body></html>"


def test_a_board_posting_that_says_it_is_closed_is_marked_closed(repo):
    """The describe fetch was always going to happen — reading the answer off it is free."""
    corpus, session = repo
    job_id = _board(corpus)

    report = describe_pending(corpus, FakeClient(GONE_BOARD), limit=10)

    assert get(session, CorpusJob, job_id).closed_at is not None
    assert report.closed == 1


@pytest.mark.parametrize("answer", [429, 503, "timeout"])
def test_a_board_that_did_not_answer_is_asked_again_however_often(repo, answer):
    """A refusal, a server's failure or no answer at all counted as a page with no text, and two gave a live
    job up for good: 1,398 of server_db's 2,417 Workday jobs, whose pages all read whole when asked again
    (2026-12-01). None of them says anything about the posting, for a day; nor does one board's stop
    another's."""
    import httpx

    corpus, session = repo
    job_id = _board(corpus)
    other = corpus.add(url=f"https://jobs.lever.co/acme/{uuid.uuid4()}", source="lever", title="Engineer",
                       company="Acme")

    class NoAnswer(FakeClient):
        def get(self, url: str, **_: object) -> FakeResponse:
            self.requested.append(url)
            if answer == "timeout":
                raise httpx.ReadTimeout("no answer")
            return FakeResponse("", answer)

    for _ in range(3):
        client = NoAnswer()
        report = describe_pending(corpus, client, linkedin=False)
        assert (report.throttled, report.still_thin, report.abandoned) == (2, 0, 0)
        assert len(client.requested) == 2, "one board's refusal did not stop the other's"
    assert {job.id for job in corpus.awaiting_description(linkedin=False)} == {job_id, other}
    assert get(session, CorpusJob, job_id).describe_failures in (None, 0)


def test_a_page_that_gave_no_answer_for_a_day_is_given_up_on(repo):
    """A page behind a bot wall a day after its job was found stays behind it: six Workday jobs waited from
    2026-12-03 on, asked every run and refused every time. From then on no answer counts as a failed read."""
    from datetime import timedelta

    from libs.db import now

    corpus, session = repo
    walled, fresh = _board(corpus), _board(corpus)
    found = now() - timedelta(days=2)
    session[CorpusJob.COLLECTION].update_one({"_id": walled}, {"$set": {"first_seen_at": found}})

    for _ in range(2):
        describe_pending(corpus, FakeClient("", 429), linkedin=False)

    assert [job.id for job in corpus.awaiting_description(linkedin=False)] == [fresh]


def test_a_board_refusing_us_is_not_a_posting_ending(repo):
    """404 and 410 mean gone; a 429 is the board rate-limiting us and must not close the row."""
    corpus, session = repo
    job_id = _board(corpus)

    describe_pending(corpus, FakeClient("", status_code=429), limit=10)

    assert get(session, CorpusJob, job_id).closed_at is None
