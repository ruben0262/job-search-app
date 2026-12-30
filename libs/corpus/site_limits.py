"""What each site the platform reads job postings from will put up with, in one place: how many pages at once,
how fast, how long it is waited for, how many it sends a page, how late it lists a job. Each number was
measured against the site, and says when. When a site starts refusing (403, 429), slowing or answering
differently, the number to look at is here; how a site is read, and its addresses, stay with its reader in
`services/harvester`.

These are facts about the sites, not choices an operator makes, so they are constants and not settings: a
wrong one is changed after measuring the site again, and the measurement goes beside it."""
from __future__ import annotations

from datetime import timedelta

# ── Every site ───────────────────────────────────────────────────────

# Seconds a site has to answer, where its own lines below say nothing else.
SITE_TIMEOUT = 25

# ── Company boards (ATS) ─────────────────────────────────────────────

ATS_TIMEOUT = 15
# Lever answers a board it has not served lately slowly, whatever its size, and fast after: Palantir took 40.9
# s, Pigment 25.7 s, Spotify 22 s for its first 50 jobs then 3 s for all 86 (2026-11-02). At 15 s every such
# board failed every pass. Its own limit, so no other board waits this long.
LEVER_TIMEOUT = 60
# How many company boards are being read at any moment, across every ATS: as many as the shared client has
# connections. The ATS families are read at the same time (`cycle._gather`), each with its own workers, and
# without this they would outnumber the connections: a read then waits for one on its own clock, and is timed
# out by a board that never heard of it. A worker waits here instead, on no clock, for its turn. 120 with
# names asked of a public resolver (`deploy/compose.yml`): 10,730 boards, two runs, 9,099 reached against
# 6,034 at 60 on the LAN's resolver, at 0.28 GB against 0.26 (2026-11-24). A slow resolver fails at 60.
ATS_AT_ONCE = 120
# Each family's workers where it sets no fewer of its own (`source_config.PLATFORM_DEFAULTS`): so many
# that every family's together are no more than the turns. Thirty each, 192 workers wanted 120 turns, and a
# family held to two waited behind the rest: Workable took 1.9 s a board on the server against the 0.17 s
# its answer takes, and read 343 of its 3,732 boards in the run's share (2026-12-13).
ATS_FAMILY_AT_ONCE = 18
# Companies looked for at once, each trying its ATS in turn: at most this many requests at a time, and on one
# ATS. Measured 2026-11-06: eight at once, 4 of 1,820 requests failed to connect; seven ATS sixteen at once
# each, 88 of 280 did, and the look-ups took 101 s of a 60 s budget.
ATS_LOOKUP_AT_ONCE = 8

# The most one board's answer is read to. The largest a board needed was 17.9 MB (Ashby's), and Recruitee's
# TransPerfect 11.4 MB; one Recruitee board answered 89.5 MB on each first read, its parse alone most of the
# harvester's 1 GB (2026-11-23). Past it the board is one that did not answer.
ATS_LARGEST_ANSWER = 32_000_000
# A Teamtailor feed's pages: 100 jobs each, `offset` for the next (Teamtailor's help, "RSS feed how-to
# guide").
TEAMTAILOR_PAGE, TEAMTAILOR_PAGES = 100, 5

# The sites whose job pages are read at once for their texts, one page of each at a time
# (`describe.describe_pending`). Measured over 2,192 jobs on 238 company sites, each reader count in a fresh
# process (2026-12-13): 16 read 1,772 pages a minute at 375 MB; 24 read 2,492 at 503 MB and 0.91 of a core; 32
# read 2,338. Past 24 one core was full, and Python reads on one core however many threads there are. With
# lxml (2026-12-13, late, old and new taken in turn) 24 read the same 2,500 a minute on 0.55 of a core against
# 0.88, and 48 read 2,677 and 2,857 against 2,382 and 2,627 on 0.43: the sites with the most jobs, one page
# at a time each, are what is left. Left at 24: 48 adds a tenth, and 1,158 board jobs waited outside
# Workday's (production, 2026-12-13).
TEXT_SITES_AT_ONCE = 24

# ── LinkedIn ─────────────────────────────────────────────────────────

# Its guest job list: ten jobs a page, and nothing past the thousandth.
LINKEDIN_PAGE, LINKEDIN_DEPTH = 10, 1000
# LinkedIn answers a refusal with the same empty page as the end of its list: a sweep of Germany's last hour
# stopped at 20 of ~300 jobs that way (2026-11-03). An empty page, the first too, is asked again, each time
# from another of the proxy's addresses, before it counts as the end.
LINKEDIN_EMPTY_RETRIES = 3
# LinkedIn rate-limits bulk guest fetches: a refused page is asked this many times, this many seconds apart.
LINKEDIN_RETRIES = 6
LINKEDIN_BACKOFF = 2.0
# A person waits on a job added by its link, so a LinkedIn page refused is asked again at once, each time from
# the proxy's next address, rather than after the harvest's backoff.
LINKEDIN_LINK_TRIES = 3
# Jobs a describer round reads before looking again for newer ones: about half a minute at the pace six
# addresses allow.
LINKEDIN_ROUND = 120
# The rest after a round that read nothing. LinkedIn answered again a minute after refusing everything
# (2026-11-04): half a minute is not late by much.
LINKEDIN_REST_SECONDS = 30

# ── Himalayas ────────────────────────────────────────────────────────

