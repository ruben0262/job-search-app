"""The source registry, and the structural rules the adapter port had to preserve."""
from __future__ import annotations

import ast
import logging
import os
import re
import uuid
from pathlib import Path

import httpx
import pytest

from services.harvester.sources import REGISTRY
from services.harvester.sources.base import JobLink
from tests.conftest import needs_db

HARVESTER = Path(__file__).resolve().parents[1] / "services" / "harvester"


def _read(batches) -> list[JobLink]:
    """Every job an adapter yields, its batches in one list, as a run stores them."""
    return [job for batch in batches for job in batch]


def _count_its_sleeps(monkeypatch, slept: list[float]) -> None:
    """Every pause the boards' reader takes, into `slept`, and nobody else's: `time.sleep` itself is the whole
    process's, where pymongo's monitor of a database another test opened sleeps half a second at a time, and
    was counted as the board's (2026-12-22: [10, 10, 0.5, 0.5, ...] for one page's 10)."""
    from types import SimpleNamespace

    from services.harvester.sources import http_apis

    monkeypatch.setattr(http_apis, "time", SimpleNamespace(sleep=slept.append))


def _kinds(link: JobLink) -> list[str]:
    """Full-time, part-time, a contract: what a job is stored as from what its board said, before its text
    is read (`libs.corpus.employment`)."""
    from libs.corpus.employment import read

    return read(link.as_corpus_row()["employment_stated"], link.title, None)


# ── the one-factory rule ──────────────────────────────────────────────────────────────────────

def test_no_adapter_builds_its_own_http_client():
    """The rule the whole fetch layer rests on: `fetch.py` builds every client, and nothing else does."""
    offenders = [
        f"{path.relative_to(HARVESTER)}:{i}"
        for path in HARVESTER.rglob("*.py") if path != HARVESTER / "fetch.py"
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if re.search(r"\bhttpx\.Client\(", line)
    ]
    assert offenders == [], (
        "these construct an HTTP client directly instead of using services.harvester.fetch: "
        + ", ".join(offenders))


def _env_reads(path: Path) -> list[tuple[int, str]]:
    """Every environment-variable name a module actually reads, with its line number."""
    found: list[tuple[int, str]] = []
    tree = ast.parse(path.read_text(encoding="utf-8"))

    def _is_environ(node: ast.expr) -> bool:
        """`os.environ` or a bare `environ`. Not any object that happens to have `.get`."""
        return (isinstance(node, ast.Attribute) and node.attr == "environ") or \
            (isinstance(node, ast.Name) and node.id == "environ")

    for node in ast.walk(tree):
        # os.environ.get("X") / os.getenv("X") — but NOT some_dict.get("proxy").
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.args:
            is_env_get = node.func.attr == "get" and _is_environ(node.func.value)
            is_getenv = node.func.attr == "getenv"
            first = node.args[0]
            if (is_env_get or is_getenv) and isinstance(first, ast.Constant) \
                    and isinstance(first.value, str):
                found.append((node.lineno, first.value))
        # os.environ["X"]
        elif isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) \
                and node.value.attr == "environ" and isinstance(node.slice, ast.Constant) \
                and isinstance(node.slice.value, str):
            found.append((node.lineno, node.slice.value))
    return found


def test_the_fetch_layer_is_the_only_place_that_reads_a_proxy_setting():
    """A proxy read anywhere else is a proxy no lease governs."""
    offenders = [
        f"{path.relative_to(HARVESTER)}:{line} reads {name}"
        for path in HARVESTER.rglob("*.py") if path.name != "fetch.py"
        for line, name in _env_reads(path)
        if re.search(r"PROXY", name, re.IGNORECASE)
    ]
    assert offenders == [], "proxy configuration read outside fetch.py: " + ", ".join(offenders)


def test_the_check_above_would_actually_catch_one():
    """A guard that cannot fail is worse than none, so prove this one detects the thing it forbids."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        offender = Path(tmp) / "sneaky.py"
        offender.write_text(
            'import os\n'
            '"""A docstring mentioning HTTP_PROXY must NOT trigger this."""\n'
            'proxy = os.environ.get("PROXY_URL")\n', encoding="utf-8")
        names = [name for _, name in _env_reads(offender)]
        assert "PROXY_URL" in names, "the check would miss a real environment read"

        innocent = Path(tmp) / "prose.py"
        innocent.write_text('"""Mentions HTTP_PROXY and ALL_PROXY in prose only."""\n',
                            encoding="utf-8")
        assert _env_reads(innocent) == [], "the check flags documentation as a violation"


# ── the registry ──────────────────────────────────────────────────────────────────────────────

def test_linkedin_is_not_a_board_the_shared_loop_can_be_handed():
    """LinkedIn is read by its own pass, through the site proxy (`services.harvester.linkedin`); a board
    here goes out direct, so LinkedIn listed here would be read from the server's own address."""
    assert REGISTRY and not [key for key in REGISTRY if "linkedin" in key]


def test_every_board_with_an_adapter_is_one_a_run_can_be_told_to_read():
    """A board is read when it is on the one list (`HARVEST_SOURCES`) and has an adapter here. Two had an
    adapter and a place on no list, Hacker News' hiring thread and No Fluff Jobs' Hungarian site: code that
    read as live and that no setting could ever switch on (2026-11-20)."""
    from libs.settings import HARVEST_SOURCES

    assert set(REGISTRY) <= set(HARVEST_SOURCES)


def test_only_the_ats_family_needs_the_token_and_etag_repository():
    """Everything else is stateless."""
    needing = {s.key for s in REGISTRY.values() if s.needs_ats_repo}
    assert needing == {"greenhouse", "ashby", "lever", "smartrecruiters", "recruitee",
                       "breezy", "workday", "personio", "workable", "teamtailor"}


TEAMTAILOR_FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel><title>Vardaga</title>
<item><title>Undersköterska</title><link>https://vardaga.teamtailor.com/jobs/1-underskoterska</link>
<pubDate>Mon, 23 Nov 2026 13:58:33 +0100</pubDate>
<description>&lt;p&gt;Vi söker en undersköterska.&lt;/p&gt;</description><remoteStatus>none</remoteStatus>
<tt:locations><tt:location><tt:name>Pilfinksgården</tt:name><tt:city>Västerås</tt:city>
<tt:country>Sweden </tt:country></tt:location></tt:locations></item>
<item><title>Support Agent</title><link>https://vardaga.teamtailor.com/jobs/2-support</link>
<pubDate>Sun, 22 Nov 2026 09:00:00 +0100</pubDate><description>Answer families by phone.</description>
<remoteStatus>fully</remoteStatus><tt:locations></tt:locations></item>
</channel></rss>"""


def test_a_teamtailor_board_is_read_from_its_feed_each_job_whole_with_its_places(monkeypatch):
    """Teamtailor publishes every company's jobs as a feed for job boards to read. Our postings named 17
    companies on it, care homes, restaurants and builders among them, and none was read (2026-11-23)."""
    from datetime import UTC, datetime

    from libs.corpus.filters import parse_date
    from libs.corpus.geo import posting_country
    from services.harvester.sources import ats

    def teamtailor(request: httpx.Request) -> httpx.Response:
        if request.url.host != "vardaga.teamtailor.com":
            return httpx.Response(404)
        if request.headers.get("if-none-match") == 'W/"v1"':
            return httpx.Response(304)
        return httpx.Response(200, text=TEAMTAILOR_FEED, headers={"etag": 'W/"v1"'})

    monkeypatch.setattr(ats, "_CLIENT", httpx.Client(transport=httpx.MockTransport(teamtailor)))
    jobs, _ = ats.fetch_teamtailor("vardaga")

    assert [(job.title, job.company, job.location) for job in jobs] == [
        ("Undersköterska", "Vardaga", "Västerås, Sweden"), ("Support Agent", "Vardaga", "")]
    assert posting_country(jobs[0].location) == "SE"
    assert (jobs[0].is_remote, jobs[1].is_remote) == (None, True)
    assert parse_date(jobs[0].date_posted) == datetime(2026, 11, 23, 12, 58, 33, tzinfo=UTC)
    assert jobs[0].snippet == "Vi söker en undersköterska." and jobs[0].source == "teamtailor"
    assert ats.fetch_teamtailor("nosuchcompany")[0] is ats.GONE


def test_a_teamtailor_board_is_read_whole_every_run_as_its_tag_does_not_follow_its_jobs(monkeypatch):
    """Teamtailor's feed sends a tag that stays the same when a job is added (one board: the same tag with 7
    jobs, 4, 2 and none, 2026-12-12). Asked "changed since this tag?" it answered "not modified" over new
    jobs, and production held 77% of what its boards listed in 72 hours. A second read finds the job added
    since, under the same tag, and no tag is given back to keep."""
    from services.harvester.sources import ats

    added = TEAMTAILOR_FEED.replace("</channel>", """<item><title>Kock</title>
<link>https://vardaga.teamtailor.com/jobs/3-kock</link><pubDate>Mon, 23 Nov 2026 15:00:00 +0100</pubDate>
<description>Laga mat.</description></item></channel>""")
    feeds = iter([TEAMTAILOR_FEED, added])

    def teamtailor(request: httpx.Request) -> httpx.Response:
        if request.headers.get("if-none-match") == 'W/"same"':
            return httpx.Response(304)
        return httpx.Response(200, text=next(feeds), headers={"etag": 'W/"same"'})

    monkeypatch.setattr(ats, "_CLIENT", httpx.Client(transport=httpx.MockTransport(teamtailor)))
    first, kept = ats.fetch_teamtailor("vardaga")
    again, _ = ats.fetch_teamtailor("vardaga", 'W/"same"')

    assert kept is None
    assert [job.title for job in again] == [*(job.title for job in first), "Kock"]


def test_a_teamtailor_feed_that_cannot_be_read_is_a_board_that_did_not_answer(monkeypatch):
    """Half a feed (a connection cut, an error page) read as a board with nothing open, said nowhere. It is
    raised, so the run asks the board again and counts it among those that did not answer."""
    from xml.etree.ElementTree import ParseError

    from services.harvester.sources import ats

    monkeypatch.setattr(ats, "_CLIENT", httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, text=TEAMTAILOR_FEED[:300]))))
    with pytest.raises(ParseError):
        ats.fetch_teamtailor("vardaga")


# ── the JobLink contract ──────────────────────────────────────────────────────────────────────

def test_a_joblink_maps_onto_a_corpus_row_and_carries_no_user():
    """A source adapter has no access to a user and must not acquire one."""
    row = JobLink(url="https://boards.greenhouse.io/acme/jobs/1", title="Backend Engineer",
                  company="Acme", location="London", source="greenhouse",
                  is_remote=True).as_corpus_row()

    assert row["url"] == "https://boards.greenhouse.io/acme/jobs/1"
    assert row["source"] == "greenhouse" and row["title"] == "Backend Engineer"
    assert row["company"] == "Acme" and row["location"] == "London" and row["is_remote"] is True
    assert not any("user" in key for key in row)


def test_a_joblink_carries_the_posting_metadata_the_feed_card_reads():
    """Both of these were collected and then dropped."""
    row = JobLink(url="https://www.linkedin.com/jobs/view/1", title="Backend Engineer (Remote)",
                  company="Acme", location="London", source="linkedin",
                  date_posted="2026-07-29T08:00:00+00:00", easy_apply=True,
                  is_remote=True).as_corpus_row()

    assert row["posted_at"] is not None and row["posted_at"].year == 2026
    assert row["easy_apply"] is True
    # Classified from what the source gave us; LinkedIn's own pill overwrites it at fetch time.
    assert row["workplace"] == "remote"


# ── company boards that are slow, or that refuse a burst (2026-11-02) ─────────────────────────

def test_a_lever_board_slow_to_answer_is_read_where_other_boards_would_give_up(monkeypatch):
    """Lever answers a board it has not served lately in up to 41 s, measured; at the 15 s every
    board had, each such board failed every pass. Here the "server" takes 20 s."""
    import httpx

    from services.harvester.sources import ats

    def slow_server(request: httpx.Request) -> httpx.Response:
        if request.extensions["timeout"]["read"] < 20:
            raise httpx.ReadTimeout("gave up before the board answered", request=request)
        return httpx.Response(200, json=[{"hostedUrl": "https://jobs.lever.co/acme/1", "text": "Engineer",
                                          "categories": {"location": "Berlin"}, "createdAt": 0}])

    monkeypatch.setattr(ats, "_CLIENT", httpx.Client(transport=httpx.MockTransport(slow_server)))

    jobs, _etag = ats.fetch_lever("acme")
    assert [job.title for job in jobs] == ["Engineer"]
    with pytest.raises(httpx.ReadTimeout):
        ats.fetch_greenhouse("acme")


def test_workable_is_asked_two_boards_at_a_time():
    """Sixteen at once got 490 refusals in 555, and the harvest asked thirty."""
    import threading

    from services.harvester.source_config import build_source_configs
    from services.harvester.sources.ats import gather_ats

    reading, most, lock = 0, 0, threading.Lock()
    two, three, settled = threading.Event(), threading.Event(), threading.Event()

    def fetch(_token, _etag, within=None):
        nonlocal reading, most
        with lock:
            reading += 1
            most = max(most, reading)
            (three if reading > 2 else two if reading == 2 else threading.Event()).set()
        if not settled.is_set():
            # The first two are held until both are being read, then a moment in which a third would come in.
            two.wait(timeout=10)
            three.wait(timeout=0.1)
            settled.set()
        with lock:
            reading -= 1
        return [], None

    cfg = build_source_configs({uuid.uuid4(): {"sections": [{"keywords": ["engineer"]}]}}, env={})["workable"]
    _read(gather_ats(cfg, logging.getLogger("test"), ats="workable", repo=_boards(8), fetch_company=fetch))

    assert most == 2



def test_every_company_board_familys_workers_together_are_no_more_than_the_turns():
    """**A relationship.** The families are read at once and a board is read only in a turn (`ATS_AT_ONCE`).
    Thirty workers each, 192 wanted 120 turns, and a board of a family held to two waited behind the rest: on
    the server Workable took 1.9 s a board where its answer takes 0.17 s, and read 343 of its 3,732 boards in
    the run's share, Personio 279 of 2,435, Recruitee 226 of 1,270 (2026-12-13)."""
    from services.harvester.source_config import ATS_SOURCES, build_source_configs
    from services.harvester.sources.ats import ATS_AT_ONCE, ATS_FAMILY_AT_ONCE

    configs = build_source_configs({uuid.uuid4(): {"sections": [{"keywords": ["engineer"]}]}}, env={})
    workers = {family: int(configs[family].get("concurrency", ATS_FAMILY_AT_ONCE)) for family in ATS_SOURCES}

    assert sum(workers.values()) <= ATS_AT_ONCE, workers
    assert workers["workable"] == workers["personio"] == workers["recruitee"] == 2, "low for their refusals"

