"""Settings the operator owns, and the defaults they start from."""
from __future__ import annotations

from pymongo.database import Database

from libs.db import now
from libs.db.models import PlatformSetting

# How often the platform's one-shots run, and the only schedule number in the tree.
PLATFORM_TICK_MIN = 15

# How fresh a posting must be, per source, in hours.
DEFAULT_SOURCE_FRESHNESS_HOURS: dict[str, int] = {
    # How far back the first sweep of a place reaches. After that a sweep reaches back to the place's last
    # full read, however long ago, as far as a job is still shown
    # (`services.harvester.linkedin.sweep_window`).
    "linkedin": 4,
    # Not a statement about Adzuna, which is a live feed — 27 postings inside sixty minutes when
    # probed directly. It is a statement about *us*: the free tier allows ~250 calls a day against
    # ninety-six cycles, so each (country, keyword) pair is asked roughly once every twenty-four
    # hours. A window shorter than the sweep asks for jobs posted since a moment we were not
    # looking, and returns nothing every time. Measured 2026-08-10: 2 of 243 pairs a cycle against
    # a six-hour window produced one row in three cycles.
    "adzuna": 48,
    # Feed-shaped aggregators: what they publish is what is new.
    "himalayas": 12,
    "justjoinit": 12,
    "workingnomads": 24,
    "jobicy": 24,
    # Newest first by when a posting went up or was renewed: everything renewed in the last hour is on its
    # first four pages, and a run walks until a page has nothing inside the window (measured 2026-11-04).
    "nofluffjobs": 2,
    # Read from its sitemaps since 2026-12-01: what changed since the last full read, a day when never read.
    "profession": 24,
    # Its whole API every run, each job of the last day kept: it lists a job from half an hour to hours after
    # it went up, and in no strict order (2026-12-01).
    "arbeitnow": 24,
    # The whole board in one request, so a wider window costs nothing: 100 jobs over a day and a half, the
    # newest 33 hours old on a Sunday evening, when a day's window kept none (2026-11-22).
    "remoteok": 72,
    # What went up in the last two hours, newest first, asked every fifteen minutes, as No Fluff Jobs is.
    "platsbanken": 2,
    # Its site's list, read since 2026-12-01, gives a time to the second and reaches 27 hours back: a day.
    "reed": 24,
    # A job's date has no time, so a window counts from midnight: two days hold today's and yesterday's.
    "teachingvacancies": 48,
    # Feina Activa's offers are dated without a time too; its file is made as asked, so today's are in it.
    "feinaactiva": 48,
    # NAV's feed is asked for what changed since then, every fifteen minutes: two hours of overlap.
    "nav": 2,
    # Czechia's labour office writes a file of each day's changes, dated without a time, and late: the 1
    # December file was still missing at 09:40 UTC on the 2nd (2026-12-02). Four days take in one a day and a
    # half late.
    "uradprace": 96,
    # Jobs first published inside it, a day's date: two days hold today's and yesterday's. Its list is read
    # back to the last full read whatever this says.
    "arbeitsagentur": 48, "hzz": 48,
    # Its feed holds its 1,000 newest jobs, a day and a quarter (2026-12-02).
    "netempregos": 48,
    # Company boards, reached when our token list gets there.
    "greenhouse": 72, "ashby": 72, "lever": 72, "smartrecruiters": 72,
    "recruitee": 72, "breezy": 72, "personio": 72, "workable": 72, "teamtailor": 72,
    # What its reader kept until 2026-11-23, four days, whatever this said (168): now the one window it reads.
    "workday": 96,
}

# Anything not named above (Findwork). A setting until 2026-11-21, with no control in Admin from the day it
# was made: a board's own window is set from its row there (`source_freshness_hours`), this one's among them.
DEFAULT_FRESHNESS_HOURS = 6

# Every source the harvester collects from.
HARVEST_SOURCES: tuple[str, ...] = (
    # Remote-work aggregators.
    "himalayas", "workingnomads", "jobicy", "remoteok",
    # ATS boards, polled directly per company.
    "greenhouse", "ashby", "lever", "smartrecruiters", "recruitee",
    "breezy", "workday", "personio", "workable", "teamtailor",
    # European boards, Sweden's public employment service among them.
    "nofluffjobs", "profession", "justjoinit", "arbeitnow", "platsbanken", "reed", "teachingvacancies", "nav",
    "feinaactiva", "uradprace", "arbeitsagentur", "hzz", "netempregos",
    # Key-gated, enabled only with a credential.
    "findwork", "adzuna",
    # The per-user tier, on the user's own proxy.
    "linkedin",
)

