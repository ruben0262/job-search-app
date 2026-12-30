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
    # Its 100 newest in one ask, which its API gives a day or more after the site lists them: at 18:45 UTC on
    # 2026-12-14 its newest was 37 hours old, while the site showed four from 4 to 18 hours old. A day's
    # window kept none from 2026-12-12 on; three days, as Remote OK's.
    "web3career": 72,
    # Newest first by when a posting went up or was renewed: everything renewed in the last hour is on its
    # first four pages, and a run walks until a page has nothing inside the window (measured 2026-11-04).
    "nofluffjobs": 2,
    # Read from its sitemaps since 2026-12-01: every ad they date inside it not read at that date yet.
    "profession": 24,
    # Read from their sitemaps (2026-12-12), each listing once a date. karriere.at's is made once a day, its
    # jobs at the moment each went up, up to a day before; Helplavoro's and eFinancialCareers' date one by the
    # day, so two days hold today's and yesterday's; Jobbird's and eJobs' to the second, eJobs' every one anew
    # each morning.
    "karriere": 48, "jobbird": 48, "ejobs": 48, "helplavoro": 48, "efinancialcareers": 48,
    # The same (2026-12-30): stellenanzeigen.de's and CV.lt's date many by the day, nachrichten.at's and
    # greenjobs.de's date none, each read once whatever this says, and Djinni's feed holds 16 hours.
    "willhaben": 48, "tirolerjobs": 48, "nachrichten": 48, "meinjob": 48, "stellenanzeigen": 48,
    "greenjobs": 48, "cvlt": 48, "kandideeri": 48, "joblab": 48, "djinni": 48,
    # Its whole API every run, each job of the last day kept: it lists a job from half an hour to hours after
    # it went up, and in no strict order (2026-12-01).
    "arbeitnow": 24,
    # The whole board in one request, so a wider window costs nothing: 100 jobs over a day and a half, the
    # newest 33 hours old on a Sunday evening, when a day's window kept none (2026-11-22).
    "remoteok": 72,
    # What went up in the last two hours, newest first, asked every fifteen minutes, as No Fluff Jobs is.
    "platsbanken": 2,
    # Its API's search, read since 2026-12-12: a job's date has no time, so two days hold today's and
    # yesterday's.
    "reed": 48,
    # A job's date has no time, so a window counts from midnight: two days hold today's and yesterday's.
    "teachingvacancies": 48,
    # Feina Activa's offers are dated without a time too; its file is made as asked, so today's are in it.
    "feinaactiva": 48,
    # NAV's feed is asked for what changed since then, every fifteen minutes: two hours of overlap.
    "nav": 2,
    # Czechia's labour office writes a file a day, dated without a time, a day or more late (2026-12-07). A
    # week takes in a weekend and a file that came late; what is held already is not read again.
    "uradprace": 168,
    # Croatia's seasonal ads, all dated by their site's last import, on 2026-12-23: a month, for a deploy to
    # come in.
    "hzz": 720,
    # Jobs first published inside it, a day's date: two days hold today's and yesterday's. Its list is read
    # back to the last full read whatever this says.
    "arbeitsagentur": 48,
    # Its feed holds its 1,000 newest jobs, a day and a quarter (2026-12-02).
    "netempregos": 48,
    # Newest first to the minute, read back to the last full read whatever this says.
    "nhsjobs": 48, "apprenticeships": 48, "nva": 48,
    # Newest first to the second, read back to the last full read whatever this says; a first read goes back
    # this far, a day of its offers (7,201 on 2026-12-12).
    "francetravail": 24,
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
    "nhsjobs", "apprenticeships", "francetravail", "nva",
    # Read from their sitemaps, by their owners' consent (owner, 2026-12-12).
    "karriere", "jobbird", "ejobs", "helplavoro", "efinancialcareers",
    # Read from theirs, open to anybody's reading (2026-12-30).
    "willhaben", "tirolerjobs", "nachrichten", "meinjob", "stellenanzeigen", "greenjobs", "cvlt",
    "kandideeri", "joblab", "djinni",
    # Key-gated, enabled only with a credential.
    "findwork", "adzuna", "web3career",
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

# How far back the cycle reads posting URLs looking for company boards it does not already poll,
# and how many rows it will read. Both are guards rather than tuning: the pass is idempotent —
# `add_tokens` ignores a token already enrolled — so the lookback only has to cover the gap since
# the last cycle, with enough margin that a few missed ticks lose nothing. The row cap keeps one
# cycle's cost bounded when a backfill lands a very large batch at once.
ATS_DISCOVERY_LOOKBACK_HOURS = 48
ATS_DISCOVERY_MAX_ROWS = 20_000