def test_just_join_it_is_read_page_by_page_back_to_the_last_full_read(monkeypatch):
    """Its old API answers 503 to everything since 2026-11-01; the site's own one lists newest first,
    a page at a time, read to the first page with nothing since the last full read. A page that fails ends the
    read with what came before it handed over, and the read unfinished. An offer moved up the list again weeks
    after it went up is not new (2026-12-27: 450 of the day's 501 had been)."""
    from datetime import UTC, datetime, timedelta

    import httpx

    from services.harvester.sources import http_apis

    def offer(n: int, hours_ago: float, went_up: float | None = None) -> dict:
        moved, when = ((datetime.now(UTC) - timedelta(hours=hours)).isoformat()
                       for hours in (hours_ago, went_up or hours_ago))
        return {"slug": f"acme-dev-{n}", "title": f"Python Developer {n}", "companyName": "Acme",
                "city": "Kraków", "workplaceType": "remote", "publishedAt": moved, "lastPublishedAt": when,
                "requiredSkills": [{"name": "Python"}], "workingTime": "part_time",
                "employmentTypes": [{"type": "b2b"}]}

    pages = {0: [offer(1, 1), offer(2, 5)], 2: [offer(3, 20), offer(7, 21, went_up=24 * 40)],
             4: [offer(5, 40), offer(6, 50)]}
    asked: list[str] = []

    def api(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        assert request.url.host == "justjoin.it" and request.url.path == "/api/candidate-api/offers"
        start = int(request.url.params["from"])
        return httpx.Response(200, json={"data": pages[start]}) if start in pages else httpx.Response(503)

    monkeypatch.setattr(http_apis, "make_shared_client",
                        lambda **_: httpx.Client(transport=httpx.MockTransport(api)))
    cfg = {"per_page": 2, "max_age_hours": 24}

    links = _read(http_apis.gather_justjoinit(cfg, logging.getLogger("test")))

    assert [link.url.rsplit("-", 1)[1] for link in links] == ["1", "2", "3"], "within 24 hours, newest first"
    assert len(asked) == 3, "the third page had nothing inside the window, so no fourth was asked for"
    assert links[0].is_remote is True and links[0].company == "Acme"
    assert _kinds(links[0]) == ["part_time", "contract"], "its hours, and paid as a business (B2B)"

    pages.pop(2)
    kept: list[JobLink] = []
    with pytest.raises(httpx.HTTPStatusError):
        for batch in http_apis.gather_justjoinit(cfg, logging.getLogger("t")):
            kept += batch
    assert [link.url.rsplit("-", 1)[1] for link in kept] == ["1", "2"], "a failed page keeps the ones before"


def test_arbeitnow_is_read_whole_its_order_being_rough(monkeypatch):
    """Its API's pages are a slice of each of its sites' lists, each newest first only roughly: .com's held 60
    jobs under a day old among older ones, one 0.7 hours old on its 26th page of 27 (2026-12-01). Its sitemaps
    date a job by when it was last looked at, about 500 an hour. So every page is read, three seconds apart
    for its limit, and every job inside the window kept, one listed late too: no page says the rest are
    older."""
    from datetime import UTC, datetime, timedelta

    from libs.corpus.filters import parse_date
    from services.harvester.sources import http_apis

    now = datetime.now(UTC)
    pages = {1: [(1, 0.5), (2, 30)], 2: [(3, 50), (4, 3)], 3: [(5, 0.7)]}
    asked: list[int] = []

    def api(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        asked.append(page)
        return httpx.Response(200, json={"data": [{
            "url": f"https://www.arbeitnow.com/jobs/companies/acme/support-engineer-{n}",
            "title": "Support Engineer", "company_name": "Vinny", "location": "Berlin", "remote": n == 1,
            "description": "<p>Help our customers by email and phone.</p>",
            "job_types": ["Student college", "parttime fixed term"],
            "created_at": int((now - timedelta(hours=hours)).timestamp())} for n, hours in pages[page]],
            "links": {"next": f"/api/job-board-api?page={page + 1}" if page < 3 else None}})

    monkeypatch.setattr(http_apis, "make_shared_client",
                        lambda **_: httpx.Client(transport=httpx.MockTransport(api)))
    slept: list[float] = []
    _count_its_sleeps(monkeypatch, slept)
    cfg = {"since": now - timedelta(hours=1), "max_age_hours": 24}
    jobs = _read(http_apis.gather_arbeitnow(cfg, logging.getLogger("test")))

    assert asked == [1, 2, 3], "every page, whatever the one before held"
    assert [job.url.rsplit("-", 1)[1] for job in jobs] == ["1", "4", "5"], "in the window, wherever listed"
    job = jobs[0]
    assert (job.title, job.company, job.location, job.is_remote) == (
        "Support Engineer", "Vinny", "Berlin", True)
    assert job.snippet == "Help our customers by email and phone."
    assert _kinds(job) == ["part_time", "contract"]
    assert abs(parse_date(job.date_posted) - (now - timedelta(hours=0.5))) < timedelta(seconds=2)
    assert slept == [http_apis.ARBEITNOW_PACE] * 2 and http_apis.ARBEITNOW_PACE >= 3, "at two, refused (429)"


def test_remote_ok_is_read_whole_in_one_request_and_named_as_its_terms_ask(monkeypatch):
    """Its whole board, newest first, in one request. The first item is its terms: a link back to the job on
    Remote OK and its name shown, which a card's "Apply on Remote OK" is."""
    from datetime import UTC, datetime, timedelta

    from libs.corpus.boards import apply_on
    from services.harvester.sources import http_apis

    def job(slug: str, hours_ago: float, location: str = "") -> dict:
        return {"id": slug, "url": f"https://remoteOK.com/remote-jobs/{slug}", "position": "Support Agent",
                "company": "Acme", "location": location, "description": "<p>Answer customers by email.</p>",
                "date": (datetime.now(UTC) - timedelta(hours=hours_ago)).isoformat()}

    asked: list[str] = []

    def api(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return httpx.Response(200, json=[{"legal": "API Terms of Service: Please link back ..."},
                                         job("fresh", 1), job("europe", 3, "Europe"), job("stale", 50)])

    monkeypatch.setattr(http_apis, "make_shared_client",
                        lambda **_: httpx.Client(transport=httpx.MockTransport(api)))

    links = _read(http_apis.gather_remoteok({"max_age_hours": 24}, logging.getLogger("test")))

    assert asked == ["https://remoteok.com/api"]
    assert [link.url.rsplit("/", 1)[1] for link in links] == ["fresh", "europe"]
    assert links[0].location == "Remote" and links[1].location == "Europe"
    assert all(link.is_remote and link.source == "remoteok" for link in links)
    assert apply_on("remoteok") == "Remote OK"


def _reed_site(monkeypatch, search: list[tuple[int, int]], *, sitemap: list[tuple[int, float]],
               rebuilt_hours_ago: float, details: int = 200, sitemaps: int = 200) -> list[str]:
    """Reed: its API's search (`search`: each job's number and how many days ago it is dated, 100 a page),
    its sitemaps (one live-jobs file listing `sitemap`, each job's number and how many hours ago it changed,
    rebuilt `rebuilt_hours_ago`, answering `sitemaps`) and its details API, answering `details`. Its site's
    own pages answer 403, as its Cloudflare answers the server. The addresses asked come back."""
    from datetime import UTC, datetime, timedelta
    from email.utils import format_datetime

    from services.harvester.sources import http_apis

    asked: list[str] = []
    tag = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'

    def day(days_ago: int) -> str:
        return f"{datetime.now(UTC) - timedelta(days=days_ago):%d/%m/%Y}"

    def api(request: httpx.Request, path: str) -> httpx.Response:
        if path == "/api/1.0/search":
            skip, take = int(request.url.params["resultsToSkip"]), int(request.url.params["resultsToTake"])
            return httpx.Response(200, json={"totalResults": len(search), "results": [
                {"jobId": n, "jobTitle": "Support Worker", "employerName": "Acme Care",
                 "locationName": "G11AA", "date": day(days),
                 "jobUrl": f"{http_apis.REED}/jobs/support-worker/{n}",
                 "jobDescription": "Support adults in their own homes..."}
                for n, days in search[skip:skip + take]]})
        if details != 200:
            return httpx.Response(details, text="Forbidden")
        n = int(path.rsplit("/", 1)[1])
        return httpx.Response(200, json={
            "jobId": n, "jobTitle": "Cook & Cleaner", "employerName": "Acme", "locationName": "Leeds",
            "datePosted": "01/12/2026", "jobDescription": "<p>Cook for the residents.</p>",
            "partTime": "True", "fullTime": "False", "contractType": "Temporary",
            "jobUrl": f"{http_apis.REED}/jobs/cook/{n}", "externalUrl": "https://acme.example/apply"})

    def sitemap_file(request: httpx.Request, path: str) -> httpx.Response:
        if sitemaps != 200:
            return httpx.Response(sitemaps, text="Forbidden")
        if path == "/sitemap.xml":
            index = f"<sitemap><loc>{http_apis.REED}/sitemap/live-jobs-1.xml</loc></sitemap>"
            return httpx.Response(200, text=f"<sitemapindex {tag}>{index}</sitemapindex>")
        rebuilt = format_datetime(datetime.now(UTC) - timedelta(hours=rebuilt_hours_ago), usegmt=True)
        # Its job sitemaps name the namespace with "https://", its index with "http://".
        body = "" if request.method == "HEAD" else f"<urlset {tag.replace('http:', 'https:')}>" + "".join(
            f"<url><lastmod>{datetime.now(UTC) - timedelta(hours=hours):%Y-%m-%dT%H:%M:%S.000Z}</lastmod>"
            f"<loc>{http_apis.REED}/jobs/support-worker/{n}</loc></url>"
            for n, hours in sitemap) + "</urlset>"
        return httpx.Response(200, text=body, headers={"last-modified": rebuilt})

    def site(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        asked.append(f"{request.method} {path}")
        if path.startswith("/api/1.0/"):
            return api(request, path)
        if path in {"/sitemap.xml", "/sitemap/live-jobs-1.xml"}:
            return sitemap_file(request, path)
        return httpx.Response(403, text="Forbidden")

    monkeypatch.setattr(http_apis, "REED_PAGE", 2)
    monkeypatch.setattr(http_apis, "REED_DEEPEST", 6)
    monkeypatch.setattr(http_apis, "make_shared_client",
                        lambda **_: httpx.Client(transport=httpx.MockTransport(site)))
    return asked


def test_reed_is_read_from_its_apis_search_as_deep_as_it_reads(monkeypatch):
    """Its site's own list, newest first, read from 2026-12-01, was refused to the server by Cloudflare every
    run (403 at its first page) while it answered the laptop on the same address: nothing was stored from Reed
    for eleven days (2026-12-12). Its API's search, which its key opens, lists in an order of its own, today's
    jobs as deep as 1,800 to 2,000: it is read as deep as it goes, each job dated today or yesterday kept."""
    from datetime import UTC, datetime, timedelta

    from libs.corpus.geo import posting_country
    from services.harvester.sources import http_apis

    asked = _reed_site(monkeypatch, [(1, 0), (2, 5), (3, 1), (4, 0), (5, 9), (6, 0), (7, 0)], sitemap=[],
                       rebuilt_hours_ago=5)
    cfg = {"since": datetime.now(UTC) - timedelta(hours=1), "max_age_hours": 48}
    jobs = _read(http_apis.gather_reed(cfg, logging.getLogger("test")))

    searched = [path for path in asked if path.startswith("GET /api/1.0/search")]
    assert searched == ["GET /api/1.0/search"] * 3, "as deep as it reads, and no deeper"
    assert [job.url.rsplit("/", 1)[1] for job in jobs] == ["1", "3", "4", "6"], "today's and yesterday's"
    assert not [path for path in asked if path.startswith("GET /jobs")], "its walled list is not asked"
    job = jobs[0]
    assert (job.title, job.company, job.location) == ("Support Worker", "Acme Care", "G11AA, United Kingdom")
    assert posting_country(job.location) == "GB" and job.snippet == "", "its text is read from the API after"
    assert job.date_posted == f"{datetime.now(UTC):%Y-%m-%d}"


def test_reeds_sitemaps_bring_each_job_the_search_did_not_once_they_are_rebuilt(monkeypatch):
    """The safety net behind the search: every job Reed has open, in sitemaps rebuilt about twice a day. After
    a rebuild, a job changed inside the window that is not stored is read whole from Reed's details API, its
    pages being as walled as its list; one stored, or one outside the window, is not asked for."""
    from datetime import UTC, datetime, timedelta

    from services.harvester.sources import http_apis

    asked = _reed_site(monkeypatch, [], sitemap=[(7, 0.5), (8, 60), (9, 1)], rebuilt_hours_ago=0.2)
    cfg = {"since": datetime.now(UTC) - timedelta(hours=1), "max_age_hours": 48,
           "stored": lambda urls: {url for url in urls if url.endswith("/9")}}
    jobs = _read(http_apis.gather_reed(cfg, logging.getLogger("test")))

    assert [path for path in asked if path.startswith("GET /api/1.0/jobs/")] == ["GET /api/1.0/jobs/7"]
    (job,) = jobs
    assert (job.url, job.title, job.company, job.location) == (
        f"{http_apis.REED}/jobs/support-worker/7", "Cook & Cleaner", "Acme", "Leeds, United Kingdom")
    assert job.snippet == "Cook for the residents." and job.date_posted == "2026-12-01"
    assert job.application_url == "https://acme.example/apply"
    assert _kinds(job) == ["part_time", "contract"], "part-time and temporary, as its details say"


@pytest.mark.parametrize("walled", ["details", "sitemaps"])
def test_a_refusal_ends_reeds_safety_net_and_not_its_read_and_asks_no_more(monkeypatch, caplog, walled):
    """Every job behind the first a site refused was asked anyway, each refused in turn, which kept its
    limit on for hours (2026-12-01): the first refusal ends the net, its API's or its sitemaps' walled as its
    list is. It ends the net only: the search's read stands, so the next run starts from it. Ending the read
    with it, every run read the whole list again and was refused again in the same net (39,946 pages,
    2026-12-07)."""
    from datetime import UTC, datetime, timedelta

    from services.harvester.sources import http_apis

    asked = _reed_site(monkeypatch, [(1, 0)], sitemap=[(n, 0.5) for n in range(10, 40)],
                       rebuilt_hours_ago=0.2, **{walled: 403})
    cfg = {"since": datetime.now(UTC) - timedelta(hours=1), "max_age_hours": 48}
    with caplog.at_level(logging.WARNING):
        jobs = _read(http_apis.gather_reed(cfg, logging.getLogger("test")))

    assert [job.url.rsplit("/", 1)[1] for job in jobs] == ["1"], "the search's job, the read ended well"
    assert len([path for path in asked if path.startswith("GET /api/1.0/jobs/")]) <= 1, "one refused, no more"
    said = [record.getMessage() for record in caplog.records]
    assert any("net stopped" in line and "403" in line for line in said)


def test_reeds_safety_net_reads_its_newest_missing_jobs_and_no_more_than_a_runs_share(monkeypatch):
    """A net of every job changed since a long stoppage was too many for one run, and the next began it again
    (2026-12-07): it reads the newest changed first, `REED_NET_MOST` a run."""
    from datetime import UTC, datetime, timedelta

    from services.harvester.sources import http_apis

    monkeypatch.setattr(http_apis, "REED_NET_MOST", 3)
    asked = _reed_site(monkeypatch, [], sitemap=[(n, n / 10) for n in range(10, 20)], rebuilt_hours_ago=0.2)
    cfg = {"since": datetime.now(UTC) - timedelta(hours=1), "max_age_hours": 48}
    _read(http_apis.gather_reed(cfg, logging.getLogger("test")))

    assert [path for path in asked if path.startswith("GET /api/1.0/jobs/")] == [
        f"GET /api/1.0/jobs/{n}" for n in (10, 11, 12)], "the three changed last"


def test_teaching_vacancies_is_read_newest_first_back_to_the_day_of_the_last_full_read(monkeypatch):
    """England's school jobs, the Department for Education's open API: 100 a page, newest first, each a
    schema.org JobPosting with its whole text (6,370 on 2026-11-23, its first two pages that day's). A date
    has no time, so the walk reads back to the start of the last full read's day, and ends at the first page
    with nothing from then; what it read inside the window is kept, yesterday's too."""
    from datetime import UTC, datetime, timedelta

    from libs.corpus.geo import posting_country
    from services.harvester.sources import http_apis

    def job(n: int, days_ago: int) -> dict:
        return {"url": f"https://teaching-vacancies.service.gov.uk/jobs/teacher-{n}",
                "title": "Science Teacher", "description": "<p>Teach science to Key Stage 3 and 4.</p>",
                "datePosted": (datetime.now(UTC).date() - timedelta(days=days_ago)).isoformat(),
                "hiringOrganization": {"name": "Harris Academy"},
                "employmentType": ["PART_TIME", "TEMPORARY"],
                "jobLocation": {"address": {"addressLocality": "Royal Leamington Spa"}}}

    pages = {1: [job(1, 0), job(2, 0)], 2: [job(3, 1), job(4, 9)], 3: [job(5, 0)]}
    asked: list[int] = []

    def api(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/jobs.json"
        asked.append(int(request.url.params["page"]))
        return httpx.Response(200, json={"data": pages[asked[-1]], "meta": {"totalPages": 64}})

    monkeypatch.setattr(http_apis, "TEACHING_PAGE", 2)
    monkeypatch.setattr(http_apis, "make_shared_client",
                        lambda **_: httpx.Client(transport=httpx.MockTransport(api)))

    cfg = {"since": datetime.now(UTC), "max_age_hours": 48}
    links = _read(http_apis.gather_teachingvacancies(cfg, logging.getLogger("t")))

    assert asked == [1, 2], "the second page had nothing from today, so no third was asked for"
    assert [link.url.rsplit("-", 1)[1] for link in links] == ["1", "2", "3"]
    assert (links[0].company, links[0].location) == ("Harris Academy", "Royal Leamington Spa, United Kingdom")
    assert posting_country(links[0].location) == "GB"
    assert links[0].snippet == "Teach science to Key Stage 3 and 4."
    assert _kinds(links[0]) == ["part_time", "contract"]


def test_each_boards_key_goes_to_its_own_api_and_nowhere_else(monkeypatch):
    """Reed takes its key as a basic-auth user name, NAV its token as a bearer. Added where every client is
    built, so the page reader can ask each one's API without holding a key, and sent to no other site, the
    boards' own pages included."""
    import base64

    from services.harvester.fetch import make_shared_client

    heard: dict[str, str | None] = {}

    def record(request: httpx.Request) -> httpx.Response:
        heard[str(request.url)] = request.headers.get("Authorization")
        return httpx.Response(200)

    monkeypatch.setenv("REED_API_KEY", "a-reed-key")
    monkeypatch.setenv("NAV_API_TOKEN", "a-nav-token")
    with make_shared_client(transport=httpx.MockTransport(record)) as client:
        for url in ("https://www.reed.co.uk/api/1.0/jobs/1", "https://www.reed.co.uk/jobs/a/1",
                    "https://pam-stilling-feed.nav.no/api/v1/feed", "https://arbeidsplassen.nav.no/stillinger",
                    "https://example.com/api/1.0/jobs/1"):
            client.get(url)

    basic = "Basic " + base64.b64encode(b"a-reed-key:").decode()
    assert heard == {"https://www.reed.co.uk/api/1.0/jobs/1": basic, "https://www.reed.co.uk/jobs/a/1": None,
                     "https://pam-stilling-feed.nav.no/api/v1/feed": "Bearer a-nav-token",
                     "https://arbeidsplassen.nav.no/stillinger": None,
                     "https://example.com/api/1.0/jobs/1": None}


def test_nav_is_read_from_what_changed_inside_the_window_a_withdrawn_ad_passed_on_closed(monkeypatch):
    """NAV's official feed of Norway's job ads: everything changed since a moment (If-Modified-Since), page
    after page (86 changes in two hours of a Monday afternoon, 76 live; 2026-11-23). A withdrawn ad is passed
    on closed, as NAV's terms ask that it leave at once; a live one's text is read from its entry after. Each
    change is an entry, so an ad changed twice is listed twice (75 entries for 65 ads in two hours, measured
    live 2026-11-23): it is passed on once, as it stands last, or one withdrawn after it went up stays up."""
    from libs.corpus.geo import posting_country
    from services.harvester.sources import http_apis

    def entry(uuid: str, status: str) -> dict:
        return {"url": f"/api/v1/feedentry/{uuid}", "_feed_entry": {
            "uuid": uuid, "status": status, "title": "Sjåfør", "businessName": "Arnesen Transport",
            "municipal": "SØR-VARANGER", "sistEndret": "2026-11-23T15:38:16+01:00"}}

    pages = {"/api/v1/feed": {"items": [entry("a" * 36, "ACTIVE"), entry("b" * 36, "INACTIVE")],
                              "next_url": "/api/v1/feed/next"},
             "/api/v1/feed/next": {"items": [entry("a" * 36, "INACTIVE"), entry("c" * 36, "ACTIVE")],
                                   "next_url": "/api/v1/feed/last"},
             "/api/v1/feed/last": {"items": [], "next_url": "/api/v1/feed/last"}}
    asked: list[tuple[str, str | None]] = []

    def feed(request: httpx.Request) -> httpx.Response:
        asked.append((request.url.path, request.headers.get("If-Modified-Since")))
        return httpx.Response(200, json=pages[request.url.path])

    monkeypatch.setattr(http_apis, "make_shared_client",
                        lambda **_: httpx.Client(transport=httpx.MockTransport(feed)))

    links = _read(http_apis.gather_nav({"max_age_hours": 2}, logging.getLogger("test")))

    assert [path for path, _since in asked] == ["/api/v1/feed", "/api/v1/feed/next", "/api/v1/feed/last"]
    assert asked[0][1] and asked[0][1].endswith("GMT"), "the first page is asked from the moment"
    assert asked[1][1] is None, "the next page's address carries its own place"
    assert [(link.url.rsplit("/", 1)[1][:1], link.closed) for link in links] == [
        ("a", True), ("b", True), ("c", False)], "an ad listed twice is passed on once, as it stands last"
    assert (links[2].company, links[2].location) == ("Arnesen Transport", "Sør-Varanger, Norway")
    assert posting_country(links[2].location) == "NO" and links[2].snippet == ""


def test_feina_activa_reads_catalonias_offers_inside_the_window_with_their_whole_text(monkeypatch):
    """Catalonia's public employment service (the SOC) publishes every offer in one XML file made as it is
    asked, in two lists, its board's and its offices', each dated without a time (4,949 offers, 116 dated
    that day by 17:00; 2026-11-23). One inside the window is passed on with its parts, in order, as its
    text, and its town in Spain as it is said ("Albi, L'" is L'Albi); an older one, or one no longer
    published, is not."""
    from datetime import UTC, datetime, timedelta

    from libs.corpus.geo import posting_country
    from services.harvester.sources import http_apis

    today, old = (f"{datetime.now(UTC) - timedelta(days=days):%d/%m/%Y}" for days in (0, 10))

    def ad(ad_id: str, day: str, town: str = "CALELLA", status: str = "PUBLISHED") -> str:
        return (f"<ad><id>{ad_id}</id><url>https://feinaactiva.gencat.cat/search/offers/detail/{ad_id}</url>"
                "<title>CAMBRER/A MENJADOR</title>"
                "<content>Retirar platos de las mesas, servir bebidas.</content>"
                "<company>Empresa de restauració</company><experience>Experiència 0 anys.</experience>"
                "<requirements>anglès (parlat Baix, escrit Baix)</requirements><studies></studies>"
                "<contract>Contracte laboral temporal (2 mesos)</contract>"
                "<workingHours>Jornada completa</workingHours>"
                f"<date>{day}</date>"
                f"<city>{town}</city><region>BARCELONA</region><status>{status}</status></ad>")

    board = f"{ad('FA1', today)}{ad('FA2', old)}{ad('FA3', today, status='CLOSED')}"
    offices = ad("0920", today, town="ALBI, L&apos;")
    body = f"<ofertes><feinaactiva>{board}</feinaactiva><sicas>{offices}</sicas></ofertes>"
    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(lambda _request: httpx.Response(200, text=body))))

    links = _read(http_apis.gather_feinaactiva({"max_age_hours": 48}, logging.getLogger("test")))

    assert [link.url.rsplit("/", 1)[1] for link in links] == ["FA1", "0920"]
    assert links[0].snippet.split("\n\n") == [
        "Retirar platos de las mesas, servir bebidas.", "Experiència 0 anys.",
        "anglès (parlat Baix, escrit Baix)", "Contracte laboral temporal (2 mesos)", "Jornada completa",
    ], "its parts in order, with contract and hours: half the thin offers were not thin with them"
    assert (links[0].company, links[0].location, links[1].location) == (
        "Empresa de restauració", "Calella, Spain", "L'Albi, Spain")
    assert posting_country(links[0].location) == "ES"

    assert links[0].date_posted == f"{datetime.now(UTC):%Y-%m-%d}", "the day it went up, in ISO"
    assert _kinds(links[0]) == ["full_time", "contract"], "a temporary contract (2 months), full days"

def test_platsbanken_reads_what_went_up_inside_the_window_in_stockholm_time(monkeypatch):
    """Sweden's public employment service (JobTech's JobSearch, ads under CC0): what went up in the window's
    minutes, newest first, 100 a page until a short one. Its times are Stockholm's, written without an offset
    (an ad read at 19:51 UTC said 20:36, 2026-11-22): read as UTC, it would look an hour younger."""
    from datetime import UTC, datetime

    from libs.corpus.filters import parse_date
    from libs.corpus.geo import posting_country
    from services.harvester.sources import http_apis

    def ad(n: int) -> dict:
        return {"webpage_url": f"https://arbetsformedlingen.se/platsbanken/annonser/{n}",
                "headline": "Undersköterska", "employer": {"name": "Vara kommun"},
                "workplace_address": {"municipality": "Vara", "country": "Sverige"},
                "publication_date": "2026-11-22T20:36:58",
                "description": {"text": "Vi söker en undersköterska.\nHeltid, dagtid."},
                "working_hours_type": {"label": "Deltid"}, "employment_type": {"label": "Vanlig anställning"},
                "duration": {"label": "3 månader \u2013 upp till 6 månader"},
                "application_details": {"url": f"https://jobs.example.se/apply/{n}" if n % 2 else None}}

    asked: list[dict] = []

    def api(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "jobsearch.api.jobtechdev.se" and request.url.path == "/search"
        asked.append(dict(request.url.params))
        offset = int(request.url.params["offset"])
        count = 100 if offset == 0 else 1
        return httpx.Response(200, json={"hits": [ad(n) for n in range(offset, offset + count)]})

    monkeypatch.setattr(http_apis, "make_shared_client",
                        lambda **_: httpx.Client(transport=httpx.MockTransport(api)))

    links = _read(http_apis.gather_platsbanken({"max_age_hours": 2}, logging.getLogger("test")))

    assert [(each["offset"], each["published-after"], each["sort"]) for each in asked] == [
        ("0", "120", "pubdate-desc"), ("100", "120", "pubdate-desc")], "a short page ends the walk"
    assert len(links) == 101
    one = links[1]
    assert (one.title, one.company, one.source) == ("Undersköterska", "Vara kommun", "platsbanken")
    assert parse_date(one.date_posted) == datetime(2026, 11, 22, 19, 36, 58, tzinfo=UTC)
    assert posting_country(one.location) == "SE", "kept for the people who picked Sweden"
    assert one.application_url == "https://jobs.example.se/apply/1" and links[0].application_url is None
    assert one.snippet == "Vi söker en undersköterska.\nHeltid, dagtid."
    assert _kinds(one) == ["part_time", "contract"], "its fields over what its text says"


def test_czechias_labour_office_is_read_from_each_days_file_not_read_yet_however_late_it_came(monkeypatch):
    """MPSV writes a file of each day's changes to the labour office's ads, late, and after the time it says
    it was written. Every run asks for each day of its window with the ETag of the copy it last read: one read
    already answers 304, one not made yet 404, and one never read comes whole whatever its time, its tag kept
    once its jobs are stored; a day past the window is forgotten (2026-12-07: nothing was read from 2 to 5
    December when the files were asked as changed since our own last run). A new ad in the window is passed on
    with its own text,
    its pay and hours, its town and the moment it went up in Prague; a withdrawn one closed; one its employer
    asked not to publish, one too short to be shown and one from before the window are not; and its contact
    people never are (2026-12-02)."""
    from datetime import UTC, datetime, timedelta

    from libs.corpus.filters import parse_date
    from libs.corpus.geo import posting_country
    from libs.corpus.repository import MIN_DESCRIPTION
    from services.harvester.sources import http_apis

    prague = http_apis._PRAGUE
    now = datetime.now(prague)
    since = datetime.now(UTC) - timedelta(hours=3)
    went_up = (now - timedelta(hours=2)).replace(tzinfo=None, microsecond=0)
    text = "Jsme rodinná firma s tradicí. Hledáme svářeče do výroby ohýbaných trubek a profilů. " * 2

    def ad(number: int, kind: str = "novy", words: str = text, published: str = "ano",
           inserted: datetime = went_up) -> dict:
        workplace = {"nazev": "RONELT s.r.o. - Výpusta 656", "email": "petra@ronelt.cz",
                     "telefon": "608744722", "adresa": {"obec": {"id": "Obec/500011"}}}
        return {"portalId": number, "datumVlozeni": f"{inserted:%Y-%m-%d}T00:00:00.000Z",
                "datumZmeny": f"{went_up:%Y-%m-%dT%H:%M:%S}.000Z",
                "typZmenyOpenData": {"id": f"TypyZmenOpenData/{kind}"},
                "zverejnovat": {"id": f"ZverejnovatVpm/{published}"},
                "pozadovanaProfese": {"cs": "SVÁŘEČ MIG/MAG"},
                "zamestnavatel": {"nazev": "RONELT s.r.o.", "ico": "14011298"},
                "upresnujiciInformace": {"cs": words}, "mesicniMzdaOd": 35000, "mesicniMzdaDo": 45000,
                "typMzdy": {"id": "TypMzdy/mesic"}, "pocetHodinTydne": 40,
                "pracovnePravniVztahy": [{"id": "PracovnepravniVztah/zkraceny"}],
                "terminUkonceniPracovnihoPomeru": "2027-06-30",
                "urlAdresa": "https://ronelt.cz/kariera/",
                "vyhodyVolnehoMista": [{"popis": "Náborový příspěvek 50 000 Kč"}],
                "mistoVykonuPrace": {"pracoviste": [workplace]},
                "prvniKontaktSeZamestnavatelem": {"komuSeHlasit": {"jmeno": "Petra", "prijmeni": "Bastlová",
                                                                   "email": "petra@ronelt.cz"}}}

    today, yesterday, earlier = (f"{now - timedelta(days=back):%Y-%m-%d}" for back in (0, 1, 2))
    files = {today: [ad(1), ad(2, kind="zruseny"), ad(3, published="ne"), ad(4, words="Pomocné práce."),
                     ad(5, inserted=went_up - timedelta(days=30))],
             yesterday: [ad(7)], earlier: [ad(6)]}
    tags = {yesterday: '"read"', "2020-01-01": '"old"'}
    asked: list[tuple[str, str | None]] = []
    kept: list[tuple] = []

    def site(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/ciselniky/obce.json"):
            town = {"id": "Obec/500011", "nazev": {"cs": "Želechovice nad Dřevnicí"}}
            return httpx.Response(200, json={"polozky": [town]})
        day = path.rsplit("-prirustek-", 1)[1].removesuffix(".json")
        asked.append((day, request.headers.get("if-none-match")))
        if day in tags and request.headers.get("if-none-match") == tags[day]:
            return httpx.Response(304)
        if day in files:
            return httpx.Response(200, json={"polozky": files[day]}, headers={"etag": f'"{day}"'})
        return httpx.Response(404)

    monkeypatch.setattr(http_apis, "make_shared_client",
                        lambda **_: httpx.Client(transport=httpx.MockTransport(site)))
    cfg = {"since": since, "max_age_hours": 96, "validators": (lambda: dict(tags), kept.extend)}
    links = _read(http_apis.gather_uradprace(cfg, logging.getLogger("test")))

    assert len(asked) == 5 and asked[-1][0] == today, "today and each of the four days before it"
    assert dict(asked)[yesterday] == '"read"' and dict(asked)[today] is None, "its own copy's tag, or none"
    page = "https://up.gov.cz/volna-mista-v-cr#/volna-mista-detail/"
    assert [(link.url, link.closed) for link in links] == [
        (f"{page}6", False), (f"{page}1", False), (f"{page}2", True)], "the older file never read, read now"
    assert kept == [("2020-01-01", None, False), (earlier, f'"{earlier}"', True), (today, f'"{today}"', True)]
    job = links[1]
    assert (job.title, job.company, job.location, job.application_url) == (
        "SVÁŘEČ MIG/MAG", "RONELT s.r.o.", "Želechovice nad Dřevnicí, Czechia", "https://ronelt.cz/kariera/")
    assert posting_country(job.location) == "CZ"
    assert job.snippet.startswith(text.strip()) and len(job.snippet) >= MIN_DESCRIPTION
    assert "Mzda: 35 000 \u2013 45 000 CZK měsíčně. Úvazek: 40 hodin týdně." in job.snippet
    assert "Náborový příspěvek" in job.snippet
    assert not any(contact in job.snippet for contact in ("petra@", "608744722", "Bastlová"))
    assert parse_date(job.date_posted) == went_up.replace(tzinfo=prague)
    assert _kinds(job) == ["part_time", "contract"], "a shortened week, until a date"


def test_germanys_job_search_is_read_back_to_the_last_full_read_and_each_new_job_read_whole(monkeypatch):
    """The Bundesagentur's list is newest change first: it is read back to the last full read, and each job
    first published inside the window and not held is read from its details, its markdown taken off; a
    change to an older job and a job held already are not read (2026-12-02). Dated by the moment it changed,
    the day it went up: also in the hour after midnight there, when UTC's day is still the one before, and
    the job was dated by its day alone (and this test failed, every night from midnight to one;
    2026-12-24)."""
    from datetime import datetime, timedelta

    from libs.corpus.filters import parse_date
    from services.harvester.sources import http_apis

    berlin = http_apis._BERLIN
    now = datetime.now(berlin).replace(hour=0, minute=30, second=0, microsecond=0, tzinfo=None)
    today = f"{now:%Y-%m-%d}"

    def job(ref: str, changed: datetime, first: str = today) -> dict:
        return {"referenznummer": ref, "stellenangebotsTitel": "Bauzeichner (m/w/d)",
                "firma": "blue-ing. GmbH",
                "aenderungsdatum": f"{changed:%Y-%m-%dT%H:%M:%S}.000", "datumErsteVeroeffentlichung": first,
                "stellenlokationen": [{"adresse": {"ort": "Berlin", "land": "DEUTSCHLAND"}}]}

    pages = {1: [job("10000-1-S", now), job("10000-2-S", now, first="2026-01-05"), job("10000-3-S", now)],
             2: [job("10000-4-S", now - timedelta(hours=5))]}
    asked: list[str] = []

    dropped: list[str] = []

    def api(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-api-key"] == "jobboerse-jobsuche"
        if "/jobdetails/" in request.url.path and not dropped:
            dropped.append(request.url.path)
            raise httpx.RemoteProtocolError("Server disconnected", request=request)
        if "/jobdetails/" in request.url.path:
            asked.append(request.url.path.rsplit("/", 1)[1])
            text = "### Ihre Aufgaben\n**Pläne** zeichnen."
            return httpx.Response(200, json={
                "stellenangebotsBeschreibung": text, "arbeitszeitVollzeit": False,
                "arbeitszeitTeilzeitVormittag": True, "vertragsdauer": "BEFRISTET"})
        return httpx.Response(200, json={"ergebnisliste": pages.get(int(request.url.params["page"]), [])})

    monkeypatch.setattr(http_apis, "make_shared_client", lambda **kw: httpx.Client(
        headers=kw.get("headers"), transport=httpx.MockTransport(api)))
    held = "https://www.arbeitsagentur.de/jobsuche/jobdetail/10000-3-S"
    cfg = {"since": now.replace(tzinfo=berlin) - timedelta(hours=1), "max_age_hours": 48,
           "stored": lambda urls: {held} & set(urls)}
    jobs = _read(http_apis.gather_arbeitsagentur(cfg, logging.getLogger("test")))

    assert [job.url.rsplit("/", 1)[1] for job in jobs] == ["10000-1-S"]
    assert asked == ["MTAwMDAtMS1T"], "only the new job's details, its number in base64"
    assert len(dropped) == 1, "a dropped connection asked once more"
    one = jobs[0]
    assert (one.title, one.company, one.location) == (
        "Bauzeichner (m/w/d)", "blue-ing. GmbH", "Berlin, Germany")
    assert one.snippet == "Ihre Aufgaben\nPläne zeichnen."
    assert _kinds(one) == ["part_time", "contract"], "Teilzeit, befristet"
    assert parse_date(one.date_posted) == now.replace(tzinfo=berlin)


def test_croatias_seasonal_ads_are_read_whole_from_their_last_import_and_from_no_later_one(monkeypatch):
    """Croatia's job board answers nobody since 2026-12-10 and its system ends; the employment service's
    seasonal site still shows the ads it last took in (2026-12-28). Each is read from its page with the
    employer, town and requirements its JSON-LD leaves out, and without the employer's contact. An import
    gives the addresses out again, so an ad of a later one is not kept: its link would open another's."""
    from libs.corpus.filters import parse_date
    from libs.corpus.geo import posting_country
    from libs.settings import Snapshot, freshness_hours

    base = "https://sezonski.hzz.hr"
    duties = "Spremanje i čišćenje hotelskih soba u skladu sa standardima. " * 4

    def ad(imported: str) -> str:
        return (f'<meta property="article:modified_time" content="{imported}T07:34:59+00:00" />'
                '<script type="application/ld+json">{"@type": "JobPosting", "title": "SOBAR\\/SOBARICA", '
                '"datePosted": "2026-12-17T00:00:00+01:00", "description": "Opis", '
                '"employmentType": ["TEMPORARY"], "hiringOrganization": {"name": ""}, '
                '"jobLocation": {"@type": "Place", "address": "RABAC"}}</script>'
                '<div class="job-detail-description"><h3 class="title">Radno mjesto</h3>'
                "<div><strong>Lokacija:</strong> <span>RABAC</span></div>"
                "<div><strong>Smještaj:</strong> <span>Zajednički smještaj</span></div>"
                '<h3 class="title">Poslodavac</h3><div><strong>Poslodavac:</strong> '
                "<span>Hoteli &amp; More d.d.</span></div>"
                "<div><strong>Kontakt:</strong><ul><li>Email: ana@hoteli.hr</li></ul></div>"
                '<h3 class="title">Posloprimac</h3><div><strong>Radno iskustvo:</strong> Nije potrebno</div>'
                f'<h3 class=" title">Ostale informacije</h3><p>{duties}</p></div><div class="sharebox-job">')

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/job_listing-sitemap.xml":
            return httpx.Response(200, text=_urlset([
                (f"{base}/sezonski-poslovi/", _ago(1)), (f"{base}/sezonski-posao/sobar-10/", _ago(24 * 6)),
                (f"{base}/sezonski-posao/sobar-11/", _ago(1))]))
        return httpx.Response(200, text=ad("2027-01-20" if "sobar-11" in request.url.path else "2026-12-23"))

    asked = _sitemap_read(monkeypatch, site)
    jobs = _read(REGISTRY["hzz"].adapter({"max_age_hours": freshness_hours(Snapshot(), "hzz")},
                                         logging.getLogger("test")))

    assert not any(url.endswith("/sezonski-poslovi/") for url in asked), "the list of them all is no ad"
    assert [job.url for job in jobs] == [f"{base}/sezonski-posao/sobar-10/"]
    job = jobs[0]
    assert (job.title, job.company) == ("SOBAR/SOBARICA", "Hoteli & More d.d.")
    assert job.location == "Rabac, Croatia"
    assert posting_country(job.location) == "HR"
    assert duties.strip() in job.snippet and "Zajednički smještaj" in job.snippet
    assert "Nije potrebno" in job.snippet
    assert "ana@" not in job.snippet and "Kontakt" not in job.snippet
    assert f"{parse_date(job.date_posted):%Y-%m}" == "2026-12", "the day it went up, not its import's"


def test_net_empregos_is_read_from_its_feed_alone_each_job_in_its_window_not_held(monkeypatch):
    """Net-Empregos' feed holds its 1,000 newest jobs, each with its company, zone and the start of its offer:
    the whole feed is read each run, and each job in the window not held is passed on with that text, and its
    page is never asked, as after about seventy pages it shows a sign-in instead (2026-12-02). One held
    already, one too short to be shown and one past the window are not. One in a zone abroad is in the
    country its title names, not in Portugal (2026-12-14)."""
    from datetime import UTC, datetime, timedelta
    from email.utils import format_datetime

    from services.harvester.sources import http_apis

    now = datetime.now(UTC)
    offer = "Recepcionista de SPA, a part-time ou a tempo inteiro. Simpatia e responsabilidade contam. " * 3

    def item(number: int, when: datetime, words: str = offer, zone="Porto", title="Recepção de SPA") -> str:
        return (f"<item><title>{title}</title><dc:creator>Confidencial</dc:creator>"
                f"<link>https://www.net-empregos.com/{number}/recepcao/</link>"
                "<description>&lt;b&gt;Empresa: &lt;/b&gt;Confidencial&lt;br&gt;"
                f"&lt;b&gt;Zona: &lt;/b&gt;{zone}&lt;br&gt;&lt;b&gt;Descrição: &lt;/b&gt;{words}"
                "</description>"
                f"<pubDate>{format_datetime(when, usegmt=True)}</pubDate></item>")

    feed = ('<rss xmlns:dc="http://purl.org/dc/elements/1.1/"><channel>'
            f"{item(1, now - timedelta(minutes=20))}{item(2, now - timedelta(hours=5))}"
            f"{item(3, now - timedelta(minutes=10), words='Part-time.')}{item(4, now - timedelta(hours=1))}"
            f"{item(5, now - timedelta(days=3))}"
            f"{item(6, now, zone='Outros Locais - Estrangeiro', title='Soldador - Holanda')}</channel></rss>")
    asked: list[str] = []

    def site(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return httpx.Response(200, text=feed)

    monkeypatch.setattr(http_apis, "make_shared_client",
                        lambda **_: httpx.Client(transport=httpx.MockTransport(site)))
    held = {"https://www.net-empregos.com/4/recepcao/"}
    cfg = {"since": now - timedelta(minutes=30), "max_age_hours": 48, "stored": lambda urls: held & set(urls)}
    jobs = _read(http_apis.gather_netempregos(cfg, logging.getLogger("test")))

    assert asked == ["/rss.asp"], "its feed alone"
    assert [job.url.split("/")[3] for job in jobs] == ["1", "2", "6"], "the whole window, not the last read's"
    one = jobs[0]
    assert (one.title, one.company, one.location) == ("Recepção de SPA", "Confidencial", "Porto, Portugal")
    assert jobs[2].location == "Netherlands"
    assert offer.strip() in one.snippet and "Zona: Porto" in one.snippet


def test_nhs_jobs_is_read_newest_first_from_its_feed_alone_its_text_with_its_facts(monkeypatch):
    """NHS Jobs' feed cuts each advert's text to 153 characters, and its pages' terms forbid copying them: a
    job's text is the cut and its facts, its pay with the period its size says, its contract and its closing
    date, and its page is never asked; one still too short is not kept; the list is read back to the last full
    read (2026-12-07)."""
    from datetime import UTC, datetime, timedelta

    from libs.corpus.filters import parse_date
    from libs.corpus.geo import posting_country
    from services.harvester.sources import http_apis

    now = datetime.now(UTC).replace(microsecond=0, tzinfo=None)
    cut = ("Right to work: we actively promote diversity and inclusion. This role may be eligible for "
           "sponsorship under the Skilled Worker route. We recommend tha...")

    def vacancy(ref: str, hours: float, salary: str = "£32073.00 to £39043.00", words: str = cut,
                kind: str = "Permanent") -> str:
        posted = f"{now - timedelta(hours=hours):%Y-%m-%dT%H:%M:%S}.581746258"
        return (f"<vacancyDetails><id>{ref}</id><title>Porter</title><description>{words}</description>"
                f"<employer>Leeds Teaching Hospitals</employer><type>{kind}</type>"
                f"<salary>{salary}</salary><closeDate>2026-12-21</closeDate><postDate>{posted}</postDate>"
                f"<url>https://beta.jobs.nhs.uk/candidate/jobadvert/{ref}</url>"
                "<locations><location>Leeds, LS9 7TA</location></locations></vacancyDetails>")

    pages = {1: vacancy("A1", 0.2) + vacancy("A2", 0.3, salary="£12.50 to £13.80")
             + vacancy("A3", 0.4, "", "x"), 2: vacancy("A4", 9, kind="Fixed-Term") + vacancy("A5", 60)}
    # Its lists by working pattern: A1 offered both ways.
    patterns = {"full-time": vacancy("A1", 0.2) + vacancy("A4", 9),
                "part-time": vacancy("A1", 0.2) + vacancy("A2", 0.3)}
    asked: list[str] = []

    def feed(request: httpx.Request) -> httpx.Response:
        pattern, number = request.url.params.get("workingPattern"), int(request.url.params["page"])
        asked.append(f"{request.url.path} {pattern or 'every job'} {number}")
        body = (patterns[pattern] if number == 1 else "") if pattern else pages.get(number, "")
        return httpx.Response(200, text=f"<nhsJobs>{body}</nhsJobs>")

    monkeypatch.setattr(http_apis, "NHS_PAGE", 3)
    monkeypatch.setattr(http_apis, "make_shared_client",
                        lambda **_: httpx.Client(transport=httpx.MockTransport(feed)))
    cfg = {"since": datetime.now(UTC) - timedelta(hours=1), "max_age_hours": 48}
    jobs = _read(http_apis.gather_nhsjobs(cfg, logging.getLogger("test")))

    assert asked == [f"/api/v1/search_xml {each}" for each in (
        "full-time 1", "part-time 1", "every job 1", "every job 2")], "its feed, to the last read"
    assert [job.url.rsplit("/", 1)[1] for job in jobs] == ["A1", "A2", "A4"], "not the short one, nor the old"
    one, two = jobs[:2]
    assert (one.title, one.company, one.location) == (
        "Porter", "Leeds Teaching Hospitals", "Leeds, United Kingdom")
    assert posting_country(one.location) == "GB"
    assert one.snippet.startswith(cut)
    assert "Salary: £32,073 to £39,043 a year. Contract: Permanent. Closes 2026-12-21." in one.snippet
    assert "Salary: £12.50 to £13.80 an hour." in two.snippet
    assert [_kinds(job) for job in jobs] == [
        ["full_time", "part_time"], ["part_time"], ["full_time", "contract"]], "its lists' hours, its type"
    went_up = now - timedelta(hours=0.2) + timedelta(microseconds=581746)
    assert parse_date(one.date_posted) == went_up.replace(tzinfo=UTC)


def _france_travail(monkeypatch, lists: dict[str, list[dict]], *, page: int, depth: int) -> list[dict]:
    """France Travail's job list answering from `lists`, the whole country's under "" and a region's under
    its code, `page` offers a request and none past its `depth`th, as its own does; what it was asked, in
    order."""
    import json

    from services.harvester.sources import http_apis

    asked: list[dict] = []

    def site(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        asked.append(body)
        first, last = map(int, body["range"].split("-"))
        if first >= depth:
            return httpx.Response(500, json={"message": "Erreur externe au composant"})
        region = (body.get("lieux") or [{"code": "R"}])[0]["code"][:-1]
        return httpx.Response(200, json={"listeOffres": lists.get(region, [])[first:last + 1]})

    monkeypatch.setattr(http_apis, "FRANCE_TRAVAIL_PAGE", page)
    monkeypatch.setattr(http_apis, "FRANCE_TRAVAIL_DEPTH", depth)
    monkeypatch.setattr(http_apis.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(http_apis, "make_shared_client",
                        lambda **_: httpx.Client(transport=httpx.MockTransport(site)))
    return asked


def _offer(ref: str, hours: float, **fields) -> dict:
    """One of France Travail's offers, made `hours` ago: its time is Paris's, written without an offset."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    made = datetime.now(ZoneInfo("Europe/Paris")).replace(tzinfo=None) - timedelta(hours=hours)
    text = "Nous recherchons un serveur ou une serveuse pour notre restaurant du centre-ville. " * 3
    return {"idOffre": ref, "intituleOffre": "Serveur / Serveuse (H/F)", "nomEntreprise": "LE GRAND CAFE",
            "description": text, "dateCreationIso": made.isoformat(timespec="milliseconds"),
            "lieuTravailCommuneLib": "Bordeaux", "lieuTravailDepartementLib": "Gironde",
            "typeContratLibLong": "CDI", "dureeTravailLibConverti": "Temps plein", **fields}


def test_france_travail_is_read_newest_first_each_offer_whole_back_to_the_last_full_read(monkeypatch):
    """France Travail's own offers, from the list its site's search page reads (open: no key, no sign-in):
    newest first by when each was made, each with its whole text, back to the last full read and no further;
    its partner boards' offers not asked for; an offer too short to be shown passed over (2026-12-12)."""
    from datetime import UTC, datetime, timedelta

    from libs.corpus.filters import parse_date
    from libs.corpus.geo import posting_place
    from services.harvester.sources import http_apis

    now = datetime.now(UTC)
    lists = {"": [
        _offer("217AAA1", 0.1, salaireLib="Mensuel de 2130.0 Euros à 2300.0 Euros",
               dureeTravailLib="39H/semaine\nTravail le samedi"),
        _offer("217AAA2", 0.2, lieuTravailCommuneLib=None, typeContratLibLong="CDD - 6 Mois",
               dureeTravailLibConverti="Temps partiel", nomEntreprise=None),
        _offer("217AAA3", 0.3, description="Serveur."), _offer("217AAA4", 5),
        _offer("217AAA5", 6), _offer("217AAA6", 7)]}
    asked = _france_travail(monkeypatch, lists, page=2, depth=1000)
    cfg = {"since": now - timedelta(hours=1), "max_age_hours": 24}
    jobs = _read(http_apis.gather_francetravail(cfg, logging.getLogger("test")))

    assert [body["range"] for body in asked] == ["0-1", "2-3", "4-5"], "to the first page with nothing since"
    assert all(body["tri"] == 1 and body["offresPartenaires"] is False and "lieux" not in body
               for body in asked)
    assert [job.url.rsplit("/", 1)[1] for job in jobs] == ["217AAA1", "217AAA2", "217AAA4", "217AAA5",
                                                           "217AAA6"], "not the short one"
    one, two = jobs[:2]
    assert one.url == "https://candidat.francetravail.fr/offres/recherche/detail/217AAA1"
    assert (one.title, one.company, one.source) == (
        "Serveur / Serveuse (H/F)", "LE GRAND CAFE", "francetravail")
    assert posting_place(one.location) == ("FR", "Bordeaux")
    assert (two.location, two.company) == ("Gironde, France", ""), "its département where it names no town"
    assert one.snippet.startswith("Nous recherchons un serveur") and one.snippet.endswith(
        "Salaire : Mensuel de 2130.0 Euros à 2300.0 Euros. Contrat : CDI. "
        "Durée du travail : 39H/semaine Travail le samedi.")
    assert [_kinds(job) for job in jobs[:2]] == [["full_time"], ["part_time", "contract"]]
    assert abs(parse_date(one.date_posted) - (now - timedelta(hours=0.1))) < timedelta(seconds=2), \
        "Paris's time"


def test_france_travail_reads_each_regions_list_where_the_whole_countrys_ends_before_the_last_read(
        monkeypatch, caplog):
    """Its list reads no further than its 1,050th offer, an hour or two of a weekday. After a stoppage, or
    on a first read, the last full read is further back than that: each region's own list reaches as far
    again, so it is read too, every offer once, and a region whose list still ends short is said
    (2026-12-12)."""
    from datetime import UTC, datetime, timedelta

    from services.harvester.sources import http_apis

    rhone = [_offer("R1", 0.1), _offer("R2", 3), _offer("R3", 4), _offer("R4", 5)]
    paris = [_offer("P1", 0.2), _offer("P2", 2), _offer("P3", 30)]
    lists = {"": [rhone[0], paris[0], paris[1], rhone[1], rhone[2], rhone[3], paris[2]],
             "84": rhone, "11": paris}
    asked = _france_travail(monkeypatch, lists, page=2, depth=2)
    monkeypatch.setattr(http_apis, "FRANCE_TRAVAIL_REGIONS", ("84", "11"))
    cfg = {"since": datetime.now(UTC) - timedelta(hours=12), "max_age_hours": 24}
    with caplog.at_level(logging.WARNING):
        jobs = _read(http_apis.gather_francetravail(cfg, logging.getLogger("test")))

    assert [(body["range"], (body.get("lieux") or [{}])[0].get("code")) for body in asked] == [
        ("0-1", None), ("0-1", "84R"), ("0-1", "11R")], "the country's list, then each region's"
    assert sorted(job.url.rsplit("/", 1)[1] for job in jobs) == ["P1", "P2", "R1", "R2"], "each once"
    assert "the lists of 2 region(s) end before the last full read" in caplog.text


def test_france_travails_refusal_ends_its_read_unfinished(monkeypatch):
    """A refusal is not the end of its list: the read is left unfinished, so the run says so and the next one
    reads back past it."""
    from datetime import UTC, datetime, timedelta

    from services.harvester.sources import http_apis
    from services.harvester.sources.base import Unfinished

    monkeypatch.setattr(http_apis.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(429))))
    with pytest.raises(Unfinished):
        _read(http_apis.gather_francetravail({"since": datetime.now(UTC) - timedelta(hours=1)},
                                             logging.getLogger("test")))


def test_englands_apprenticeships_are_read_newest_first_with_their_whole_text_by_their_key(monkeypatch):
    """The Department for Education's Display Advert API, by the key the owner makes: newest first, each with
    its whole text, back to the last full read (2026-12-07)."""
    from datetime import UTC, datetime, timedelta

    from services.harvester.sources import http_apis

    now = datetime.now(UTC)
    monkeypatch.setenv("APPRENTICESHIPS_API_KEY", "the-key")
    monkeypatch.setattr(http_apis, "APPRENTICESHIPS_PAGE", 2)

    def ad(ref: str, hours: float) -> dict:
        whole = "<p>Wire new homes with a qualified electrician.</p>" * 5
        return {"vacancyReference": ref, "title": "Electrical installation apprentice",
                "employerName": "Sparks Ltd",
                "postedDate": f"{now - timedelta(hours=hours):%Y-%m-%dT%H:%M:%S}Z",
                "description": "Short.", "fullDescription": whole,
                "vacancyUrl": f"https://www.findapprenticeship.service.gov.uk/apprenticeship/{ref}",
                "applicationUrl": "https://sparks.example/apply",
                "addresses": [{"addressLine1": "Unit 5", "addressLine3": "Coventry", "postcode": "CV1 2AB"}]}

    pages = {1: [ad("VAC1", 0.2), ad("VAC2", 0.5)], 2: [ad("VAC3", 9), ad("VAC4", 60)]}
    asked: list[httpx.Request] = []

    def api(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(200, json={"vacancies": pages.get(int(request.url.params["PageNumber"]), [])})

    monkeypatch.setattr(http_apis, "make_shared_client", lambda **kw: httpx.Client(
        headers=kw.get("headers"), transport=httpx.MockTransport(api)))
    cfg = {"since": now - timedelta(hours=1), "max_age_hours": 48}
    jobs = _read(http_apis.gather_apprenticeships(cfg, logging.getLogger("test")))

    assert [job.url.rsplit("/", 1)[1] for job in jobs] == ["VAC1", "VAC2", "VAC3"], "inside the window"
    first = asked[0]
    assert (first.headers["ocp-apim-subscription-key"], first.headers["x-version"]) == ("the-key", "2")
    assert (first.url.params["Sort"], first.url.params["IncludeDetails"]) == ("AgeDesc", "true")
    assert len(asked) == 2, "to the first page with nothing since the last full read"
    job = jobs[0]
    assert job.snippet.startswith("Wire new homes with a qualified electrician.")
    assert (job.location, job.application_url) == (
        "Coventry, United Kingdom", "https://sparks.example/apply")

def test_a_job_carries_its_companys_own_name_where_the_board_does_not_say_it(monkeypatch):
    """Ashby and Lever name no company, so cards read "Openai" and "Elevenlabs". The name the board was
    stored with fills it; a board found from a link has its address in words. SmartRecruiters says
    its name, and that is the one used, not the identifier in its address ("BoschGroup")."""
    import httpx

    from services.harvester.sources import ats

    class Boards:
        def live_tokens(self, _ats):
            return ["openai", "acme-robotics"]

        def etags(self, _ats):
            return {}

        def names(self, _ats):
            return {"openai": "OpenAI"}

        def record_polls(self, *_args, **_kwargs):
            pass

        def record_asked(self, *_args, **_kwargs):
            pass

    def fetch(token, _etag, within=None):
        return [JobLink(url=f"https://jobs.ashbyhq.com/{token}/1", title="Engineer", source="ashby")], None

    links = _read(ats.gather_ats({"posted_within_hours": 72}, logging.getLogger("test"), ats="ashby",
                                 repo=Boards(), fetch_company=fetch))
    assert sorted(link.company for link in links) == ["Acme Robotics", "OpenAI"]

    def smartrecruiters(_request: httpx.Request) -> httpx.Response:
        posting = {"id": "1", "name": "Engineer", "location": {"city": "Stuttgart", "country": "de"},
                   "company": {"identifier": "BoschGroup", "name": "Bosch Group"}}
        return httpx.Response(200, json={"content": [posting]})

    monkeypatch.setattr(ats, "_CLIENT", httpx.Client(transport=httpx.MockTransport(smartrecruiters)))
    jobs, _ = ats.fetch_smartrecruiters("BoschGroup")
    assert [job.company for job in jobs] == ["Bosch Group"]


# ── each board's text, laid out as it laid it out (2026-11-03) ────────────────────────────────

def test_a_lever_job_is_kept_whole_its_lists_as_lists(monkeypatch):
    """`descriptionPlain` is Lever's opening paragraph alone: what the job asks for, in `lists`, and the
    closing were never kept, and its `&nbsp;` lines were stored as they were."""
    import httpx

    from services.harvester.sources import ats

    posting = {"hostedUrl": "https://jobs.lever.co/acme/1", "text": "Engineer", "createdAt": 0,
               "categories": {"location": "Paris"},
               "descriptionPlain": "We build things.\n\u00a0\n",
               "description": "<div><span>We build things.</span></div><div><br></div>",
               "lists": [{"text": "What you will do", "content": "<li>Ship the ledger</li><li>Own it</li>"},
                         {"text": "What you bring", "content": "<li>Python &amp; Postgres</li>"}],
               "additional": "<div><b>Why join</b></div><div>Good people.</div>"}
    monkeypatch.setattr(ats, "_CLIENT", httpx.Client(transport=httpx.MockTransport(
        lambda _request: httpx.Response(200, json=[posting]))))

    (job,), _etag = ats.fetch_lever("acme")

    assert job.snippet == ("We build things.\n\nWhat you will do\n\n• Ship the ledger\n• Own it\n\n"
                           "What you bring\n\n• Python & Postgres\n\nWhy join\n\nGood people.")


def test_an_ashby_jobs_lists_are_lists_not_a_paragraph_each(monkeypatch):
    import httpx

    from services.harvester.sources import ats

    job = {"jobUrl": "https://jobs.ashbyhq.com/acme/1", "title": "Engineer", "location": "London",
           "descriptionPlain": "About the role\n\n - Ship it\n\n - Own it",
           "descriptionHtml": "<p><strong>About the role</strong></p>"
                              "<ul><li>Ship it</li><li>Own it</li></ul>"}
    monkeypatch.setattr(ats, "_CLIENT", httpx.Client(transport=httpx.MockTransport(
        lambda _request: httpx.Response(200, json={"jobs": [job]}))))

    (link,), _etag = ats.fetch_ashby("acme")

    assert link.snippet == "About the role\n\n• Ship it\n• Own it"


def test_a_workable_jobs_text_comes_with_its_boards_list(monkeypatch):
    """Workable's job pages are a script that draws the job, holding its title alone, so every Workable job
    was stored without its text and shown to nobody: all 9 of the dev copy's (2026-12-13). Its list sends each
    job's whole text, description, requirements and benefits, when asked (`details=true`), as fast as
    without."""
    from libs.corpus.repository import MIN_DESCRIPTION
    from services.harvester.sources import ats

    def answer(request):
        job = {"url": "https://apply.workable.com/j/ABC123", "title": "Engineer", "department": "R&D"}
        if request.url.params.get("details") == "true":
            job["description"] = "<p>We build bridges.</p>" + "<p>You will plan and build them.</p>" * 10
        return httpx.Response(200, json={"name": "Acme", "jobs": [job]})
    monkeypatch.setattr(ats, "_CLIENT", httpx.Client(transport=httpx.MockTransport(answer)))

    (link,), _etag = ats.fetch_workable("acme")

    assert link.snippet.startswith("We build bridges.") and len(link.snippet) >= MIN_DESCRIPTION


@pytest.mark.parametrize(("fetch", "answer", "kinds"), [
    # The fields a company adds to its jobs, by their names; Workday's words, as several companies sync them.
    ("fetch_greenhouse", {"jobs": [{"absolute_url": "https://acme.example/1", "title": "Engineer",
                                    "metadata": [
        {"name": "Time Type", "value": "Part time"},
        {"name": "Worker Sub - Type", "value": "Fixed Term (Fixed Term)"},
        {"name": "Workplace Type", "value": "Hybrid"}]}]}, ["part_time", "contract"]),
    ("fetch_ashby", {"jobs": [{"jobUrl": "https://acme.example/1", "title": "Engineer",
                               "employmentType": "PartTime"}]}, ["part_time"]),
    ("fetch_lever", [{"hostedUrl": "https://acme.example/1", "text": "Engineer", "createdAt": 0,
                      "categories": {"commitment": "Fixed-term"}}], ["full_time", "contract"]),
    ("fetch_smartrecruiters", {"content": [{"id": "1", "name": "Engineer",
                                            "typeOfEmployment": {"id": "part-time", "label": "Part-time"}}]},
     ["part_time"]),
    ("fetch_recruitee", {"offers": [{"careers_url": "https://acme.example/1", "title": "Engineer",
                                     "employment_type_code": "parttime_fixed_term"}]},
     ["part_time", "contract"]),
    ("fetch_breezy", [{"url": "https://acme.example/1", "name": "Engineer",
                       "type": {"id": "contract", "name": "Contract"}}], ["full_time", "contract"]),
    ("fetch_personio", "<workzag-jobs><position><id>1</id><name>Engineer</name>"
                       "<employmentType>freelance</employmentType><schedule>part-time</schedule>"
                       "</position></workzag-jobs>", ["part_time", "contract"]),
    ("fetch_workable", {"name": "Acme", "jobs": [{"url": "https://acme.example/1", "title": "Engineer",
                                                  "employment_type": "Part-time"}]}, ["part_time"]),
])
def test_what_a_company_board_says_of_a_jobs_hours_and_term_is_what_it_is_stored_as(
        monkeypatch, fetch, answer, kinds):
    """Each board's own field for it, read before the job's text is (owner, 2026-12-09: full-time, part-time
    and contract jobs told apart on every board)."""
    from services.harvester.sources import ats

    monkeypatch.setattr(ats, "_CLIENT", httpx.Client(transport=httpx.MockTransport(
        lambda _request: httpx.Response(200, text=answer) if isinstance(answer, str)
        else httpx.Response(200, json=answer))))

    (job,), _etag = getattr(ats, fetch)("acme")

    assert _kinds(job) == kinds


def test_a_jobicy_job_is_kept_whole_not_its_teaser(monkeypatch):
    """The 150-character excerpt counted as described (past `MIN_DESCRIPTION`), so it was never read in
    full: every Jobicy card ended "industry leaders&hellip;"."""
    from datetime import UTC, datetime

    import httpx

    from services.harvester.sources import http_apis

    job = {"url": "https://jobicy.com/jobs/1-engineer", "jobTitle": "Go Engineer", "companyName": "Canonical",
           "jobGeo": "Anywhere", "pubDate": datetime.now(UTC).isoformat(),
           "jobExcerpt": "Canonical is a leading provider&hellip;", "jobType": ["Part-Time"],
           "jobDescription": "<p>Canonical is a leading provider of open source software.</p>"
                             "<ul><li>Go</li></ul>"}
    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(lambda _request: httpx.Response(200, json={"jobs": [job]}))))

    (link,) = _read(http_apis.gather_jobicy({"max_age_hours": 24}, logging.getLogger("test")))

    assert link.snippet == "Canonical is a leading provider of open source software.\n\n• Go"
    assert _kinds(link) == ["part_time"]


def test_web3career_is_read_from_the_list_inside_its_answer_each_job_at_its_apply_address(monkeypatch):
    """web3.career's answer is a list holding two strings and then the jobs' list, its dates in more than one
    form, and its terms ask that a job be linked at its `apply_url` (2026-12-12, from its documentation)."""
    from datetime import UTC, datetime, timedelta
    from email.utils import format_datetime

    import httpx

    from services.harvester.sources import http_apis

    now = datetime.now(UTC).replace(microsecond=0)
    jobs = [{"title": "Solidity Engineer", "company": "Parity", "location": "Berlin, Germany",
             "remote": False, "url": "https://web3.career/solidity-engineer-parity/101",
             "apply_url": "https://web3.career/solidity-engineer-parity/101?utm_source=api",
             "description": "<p>Write <strong>contracts</strong>.</p>",
             "date_epoch": int(now.timestamp()) - 3600},
            {"title": "Community Manager", "company": "Aave", "location": "Remote", "remote": True,
             "url": "https://web3.career/community-manager-aave/102",
             "apply_url": "https://web3.career/community-manager-aave/102?utm_source=api",
             "postedAt": (now - timedelta(hours=2)).isoformat()},
            {"title": "Analyst", "company": "Kraken", "location": "Dublin, Ireland",
             "url": "https://web3.career/analyst-kraken/103",
             "apply_url": "https://web3.career/analyst-kraken/103?utm_source=api",
             "date": format_datetime(now - timedelta(hours=3), usegmt=True)},
            {"title": "Old", "company": "Gone", "location": "Paris, France", "apply_url": "https://web3.career/o/9",
             "postedAt": (now - timedelta(days=3)).isoformat()}]
    asked: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(200, json=["Web3 Jobs API", "Link to jobs with apply_url", jobs])

    monkeypatch.setenv("WEB3CAREER_TOKEN", "t0ken")
    monkeypatch.setattr(http_apis, "make_shared_client",
                        lambda **_: httpx.Client(transport=httpx.MockTransport(answer)))

    links = _read(http_apis.gather_web3career({"max_age_hours": 24}, logging.getLogger("test")))

    assert [link.url for link in links] == [job["apply_url"] for job in jobs[:3]], "the three of the last day"
    assert [datetime.fromisoformat(link.date_posted) for link in links] == [
        now - timedelta(hours=hours) for hours in (1, 2, 3)]
    assert (links[0].company, links[0].location, links[0].snippet) == (
        "Parity", "Berlin, Germany", "Write contracts.")
    assert [link.is_remote for link in links] == [None, True, None]
    assert (asked[0].url.params["token"], asked[0].url.params["limit"]) == ("t0ken", "100")



@pytest.mark.parametrize("answer", [["Web3 Jobs API", "Your token is waiting to be approved"],
                                    ["Web3 Jobs API", "Link to jobs with apply_url", []]])
def test_web3career_stops_with_what_its_answer_said_when_it_holds_no_jobs(monkeypatch, answer):
    """Its newest 100 of about 104,000 jobs are never none. An answer without them, a message in their place
    or an empty list, was read as a board with nothing new: web3.career had stored no job ever, its read
    ending well every run (production, 2026-12-13)."""
    import httpx

    from services.harvester.sources import http_apis

    monkeypatch.setenv("WEB3CAREER_TOKEN", "t0ken")
    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=answer))))

    with pytest.raises(RuntimeError, match="no jobs") as stopped:
        _read(http_apis.gather_web3career({"max_age_hours": 24}, logging.getLogger("test")))
    assert answer[1] in str(stopped.value), "Admin says what its answer said"

def test_web3career_says_which_rule_took_every_job_of_an_answer_it_keeps_none_of(monkeypatch, caplog):
    """web3.career listed none on every run, its answer holding jobs and nothing saying why (production,
    2026-12-14). Its warning says how many were older than its window, its newest, and a date as it wrote it,
    so the server's log tells a slow board from a date read wrong."""
    import httpx

    from services.harvester.sources import http_apis

    jobs = [{"title": "Analyst", "apply_url": f"https://web3.career/a/{n}",
             "postedAt": f"2026-11-0{n}T09:00:00Z"} for n in (1, 2)]
    monkeypatch.setenv("WEB3CAREER_TOKEN", "t0ken")
    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=["Web3 Jobs API", "", jobs]))))

    assert _read(http_apis.gather_web3career({"max_age_hours": 24}, logging.getLogger("test"))) == []
    said = [record.getMessage() for record in caplog.records if record.levelname == "WARNING"]
    assert len(said) == 1
    assert all(part in said[0] for part in (" 2 older", "2026-11-02T09:00", "2026-11-01T09:00:00Z"))