# How old a copy of its list Himalayas hands over. Its CDN keeps each page two hours (`s-maxage=7200`) and
# answers with it once more while it fetches the next (`stale-while-revalidate`), so a job is in no page for
# up to two hours and a quarter after its own time: of server_db's rows of twelve days half were stored 73
# minutes after, nine in ten 155 (2026-12-12). A run reads back this much past its last full read, and a first
# page that says it is an older copy than this is an unfinished read.
HIMALAYAS_LATE = timedelta(minutes=150)

# ── Jobicy ───────────────────────────────────────────────────────────

# The most Jobicy sends a request, whatever `count` asks for (2026-12-01).
JOBICY_MOST = 100

# ── web3.career ──────────────────────────────────────────────────────

# The most its API sends a request, its newest, with no page after them (its documentation, 2026-12-12).
WEB3CAREER_MOST = 100

# ── Boards read from their sitemaps (`http_apis.SITEMAP_BOARDS`) ─────

# A board's job pages read at once where its robots.txt asks for no delay: karriere.at, Jobbird and eJobs
# answer one in 0.2 to 0.6 s (2026-12-12).
SITEMAP_AT_ONCE = 2
# Seconds before each page, as each one's robots.txt asks (`Crawl-Delay`, 2026-12-12): one at a time, so a
# day's 3,000 Helplavoro offers take under an hour, and eFinancialCareers' 2,000 under six.
HELPLAVORO_PAUSE = 1
EFINANCIALCAREERS_PAUSE = 10
# Jobbird's, one at a time: two at once with none, its first run read 30,443 pages and its CloudFront then
# refused every address we ask from, its robots.txt too (2026-12-13). At two seconds a run reads about 400,
# against the 50 or so a quarter of an hour lists.
JOBBIRD_PAUSE = 2
# meinjob.at's, as its robots.txt asks (2026-12-30): a day's most, 140 jobs, in under half an hour.
MEINJOB_PAUSE = 10
# stellenanzeigen.de's, which asks for none: it dates some 9,000 jobs in two days, more than Jobbird let us
# read at once.
STELLENANZEIGEN_PAUSE = 1
# willhaben's: some 400 pages in an hour, two at once with no pause, and it refused the next (429) for an hour
# (2026-12-30). One every ten seconds is about 130 an hour, of the 330 to 510 jobs it gets a day.
WILLHABEN_PAUSE = 10
# The newest jobs, by the numbers ending their addresses, read of a board that dates its old ones anew
# (`SitemapBoard.newest`): two days of willhaben's and JobLab's, whose numbers rise by up to some 500 a day.
SITEMAP_NEWEST = 1000

# ── Profession.hu ────────────────────────────────────────────────────

# Its ad pages read at once: one takes 1.3 to 1.8 s, and a busy quarter of an hour lists up to a hundred.
PROFESSION_AT_ONCE = 8

# ── The Bundesagentur für Arbeit (Germany) ───────────────────────────

# Its job search's page, and the furthest it reads: page 101 answers 400, "Ergebnismenge überschritten"; 100
# pages went back 16 hours on a weekday morning (2026-12-02).
ARBEITSAGENTUR_PAGE, ARBEITSAGENTUR_PAGES = 100, 100
# Jobs' details read at once: 200 in 1.9 s with no refusal (2026-12-02).
ARBEITSAGENTUR_AT_ONCE = 8

# ── NHS Jobs and Find an apprenticeship (England) ───────────────────

# A page of each, the most each gives: NHS Jobs' `limit` and the apprenticeships API's `PageSize` ("max is
# 100").
NHS_PAGE, APPRENTICESHIPS_PAGE = 100, 100

# ── France Travail (France) ──────────────────────────────────────────

# The list its site's search page reads: the most it sends a request, and the furthest it reads. A "range"
# past its 1,050th answers 500; that deep was 17 hours of a Friday evening and night, its own offers alone
# (2026-12-12).
FRANCE_TRAVAIL_PAGE, FRANCE_TRAVAIL_DEPTH = 150, 1050
# Seconds between its requests: thirty in a row a second apart, and thirty half a second apart, were never
# refused; about twenty in eight seconds were (429) (2026-12-12).
FRANCE_TRAVAIL_PACE = 1.0

# ── Arbeitnow ────────────────────────────────────────────────────────

# Seconds between its API's pages. Its limit says 50 (its x-ratelimit-limit) and not over what time: read
# whole a page every two seconds twice a quarter-hour apart, it refused (429) the second time at its 26th
# page; a page every three, twice, it did not (2026-12-01). Its pages come through a cache, which counts for
# nothing: one is up to half an hour old.
ARBEITNOW_PACE = 3.0

# ── Platsbanken (Sweden) ─────────────────────────────────────────────

# Its JobSearch API's page, and the furthest its search reads: no further than its 2,000th ad.
PLATSBANKEN_PAGE, PLATSBANKEN_LAST = 100, 2000

# ── NVA (Latvia) ─────────────────────────────────────────────────────

# Its vacancy list's page: a request for 5,000 is refused (2026-12-30).
NVA_PAGE = 100

# ── Reed (the UK) ────────────────────────────────────────────────────

# Its API's search: the most a request takes, and how deep it reads, past which it answers 500 (2026-12-01).
REED_PAGE = 100
REED_DEEPEST = 2000
# Jobs its sitemaps' net reads from its details API after a rebuild, the newest first, one at a time: its
# keyed API refused (403) after about 1,390 reads eight at once, for an hour, with no limit published
# (2026-12-01), and a net with no end was refused every run (2026-12-07).
REED_NET_MOST = 100

# ── Teaching Vacancies ───────────────────────────────────────────────

# Jobs its API sends a page.
TEACHING_PAGE = 100