# How many calls a source may make in one 15-minute cycle, for the one source that is metered by the call.
# No source is asked for a word (owner, 2026-11-04), and the two that could only be asked for one, Hiring
# Cafe and Jooble, were removed on 2026-11-06 with the query set that asked them.
DEFAULT_SOURCE_QUERIES_PER_CYCLE: dict[str, int] = {
    # The free tier is roughly 250 calls a day and the cycle runs ninety-six times, so two is what stays
    # inside it: two countries a run, each at its newest.
    "adzuna": 2,
}


# How many results one query may bring back, per source.
DEFAULT_SOURCE_RESULTS_PER_QUERY: dict[str, int] = {
    "justjoinit": 100,
    # The most it sends: its 100 newest were 41 minutes of a burst on 2026-12-01, and it has no next page.
    "jobicy": 100,
}

# How many company boards each ATS polls in one cycle, the rest on the next cycles in turn; 0 is every board,
# every cycle (owner, 2026-11-23: over 3,000 companies, "we need to search all of them"). Measured that day,
# every ATS at once with no ceiling: 626 boards in 71 s once their answers were known (519 unchanged), about
# 8.8 a second, so 3,000 take about six of a run's eleven minutes. A number here again if the run's warning
# says it nears its budget.
DEFAULT_ATS_COMPANIES_PER_CYCLE = 0

# How far back the cycle reads posting URLs looking for company boards it does not already poll,
# and how many rows it will read. Both are guards rather than tuning: the pass is idempotent —
# `add_tokens` ignores a token already enrolled — so the lookback only has to cover the gap since
# the last cycle, with enough margin that a few missed ticks lose nothing. The row cap keeps one
# cycle's cost bounded when a backfill lands a very large batch at once.
ATS_DISCOVERY_LOOKBACK_HOURS = 48
ATS_DISCOVERY_MAX_ROWS = 20_000

# How many postings the shared cycle will fetch descriptions for in one pass: the boards', not LinkedIn's,
# whose text is fetched for the rest of its pass, `proxy_exits` pages at a time.
DEFAULT_DESCRIBE_PER_CYCLE = 200

# How many addresses the site proxy (`HARVEST_PROXY`) sends from, each new connection from the next in
# turn. LinkedIn is read that many pages at once (`services.harvester.linkedin`): its limit is a rate per
# address, ~40 pages a minute (2026-11-04: 240 asked a minute of four addresses got ~180 through, 360
# almost none), and four readers on four addresses reached it. Measured through the proxy, 2026-11-02: one
# reader took 1.1–1.4 s a page, four 0.24–0.47 s, eight on four addresses gave up on 3 of 24. The owner
# went to six addresses on 2026-11-05, and the count stayed four in code, reading at most two thirds of
# what six allow.
DEFAULT_PROXY_EXITS = 6

# How long a posting stays in the corpus before it is archived to a file and deleted
# (`libs.corpus.archive`). Thirty days, the job shelf life (owner, 2026-11-12: "show jobs as old as 30 days
# and retire them afterwards from corpus too"); fifteen from 2026-11-05, thirty from 2026-08-11. A setting
# since 2026-10-30, in Admin → Settings.
#
# One definition, because the number this replaced had two: `CORPUS_HOT_DAYS = 90` in the corpus
# repository against the 30 the owner had stated twice, and the code wins that argument silently.
DEFAULT_CORPUS_RETENTION_DAYS = 30

# How many jobs one archive pass moves out of the database (`libs.corpus.archive`), the operator's in
# Admin → Settings (owner, 2026-12-02: "we can add to the admin page"). The pass runs on the harvest tick,
# so this is a ceiling on the work added to a cycle that already has an 11-minute budget, not a limit on how
# much can ever be archived: the next tick continues where this one stopped. Measured 2026-11-05 at 400,000
# postings: 5,000 a pass took 35.6 s written with xz (`archive.ARCHIVE_PRESET`), 480,000 a day at a pass a
# tick. A keep shortened from 30 days to 21 left 403,427 jobs past it (2026-12-02): about 20 hours at 5,000.
DEFAULT_ARCHIVE_BATCH = 5000

# Where the archive is copied, over SSH to a Linux machine on the network (`libs.ops.archive_copy`; owner,
# 2026-12-02: "the ability to send the archive files to backup on some other device on the network"): its
# address, the account there, the SSH port and the folder. No address is no copy. The operator's, in Admin →
# Storage. The key that signs in is a file on the server (`archive_copy.SSH_DIR`), never a setting.
DEFAULT_ARCHIVE_COPY: dict[str, object] = {"host": "", "user": "", "port": 22, "folder": ""}

# How many days apart the copy runs by itself, from the nightly backup (`deploy/scripts/backup.py`); 0 is
# never. Weekly (owner, 2026-12-02: "say on a weekly basis").
DEFAULT_ARCHIVE_COPY_EVERY_DAYS = 7