# How many addresses the site proxy (`HARVEST_PROXY`) sends from, each new connection from the next in
# turn. LinkedIn is read that many pages at once (`services.harvester.linkedin`): its limit is a rate per
# address, ~40 pages a minute (2026-11-04: 240 asked a minute of four addresses got ~180 through, 360
# almost none), and four readers on four addresses reached it. Measured through the proxy, 2026-11-02: one
# reader took 1.1–1.4 s a page, four 0.24–0.47 s, eight on four addresses gave up on 3 of 24. The owner
# went to six addresses on 2026-11-05, and the count stayed four in code, reading at most two thirds of
# what six allow.
DEFAULT_PROXY_EXITS = 6

# Whether jobs are read and kept in every country somebody picked (1) or in Europe's alone (0), LinkedIn and
# the boards alike (`source_config.kept_countries`), in Admin → Settings. Six proxy addresses read about 231
# of LinkedIn's pages a minute, shared by the sweep and the texts, and a busy hour's new jobs took all of it;
# the United States and Canada were 37% of them, picked by one and two of seven accounts (2026-12-09). Europe
# alone until there are more addresses (owner: "focus only on europe, we can upgrade when we have more
# proxies ... limit the company boards also"). Europe is the site's own (`geo.continent_of`).
DEFAULT_READ_EVERYWHERE = 0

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

# Where the Help page's contact form is emailed, with the person's own address to reply to, and the address
# every legal page gives. The FlowSolutions inbox the owner's marketplace app already sends its support mail
# to. Here, not in Admin, since 2026-12-05 (owner: "support address ... can be moved to a config").
SUPPORT_EMAIL = "hello@flow-solutions.xyz"

# The hour of a person's own day (their timezone) their daily email of new jobs goes out, at the
# notifier's next sweep after it (`libs.mail.daily`).
DEFAULT_EMAIL_DIGEST_HOUR = 8
# Whether the request for a review goes (`libs.mail.review`): 1 on, 0 off. Off until the owner has read it
# (owner, 2026-12-22: "before we enable the review collecting email, let me confirm the wording").
DEFAULT_REVIEW_EMAIL = 0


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

# The most of a person's newest matches one Jobs list reads, whatever time they pick (`libs.matching._read`):
# a list with more is its newest, and says so. Enough for a broad search's whole day, which is what it is for
# (owner, 2026-12-12: "5000 is fine ... ideally its enough for us to store all the jobs every day"): the
# first account's words matched about 3,300 jobs a day among 2.1 million. A read costs what it reads, about
# 84 µs a job and 190 µs with a match score picked: "Any time" read 60,000 in 5.1 s, and 10.6 s with a
# score, every minute for the count of new jobs too; 5,000 in 0.42 s and 1.2 s (2026-12-12).
DEFAULT_LIST_MOST = 5_000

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

# How hard ChatGPT is told to think, on a ChatGPT sign-in (`CliClient.codex_effort`): "" is not told, Codex's
# own setting for its model, which every ChatGPT document was written at until this was a choice (owner,
# 2026-12-05: "how hard claude or gpt thinks"). A change changes every ChatGPT user's documents (§3b).
GPT_EFFORTS = ("", "low", "medium", "high")
DEFAULT_GPT_EFFORT: dict[str, str] = {"cv": "", "cover": ""}

# The models Admin offers for each provider, the defaults above first: Claude's current family, and the
# ChatGPT models the bench has run (CHANGELOG). A name stored that is not here is offered too. Gemini is off
# the site (owner, 2026-11-22), so none is offered; its row in `document_models` stays for the code kept.
MODELS: dict[str, tuple[str, ...]] = {
    "anthropic": ("claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2"),
    "codex": ("gpt-6.2-sol", "gpt-6.2-astra", "gpt-6.1-terra", "gpt-6-luna"),
    "openai": ("gpt-6-luna", "gpt-6.2-sol", "gpt-6.2-astra", "gpt-6.1-terra"),
}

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
# `libs.membership.TRIALS`). The price is Stripe's, made from Admin (`stripe_prices`, below).
DEFAULT_TRIAL_DAYS = 7