def test_web3career_keeps_the_jobs_its_api_gives_a_day_and_a_half_late(monkeypatch):
    """Its API gives a job a day or more after the site lists it: the newest of its 100 was 37 hours old at
    18:45 UTC on 2026-12-14, while the site showed four from 4 to 18 hours old. The window the platform gave
    it, a day, kept none of them on any run since it was added (production, 2026-12-12 to 12-14)."""
    from datetime import UTC, datetime, timedelta

    from libs.settings import Snapshot, freshness_hours
    from services.harvester.source_config import build_source_configs
    from services.harvester.sources import http_apis

    now = datetime.now(UTC)
    jobs = [{"title": "Analyst", "location": "Remote", "apply_url": f"https://web3.career/a/{hours}",
             "date_epoch": int((now - timedelta(hours=hours)).timestamp())} for hours in (37, 50, 100)]
    monkeypatch.setenv("WEB3CAREER_TOKEN", "t0ken")
    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=["Web3 Jobs API", "", jobs]))))
    # Its window as the harvester asks it (`source_configs_for`), nothing set in Admin, as in production.
    window = {"web3career": freshness_hours(Snapshot(), "web3career")}
    cfg = build_source_configs({uuid.uuid4(): {"sections": [{"locations": ["london"]}]}}, freshness=window)

    links = _read(http_apis.gather_web3career(cfg["web3career"], logging.getLogger("test")))

    assert [link.url for link in links] == ["https://web3.career/a/37", "https://web3.career/a/50"]