# How many days a deleted account is still listed in Admin before the database erases what was kept of it
# (`DeletedAccount`; owner, 2026-12-02: 30). The Privacy Policy states it (`libs.legal.documents`).
DEFAULT_DELETED_ACCOUNT_KEEP_DAYS = 30

# Where the Help page's contact form is emailed, with the person's own address to reply to. The
# FlowSolutions inbox the owner's marketplace app already sends its support mail to.
DEFAULT_SUPPORT_EMAIL = "hello@flow-solutions.xyz"

# Who runs the site, as the law requires it be said before anybody signs up or pays (Hungary's e-commerce act,
# the EU's consumer rights rules, the GDPR): every legal page names them (`libs.legal.documents`). The
# operator's, in Admin → Settings, and never in the code (owner, 2026-11-17: their name off the site and the
# project). Each is one line of text; empty until filled in, and a page then says so where it belongs.
# `registration`: the company's or sole trader's registration number; `tax_number`: the tax or VAT number;
# `hosting`: the hosting provider's name, address and email (Ekertv. 4. § h)).
OPERATOR_FIELDS = ("name", "address", "registration", "tax_number", "phone", "hosting")
DEFAULT_OPERATOR: dict[str, str] = dict.fromkeys(OPERATOR_FIELDS, "")

# The hour of a person's own day (their timezone) their daily email of new jobs goes out, at the
# notifier's next sweep after it.
DEFAULT_EMAIL_DIGEST_HOUR = 8


# How long one harvest cycle may spend before it must stop and let the next tick have the box.
# Below `harvester.service`'s TimeoutStartSec, which is what kills a cycle that ignores this — and
# a killed cycle skips the stages after the one that overran, silently (`test_schedules.py`).
HARVEST_CYCLE_BUDGET_SECONDS = 11 * 60

# The share of that budget the company boards may take, the boards asked longest ago first: the rest wait for
# the next run (`sources.ats.gather_ats`). Every board one crawl lists, 10,730 of them, took 23 minutes on
# the laptop, Workable's 3,664 alone some nine at two at a time; what is left of the run reads the texts.
BOARDS_SHARE_OF_RUN = 0.5

# How long one harvest run may spend searching the stored postings for people's new words, after the boards
# and LinkedIn: it stops there and goes on in the next run (`libs.corpus.terms`). Measured 2026-11-04 at
# 1.5 million postings, the whole store searched for one common word took 612 s, past the unit's 14
# minutes; the postings that can still be shown are about a quarter of it (`test_schedules.py`).
TERMS_BUDGET_SECONDS = 90

# How long one harvest run may spend looking for the company boards of the companies its postings name
# (`services.harvester.cycle._boards_by_name`), last in the run and inside its budget: the rest waits for the
# next run. Measured 2026-11-06, a company took about 1.3 s of requests on seven ATS at eight at once, and
# the laptop's postings named about 5,000 new companies a day, some 50 a run.
BOARD_LOOKUP_BUDGET_SECONDS = 60

# The share of that budget above which a cycle is reported as close to its ceiling. Derived from the
# budget rather than being a second time bound, so raising one raises both.
#
# Measured 2026-08-10, when the ATS backfill took the polled board list from 337 to 641 and the
# cycle went from seconds to minutes: the peak was 8.4 minutes (76% of budget), the cycle after it
# 5.6 minutes (51%), and the one before 30.7 seconds (5%). 0.75 reports the one cycle worth knowing
# about and stays quiet for the routine ones — and a threshold that fires on the routine case is a
# line an operator learns to skip past, which is the same as no line (ROADMAP 6az).
HARVEST_CYCLE_WARN_FRACTION = 0.75

# How old a posting may be and still be worth scoring and sending. A different question from the
# freshness windows above, which say how far back to *ask* a source: this one is how long a posting
# already in the corpus stays a candidate, and it is the only age check between the corpus and a
# user's feed. Thirty days (owner, 2026-11-12: "instead of 15 days its 30 days now"), so a free account,
# a week behind (`free_delay_hours`), still has three weeks of them; a week from 2026-11-07, a day before.
# The Jobs page opens on the last 24 hours, and "Posted" reaches back the rest.
DEFAULT_JOB_MAX_AGE_HOURS = 720