# How long after it is found a job reaches a free account's list, in hours (owner, 2026-11-12: "only jobs
# that have passed the 7 day mark should appear for them"), and a Starter account's (owner, 2026-11-16: "once
# they are 3 days old"). Each leaves with everybody's, at the job shelf life, which must be the longer
# (`services.api.admin_routes.write_setting`), and Starter's is never the longer of the two: Starter has
# everything Free has (`libs.membership.PLANS`). 0 shows the jobs as they come.
DEFAULT_FREE_DELAY_HOURS = 168
DEFAULT_STARTER_DELAY_HOURS = 72

# How many of the new jobs reach a free account's list as they are found, and a Starter account's, one in so
# many (owner, 2026-12-23: "the 1 in 5 and 1 in 2 models are great"), before the plan's wait above brings
# every job: picked by a number each job is given at random, never by how well it fits anybody. 0 is none at
# once, as before, and 1 every one. Starter never has fewer than Free
# (`services.api.admin_routes.write_setting`).
DEFAULT_FREE_ONE_IN = 5
DEFAULT_STARTER_ONE_IN = 2

# What each of the landing page's three pricing cards, Free, Starter and Member, gives apart, the operator's
# to change in Admin (`services.api.pricing_routes`). `bonus`: what a card gives apart, marked as a bonus
# (owner, 2026-11-17: "the ATS check as a bonus to the members plan"), by area (`libs.membership.AREAS`);
# which a plan has is the plans', so no card can give what its plan lacks. A card no longer crosses out what
# its plan lacks (owner, 2026-12-23: "that might be too much"); the `crossed` saved before then is not read.
# Every word on the cards is the site's, in each language it is read in (`web/src/i18n`,
# `offer`), since 2026-12-05 (owner: "the offer should be translated too"): typed here they were English
# alone, and a line changed in Admin would have left its translations saying what it no longer said. The words
# saved before then (`name`, `highlight`, `button`, `note`, and `pricing_lines`) are not read, and the deploy
# deletes the second.
DEFAULT_PRICING_CARDS: dict[str, dict[str, object]] = {
    "free": {"bonus": []},
    "starter": {"bonus": []},
    "member": {"bonus": ["ats_checks"]},
}

# The members' chat with the people who build the site, a link to a group the owner runs (owner, 2026-11-16:
# "direct access"), shown to whoever has `team_access` on the Help page. Empty is none: nothing is shown, and
# the Member card does not promise it.
DEFAULT_MEMBERS_CHANNEL_URL = ""

# The site's own places on social networks, for everybody. Discord is where people join, say what they think
# and ask the people who build it for what they want (owner, 2026-11-18: "users can join and share their
# thoughts as well as their requests to the devs"): under the landing page's Ask and in the app. The others
# are at the landing page's foot alone (owner, 2026-11-23: "they don't need to be mentioned anywhere else").
# A link each, here since 2026-12-05 (owner: "social links ... can be moved to a config"); empty is not shown.
# A network's name and picture are the site's (`web/src/socials.tsx`): another is a line there and here.
SOCIALS: dict[str, str] = {
    "discord": "https://discord.gg/UR3FNC4gyT",
    "facebook": "https://www.facebook.com/profile.php?id=61596985945304",
    "tiktok": "https://www.tiktok.com/@mahoraga.cc",
    "instagram": "https://www.instagram.com/mahoraga.cc/",
}

# The price each plan is shown as reduced from, in the smallest unit of the plan's currency (2999 is 29.99),
# the operator's in Admin → Subscriptions; 0 shows none. The card crosses it out beside Stripe's price and
# works out the saving, so the two cannot disagree (owner, 2026-11-16: 4.99 from 29.99, 2.99 from 18.99).
DEFAULT_PRICE_WAS = {"member": 2999, "starter": 1899}

# The price at Stripe a new subscription to each plan is made on: {"member": "price_…", "starter": "price_…"}.
# Changed only by Admin → Subscriptions → *Change price* (`services.api.billing_routes.change_price`, owner
# 2026-12-17: "Admin does it all"), which makes the price at Stripe, sets Stripe's portal by it and retires
# the old one; never by the generic settings route, which refuses it. Kept in `server.env` until 2026-12-17
# and moved here once (`libs.membership.prices_from_environment`). A plan without one is not sold.
DEFAULT_STRIPE_PRICES: dict[str, str] = {}