# ── one set of headers (2026-11-03) ───────────────────────────────────────────────────────────

def test_an_adapter_adds_to_the_page_headers_rather_than_replacing_them():
    """`headers=` used to throw the shared ones away, so adapters wrote out a User-Agent of their own,
    and Adzuna, passing only an `Accept`, went out as `python-httpx`."""
    from libs.corpus.postings import PAGE_HEADERS
    from services.harvester.fetch import make_shared_client

    with make_shared_client(headers={"Accept": "application/json"}) as client:
        assert client.headers["User-Agent"] == PAGE_HEADERS["User-Agent"]
        assert client.headers["Accept"] == "application/json"


def test_a_user_agent_is_written_in_one_place():
    """Five were written out across the services. Profession's feed was the one that must not look like a
    browser (it answered one with a 500 page, 2026-11-03); its sitemaps and pages, read since 2026-12-01,
    answer the shared one."""
    root = HARVESTER.parents[1]
    written = {path.relative_to(root).as_posix() for base in ("libs", "services")
               for path in (root / base).rglob("*.py")
               if "__pycache__" not in path.parts
               and re.search(r"[\"']User-Agent[\"']\s*:", path.read_text(encoding="utf-8"))}
    assert written == {"libs/corpus/postings.py"}


# ── every board read whole; the words are matched here (2026-11-03, 2026-11-04) ────────────────