# The floor a source's delivery window may not go below, because below it that source stops
# existing rather than getting stricter.
#
# Measured 2026-08-09 against the live corpus, counting open postings inside each window. At the
# operator's setting of 6 hours, **fifteen of seventeen sources returned nothing at all** — not
# because their jobs were poor but because a board that publishes a few times a day has nothing
# posted in the last six hours. `arbeitnow` is the extreme: 2,691 open jobs and zero inside 72
# hours, harvested every cycle and discarded in full.
#
# So one global window does not mean "fresher jobs", it means "LinkedIn only". These numbers are
# the smallest window at which each source still answers with a useful count rather than a token
# one or two — remeasured against the live corpus on 2026-08-10, and **the direction is worth
# stating because it is the opposite of the intuition**: a smaller number here is *stricter* and
# yields fewer jobs, not fresher ones. There is nothing to gain by lowering one below what its
# source can serve, and `hiringcafe` is what that costs — it sat at 12 hours, where the corpus
# holds one open posting, while at 168 it holds 526 (it was removed on 2026-11-06, unreadable).
#
# A floor below the harvest window (`source_freshness_hours`) discards rows the cycle just paid to
# fetch, so the two are set together in the admin panel.
SOURCE_MIN_AGE_HOURS: dict[str, int] = {
    # Live aggregators: they publish continuously, so an hour is a real window and not an outage.
    "linkedin": 1,          # 152 open postings inside 60 minutes
    # A few times an hour.
    "himalayas": 6,         # 1 at 1h, 42 at 6h
    "justjoinit": 6,        # 4 at 1h, 20 at 6h
    "profession": 12,       # 6 at 6h, 23 at 12h
    # The board APIs.
    "nofluffjobs": 48,      # 17 at 6h, 87 at 48h
    # Bounded by our own sweep rather than by the board: see the note in the harvest windows above.
    # A floor below the harvest window discards what the cycle just paid to fetch.
    "adzuna": 48,
    # Company boards, reached when the token list gets to them rather than when they publish, so
    # the whole family keeps the window it is polled over. A floor below that is not "fresher": it
    # is the describe and embed spend for rows that are dropped before anybody sees them, and
    # `recruitee` was the worst of it at 168 hours fetched against 24 delivered.
    "greenhouse": 72,       # 7 at 6h, 21 at 72h
    "lever": 72,            # 7 at 6h, 16 at 72h
    "ashby": 72,            # 30 at 6h, 152 at 72h
    "smartrecruiters": 72,  # 118 at 6h, 257 at 72h
    "recruitee": 72,        # 10 at 6h, 16 at 72h
    "personio": 72,
    "teamtailor": 72,
    # Weekly batches and slow boards. A tighter window here is not stricter, it is off.
    "workday": 168,         # 6 at 24h, 133 at 168h
    "breezy": 168,          # 4 at 6h, 21 at 168h
    "jobicy": 168,          # 3 at 12h, 13 at 168h
    "workingnomads": 168,   # nothing inside 72h, 14 at 168h
    "workable": 168,
    "findwork": 168,        # a developer board, and a thin one
}

# A source nobody measured gets the global window and nothing else.
DEFAULT_SOURCE_MIN_AGE_HOURS = 24


def source_min_ages(db: Database | Snapshot) -> dict[str, int]:
    """The delivery floor per source, with the operator's overrides applied over the measured map.

    The twin of `freshness_hours`, and it needed to become one. That setting says how far back a
    source is *asked*; this says how long what it returned stays a candidate. Both are per-source
    hour maps on adjacent halves of one pipeline, but only the first had a control — so an operator
    could widen a source's harvest window in the panel, watch the corpus fill with rows, and never
    learn that a floor they could not see was discarding them. Now they are set in the same place.
    """
    stored = get(db, "source_min_age_hours") or {}
    merged = dict(SOURCE_MIN_AGE_HOURS)
    merged.update({str(name).lower(): int(hours) for name, hours in stored.items()})
    return merged


# The model each provider writes each thing with, until the operator says otherwise: a CV, a cover letter, and
# the help chat's answers (`WRITES`). One model a provider for all three until 2026-11-30, when the owner
# asked for "models for both the cv and the cover to switch if needed": a letter could not go to a bigger
# model without every CV and the chat going with it.
#
# **Haiku, deliberately**: the fast tier, for a CV done in under 20 s. Haiku 5.5 since 2026-11-10 (owner),
# chosen before the new CV and cover-letter prompts are written and tuned on it, Claude's first; a model
# change is a measured change (CLAUDE.md §3a, §4). It thinks adaptively only, and answers a token budget
# with a 400 (`libs.llm.client._thinking`). The Gemini and OpenAI entries run the same
# prompts unmeasured — they exist because the owner chose own-key providers, and they are settings
# so a better or cheaper model is a panel change rather than a deploy. Both were each provider's
# documented recommendation on 2026-10-28: "For any new projects, use our latest models: 3.5
# Flash-Lite or 3.8 Flash" (ai.google.dev), and GPT-6 Luna "for cost-sensitive, high-volume
# workloads" (developers.openai.com), whose `gpt-5-mini` is deprecated.
WRITES = ("cv", "cover", "chat")
_EACH_PROVIDER = {
    "anthropic": "claude-haiku-5-5",
    "gemini": "gemini-3.8-flash",
    "openai": "gpt-6-luna",
    # A ChatGPT sign-in, through Codex (`libs.llm.cli`). Sol, named (owner, 2026-11-19): left empty it was
    # Codex's own choice for the plan, which was Sol on Plus that day, so a change at OpenAI would have
    # changed every ChatGPT document and its cost with nothing changed here. Terra lean costs a quarter of a
    # letter and wrote weaker closes and reasons; Luna flatter ones (CHANGELOG 2026-11-19, evening).
    "codex": "gpt-6.2-sol",
}
DEFAULT_DOCUMENT_MODELS: dict[str, dict[str, str]] = {kind: dict(_EACH_PROVIDER) for kind in WRITES}