DEFAULTS: dict[str, object] = {
    "job_max_age_hours": DEFAULT_JOB_MAX_AGE_HOURS,
    "list_most": DEFAULT_LIST_MOST,
    "source_freshness_hours": DEFAULT_SOURCE_FRESHNESS_HOURS,
    # Its twin, and deliberately adjacent: one says how far back a source is asked, the
    # other how long what it returned stays deliverable. Kept in one place so an operator
    # cannot widen the first while an invisible second discards the result.
    "source_queries_per_cycle": DEFAULT_SOURCE_QUERIES_PER_CYCLE,
    "source_results_per_query": DEFAULT_SOURCE_RESULTS_PER_QUERY,
    "proxy_exits": DEFAULT_PROXY_EXITS,
    "read_everywhere": DEFAULT_READ_EVERYWHERE,
    "document_models": DEFAULT_DOCUMENT_MODELS,
    "claude_effort": DEFAULT_CLAUDE_EFFORT,
    "gpt_effort": DEFAULT_GPT_EFFORT,
    "document_keep_hours": DEFAULT_DOCUMENT_KEEP_HOURS,
    "support_chat_enabled": DEFAULT_SUPPORT_CHAT_ENABLED,
    "corpus_retention_days": DEFAULT_CORPUS_RETENTION_DAYS,
    "archive_batch": DEFAULT_ARCHIVE_BATCH,
    "archive_copy": DEFAULT_ARCHIVE_COPY,
    "archive_copy_every_days": DEFAULT_ARCHIVE_COPY_EVERY_DAYS,
    "deleted_account_keep_days": DEFAULT_DELETED_ACCOUNT_KEEP_DAYS,
    "email_digest_hour": DEFAULT_EMAIL_DIGEST_HOUR,
    "review_email": DEFAULT_REVIEW_EMAIL,
    "trial_days": DEFAULT_TRIAL_DAYS,
    "free_delay_hours": DEFAULT_FREE_DELAY_HOURS,
    "starter_delay_hours": DEFAULT_STARTER_DELAY_HOURS,
    "free_one_in": DEFAULT_FREE_ONE_IN,
    "starter_one_in": DEFAULT_STARTER_ONE_IN,
    "pricing_cards": DEFAULT_PRICING_CARDS,
    "price_was": DEFAULT_PRICE_WAS,
    "stripe_prices": DEFAULT_STRIPE_PRICES,
    "members_channel_url": DEFAULT_MEMBERS_CHANNEL_URL,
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
    return values | {"document_models": models,
                     "claude_effort": {kind: claude_effort(stored, kind) for kind in DEFAULT_CLAUDE_EFFORT},
                     "gpt_effort": {kind: gpt_effort(stored, kind) for kind in DEFAULT_GPT_EFFORT}}


def put(db: Database, key: str, value: object, *, by: str | None = None) -> None:
    """Set one setting."""
    if key not in DEFAULTS:
        raise KeyError(f"unknown platform setting {key!r}; known: {sorted(DEFAULTS)}")
    db[PlatformSetting.COLLECTION].update_one(
        {"_id": key}, {"$set": {"value": value, "updated_by": by, "updated_at": now()}}, upsert=True)


def drop_removed(db: Database) -> list[str]:
    """Delete the stored rows of settings that are gone, and say which. `put` takes only a key `DEFAULTS`
    names, so a row of any other key is a setting removed since, read by nothing (owner, 2026-12-05:
    "removed settings can be deleted nothing reads them"). The deploy's schema step runs it, from the image
    being deployed, so a service still on the code before cannot lose a row it reads."""
    rows = db[PlatformSetting.COLLECTION]
    gone = sorted(rows.distinct("_id", {"_id": {"$nin": sorted(DEFAULTS)}}))
    if gone:
        rows.delete_many({"_id": {"$in": gone}})
    return gone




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


def proxy_exits(db: Database) -> int:
    """How many addresses the site proxy sends from: how many LinkedIn pages are read at once."""
    return max(1, int(get(db, "proxy_exits")))


def read_everywhere(db: Database | Snapshot) -> bool:
    """Whether jobs are read in every country somebody picked, or in Europe's alone."""
    return bool(int(get(db, "read_everywhere")))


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


def gpt_effort(db: Database | Snapshot, kind: str) -> str:
    """How hard ChatGPT is told to think before it writes a CV or a letter (`GPT_EFFORTS`); "" is not told."""
    return str((get(db, "gpt_effort") or {}).get(kind, DEFAULT_GPT_EFFORT.get(kind, "")))


def document_keep_hours(db: Database) -> int:
    """How many hours a built document is kept for download."""
    return int(get(db, "document_keep_hours"))


def list_most(db: Database | Snapshot) -> int:
    """How many of a person's newest matches one Jobs list reads (`DEFAULT_LIST_MOST`)."""
    return int(get(db, "list_most"))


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