def _feed_job(name: str, request) -> httpx.Response:
    """One "Registered Nurse" job, posted an hour ago, in the shape each feed answers with."""
    from datetime import UTC, datetime, timedelta

    posted = datetime.now(UTC) - timedelta(hours=1)
    page = dict(request.url.params).get("page", "1")
    url = f"https://example.com/{name}/nurse-{page}"
    if name == "jobicy":
        return httpx.Response(200, json={"jobs": [{
            "url": url, "jobTitle": "Registered Nurse", "companyName": "Mercy", "jobGeo": "USA",
            "pubDate": posted.isoformat(), "jobDescription": "<p>Ward nursing, nights.</p>"}]})
    return httpx.Response(200, json=[{
        "url": url, "title": "Registered Nurse", "company_name": "Mercy", "location": "Remote",
        "pub_date": posted.isoformat(), "description": "<p>Ward nursing, nights.</p>"}])


def _feed(monkeypatch, name: str, requests: list):
    from services.harvester.sources import http_apis

    def answer(request):
        requests.append(request)
        return _feed_job(name, request)

    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(answer)))
    return getattr(http_apis, f"gather_{name}")


@pytest.mark.parametrize("name", ["jobicy", "workingnomads"])
def test_a_feed_keeps_a_job_nobody_has_a_word_for_yet(monkeypatch, name):
    """The word added tomorrow finds today's jobs: a feed no longer drops what today's words miss.
    A Jobicy job only open in the USA is kept too: where it may be done is each person's countries'
    to judge, not a list of regions the first account wanted."""
    from services.harvester.source_config import build_source_configs

    cfg = build_source_configs({uuid.uuid4(): {"sections": [{"keywords": ["software engineer"]}]}},
                               env={})[name]
    links = _read(_feed(monkeypatch, name, [])(cfg, logging.getLogger("test")))
    assert [link.title for link in links][:1] == ["Registered Nurse"]


PROFESSION_AD = """<html><head><script type="application/ld+json">
{"@context": "https://schema.org", "@graph": [
{"@type": "Organization", "name": "Profession.hu"},
{"@type": "JobPosting", "title": "Gépészmérnök / gyártástechnológus", "datePosted": "2026-11-25",
 "hiringOrganization": {"@type": "Organization", "name": "HM ARZENÁL Zrt."},
 "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": "Nyírtelek"}},
 "description":
   "<p>Főbb feladatok: gyártási és gyártástechnológiai folyamatok tervezése, fejlesztése.</p>\
<ul><li>Gépészmérnöki végzettség</li></ul>"}
]}</script></head><body><div class="my-auto classificationType">
<span class="bullet-wrapper">Részmunkaidő</span>
<span class="bullet-wrapper">Kötött munkarend</span>
<span class="bullet-wrapper">Alkalmazotti jogviszony</span>
</div></body></html>"""


def _ago(hours: float) -> str:
    from datetime import UTC, datetime, timedelta

    return (datetime.now(UTC) - timedelta(hours=hours)).isoformat()


def _urlset(entries: list[tuple[str, str]]) -> str:
    """A sitemap of pages, each with when it last changed."""
    return ('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(
        f"<url><loc>{url}</loc><lastmod>{at}</lastmod></url>" for url, at in entries) + "</urlset>")


def _index(files: list[str]) -> str:
    """An index of sitemaps."""
    return ('<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(
        f"<sitemap><loc>{file}</loc></sitemap>" for file in files) + "</sitemapindex>")


def _job_page(title: str, *, town: str = "Wien", country: str = "AT", posted: str = "2026-11-25",
              more: str = "") -> str:
    """A job's page with its schema.org JobPosting."""
    return (f'<html><head><script type="application/ld+json">{{"@type": "JobPosting", "title": "{title}", '
            f'"datePosted": "{posted}", "hiringOrganization": {{"name": "Firma GmbH"}}, '
            f'"jobLocation": {{"address": {{"addressLocality": "{town}", "addressCountry": "{country}"}}}}, '
            f'"description": "<p>{"Was du tust. " * 12}</p>"{more}}}</script></head></html>')


def _sitemap_read(monkeypatch, site) -> list[str]:
    """Every board's client answered by `site`; the addresses asked come back, in order."""
    from services.harvester.sources import http_apis

    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return site(request)

    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(answer)))
    return asked