# How hard Claude thinks before it writes a CV or a letter (`output_config.effort`; Claude Code's `--effort`),
# told on every call so an API key and a Claude sign-in write alike: unset, a key ran at the model's own
# default and a sign-in at Claude Code's, which nobody had chosen. Medium, measured 2026-11-11 (CHANGELOG); a
# letter high since 2026-12-01 (owner: "lets do high effort"; a blind reader preferred high to medium, 10 to 6
# of 19). Claude's alone: the OpenAI and Gemini clients take no effort, and a ChatGPT sign-in thinks at
# Codex's own setting for its model.
CLAUDE_EFFORTS = ("low", "medium", "high", "xhigh", "max")
DEFAULT_CLAUDE_EFFORT: dict[str, str] = {"cv": "medium", "cover": "high"}

# How long a built document waits to be downloaded before the docgen worker deletes it (D9:
# generated documents are ephemeral). An hour covers "build, then download" with room to spare; a
# person who comes back later builds it again.
DEFAULT_DOCUMENT_KEEP_HOURS = 1

# Whether the help chat answers (`services/api/support_routes.py`): 1 is on. Its prompt,
# `libs/prompts/support.md`, was approved by the owner on 2026-10-30 (CLAUDE.md §3a). It answers with
# `document_models`' "chat".
DEFAULT_SUPPORT_CHAT_ENABLED = 1

# How many days free a membership starts with (owner, 2026-11-11: "a 7 day free trial"), for somebody who
# never had a subscription; 0 is none. The membership's alone: Starter has no trial (owner, 2026-11-17;
# `libs.membership.TRIALS`). The price is Stripe's, picked with `STRIPE_PRICE_ID` (`billing_routes`).
DEFAULT_TRIAL_DAYS = 7

# How long after it is found a job reaches a free account's list, in hours (owner, 2026-11-12: "only jobs
# that have passed the 7 day mark should appear for them"), and a Starter account's (owner, 2026-11-16: "once
# they are 3 days old"). Each leaves with everybody's, at the job shelf life, which must be the longer
# (`services.api.admin_routes.write_setting`), and Starter's is never the longer of the two: Starter has
# everything Free has (`libs.membership.PLANS`). 0 shows the jobs as they come.
DEFAULT_FREE_DELAY_HOURS = 168
DEFAULT_STARTER_DELAY_HOURS = 72

# What the landing page's three pricing cards say of their own, Free, Starter and Member (owner, 2026-11-12
# and 2026-11-16), the operator's to change in Admin (`services.api.pricing_routes`). The lines of what each
# plan gives and lacks are `pricing_lines`, below; which card ticks which follows the plans fixed in code
# (`libs.membership.PLANS`) and the waits, so no card can promise what its plan does not give. Neither is a
# price (Stripe's), the price it is shown as reduced from (`price_was`) or the free days (`trial_days`), each
# filled in where the cards are drawn. A card's lists saved before 2026-11-16's plans (`benefits`,
# `left_out`, `also`) and its line under the name (`tagline`) are not read. `highlight` is the band under a
# paid plan's price, read at a glance while scrolling: the price kept for as long as they stay (owner,
# 2026-11-16: "lifetime").
# `crossed`: what a card crosses out, up to four of what its plan lacks, said by each area's first line
# (owner, 2026-11-17: "adding like 3-4 negatives to each offer except member ... make them powerful and the
# most important"). `bonus`: what a card gives apart, marked as a bonus (owner, 2026-11-17: "the ATS check as
# a bonus to the members plan"). Both name areas (`libs.membership.AREAS`); which a plan has is the plans', so
# neither can cross out what a plan gives or give what it lacks (`services.api.pricing_routes.PricingCards`).
DEFAULT_PRICING_CARDS: dict[str, dict[str, object]] = {
    "free": {
        "name": "Free",
        "highlight": "",
        "button": "Start free",
        "note": "No card needed. Upgrade when you like.",
        "crossed": ["early_jobs", "alerts", "match_scores", "cvs"],
        "bonus": [],
    },
    "starter": {
        "name": "Starter",
        # The price a plan is joined at is kept for as long as it runs (owner, 2026-11-16: "lifetime").
        "highlight": "Price locked for life",
        "button": "Start with Starter",
        # No free days on Starter (owner, 2026-11-17): billed from its first day.
        "note": "Card needed. Cancel any time.",
        "crossed": ["early_jobs", "cvs", "covers", "add_job"],
        "bonus": [],
    },
    "member": {
        "name": "Member",
        "highlight": "Price locked for life",
        "button": "Start your free trial",
        # One line on the card (owner, 2026-11-16).
        "note": "Card needed. Free to cancel in the trial.",
        "crossed": [],
        "bonus": ["ats_checks"],
    },
}

