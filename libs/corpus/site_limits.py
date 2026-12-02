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
# Companies looked for at once, each trying its ATS in turn: at most this many requests at a time, and on one
# ATS. Measured 2026-11-06: eight at once, 4 of 1,820 requests failed to connect; seven ATS sixteen at once
# each, 88 of 280 did, and the look-ups took 101 s of a 60 s budget.
ATS_LOOKUP_AT_ONCE = 8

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
# Jobs a describer round reads before looking again for newer ones and for a sweep: about half a minute at the
# pace six addresses allow.
LINKEDIN_ROUND = 120
# The rest after a round that read nothing. LinkedIn answered again a minute after refusing everything
# (2026-11-04), and a sweep takes one to three minutes: half a minute is late for neither by much.
LINKEDIN_REST_SECONDS = 30

# ── Himalayas ────────────────────────────────────────────────────────

# Himalayas answers at most 20 jobs a page, whatever `limit` asks for (measured 2026-11-03).
HIMALAYAS_PAGE = 20
# How long after its own time a Himalayas job can first be listed: of server_db's 2,037 in three days, half 50
# minutes after, nine in ten 104, 99 in 100 132 (2026-12-01). A run reads back that much past its last full
# read, where reading back to it lost 5 of the 17 of four hours.
HIMALAYAS_LATE = timedelta(minutes=150)

# ── Jobicy ───────────────────────────────────────────────────────────

# The most Jobicy sends a request, whatever `count` asks for (2026-12-01).
JOBICY_MOST = 100

# ── Profession.hu ────────────────────────────────────────────────────

# Its ad pages read at once: one takes 1.3 to 1.8 s, and a busy quarter of an hour lists up to a hundred.
PROFESSION_AT_ONCE = 8

# ── Arbeitnow ────────────────────────────────────────────────────────

# Seconds between its API's pages. Its limit says 50 (its x-ratelimit-limit) and not over what time: read
# whole a page every two seconds twice a quarter-hour apart, it refused (429) the second time at its 26th
# page; a page every three, twice, it did not (2026-12-01). Its pages come through a cache, which counts for
# nothing: one is up to half an hour old.
ARBEITNOW_PACE = 3.0

# ── Reed (the UK) ────────────────────────────────────────────────────

# Its site's own list of jobs, newest first by when each was shown, 25 a page (0.4 s); past about its 400th
# page, 27 hours back, it sends that page again (2026-12-01).
REED_PAGE = 25
# Job pages read at once, for those its sitemaps list and the list did not give: one at a time read 80 in 23 s
# with no refusal, where four at once were refused (429) in a run's first seconds (2026-12-01). Its keyed API
# refused (403) after about 1,390 reads in a burst, for an hour, with no limit published: it is left to the
# describer.
REED_AT_ONCE = 1

# ── Teaching Vacancies ───────────────────────────────────────────────

# Jobs its API sends a page.
TEACHING_PAGE = 100