def test_profession_lists_every_ad_and_reads_each_new_one_from_its_own_page(monkeypatch):
    """Its RSS feed held its 15 newest ads, four minutes of a weekday morning, read every fifteen: the
    platform held 61% of the ads Profession listed, none with its company, and an engineer's job at HM Arzenál
    never arrived (2026-12-01). Its sitemaps list every ad with when it last changed. An ad dated inside the
    window, not stored and not read at that date before is read from its page, with its company and town;
    one stored, one read at that date already, one dated before the window, one gone before its page was read
    and a field unchanged since its copy last read are not. One edited is listed again at the moment of the
    edit, and keeps the day its page says it went up."""
    from libs.corpus.geo import posting_country

    base = "https://www.profession.hu"
    ads = {"gepeszmernok-hm-arzenal-zrt-nyirtelek-3059176": _ago(0.1), "stored-1": _ago(0.2),
           "hibrid-welder-2": _ago(0.15), "withdrawn-gone": _ago(0.1), "welder-expired": _ago(0.1),
           "read-already-3": _ago(2), "welder-edited-4": _ago(0.1), "a-day-and-more-5": _ago(30)}
    labor = f"{base}/sitemap-listings-labor-hu.xml"

    def site(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/sitemap-listings-index-hu.xml":
            return httpx.Response(200, text=_index([f"{base}/sitemap-listings-engineering-hu.xml", labor]))
        if path == "/sitemap-listings-labor-hu.xml":
            return httpx.Response(304 if request.headers.get("if-none-match") == '"labor-1"' else 200,
                                  text=_urlset([(f"{base}/allas/labor-ad-9", _ago(0.1))]))
        if path == "/sitemap-listings-engineering-hu.xml":
            return httpx.Response(200, headers={"ETag": '"engineering-7"'},
                                  text=_urlset([(f"{base}/allas/{ad}", at) for ad, at in ads.items()]))
        if path.endswith("-gone"):
            return httpx.Response(404)
        if path.endswith("-expired"):
            return httpx.Response(301, headers={"Location": f"{base}/allasok/hegeszto/1,1,0,0,1"})
        ad = path.rsplit("/", 1)[1]
        day = "2026-11-25" if "edited" in ad else ads[ad][:10]
        return httpx.Response(200, text=PROFESSION_AD.replace('"datePosted": "2026-11-25"',
                                                              f'"datePosted": "{day}"'))

    asked = _sitemap_read(monkeypatch, site)
    kept: list[tuple] = []
    cfg = {"max_age_hours": 24, "stored": lambda urls: {url for url in urls if "stored" in url},
           "validators": (lambda: {labor: '"labor-1"', f"{base}/allas/read-already-3": ads["read-already-3"]},
                          kept.extend)}

    jobs = _read(REGISTRY["profession"].adapter(cfg, logging.getLogger("test")))

    assert sorted(url.rsplit("/", 1)[1] for url in asked if "/allas/" in url) == [
        "gepeszmernok-hm-arzenal-zrt-nyirtelek-3059176", "hibrid-welder-2", "welder-edited-4",
        "welder-expired", "withdrawn-gone"], "unchanged, stored, read already or before the window: not asked"
    assert not any("labor-ad" in url or "hegeszto" in url for url in asked)
    by_number = {job.url.rsplit("-", 1)[1]: job for job in jobs}
    assert sorted(by_number) == ["2", "3059176", "4"]
    job = by_number["3059176"]
    assert (job.title, job.company, job.location) == (
        "Gépészmérnök / gyártástechnológus", "HM ARZENÁL Zrt.", "Nyírtelek, Hungary")
    assert posting_country(job.location) == "HU" and job.source == "profession"
    assert job.snippet.startswith("Főbb feladatok") and job.snippet.endswith("\n\n• Gépészmérnöki végzettség")
    assert job.date_posted[11:19], "dated by its sitemap, to the second"
    assert by_number["4"].date_posted == "2026-11-25", "edited today, it went up on the day its page says"
    assert _kinds(job) == ["part_time"], "the box beside it: its JSON-LD says only that it is employment"
    assert (f"{base}/sitemap-listings-engineering-hu.xml", '"engineering-7"', True) in kept
    assert (f"{base}/allas/withdrawn-gone", ads["withdrawn-gone"], True) in kept, "a gone ad: not asked again"


def test_jobbird_reads_its_newest_jobs_whatever_its_older_sitemaps_dated_anew(monkeypatch):
    """Jobbird keeps its jobs 5,000 a sitemap in the order of their numbers, the newest last. One morning it
    dated some 90,000 older ones anew, two to four weeks old by their numbers, and those were read first while
    4,021 of the 4,199 on its newest sitemap waited (2026-12-16). Its newest three are read, and the older
    ones are not asked for."""
    from dataclasses import replace

    from services.harvester.sources import http_apis

    base = "https://www.jobbird.com/nl"
    files = [f"{base}/sitemaps/jobs.xml?page={n}" for n in range(1, 6)]
    files.append(f"{base}/sitemaps/jobs.xml?closed=1&amp;page=1")

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/nl/sitemaps/index.xml":
            return httpx.Response(200, text=_index(files))
        if request.url.path == "/nl/sitemaps/jobs.xml":
            number = request.url.params["page"]
            return httpx.Response(200, text=_urlset([(f"{base}/vacature/{number}-verkoper", _ago(0.5))]))
        return httpx.Response(200, text=_job_page("Verkoper", town="Utrecht", country="NL"))

    asked = _sitemap_read(monkeypatch, site)
    board = replace(http_apis.SITEMAP_BOARDS["jobbird"], pause=0)

    jobs = _read(http_apis.sitemap_board(board, {"max_age_hours": 48}, logging.getLogger("test")))

    assert sorted(job.url.rsplit("/", 1)[1] for job in jobs) == ["3-verkoper", "4-verkoper", "5-verkoper"]
    assert not any("page=1" in url or "page=2" in url for url in asked), "its older sitemaps not asked for"


def test_a_board_read_from_its_sitemaps_reads_each_listing_once_a_date_however_late_its_sitemap(monkeypatch):
    """karriere.at's sitemap is made once a day, each job listed at the moment it went up, up to a day before
    (2026-12-12): read as changed since the last full read, a run would take none of them. Each listing dated
    inside the window is read from its page once. One its page stores under another board's posting (a twin),
    which is never stored under this address, is remembered and not read again every run; one whose page
    does not answer is read the next run; and the sitemap, unchanged since its copy last read, is not read
    again."""
    base = "https://www.karriere.at"
    listing = {"went-up-yesterday-1": _ago(20), "twin-2": _ago(5), "no-answer-3": _ago(6),
               "two-days-4": _ago(40), "too-old-5": _ago(60)}
    failing = {"no-answer-3"}

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/static/sitemaps/"):
            if request.headers.get("if-none-match") == '"day-1"':
                return httpx.Response(304)
            return httpx.Response(200, headers={"ETag": '"day-1"'}, text=_urlset(
                [(f"{base}/jobs/{name}", at) for name, at in listing.items()]))
        name = request.url.path.rsplit("/", 1)[1]
        return httpx.Response(500) if name in failing else httpx.Response(200, text=_job_page(name))

    asked = _sitemap_read(monkeypatch, site)
    stored: set[str] = set()
    remembered: dict[str, str] = {}

    def run() -> list[str]:
        def keep(marks):
            for key, value, alive in marks:
                remembered.update({key: value}) if alive else remembered.pop(key, None)

        cfg = {"max_age_hours": 48, "stored": lambda urls: {url for url in urls if url in stored},
               "validators": (lambda: dict(remembered), keep)}
        del asked[:]
        for batch in REGISTRY["karriere"].adapter(cfg, logging.getLogger("test")):
            # Stored, all but the twin: the run turns that one away as another board's posting.
            stored.update(job.url for job in batch if "twin" not in job.url)
        return [url.rsplit("/", 1)[1] for url in asked if "/jobs/" in url]

    assert sorted(run()) == ["no-answer-3", "twin-2", "two-days-4", "went-up-yesterday-1"]
    failing.clear()
    assert run() == ["no-answer-3"], "the twin is not read again, the page that did not answer is"
    assert run() == [], "the sitemap unchanged since: not read"
    assert {f"{base}/static/sitemaps/sitemap-jobs-https.xml", f"{base}/jobs/twin-2"} <= set(remembered)
    assert not {f"{base}/jobs/went-up-yesterday-1", f"{base}/jobs/two-days-4"} & set(remembered), (
        "a listing stored is forgotten once listed again")


def test_a_board_that_slows_us_down_gives_its_never_read_listings_first(monkeypatch):
    """eJobs dates every listing anew at 05:00 and answers about 16 pages a run before it asks us to slow
    down: listings read already, dated anew, took a day's pages while 970 of its 8,786 were never read
    (2026-12-27). One never read is read before them, whatever its date."""
    base = "https://www.ejobs.ro/user/locuri-de-munca"
    read_before = {f"{base}/vazut/{n}": _ago(30) for n in range(5)}
    listing = {**dict.fromkeys(read_before, _ago(1)), f"{base}/nou/9": _ago(3)}
    answered: list[str] = []

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/sitemap-listings-index.xml":
            return httpx.Response(200, text=_index(["https://www.ejobs.ro/sitemap-1.xml"]))
        if request.url.path == "/sitemap-1.xml":
            return httpx.Response(200, text=_urlset(list(listing.items())))
        if len(answered) >= 2:
            return httpx.Response(429)
        answered.append(str(request.url))
        return httpx.Response(200, text=_job_page("Zidar", town="Cluj", country="RO"))

    _sitemap_read(monkeypatch, site)
    cfg = {"max_age_hours": 48, "validators": (lambda: dict(read_before), lambda marks: None)}

    jobs = _read(REGISTRY["ejobs"].adapter(cfg, logging.getLogger("test")))

    assert f"{base}/nou/9" in [job.url for job in jobs]


def test_a_page_that_is_no_sitemap_is_a_read_that_failed_and_says_what_it_was(monkeypatch):
    """eFinancialCareers answered our address, and nobody else's, with a page saying "Scheduled Maintenance"
    and a 200: read as a sitemap of no jobs, each run was a full read of nothing, and Admin said it had
    listed nothing for four days (2026-12-27). A sitemap that is empty is still one."""
    from services.harvester.sources.base import Unfinished

    answers = {"text": "<html><title>System Maintenance</title><body>Try again later.</body></html>"}
    _sitemap_read(monkeypatch, lambda request: httpx.Response(200, **answers))
    adapter = REGISTRY["efinancialcareers"].adapter

    with pytest.raises(Unfinished, match="System Maintenance"):
        _read(adapter({"max_age_hours": 48}, logging.getLogger("test")))

    answers["text"] = _urlset([])
    assert _read(adapter({"max_age_hours": 48}, logging.getLogger("test"))) == []


@pytest.mark.parametrize("case", [
    # Its board, whether its root is an index, the country its page names, whether its sitemap dates a job by
    # its day alone, and anything else its page says.
    ("karriere", False, "AT", False, ""), ("jobbird", True, "NL", False, ""),
    ("ejobs", True, "RO", False, ""), ("helplavoro", True, "it", True, ""),
    ("efinancialcareers", False, "GB", True, ""),
    ("ejobs", True, "RO", False, ', "x": ["Franta", "Străinătate"]'),
])
def test_each_board_read_from_its_sitemaps_places_its_jobs_in_their_country(monkeypatch, case):
    """Owner, 2026-12-12: "we have consent we just need a way to connect to the jobs". Each board's sitemaps
    and job pages as it serves them: a town alone is no country ("UTRECHT" on Jobbird), so each job is placed
    by the country its page names; eJobs names Romania for a job abroad too, which keeps its town alone. Only
    an index's sitemaps of open jobs are read (Jobbird's of closed jobs and Helplavoro's of searches are not),
    and only a listing that is a job (Helplavoro's courses are not). A sitemap that dates a job by its day
    alone leaves it the moment its page gives. Its pages are asked as far apart as its robots.txt asks."""
    from libs.corpus.geo import posting_country
    from services.harvester.sources import http_apis

    board, indexed, country, dated_by_day, more = case

    spec = http_apis.SITEMAP_BOARDS[board]
    root = spec.roots[0]
    host = root.split("/")[2]
    listed, other = f"https://{host}/x{spec.listings}/job-1", f"https://{host}/course-2"
    files = [f"https://{host}/x{spec.files}1", f"https://{host}/searches.xml"]
    today = _ago(0)[:10] if dated_by_day else _ago(1)
    posted = _ago(1)

    def site(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == root and indexed:
            return httpx.Response(200, text=_index(files))
        if url == (files[0] if indexed else root):
            return httpx.Response(200, text=_urlset([(listed, today), (other, today)]))
        if url in spec.roots or url == files[1]:
            return httpx.Response(200, text=_urlset([]))
        return httpx.Response(200, text=_job_page("Buchhalter", town="Hagen", country=country, posted=posted,
                                                  more=more))

    asked = _sitemap_read(monkeypatch, site)
    slept: list[float] = []
    _count_its_sleeps(monkeypatch, slept)
    jobs = _read(REGISTRY[board].adapter({"max_age_hours": 48}, logging.getLogger("test")))

    assert [job.url for job in jobs] == [listed] + ([] if spec.listings else [other])
    # One abroad, its page saying Romania: placed by its town alone, Hagen.
    assert posting_country(jobs[0].location) == ("DE" if more else country.upper()), jobs[0].location
    assert jobs[0].date_posted == (posted if dated_by_day else today)
    assert (other in asked) == (spec.listings == ""), "a listing that is no job (a course) is not read"
    if indexed:
        assert (files[1] in asked) == (spec.files == ""), "an index's other sitemaps: where all are jobs'"
    assert slept == [spec.pause] * len(jobs) if spec.pause else not slept


@pytest.mark.parametrize("board", ["willhaben", "joblab"])
def test_an_old_ad_its_board_dates_anew_is_not_read_as_a_new_one(monkeypatch, board):
    """willhaben dates some 2,000 old ads as first published today, on their pages too, and JobLab does so
    too: job 13117020, months old, said 24 December. Their numbers rise as ads go up (2026-12-30), so only
    the newest are read, however the sitemap orders them."""
    from dataclasses import replace

    from services.harvester.sources import http_apis

    base = "https://jobs.example/job/koch-m-w-d"
    numbers = [13307364, 13117020, 13307497, 998, 13305707]

    def site(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith(".xml"):
            return httpx.Response(200, text=_urlset([(f"{base}/{number}", _ago(1)) for number in numbers]))
        return httpx.Response(200, text=_job_page("Koch", posted=_ago(1)))

    _sitemap_read(monkeypatch, site)
    spec = http_apis.SITEMAP_BOARDS[board]
    assert spec.newest, "read whole, thousands of old ads a day would be new again"
    jobs = _read(http_apis.sitemap_board(replace(spec, newest=3), {"max_age_hours": 48},
                                         logging.getLogger("test")))

    assert sorted(job.url.rsplit("/", 1)[1] for job in jobs) == ["13305707", "13307364", "13307497"]


def test_a_listing_with_no_date_is_read_once_and_dated_by_its_page(monkeypatch):
    """nachrichten.at's and greenjobs.de's sitemaps date nothing. A listing whose page has no job on it is
    never stored, and was forgotten for having no date: one in four of nachrichten.at's 974 would have been
    read again every quarter of an hour. One that moved is passed over, as one gone is, whichever way its site
    says so: willhaben's 307 and tirolerjobs' 308 ended their whole read (2026-12-30)."""
    base = "https://jobs.nachrichten.at/stellenangebot"

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".xml"):
            return httpx.Response(200, text="<urlset>" + "".join(
                f"<url><loc>{base}/{name}</loc></url>" for name in ("weg-307", "weg-308", "koch-1", "leer-2"))
                + "</urlset>")
        if "/weg-" in request.url.path:
            return httpx.Response(int(request.url.path[-3:]), headers={"Location": f"{base}/anderswo-9"})
        return httpx.Response(200, text=_job_page("Koch", town="Linz", posted="2026-12-29T18:26:24+00:00")
                              if request.url.path.endswith("koch-1") else "<html>Nicht mehr da</html>")

    asked = _sitemap_read(monkeypatch, site)
    kept: dict[str, str] = {}

    def keep(marks) -> None:
        # As the store keeps them (`AtsRepository.record_polls`): one with nothing to remember is not kept.
        kept.update({key: value for key, value, alive in marks if alive and value})

    cfg = {"max_age_hours": 48, "validators": (lambda: dict(kept), keep)}
    (job,) = _read(REGISTRY["nachrichten"].adapter(cfg, logging.getLogger("test")))
    assert (job.location, job.date_posted) == ("Linz, Austria", "2026-12-29T18:26:24+00:00")

    del asked[:]
    assert _read(REGISTRY["nachrichten"].adapter(cfg, logging.getLogger("test"))) == []
    assert not [url for url in asked if "/stellenangebot/" in url], "none is read again"


def test_a_board_s_place_is_its_town_and_its_country_however_its_page_writes_them():
    """willhaben names the country in German, wienerjobs.at writes a postcode before the town ("1020 Wien", 13
    of its 60 newest, in no town until read without it), and stellenanzeigen.de gives a job with no town its
    country's code for one ("DE, Germany" on its card)."""
    from libs.corpus.geo import posting_place
    from services.harvester.sources.http_apis import board_job

    def place(location: str, country: str) -> str:
        page = {"title": "Koch", "company": "A", "location": location, "country": country, "description": ""}
        return board_job("any")("https://x.example/1", page, None).location

    assert place("Wien", "Österreich") == "Wien, Österreich"
    assert place("1020 Wien", "AT") == "Wien, Austria"
    assert place("DE", "DE") == "Germany" and place("Serbia", "Serbia") == "Serbia"
    assert [posting_place(place(town, country)) for town, country in (
        ("Wien", "Österreich"), ("1020 Wien", "AT"), ("DE", "DE"))] == [("AT", "Vienna")] * 2 + [("DE", None)]


def test_djinni_is_read_from_its_feed_each_ad_placed_by_its_page(monkeypatch):
    """Djinni's feed holds its 100 newest IT jobs and names neither employer nor place: each ad's page does,
    its towns as a list, which stopped the reader. A job done only remotely is in no place there, and says who
    may take it: Ukraine's people, Europe's or anybody, 53 of its 100 the last two (2026-12-30)."""
    from email.utils import format_datetime

    from libs.corpus.filters import parse_date
    from libs.corpus.geo import allows, posting_place

    def ad(place: str, whose: str) -> str:
        return ('<html><script type="application/ld+json">{"@type": "JobPosting", "title": "QA Engineer", '
                f'"applicantLocationRequirements": {whose}, "datePosted": "2026-12-30T11:45:16.328849", '
                f'"hiringOrganization": {{"name": "EPAM"}}, "jobLocation": {place}, '
                f'"description": "{"What you will do. " * 15}"}}</script></html>')

    anyone = '{"address": {"addressCountry": null, "addressRegion": "Europe"}}'
    ukraine = '{"address": {"addressCountry": "UA"}}'
    kyiv = '{"address": {"addressCountry": "Ukraine", "addressLocality": ["Kyiv", "Lviv"]}}'
    pages = {"1-office": ad(kyiv, ukraine), "2-ukraine": ad("null", ukraine), "3-europe": ad("null", anyone),
             "4-anywhere": ad("null", "null")}
    went_up = parse_date(_ago(2)).replace(microsecond=0)

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/jobs/rss/":
            items = "".join(f"<item><title>QA</title><link>https://djinni.co/jobs/{name}/</link>"
                            f"<pubDate>{format_datetime(went_up)}</pubDate></item>" for name in pages)
            return httpx.Response(200, text=f"<rss><channel><title>Djinni</title>{items}</channel></rss>")
        return httpx.Response(200, text=pages[request.url.path.split("/")[2]])

    _sitemap_read(monkeypatch, site)
    jobs = {job.url.split("/")[4]: job for job in _read(REGISTRY["djinni"].adapter(
        {"max_age_hours": 48}, logging.getLogger("test")))}

    assert set(jobs) == set(pages)
    assert {name: posting_place(job.location) for name, job in jobs.items()} == {
        "1-office": ("UA", "Kyiv"), "2-ukraine": ("UA", None), **dict.fromkeys(
            ("3-europe", "4-anywhere"), (None, None))}
    assert all(allows(posting_place(jobs[name].location)[0], frozenset({"HU"})) for name in (
        "3-europe", "4-anywhere")), "shown to somebody who picked Hungary"
    office = jobs.pop("1-office")
    assert {job.as_corpus_row()["workplace"] for job in jobs.values()} == {"remote"}
    assert office.company == "EPAM" and parse_date(office.date_posted) == went_up


def test_cv_lt_is_read_from_its_pages_whichever_way_they_show_the_ad(monkeypatch):
    """CV.lt's pages have no JSON-LD. Two in three hold the ad's text; the rest draw the employer's own page
    from a script, and read by the page alone those were an ad with no text (Lidl's, IKI's, 2026-12-30)."""
    text = "Prekių priėmimas ir iškrovimas, klientų aptarnavimas. " * 6
    script = f"<p>{text}</p>".replace("<", r"\u003C").replace(">", r"\u003E").replace("/", r"\/").replace(
        "ų", r"\u0173")
    shown = {"own": f'<div class="job-offer"><h2>Darbo aprašymas:</h2><p>{text}</p></div>'
                    '<div class="lg:hidden">Kiti skelbimai</div>',
             "framed": '<iframe id="htmlContentIframe"></iframe><div class="lg:hidden">Kiti skelbimai</div>'
                       f"<script>loadHTMLContent('{script}') }})</script>"}
    base = "https://www.cv.lt/pardavejas"

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".xml"):
            return httpx.Response(200, text=_urlset([(f"{base}-{name}-1", _ago(2)) for name in shown]))
        return httpx.Response(200, text=(
            "<html><head><title>Lidl Lietuva, UAB Pardavėjas (-a) Palangoje, 2026-12-23</title>"
            '<meta property="og:title" content="Pardavėjas (-a) Palangoje"></head><div>Miestas:</div>\n'
            '<div class="font-semibold">\n Palanga</div><div class="grow">Laikas:</div>\n'
            '<div class="font-semibold text-end">Visa darbo diena</div>'
            + shown[request.url.path.split("-")[1]] + "</html>"))

    _sitemap_read(monkeypatch, site)
    jobs = _read(REGISTRY["cvlt"].adapter({"max_age_hours": 48}, logging.getLogger("test")))

    assert len(jobs) == 2
    for job in jobs:
        assert (job.title, job.company, job.location) == ("Pardavėjas (-a) Palangoje", "Lidl Lietuva, UAB",
                                                          "Palanga, Lithuania")
        assert text.strip() in job.snippet and "Kiti skelbimai" not in job.snippet
        assert job.date_posted == "2026-12-23", "listed anew today, it went up a week before"


def test_nva_is_read_from_its_list_each_new_vacancy_with_its_text_and_never_its_contact(monkeypatch):
    """Latvia's State Employment Agency lists its vacancies newest first, by Riga's clock, and each one's
    record has its text (2026-12-30). Those not held are read whole, back to the last full read; its contact
    person's name and telephone never are; one with less text than a job is shown with is passed over."""
    from datetime import UTC, datetime, timedelta
    from zoneinfo import ZoneInfo

    from libs.corpus.filters import parse_date
    from libs.corpus.geo import posting_place
    from libs.corpus.keys import canonical_url
    from services.harvester.sources import http_apis

    now = datetime.now(UTC)
    hours = {**{n: n / 100 for n in range(1, 101)}, 101: 5, 102: 90}

    def listed(n: int) -> dict:
        return {"id": n, "publicesanas_laiks": f"{(now - timedelta(hours=hours[n])).astimezone(
                    ZoneInfo('Europe/Riga')):%Y-%m-%d %H:%M:%S.%f}", "kla_profesija_nosaukums": "APKOPĒJS",
                "uzn_uznemums_nosaukums": 'Sabiedrība ar ierobežotu atbildību "Belkanto"',
                "vieta": "Ģimnāzijas iela 46, Daugavpils"}

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/data/pub_vakance_list":
            start, size = int(request.url.params["offset"]), int(request.url.params["limit"])
            return httpx.Response(200, json=[listed(n) for n in sorted(hours)][start:start + size])
        number = int(request.url.path.rsplit("/", 1)[1])
        return httpx.Response(200, json={
            "darba_apraksts": "<p>Īss.</p>" if number == 2 else f"<p>{'Telpu uzkopšana viesnīcā. ' * 12}</p>",
            "papildus_prasibas": "<ul><li>Precizitāte</li></ul>", "alga_no_lidz": "850",
            "algas_izm_veids": "Laika darba alga", "slodze": "Nepilna slodze",
            "darba_veids": "Darbinieka amats uz noteiktu laiku",
            "kontaktpersona": "Anna Bērziņa", "kontaktpersonas_talrunis": "26449106"})

    asked = _sitemap_read(monkeypatch, site)
    url = "https://cvvp.nva.gov.lv/#/pub/vakances/{}".format
    held = {url(n) for n in range(4, 101)}
    jobs = _read(http_apis.gather_nva({"since": now - timedelta(hours=8), "max_age_hours": 48,
                                       "stored": lambda urls: held & set(urls)}, logging.getLogger("test")))

    assert [job.url for job in jobs] == [url(1), url(3), url(101)], "its second page read too"
    assert not [address for address in asked if address.endswith(("/50", "/102"))], "held, or too old"
    one = jobs[0]
    assert (one.title, one.company) == ("Apkopējs", 'SIA "Belkanto"')
    assert posting_place(one.location) == ("LV", "Daugavpils")
    assert abs(parse_date(one.date_posted) - (now - timedelta(hours=0.01))) < timedelta(seconds=1)
    assert "Precizitāte" in one.snippet and "850 EUR" in one.snippet
    assert "Bērziņa" not in one.snippet and "26449106" not in one.snippet
    assert _kinds(one) == ["part_time", "contract"]
    assert len({canonical_url(job.url) for job in jobs}) == 3, "each its own job, at one address"


def test_helplavoro_s_sitemaps_are_read_only_to_the_window_s_edge(monkeypatch):
    """Helplavoro's four sitemaps are 2.2 MB each, never compressed, newest first (2026-12-12): read whole
    every run, 840 MB a day. Each is read until its first listing dated before the window."""
    from services.harvester.sources import http_apis

    base = "https://www.helplavoro.it"
    past_the_edge: list[bool] = []
    offer = f"{base}/offerta-di-lavoro-a-rapallo-cercasi-operatore/7070128.html"

    def body():
        head = _urlset([(offer, _ago(0)[:10])] + [(f"{base}/offerta-di-lavoro-old/{n}.html", "2026-01-01")
                                                  for n in range(400)])
        yield head.removesuffix("</urlset>").encode()
        past_the_edge.append(True)
        yield b"</urlset>"

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/sitemap.xml":
            return httpx.Response(200, text=_index([f"{base}/xmlofferte1/sitemap.xml"]))
        if request.url.path == "/xmlofferte1/sitemap.xml":
            return httpx.Response(200, content=body())
        return httpx.Response(200, text=_job_page("Operatore", town="Rapallo (GE)", country="it"))

    monkeypatch.setattr(http_apis.time, "sleep", lambda _seconds: None)
    _sitemap_read(monkeypatch, site)
    jobs = _read(REGISTRY["helplavoro"].adapter({"max_age_hours": 48}, logging.getLogger("test")))

    assert [job.url for job in jobs] == [offer]
    assert not past_the_edge, "the sitemap was read past its first listing before the window"