# What the pricing cards' lines say, the operator's in Admin (owner, 2026-11-17: "make sure the bullet points
# and the benefits as well as the crossed out sections appear in admin all the time"), as the words and the
# question mark's words of each. Which card ticks a line and which crosses it out is not here: that is the
# plans, fixed in code (`libs.membership.PLANS`), so no wording can promise what a plan does not give
# (`services.api.pricing_routes.lines_of`).
# - `wait` and `now`: how soon a plan sees a new job, for a plan that waits and one that does not. `{wait}` is
#   filled in with each plan's own wait, set above, so the words never hold a number of their own.
# - `everything`: a paid card's first line, all of the card before it (owner, 2026-11-17: "everything in free
#   plan"); `{plan}` is that card's name.
# - `everyone`: what every account has, a line each (owner, 2026-11-17: "reduce some negative parts of the
#   free plan and instead, add more positives"); Free's own lines, and "Everything in Free plan" after it.
# - `areas`: what each paid area gives (`libs.membership.AREAS`), a line or more each, ticked on the plans
#   that have it; a card crosses out its choice of them (`pricing_cards[...].crossed`) by each one's first
#   line.
# Each line fits on one line of a card from a 320px phone up (owner, 2026-11-16).
DEFAULT_PRICING_LINES: dict[str, object] = {
    "wait": {"text": "See new jobs after {wait}",
             "more": "A new job joins your list {wait} after we find it."},
    "now": {"text": "See new jobs right away",
            "more": "A new job joins your list as soon as we have found and read it, so you can apply among "
                    "the first."},
    "everything": {"text": "Everything in {plan} plan",
                   "more": "Every line ticked on the {plan} plan is in this plan too."},
    "everyone": [
        {"text": "Every job site in one list",
         "more": "Jobs from every job site we read, matched to the words you search for, in one list."},
        {"text": "Jobs from company sites",
         "more": "Straight from companies' own career pages, as well as the job boards."},
        {"text": "Never the same job twice",
         "more": "A job posted on several sites is shown once, and one you skip or apply to leaves your "
                 "list."},
        {"text": "Filter jobs your way",
         "more": "Filter by when a job was posted, its site, country and city, and whether it is remote; "
                 "and add words that hide any job that has them."},
        {"text": "Save jobs for later",
         "more": "Bookmark a job, and it waits for you under Bookmarks until you apply or take it off."},
        {"text": "Track every application",
         "more": "Keep each job you applied to in one place, and mark how far it got: interview, offer, "
                 "the job."},
    ],
    "areas": {
        "alerts": [
            {"text": "Job alerts sent to you",
             "more": "A notification for each new job on your list, so you don't have to keep checking."}],
        "match_scores": [
            {"text": "Match score on every job",
             "more": "Each job is scored out of 10 for how well it fits your CV, cover letter and About "
                     "you."},
            {"text": "Filter by match score",
             "more": "Show only the jobs that fit you best: 7 out of 10 or more, say."}],
        "cvs": [
            {"text": "A CV made for each job",
             "more": "One tap writes a CV for that job with your own AI account."}],
        "covers": [
            {"text": "A cover letter for each job",
             "more": "One tap writes a cover letter for that job with your own AI account."}],
        "ats_checks": [
            {"text": "Official ATS checks",
             "more": "Before you get it, every CV and cover letter is read back the way an applicant "
                     "tracking system (ATS) reads it: the software companies sort applications with."}],
        "add_job": [
            {"text": "Add jobs from any site",
             "more": "Paste the link of a job you found anywhere else: it joins your list, with a CV and "
                     "cover letter for it like any other."}],
        "team_access": [
            {"text": "A chat with the team",
             "more": "A members' chat with the people who build Mahoraga: get help, and tell us what to "
                     "build next."}],
    },
}

# The members' chat with the people who build the site, a link to a group the owner runs (owner, 2026-11-16:
# "direct access"), shown to whoever has `team_access` on the Help page. Empty is none: nothing is shown, and
# the Member card does not promise it.
DEFAULT_MEMBERS_CHANNEL_URL = ""

# The site's own places on social networks, for everybody. Discord is where people join, say what they think
# and ask the people who build it for what they want (owner, 2026-11-18: "users can join and share their
# thoughts as well as their requests to the devs"): under the landing page's Ask and in the app. The others
# are at the landing page's foot alone (owner, 2026-11-23: "they don't need to be mentioned anywhere else").
# A link each, the operator's in Admin → Settings, the owner's to begin with; empty is not shown. A network's
# name and picture are the site's (`web/src/socials.tsx`): another network is a line there and a name here.
SOCIAL_NETWORKS = ("discord", "facebook", "tiktok", "instagram")
DEFAULT_SOCIALS: dict[str, str] = {
    "discord": "https://discord.gg/UR3FNC4gyT",
    "facebook": "https://www.facebook.com/profile.php?id=61596985945304",
    "tiktok": "https://www.tiktok.com/@mahoraga.cc",
    "instagram": "https://www.instagram.com/mahoraga.cc/",
}

# The price each plan is shown as reduced from, in the smallest unit of the plan's currency (2999 is 29.99),
# the operator's in Admin → Subscriptions; 0 shows none. The card crosses it out beside Stripe's price and
# works out the saving, so the two cannot disagree (owner, 2026-11-16: 4.99 from 29.99, 2.99 from 18.99).
DEFAULT_PRICE_WAS = {"member": 2999, "starter": 1899}


DEFAULTS: dict[str, object] = {
    "job_max_age_hours": DEFAULT_JOB_MAX_AGE_HOURS,
    "source_freshness_hours": DEFAULT_SOURCE_FRESHNESS_HOURS,
    # Its twin, and deliberately adjacent: one says how far back a source is asked, the
    # other how long what it returned stays deliverable. Kept in one place so an operator
    # cannot widen the first while an invisible second discards the result.
    "source_min_age_hours": SOURCE_MIN_AGE_HOURS,
    "source_queries_per_cycle": DEFAULT_SOURCE_QUERIES_PER_CYCLE,
    "source_results_per_query": DEFAULT_SOURCE_RESULTS_PER_QUERY,
    "ats_companies_per_cycle": DEFAULT_ATS_COMPANIES_PER_CYCLE,
    "describe_per_cycle": DEFAULT_DESCRIBE_PER_CYCLE,
    "proxy_exits": DEFAULT_PROXY_EXITS,
    "document_models": DEFAULT_DOCUMENT_MODELS,
    "claude_effort": DEFAULT_CLAUDE_EFFORT,
    "document_keep_hours": DEFAULT_DOCUMENT_KEEP_HOURS,
    "support_chat_enabled": DEFAULT_SUPPORT_CHAT_ENABLED,
    "corpus_retention_days": DEFAULT_CORPUS_RETENTION_DAYS,
    "archive_batch": DEFAULT_ARCHIVE_BATCH,
    "archive_copy": DEFAULT_ARCHIVE_COPY,
    "archive_copy_every_days": DEFAULT_ARCHIVE_COPY_EVERY_DAYS,
    "deleted_account_keep_days": DEFAULT_DELETED_ACCOUNT_KEEP_DAYS,
    "support_email": DEFAULT_SUPPORT_EMAIL,
    "operator": DEFAULT_OPERATOR,
    "email_digest_hour": DEFAULT_EMAIL_DIGEST_HOUR,
    "trial_days": DEFAULT_TRIAL_DAYS,
    "free_delay_hours": DEFAULT_FREE_DELAY_HOURS,
    "starter_delay_hours": DEFAULT_STARTER_DELAY_HOURS,
    "pricing_cards": DEFAULT_PRICING_CARDS,
    "pricing_lines": DEFAULT_PRICING_LINES,
    "price_was": DEFAULT_PRICE_WAS,
    "members_channel_url": DEFAULT_MEMBERS_CHANNEL_URL,
    "socials": DEFAULT_SOCIALS,
}


class Snapshot(dict):
    """Every stored setting, read in one query, for a caller about to ask many. Pass it wherever a
    getter here takes `db`: the answers are the same, and the database is asked once, not once a
    question. `/admin/sources` asked 85 times, 2.7 s against Atlas (2026-11-03). Made per request, so
    it is never older than the request that made it."""


def snapshot(db: Database) -> Snapshot:
    rows = db[PlatformSetting.COLLECTION].find({}, {"value": 1})
    return Snapshot({row["_id"]: row["value"] for row in rows})


def get(db: Database | Snapshot, key: str) -> object:
    """One setting, or its default."""
    if key not in DEFAULTS:
        raise KeyError(f"unknown platform setting {key!r}; known: {sorted(DEFAULTS)}")
    if isinstance(db, Snapshot):
        value = db.get(key)
    else:
        stored = db[PlatformSetting.COLLECTION].find_one({"_id": key}, {"value": 1})
        value = None if stored is None else stored["value"]
    return DEFAULTS[key] if value is None else value