def test_helplavoro_is_offered_the_one_cipher_its_server_takes(monkeypatch):
    """Helplavoro's server (IIS 7.5) takes one cipher, AES256-GCM-SHA384, a key exchange without forward
    secrecy, and resets every handshake without it. Python's own cipher list, which the servers'
    python:3.12-slim is built with, leaves it out, where a laptop's Python offers OpenSSL's: Helplavoro read
    on a laptop and never once on the server, "Connection reset by peer" (2026-12-13). Every other board is
    offered what it was."""
    import ssl

    from services.harvester.fetch import make_shared_client

    made = ssl.create_default_context

    def as_built_on_the_server(*args, **kwargs):
        context = made(*args, **kwargs)
        context.set_ciphers("@SECLEVEL=2:ECDH+AESGCM:ECDH+CHACHA20:ECDH+AES:DHE+AES:!aNULL:!eNULL:!aDSS:!SHA1:!AESCCM")
        return context

    monkeypatch.setattr(ssl, "create_default_context", as_built_on_the_server)

    def offered(url: str) -> set[str]:
        with make_shared_client() as client:
            pool = client._transport_for_url(httpx.URL(url))._pool
            return {cipher["name"] for cipher in pool._ssl_context.get_ciphers()}

    assert "AES256-GCM-SHA384" in offered("https://www.helplavoro.it/xmlofferte1/sitemap.xml")
    assert "AES256-GCM-SHA384" not in offered("https://www.karriere.at/jobs/1"), "another board got it"


def test_a_profession_ad_abroad_is_in_the_country_its_page_gives():
    """Profession.hu lists jobs abroad, their places in Hungarian, and its reader put every one in Hungary: 64
    of the 66 stored that named another country (2026-12-14). A page that gives no country is in Hungary, and
    one listing Hungary's counties and its neighbours, in Hungary as its page says."""
    from libs.corpus.geo import posting_place
    from services.harvester.sources.http_apis import profession_job, profession_page

    url = "https://www.profession.hu/allas/epitesvezeto-3061690"

    def country(address: str) -> str | None:
        page = PROFESSION_AD.replace('"addressLocality": "Nyírtelek"', address)
        job = profession_job(url, profession_page(httpx.Response(200, text=page, request=httpx.Request(
            "GET", url))), None)
        return posting_place(job.location, within=job.within)[0]

    assert country('"addressLocality": "Bratislava", "addressCountry": "SK"') == "SK"
    assert country('"addressRegion": "Svájc", "addressCountry": "CH"') == "CH"
    assert country('"addressLocality": "Nyírtelek"') == "HU"
    listed = '"addressLocality": "Budapest, Pest megye, Szerbia, Szlovákia", "addressCountry": "HU"'
    assert country(listed) == "HU"


def test_a_profession_ad_is_one_ad_whatever_its_address_says_before_its_number():
    """Its address is rewritten when the ad is edited, and was read with "/sponsored" while promoted: 160 of
    the 6,314 live ads held were under another address than their sitemap's (2026-12-01). Its number is the
    ad."""
    from libs.corpus.keys import canonical_url

    one = {canonical_url(f"https://www.profession.hu/allas/{slug}") for slug in (
        "banki-tanacsado-kkv-puspokladany-k-h-bank-zrt-puspokladany-3060326",
        "banki-tanacsado-kkv-karcag-k-h-bank-zrt-karcag-3060326",
        "banki-tanacsado-kkv-karcag-k-h-bank-zrt-karcag-3060326/sponsored")}
    assert one == {"profession.hu/job/3060326"}
    assert canonical_url("https://www.profession.hu/allas/welder-3060327") != one.pop()


def test_a_pages_json_ld_is_read_with_its_type_written_as_a_character_reference():
    """Three of 411 job pages write the type's "+" as `&#x2B;` (2026-12-13). Read from a tree of the page, the
    reference was the character; the JSON-LD is found by its pattern now, which must read it too."""
    from libs.corpus.postings import jsonld_description

    page = ('<html><body><script id="js-job-posting" type="application/ld&#x2B;json">'
            '{"@type": "JobPosting", "description": "' + "Drive the van and keep its log. " * 5 + '"}'
            "</script></body></html>")

    assert jsonld_description(page).startswith("Drive the van and keep its log.")


def test_a_page_with_its_jobposting_in_a_graph_is_read():
    """Profession.hu's pages hold their JobPosting inside a `@graph`: none of their texts was read from it."""
    from libs.corpus.postings import jsonld_description, jsonld_posting

    assert jsonld_posting(PROFESSION_AD)["company"] == "HM ARZENÁL Zrt."
    assert jsonld_description(PROFESSION_AD).startswith("Főbb feladatok")


def test_a_page_whose_json_ld_names_no_town_is_in_the_town_its_microdata_names():
    """Profession.hu's hybrid and remote ads give their JobPosting only a country, and their town in the
    page's microdata: 1,187 of the dev copy's 4,415 open jobs in Hungary were in no town (2026-12-05)."""
    from libs.corpus.postings import jsonld_posting

    hybrid = """<html><head><script type="application/ld+json">
{"@context": "https://schema.org", "@type": "JobPosting", "title": "German Technical Support Agent",
 "hiringOrganization": {"@type": "Organization", "name": "Karrier Hungária Kft."},
 "jobLocationType": "TELECOMMUTE",
 "applicantLocationRequirements": [{"@type": "Country", "name": "Magyarország"}],
 "description": "<p>Support our customers in German.</p>"}</script></head><body>
<div class="my-auto font-size-16 address-data">Hibrid <span class="location-separator">•</span>
<span itemprop="jobLocation" itemscope="itemscope" itemtype="https://schema.org/Place">
<span itemprop="addressLocality">
Gy&#337;r
</span></span></div></body></html>"""

    assert jsonld_posting(hybrid)["location"] == "Győr"
    assert jsonld_posting(PROFESSION_AD)["location"] == "Nyírtelek", "where the JSON-LD names one, that one"


def _himalayas(monkeypatch, *, old_from_page: int = 99,
               titles=("Python Developer", "Registered Nurse", "Sales Manager", "Welder")) -> list:
    """Himalayas' list, newest first, 20 a page, each page naming the next (`nextCursor`), every job posted an
    hour ago until `old_from_page`."""
    from datetime import UTC, datetime, timedelta

    from services.harvester.sources import http_apis

    requests: list = []

    def answer(request):
        requests.append(request)
        page = int(request.url.params.get("cursor", 0))
        posted = datetime.now(UTC) - timedelta(hours=1 if page < old_from_page else 500)
        page_titles = list(titles) * (20 // len(titles))
        return httpx.Response(200, json={"nextCursor": str(page + 1), "jobs": [{
            "title": title, "companyName": f"Company {page}-{n}", "pubDate": int(posted.timestamp()),
            "guid": f"https://himalayas.app/jobs/{page}-{n}", "description": f"<p>{title} wanted.</p>",
            "locationRestrictions": ["Germany"], "employmentType": "Contractor"}
            for n, title in enumerate(page_titles)]})

    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(answer)))
    return requests


@pytest.mark.parametrize("words", [["nurse"], ["nurse", *[f"word{n}" for n in range(24)]]])
def test_himalayas_is_read_as_its_newest_list_every_job_kept_however_many_words(monkeypatch, words):
    """A search per word cost a request per word, 20 jobs each; its list, newest first, costs the pages
    back to the last full read, and every job on them is kept: the words are matched on what is stored."""
    from services.harvester.source_config import build_source_configs
    from services.harvester.sources import http_apis

    requests = _himalayas(monkeypatch, old_from_page=3)
    cfg = build_source_configs({uuid.uuid4(): {"sections": [{"keywords": words}]}}, env={})["himalayas"]
    links = _read(http_apis.gather_himalayas(cfg, logging.getLogger("test")))

    assert len(requests) == 4, "three pages inside the window, and the first with nothing in it"
    assert len(links) == 60, "twenty a page, three pages, whoever has a word for them"
    assert {"Welder", "Sales Manager"} <= {link.title for link in links}
    assert _kinds(links[0]) == ["full_time", "contract"]


def test_a_himalayas_job_listed_late_under_an_earlier_time_is_read(monkeypatch):
    """Himalayas hands over a copy of its list up to two hours and a quarter old, so a job is first listed
    that long after its own time (half of server_db's rows 73 minutes after, nine in ten 155): read back to
    the last full read, a run stopped at a page of such jobs, and kept 12 of the 17 of four hours
    (2026-12-01). It reads back two and a half hours past it."""
    from datetime import UTC, datetime, timedelta

    from services.harvester.sources import http_apis

    asked: list[int] = []
    now = datetime.now(UTC)

    def answer(request):
        page = int(request.url.params.get("cursor", 0))
        asked.append(page)
        # Listed since the last full read, every one of them under a time an hour and more before it.
        hours = 1.2 + page * 0.4
        return httpx.Response(200, json={"nextCursor": str(page + 1), "jobs": [{
            "title": "Nurse", "companyName": "Acme", "guid": f"https://himalayas.app/jobs/{page}-{n}",
            "pubDate": int((now - timedelta(hours=hours)).timestamp()), "locationRestrictions": ["Germany"]}
            for n in range(20)]})

    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(answer)))
    cfg = {"since": now - timedelta(minutes=30), "max_age_hours": 12}
    jobs = _read(http_apis.gather_himalayas(cfg, logging.getLogger("test")))

    assert asked == [0, 1, 2, 3, 4, 5], "back to two and a half hours before the last full read, and one past"
    assert len(jobs) == 120


def test_a_batch_himalayas_lists_between_two_copies_of_its_pages_is_read_whole(monkeypatch):
    """Every page of its list is a copy its CDN keeps two hours, each made at its own moment. Counted from the
    top (`offset`), a new copy of the first page beside older copies of the rest left out whatever had gone up
    between them: of a batch of 191 production kept 54, and of 24 hours 510 of 751 (2026-12-12). Each page is
    asked from where the one before ended, so no copy stands in for a place the list has moved from."""
    from datetime import UTC, datetime, timedelta

    from services.harvester.sources import http_apis

    now = datetime.now(UTC)

    def job(name: str, minutes: int) -> dict:
        return {"title": "Nurse", "companyName": "Acme", "guid": f"https://himalayas.app/jobs/{name}",
                "pubDate": int((now - timedelta(minutes=minutes)).timestamp()),
                "locationRestrictions": ["Spain"]}

    listed = [job(f"old-{n}", 40 + n) for n in range(60)]
    copies: dict[str, dict] = {}

    def answer(request):
        # Its CDN: what an address answered first is what it answers until that copy goes.
        if str(request.url) not in copies:
            params = request.url.params
            first = (next(n for n, each in enumerate(listed) if each["guid"] == params["cursor"]) + 1
                     if "cursor" in params else int(params.get("offset", 0)))
            page = listed[first:first + 20]
            copies[str(request.url)] = {"jobs": page, **({"nextCursor": page[-1]["guid"]} if page else {})}
        return httpx.Response(200, json=copies[str(request.url)])

    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(answer)))
    cfg = {"since": now - timedelta(minutes=30), "max_age_hours": 12}
    assert len(_read(http_apis.gather_himalayas(cfg, logging.getLogger("test")))) == 60

    # Forty go up at once, and the first page, which everybody asks for, is copied again; the rest are not.
    listed[:0] = [job(f"batch-{n}", 5) for n in range(40)]
    for address in [each for each in copies if "cursor" not in each and "offset=2" not in each
                    and "offset=4" not in each and "offset=6" not in each]:
        del copies[address]
    again = _read(http_apis.gather_himalayas(cfg, logging.getLogger("test")))

    assert sum(1 for each in again if "/batch-" in each.url) == 40, "all of the batch, not its first page"
    assert len({each.url for each in again}) == len(again) == 100, "and no job twice"


def test_a_himalayas_list_that_says_it_is_an_older_copy_than_a_run_reads_back_is_unfinished(monkeypatch):
    """Its CDN may answer with a copy a day old while it fetches a new one
    (`stale-while-revalidate=86400`), and says how old in `Age`. A run reads back `HIMALAYAS_LATE` past its
    last full read: under a copy older than that, the jobs made since it are in no page, and the next copy
    would be read from too late to have them. Left unfinished, the next run reads back past this one."""
    from datetime import UTC, datetime

    from libs.corpus.site_limits import HIMALAYAS_LATE
    from services.harvester.sources import base, http_apis

    now = int(datetime.now(UTC).timestamp())
    age = {"seconds": HIMALAYAS_LATE.total_seconds() + 60}

    def answer(_request):
        return httpx.Response(200, headers={"Age": str(int(age["seconds"]))}, json={"jobs": [{
            "title": "Nurse", "guid": "https://himalayas.app/jobs/1", "pubDate": now - 4000}]})

    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(answer)))
    with pytest.raises(base.Unfinished, match="copy"):
        _read(http_apis.gather_himalayas({"max_age_hours": 24}, logging.getLogger("test")))

    age["seconds"] = 7200
    assert len(_read(http_apis.gather_himalayas({"max_age_hours": 24}, logging.getLogger("test")))) == 1


def test_himalayas_stops_at_the_first_page_older_than_the_window(monkeypatch):
    from services.harvester.source_config import build_source_configs
    from services.harvester.sources import http_apis

    requests = _himalayas(monkeypatch, old_from_page=1)
    cfg = build_source_configs({}, env={})["himalayas"]
    links = _read(http_apis.gather_himalayas(cfg, logging.getLogger("test")))

    assert len(requests) == 2 and len(links) == 20


def test_a_list_read_a_slice_a_run_is_read_whole_over_a_round_of_runs():
    """More company boards than a run may poll, or more countries than Adzuna's free calls allow, are read a
    slice a run, counted on the platform's own clock (`base.turn`): one round of runs reads each once. Held
    through The Muse's pages until its API went (2026-11-23)."""
    import math

    from libs.settings import PLATFORM_TICK_MIN
    from services.harvester.sources import base

    count, per_run = 99, 25
    runs = math.ceil(count / per_run)
    read = [index for run in range(runs)
            for index in base.turn(count, per_run, now=run * PLATFORM_TICK_MIN * 60.0)]

    assert sorted(read) == list(range(count)), f"{runs} runs read every one once"


def _nofluffjobs(monkeypatch, renewed_hours: dict[int, float], *, posted_days_ago: float = 0) -> list:
    """No Fluff Jobs' list, newest first by renewal: page N's postings renewed `renewed_hours[N]` ago.
    A posting renewed but first put up long before is `posted_days_ago` older."""
    from datetime import UTC, datetime, timedelta

    from services.harvester.sources import http_apis

    requests: list = []

    def at(hours: float) -> int:
        return int((datetime.now(UTC) - timedelta(hours=hours)).timestamp() * 1000)

    def answer(request):
        requests.append(request)
        page = int(request.url.params["page"])
        hours = renewed_hours.get(page, 500)
        return httpx.Response(200, json={"totalPages": 130, "postings": [
            {"url": f"job-{page}-{n}", "title": title, "name": "Acme", "renewed": at(hours),
             "posted": at(hours + (posted_days_ago * 24 if page > 1 else 0)), "fullyRemote": True,
             "salary": {"from": 20000, "to": 25000, "type": "b2b", "currency": "PLN"}}
            for n, title in enumerate(("Backend Developer", "Accountant", "Welder"))]})

    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(answer)))
    return requests


def test_no_fluff_jobs_is_read_newest_first_until_a_page_has_nothing_new(monkeypatch):
    """Everything renewed in its last hour is on the first four of its 130 pages (measured 2026-11-04):
    a run stops at the first page with nothing inside the window, and keeps every posting that went up
    inside it, whoever has a word for it. A posting only renewed, first up a month ago, is not new."""
    from services.harvester.source_config import build_source_configs
    from services.harvester.sources import http_apis

    requests = _nofluffjobs(monkeypatch, {1: 0.2, 2: 1.0, 3: 30}, posted_days_ago=30)
    cfg = build_source_configs({uuid.uuid4(): {"sections": [{"keywords": ["python"]}]}}, env={},
                               freshness={"nofluffjobs": 2})["nofluffjobs"]
    links = _read(http_apis.gather_nofluffjobs(cfg, logging.getLogger("test")))

    assert [int(request.url.params["page"]) for request in requests] == [1, 2, 3], "page 3 is all old"
    assert {link.title for link in links} == {"Backend Developer", "Accountant", "Welder"}
    assert {link.url for link in links} == {f"https://nofluffjobs.com/job/job-1-{n}" for n in range(3)}
    assert _kinds(links[0]) == ["full_time", "contract"], "paid as a business (B2B)"


def test_a_no_fluff_jobs_posting_is_where_its_first_town_is_or_at_least_in_its_country(monkeypatch):
    """Its first place is often a province alone, with no town, and its town comes after "Remote": read off
    the first place, 27 of 76 postings on its first page had no place, so passed every country filter
    (2026-11-24)."""
    from datetime import UTC, datetime

    from services.harvester.source_config import build_source_configs
    from services.harvester.sources import http_apis

    province = {"country": {"code": "POL", "name": "Poland"}, "province": "lodz", "provinceOnly": True}
    places = {"job-1": [province, {"city": "Remote"}, {"country": {"name": "Poland"}, "city": "Warsaw"}],
              "job-2": [province, {"city": "Remote"}],
              "job-3": [{"city": "Kraków", "country": {"name": "Poland"}}]}
    now = int(datetime.now(UTC).timestamp() * 1000)

    def answer(request):
        return httpx.Response(200, json={"postings": [
            {"url": slug, "title": "Backend Developer", "name": "Acme", "renewed": now, "posted": now,
             "location": {"places": where}} for slug, where in places.items()]
            if int(request.url.params["page"]) == 1 else []})

    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(answer)))
    cfg = build_source_configs({}, env={})["nofluffjobs"]
    links = _read(http_apis.gather_nofluffjobs(cfg, logging.getLogger("test")))

    assert {link.url.rsplit("/", 1)[1]: link.location for link in links} == {
        "job-1": "Warsaw, Poland", "job-2": "Poland", "job-3": "Kraków, Poland"}


def test_a_list_is_read_back_to_its_last_full_read_however_many_pages_that_is(monkeypatch):
    """A list kept newest first was read a number of pages a run: Himalayas' five were half an hour of a
    weekday afternoon, and No Fluff Jobs' ten stopped wherever they stopped after a stoppage (2026-12-01). Now
    each is read to the first page with nothing since its last full read, and no further."""
    from datetime import UTC, datetime, timedelta

    from services.harvester.source_config import build_source_configs
    from services.harvester.sources import http_apis

    renewed = {**dict.fromkeys(range(1, 4), 0.1), **dict.fromkeys(range(4, 13), 1.0), 13: 3}
    requests = _nofluffjobs(monkeypatch, renewed)
    cfg = build_source_configs({}, env={}, freshness={"nofluffjobs": 2})["nofluffjobs"]
    links = _read(http_apis.gather_nofluffjobs(cfg, logging.getLogger("test")))
    assert len(requests) == 13 and len(links) == 36, "twelve pages since, and the first that is not"

    requests.clear()
    since = datetime.now(UTC) - timedelta(minutes=30)
    _read(http_apis.gather_nofluffjobs({**cfg, "since": since}, logging.getLogger("test")))
    assert len(requests) == 4, "no further back than the last full read: page 4 is older than half an hour"


def test_a_page_the_board_sends_again_ends_the_read_unfinished(monkeypatch):
    """A board that ignores where it is asked to go on from sends its first page for every page: read to "the
    first page with nothing new", that never ends. Nothing is taken for the list's end, so the next run reads
    back past it."""
    from datetime import UTC, datetime

    from services.harvester.sources import base, http_apis

    now = int(datetime.now(UTC).timestamp())
    page = {"nextCursor": "on", "jobs": [{"title": "Nurse", "guid": f"https://himalayas.app/jobs/{n}",
                                          "pubDate": now} for n in range(20)]}
    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(lambda _request: httpx.Response(200, json=page))))

    with pytest.raises(base.Unfinished, match="same"):
        _read(http_apis.gather_himalayas({"max_age_hours": 24}, logging.getLogger("test")))