def all_settings(db: Database) -> dict[str, object]:
    """Every setting with its current value — what the admin panel renders."""
    stored = snapshot(db)
    values = {key: stored.get(key, default) for key, default in DEFAULTS.items()}
    models = {kind: {provider: document_model(stored, provider, kind) for provider in each}
              for kind, each in DEFAULT_DOCUMENT_MODELS.items()}
    return values | {"socials": social_links(stored), "document_models": models,
                     "claude_effort": {kind: claude_effort(stored, kind) for kind in DEFAULT_CLAUDE_EFFORT}}


def social_links(db: Database | Snapshot) -> dict[str, str]:
    """Each network's link (`SOCIAL_NETWORKS`): the operator's where they saved one, else the default. A
    setting saved before a network was added holds no line for it, and the network shows all the same."""
    stored = get(db, "socials") or {}
    return {network: stored.get(network, DEFAULT_SOCIALS[network]) for network in SOCIAL_NETWORKS}


def put(db: Database, key: str, value: object, *, by: str | None = None) -> None:
    """Set one setting."""
    if key not in DEFAULTS:
        raise KeyError(f"unknown platform setting {key!r}; known: {sorted(DEFAULTS)}")
    db[PlatformSetting.COLLECTION].update_one(
        {"_id": key}, {"$set": {"value": value, "updated_by": by, "updated_at": now()}}, upsert=True)




def queries_per_cycle(db: Database | Snapshot, source: str) -> int | None:
    """How many calls this source may make this cycle, or `None` for a source not metered by the call."""
    per_source = get(db, "source_queries_per_cycle") or {}
    if source in per_source and source in DEFAULT_SOURCE_QUERIES_PER_CYCLE:
        return int(per_source[source])
    return DEFAULT_SOURCE_QUERIES_PER_CYCLE.get(source)


def results_per_query(db: Database | Snapshot, source: str) -> int | None:
    """How deep one query to this source may reach, or `None` when the source has no such control."""
    stored = get(db, "source_results_per_query") or {}
    if source in stored:
        return int(stored[source])
    return DEFAULT_SOURCE_RESULTS_PER_QUERY.get(source)


def ats_companies_per_cycle(db: Database | Snapshot) -> int:
    """How many company boards each ATS polls in one cycle, 0 being every board. Read as stored: `... or the
    default` read a stored 0 as 400, so every board was a value nobody could set."""
    return int(get(db, "ats_companies_per_cycle"))


def describe_per_cycle(db: Database) -> int:
    """How many postings the shared cycle fetches descriptions for in one pass."""
    return int(get(db, "describe_per_cycle") or DEFAULT_DESCRIBE_PER_CYCLE)


def proxy_exits(db: Database) -> int:
    """How many addresses the site proxy sends from: how many LinkedIn pages are read at once."""
    return max(1, int(get(db, "proxy_exits")))


def document_model(db: Database | Snapshot, provider: str, kind: str) -> str:
    """The model this provider writes this (`WRITES`) with: the operator's choice, else the default. A row
    saved before a kind was added, or in the shape before 2026-11-30 (one model a provider), names none for
    it, and the default is used; Admin's next save writes the whole shape."""
    chosen = (get(db, "document_models") or {}).get(kind)
    named = (chosen if isinstance(chosen, dict) else {}).get(provider)
    return str(named or DEFAULT_DOCUMENT_MODELS[kind][provider])


def claude_effort(db: Database | Snapshot, kind: str) -> str:
    """How hard Claude thinks before it writes a CV or a letter (`CLAUDE_EFFORTS`)."""
    return str((get(db, "claude_effort") or {}).get(kind) or DEFAULT_CLAUDE_EFFORT[kind])


def document_keep_hours(db: Database) -> int:
    """How many hours a built document is kept for download."""
    return int(get(db, "document_keep_hours"))


def corpus_retention_days(db: Database) -> int:
    """How many days a posting stays in the corpus before it is archived."""
    return int(get(db, "corpus_retention_days"))


def archive_batch(db: Database) -> int:
    """How many jobs one archive pass moves out of the database."""
    return int(get(db, "archive_batch"))


def freshness_hours(db: Database | Snapshot, source: str) -> int:
    """How fresh a posting from this source must be."""
    per_source = get(db, "source_freshness_hours") or {}
    if source in per_source:
        return int(per_source[source])
    if source in DEFAULT_SOURCE_FRESHNESS_HOURS:
        return DEFAULT_SOURCE_FRESHNESS_HOURS[source]
    return DEFAULT_FRESHNESS_HOURS