def _boards(count: int):
    class Boards:
        def live_tokens(self, _ats):
            return [f"company{n:03d}" for n in range(count)]

        def etags(self, _ats):
            return {}

        def names(self, _ats):
            return {}

        def record_polls(self, *_args, **_kwargs):
            pass

        def record_asked(self, *_args, **_kwargs):
            pass
    return Boards()


def test_a_board_that_did_not_answer_is_asked_again_once_after_the_rest(caplog):
    """Of one run's boards that "did not answer", nearly all were the resolver giving up on a burst of new
    addresses (2026-11-23: Recruitee 26, Teamtailor 19, Lever 5, against one timeout and one error), and they
    answered a moment later. Asked again after the rest, their jobs come in this run, not the next; one that
    fails twice is named in one line with the reason, not a line a board."""
    from datetime import UTC, datetime

    from services.harvester.sources.ats import gather_ats

    asked: list[str] = []

    def fetch(token, _etag, within=None):
        asked.append(token)
        if (token == "company001" and asked.count(token) == 1) or token == "company002":
            raise httpx.ConnectError("[Errno -3] Temporary failure in name resolution")
        return [JobLink(url=f"https://example.com/{token}", title="Nurse",
                        date_posted=datetime.now(UTC).isoformat())], None

    with caplog.at_level(logging.WARNING):
        links = _read(gather_ats({}, logging.getLogger("test"), ats="greenhouse", repo=_boards(3),
                                 fetch_company=fetch))

    assert sorted(link.url.rsplit("/", 1)[1] for link in links) == ["company000", "company001"]
    assert [asked.count(f"company{n:03d}") for n in range(3)] == [1, 2, 2]
    failures = [record.getMessage() for record in caplog.records if "did not answer" in record.getMessage()]
    assert len(failures) == 1 and "name resolution" in failures[0]


def test_never_more_boards_are_read_at_once_than_the_client_has_connections():
    """**A relationship, not a stopwatch.** Every ATS reads with workers of its own and all of them share
    one client. Read together, their workers outnumber its connections: a read then waits for a connection on
    its own clock, and is timed out by boards it never asked. So a worker takes a turn first, and there are
    as many turns as connections. Here half as many again want to read as there are turns, in families of
    thirty; as many as there are turns do, and the rest wait."""
    import threading

    from services.harvester.sources.ats import ATS_AT_ONCE, gather_ats

    reading, most, lock = 0, 0, threading.Lock()
    full, over, go = threading.Event(), threading.Event(), threading.Event()

    def fetch(_token, _etag, within=None):
        nonlocal reading, most
        with lock:
            reading += 1
            most = max(most, reading)
            (over if reading > ATS_AT_ONCE else full if reading == ATS_AT_ONCE else threading.Event()).set()
        go.wait(timeout=30)
        with lock:
            reading -= 1
        return [], None

    families = [threading.Thread(target=lambda n=n: _read(gather_ats(
                    {"concurrency": 30}, logging.getLogger("test"), ats=f"ats{n}", repo=_boards(30),
                    fetch_company=fetch)))
                for n in range(-(-ATS_AT_ONCE * 3 // 2 // 30))]
    for family in families:
        family.start()
    try:
        assert full.wait(timeout=30), "the premise: as many boards are being read as there are connections"
        # A moment in which the ones that wait would have come in, were anything to let them.
        over.wait(timeout=0.3)
    finally:
        go.set()
        for family in families:
            family.join(timeout=30)

    assert most == ATS_AT_ONCE


def test_adzuna_is_asked_each_countrys_newest_with_no_word_two_countries_a_run(monkeypatch):
    """Its free tier allows ~250 calls a day: two a run, a country each, every country in turn."""
    from datetime import UTC, datetime

    from libs.settings import PLATFORM_TICK_MIN
    from services.harvester.sources import base, http_apis

    monkeypatch.setenv("ADZUNA_APP_ID", "id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "key")
    asked: list[httpx.URL] = []

    def answer(request):
        asked.append(request.url)
        country = request.url.path.split("/")[4]
        return httpx.Response(200, json={"results": [{
            "redirect_url": f"https://www.adzuna.{country}/land/ad/1", "title": "Pflegekraft",
            "created": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}", "contract_time": "part_time",
            "contract_type": "contract"}]})

    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(answer)))
    cfg = {"countries": frozenset({"DE", "FR", "ES"})}   # as the run gives every board its countries
    found = []
    for run in range(2):
        monkeypatch.setattr(base.time, "time", lambda run=run: run * PLATFORM_TICK_MIN * 60.0)
        found += _read(http_apis.gather_adzuna(cfg, logging.getLogger("test")))

    assert not [url for url in asked if "what" in url.params], "no word is asked"
    assert sorted(url.path.split("/")[4] for url in asked) == ["de", "es", "fr"], "two, then the third"
    assert {url.params["sort_by"] for url in asked} == {"date"}
    assert [_kinds(job) for job in found] == [["part_time", "contract"]] * 3


def test_adzuna_says_why_when_every_country_it_asked_refused(monkeypatch, caplog):
    """Each country's failure was logged and passed over, so a key Adzuna refused read as a board with nothing
    new, with no reason in Admin (2026-12-13). Every country refusing stops the read with the reason; one
    answering is a read. Its key, in the address each warning carried whole, is not in the log."""
    from libs.secrets.redaction import install_on_handler
    from services.harvester.sources import http_apis

    install_on_handler(caplog.handler)
    monkeypatch.setenv("ADZUNA_APP_ID", "id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "not-a-real-key-0123456789")
    refusing = {"de", "fr"}

    def answer(request):
        if request.url.path.split("/")[4] in refusing:
            return httpx.Response(401, json={"exception": "AUTH_FAIL"})
        return httpx.Response(200, json={"results": []})

    monkeypatch.setattr(http_apis, "make_shared_client", lambda **_: httpx.Client(
        transport=httpx.MockTransport(answer)))
    cfg = {"countries": ["de", "fr"], "max_queries": 2}
    with pytest.raises(httpx.HTTPStatusError, match="401"):
        _read(http_apis.gather_adzuna(cfg, logging.getLogger("test")))

    refusing.discard("fr")
    assert _read(http_apis.gather_adzuna(cfg, logging.getLogger("test"))) == []
    assert "401" in caplog.text and "not-a-real-key-0123456789" not in caplog.text


# ── a board that did not answer, one with nothing open, one that is gone (2026-11-20) ─────────

def test_a_board_is_given_up_only_when_its_ats_says_it_is_not_there(db, monkeypatch):
    """One failed poll marked a company's board dead for good: a timeout, a 429, a 5xx or the resolver down
    read as an empty board, an empty board as a dead one, and nothing asks a dead board again. 542 of the
    dev copy's 565 boards had gone that way (2026-11-20). A board that did not answer says nothing about
    itself, and one with nothing open today has jobs another day: both are asked again."""
    from datetime import UTC, datetime

    from libs.corpus.ats import AtsRepository
    from services.harvester.sources import ats

    open_job = {"absolute_url": "https://boards.greenhouse.io/busy/jobs/1", "title": "Engineer",
                "first_published": datetime.now(UTC).isoformat()}
    answers = {"busy": (200, {"jobs": [open_job]}), "quiet": (200, {"jobs": []}),
               "refused": (429, {}), "broken": (502, {}), "gone": (404, {})}

    def board(request: httpx.Request) -> httpx.Response:
        token = request.url.path.split("/")[3]
        if token == "silent":
            raise httpx.ReadTimeout("no answer", request=request)
        status, body = answers[token]
        return httpx.Response(status, json=body)

    monkeypatch.setattr(ats, "_CLIENT", httpx.Client(transport=httpx.MockTransport(board)))
    repo = AtsRepository(db)
    repo.add_tokens(("greenhouse", token) for token in [*answers, "silent"])

    for _ in range(2):  # the second run asks every board the first left
        links = _read(ats.gather_ats({"posted_within_hours": 72, "concurrency": 2}, logging.getLogger("test"),
                                     ats="greenhouse", repo=repo, fetch_company=ats.fetch_greenhouse))

    assert sorted(repo.live_tokens("greenhouse")) == ["broken", "busy", "quiet", "refused", "silent"]
    assert [link.url for link in links] == [open_job["absolute_url"]]


@pytest.mark.parametrize(("board", "cfg"), [
    ("himalayas", {}), ("justjoinit", {}), ("nofluffjobs", {}), ("workingnomads", {}), ("jobicy", {}),
    ("profession", {}), ("findwork", {"api_key": "k"}),
    ("adzuna", {"app_id": "a", "app_key": "k", "countries": ["gb"]}),
])
def test_a_board_that_refuses_says_so_instead_of_having_no_jobs_today(board, cfg, monkeypatch, caplog):
    """A board that answers 403 or 429 with a body of its own (`{"error": ...}`) was read as a board with no
    jobs: the body has no `jobs`, so the list came back empty and not a line was logged, which is the silent
    kind of failure this project loses days to (CLAUDE.md §8). A refusal ends the read with its status, which
    the run logs (`cycle._gather`), or, for a board asked a country at a time, is logged by it."""
    from services.harvester.sources import http_apis

    asked: list[str] = []

    def refuses(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.host)
        return httpx.Response(403, json={"error": "forbidden", "jobs": None})

    monkeypatch.setattr(http_apis, "make_shared_client",
                        lambda **_: httpx.Client(transport=httpx.MockTransport(refuses)))
    logger = logging.getLogger(f"test.boards.{board}")

    said: list[str] = []
    with caplog.at_level(logging.WARNING, logger=logger.name):
        try:
            assert _read(REGISTRY[board].adapter(cfg, logger)) == []
        except httpx.HTTPStatusError as exc:
            said.append(str(exc))

    assert asked, "the premise: the board was asked"
    said += [record.getMessage() for record in caplog.records if record.name == logger.name]
    assert any("403" in line for line in said), said


@needs_db
def test_a_run_reads_the_platforms_settings_once_for_every_board(db):
    """**A relationship, not a stopwatch.** What each board is asked this cycle comes from five settings, and
    each board asked the database for each of them itself: about 115 questions a run for what one answers
    (2026-11-20). However many boards there are, the settings are read once, and what the operator stored
    still reaches the board it was stored for."""
    from collections import Counter

    from pymongo import MongoClient, monitoring

    from libs import settings
    from services.harvester.__main__ import source_configs_for

    settings.put(db, "source_freshness_hours", {"himalayas": 7})
    asked: Counter = Counter()

    class Reads(monitoring.CommandListener):
        def started(self, event):
            if event.command_name in ("find", "aggregate", "count", "distinct"):
                asked[str(event.command.get(event.command_name))] += 1

        def succeeded(self, event): ...

        def failed(self, event): ...

    # A client of its own, made with the counter: a listener registered later never sees an existing one.
    counted = MongoClient(os.environ["MONGODB_URI"], uuidRepresentation="standard", tz_aware=True,
                          event_listeners=[Reads()])[db.name]
    try:
        configs = source_configs_for(counted)
    finally:
        counted.client.close()

    assert len(configs) > 5, "the premise: a run asks many boards"
    assert asked["platform_settings"] == 1
    assert configs["himalayas"]["max_age_hours"] == 7
    assert configs["jobicy"]["max_age_hours"] != 7, "and only that board"


def test_a_board_is_read_for_the_runs_window_and_an_older_jobs_text_is_never_cleaned(monkeypatch):
    """Each reader is given the run's window and leaves an older job before its text is cleaned: Recruitee's
    627 boards, every offer's text cleaned and most then dropped for their age, took 476 s for 172 jobs in the
    window, and 226 s with only those cleaned (2026-11-23)."""
    from datetime import UTC, datetime, timedelta

    from services.harvester.sources import ats

    def offer(n: int, days: int) -> dict:
        posted = f"{datetime.now(UTC) - timedelta(days=days):%Y-%m-%d %H:%M:%S} UTC"
        return {"careers_url": f"https://acme.recruitee.com/o/{n}", "title": f"Engineer {n}",
                "description": f"<p>Offer {n}</p>", "published_at": posted, "city": "Berlin"}

    offers = {"offers": [offer(1, 1), offer(2, 30), offer(3, 400)]}
    monkeypatch.setattr(ats, "_CLIENT", httpx.Client(transport=httpx.MockTransport(
        lambda _request: httpx.Response(200, json=offers))))
    cleaned: list[str] = []
    monkeypatch.setattr(ats, "strip_html", lambda text, *_: cleaned.append(text) or text)

    jobs, _ = ats.fetch_recruitee("acme", None, within=72)

    assert [job.title for job in jobs] == ["Engineer 1"]
    assert cleaned == ["<p>Offer 1</p>"], "only the job a run keeps has its text cleaned"
    assert len(ats.fetch_recruitee("acme", None)[0]) == 3, "no window (the seed's probe): every job"


def test_workday_is_read_as_far_back_as_its_window_says_not_four_days_of_its_own():
    """Its reader stopped at four days of its own while the setting said seven (168 h), so a window set in
    Admin never reached it (2026-11-23). A job posted five days ago is read for a week's window, not three."""
    from services.harvester.sources import ats

    page = {"jobPostings": [{"externalPath": "/job/1", "title": "Engineer", "postedOn": "Posted 5 Days Ago",
                             "locationsText": "Berlin"}]}

    class _Client:
        def post(self, _url, json=None, **_kw):
            return httpx.Response(200, json=page)

    original = ats._http
    ats._http = _Client
    try:
        week, three_days = (ats.fetch_workday("tenant:wd3:site", within=hours)[0] for hours in (168, 72))
    finally:
        ats._http = original

    assert [job.title for job in week] == ["Engineer"]
    assert three_days == []


@pytest.mark.parametrize("posted, country", [("Posted 30+ Days Ago", "Sweden"),
                                             ("Posted Today", "United States of America")])
def test_a_workday_board_with_nothing_new_in_the_picked_countries_is_asked_once(monkeypatch, posted, country):
    """Asked for the countries people picked, a board is asked once more for them and once for each job to
    place (2026-12-13). One whose newest jobs are older than the window, or that lists none of them, has
    nothing to ask them for: asked by none, Workday's list is all of its jobs."""
    from services.harvester.sources import ats

    asked = []
    page = {"facets": [{"facetParameter": "Country", "values": [{"descriptor": country, "id": "c"}]}],
            "jobPostings": [{"externalPath": "/job/1", "title": "Welder", "postedOn": posted,
                             "locationsText": "2 Locations"}]}
    monkeypatch.setattr(ats, "_http", lambda: httpx.Client(transport=httpx.MockTransport(
        lambda request: asked.append(request) or httpx.Response(200, json=page))))

    assert ats.fetch_workday("tenant:wd3:site", within=72, countries=frozenset({"SE"}))[0] == []
    assert len(asked) == 1


@needs_db
def test_a_run_asks_the_longest_unasked_boards_first_and_the_next_begins_where_it_stopped(db, monkeypatch):
    """With every board a crawl lists (14,294) a run cannot ask them all: Workable alone is 3,664 boards at
    two at a time (2026-11-23). So the company boards have their share of a run, the boards asked longest ago
    go first, and when the share is spent the rest are the first the next run asks: every board in turn, and
    no run past its budget."""
    from libs.corpus.ats import AtsRepository
    from services.harvester.sources import ats as ats_module
    from services.harvester.sources.ats import gather_ats

    repo = AtsRepository(db)
    repo.add_tokens([("greenhouse", f"board{n}") for n in range(5)])
    clock = [0.0]
    monkeypatch.setattr(ats_module, "monotonic", lambda: clock[0])
    asked: list[str] = []

    def fetch(token, _etag, within=None):
        asked.append(token)
        clock[0] += 1.0          # each board takes a second of the run
        return [], None

    def run(until: float) -> list[str]:
        asked.clear()
        _read(gather_ats({"until": until, "max_age_hours": 72}, logging.getLogger("test"), ats="greenhouse",
                         repo=repo, fetch_company=fetch))
        return sorted(asked)

    clock[0] = 0.0
    first = run(until=3.0)
    second = run(until=clock[0] + 3.0)

    unasked = {f"board{n}" for n in range(5)} - set(first)
    assert len(first) == 3, "the share spent, no board more is started"
    assert len(unasked) == 2 and unasked <= set(second), "the boards one run did not reach, first in the next"




def test_a_board_refused_once_is_asked_again_after_the_rest():
    """Recruitee refuses a burst and answers a moment later: of 342 boards refused at a run's first ask, 167
    answered when asked again after the rest. Left for the next run at the first refusal, 333 a run were
    (2026-12-13, the server's log)."""
    from datetime import UTC, datetime

    from services.harvester.sources.ats import gather_ats

    asked: list[str] = []

    def fetch(token, _etag, within=None):
        asked.append(token)
        if token == "company001" and asked.count(token) == 1:
            raise RuntimeError("HTTP 429")
        return [JobLink(url=f"https://example.com/{token}", title="Nurse",
                        date_posted=datetime.now(UTC).isoformat())], None

    links = _read(gather_ats({}, logging.getLogger("test"), ats="recruitee", repo=_boards(2),
                             fetch_company=fetch))

    assert sorted(link.url.rsplit("/", 1)[1] for link in links) == ["company000", "company001"]

@needs_db
def test_a_board_refused_is_the_first_the_next_run_asks_and_is_not_asked_again_at_once(db, caplog):
    """Greenhouse refuses (429) what a run asks past its allowance: 857 to 1,147 of its 2,227 boards a run
    since 2026-12-12 (the server's log). Asked again at once, each was refused again, and was marked asked
    like the rest, so every run asked in the same order and refused the same boards, those found last: their
    new jobs were never read. A board refused twice is left for the next run, which asks it first."""
    from datetime import UTC, datetime

    from libs.corpus.ats import AtsRepository
    from services.harvester.sources.ats import gather_ats

    repo = AtsRepository(db)
    repo.add_tokens([("greenhouse", f"board{n}") for n in range(6)])
    asked: list[str] = []

    def fetch(token, _etag, within=None):
        asked.append(token)
        if len(asked) > 3:  # the run's allowance: three asks
            raise RuntimeError("HTTP 429")
        return [JobLink(url=f"https://example.com/{token}", title="Nurse",
                        date_posted=datetime.now(UTC).isoformat())], None

    def run() -> set[str]:
        asked.clear()
        links = _read(gather_ats({"concurrency": 1}, logging.getLogger("test"), ats="greenhouse", repo=repo,
                                 fetch_company=fetch))
        return {link.url.rsplit("/", 1)[1] for link in links}

    with caplog.at_level(logging.WARNING):
        first = run()
    second = run()

    assert first | second == {f"board{n}" for n in range(6)}, "every board read within two runs"
    assert any("429" in record.getMessage() for record in caplog.records), "the refusals are said"

def test_an_answer_past_the_ceiling_is_not_read_and_a_board_under_it_is(monkeypatch):
    """One Recruitee board answered 89.5 MB on each first read, its parse alone most of the harvester's 1 GB,
    while the largest any board needed was 17.9 MB, Ashby's (2026-11-23). An answer past the ceiling is left
    unread, a board that did not answer, and every other board is read."""
    from datetime import UTC, datetime

    from services.harvester.sources import ats

    monkeypatch.setattr(ats, "ATS_LARGEST_ANSWER", 2_000)

    def board(request: httpx.Request) -> httpx.Response:
        token = request.url.path.split("/")[3]
        jobs = [{"absolute_url": f"https://boards.greenhouse.io/{token}/jobs/{n}", "title": "Engineer",
                 "first_published": datetime.now(UTC).isoformat()}
                for n in range(1 if token == "small" else 50)]
        return httpx.Response(200, json={"jobs": jobs}, headers={"etag": '"v1"'})

    monkeypatch.setattr(ats, "_CLIENT", httpx.Client(transport=httpx.MockTransport(board)))

    jobs, etag = ats.fetch_greenhouse("small")
    assert [job.url for job in jobs] == ["https://boards.greenhouse.io/small/jobs/0"] and etag == '"v1"'
    with pytest.raises(RuntimeError, match="over"):
        ats.fetch_greenhouse("huge")
