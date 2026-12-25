"""The shared job corpus — the one collection that is not per-user, and must never become per-user."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from pymongo import DESCENDING, IndexModel

from libs.corpus import titles
from libs.db import Document, now

# How a posting is worked, and the switches My search offers for it. `None` on a posting is unknown.
WORKPLACES = ("remote", "hybrid", "onsite")
# Its hours and its term (`libs.corpus.employment`): full-time, part-time or both, and a contract or not.
EMPLOYMENT = ("full_time", "part_time", "contract")


# The index a person's list is read from, by its name: the read names it to the database (`libs.matching`).
WORDS_INDEX = "open_terms_newest"
# And the index of the new jobs a plan that waits has at once, with the most of them such a plan can have: one
# in two, the largest share short of every one (`libs.membership.arrival`).
EARLY_INDEX, EARLY = "open_terms_newest_early", 1 / 2
# The indexes the landing page's See it working reads by, named there too (`services.api.map_routes`).
TITLES_INDEX, POSTED_INDEX = "titles_by_place", "open_newest_posted"


@dataclass(kw_only=True)
class CorpusText(Document):
    """A posting's whole text, kept beside it under its id rather than in it (`libs.corpus.texts`). It was 58%
    of a stored posting, 4,006 bytes of 6,857, which the Jobs list never reads and the database kept in memory
    with every posting it did read (2026-11-24): apart, the list reads the rest."""

    COLLECTION = "corpus_texts"
    BACKED_UP = False
    OWNER = None

    id: int
    description: str


@dataclass(kw_only=True)
class CorpusFit(Document):
    """What the fit score reads of a posting (`libs.fit.job`), kept beside it under its id rather than in it
    (`libs.fit.JOINED`). It was 71% of a stored posting, 2,080 bytes of 2,910, which only a score reads and
    the database kept in memory with every posting it did read (server_db, 2026-11-28)."""

    COLLECTION = "corpus_fit"
    BACKED_UP = False
    OWNER = None
    # The postings the title model has not given a number, newest first (`libs.fit.liken`): asked for every
    # round of the describer and almost always a few.
    INDEXES = (IndexModel([("tv", 1), ("_id", DESCENDING)], name="title_queue"),)

    id: int
    fit: dict
    # The place of the reference title its own is most like, and which reference titles that is among
    # (`libs.fit.references`): what the title model gives a score. Made after its features, by the describer.
    tn: int | None = None
    tv: str | None = None


@dataclass(kw_only=True)
class CorpusJob(Document):
    """One public posting. Its integer id is what the site, the alerts and Telegram's buttons carry. Its text,
    `description`, and what the fit score reads of it, `fit`, are carried with it in this process and stored
    beside it (`CorpusText`, `CorpusFit`), never in it."""

    COLLECTION = "corpus"
    BACKED_UP = False
    OWNER = None
    SEQUENCE = True
    CHOICES = {"workplace": (*WORKPLACES, None)}  # noqa: RUF012
    INDEXES = (IndexModel("url", unique=True, name="url_unique"),
               IndexModel("canonical_url", name="canonical_url"),
               IndexModel("content_key", name="content_key"),
               IndexModel("application_canonical_url", name="application_canonical_url"),
               IndexModel([("source", 1), ("first_seen_at", 1)], name="source_first_seen"),
               # The oldest first, for the archive pass (`libs.corpus.archive`): without it, finding 1,000
               # postings to move read all 397,000 and sorted them, 2 s a run at 400,000 (2026-11-05). With
               # the source and whether it has its text, the counts by source of the admin's corpus and
               # pipeline pages read this alone: they read every posting of their window, 1.84 million and
               # 40 s a look, through the database's memory (server_db, 2026-11-28).
               IndexModel([("first_seen_at", 1), ("source", 1), ("described_at", 1)],
                          name="first_seen_source"),
               # The jobs still without their text, newest first: the describer's queue and every count of
               # it (`repository.awaiting_description_conditions`), the admin's live view once a second.
               IndexModel([("described_at", 1), ("first_seen_at", DESCENDING)], name="text_queue"),
               # The jobs page and the alerts: newest first, open postings only. With the id, the order the
               # match sorts by, so it is read in order and stops: without it, the match for a word not yet
               # searched for sorted 400,000 postings, 79 s at 1.5 million (2026-11-04).
               IndexModel([("first_seen_at", DESCENDING), ("_id", DESCENDING)],
                          partialFilterExpression={"closed_at": None}, name="open_newest_first"),
               IndexModel("describe_failures", partialFilterExpression={"describe_failures": {"$gt": 0}},
                          name="describe_failures"),
               # The few an admin asked to be read next (`libs.ops.pipeline.read_next`), found before the
               # newest by every text pass.
               IndexModel("read_next_at", partialFilterExpression={"read_next_at": {"$type": "date"}},
                          name="read_next"),
               # The postings whose match features are behind (`libs.fit.catch_up`), asked for after every
               # harvest run and almost always none: without it, finding none read every posting, 128 ms of
               # 42,377 and as much again for each as many more. With it, one index key (2026-11-20).
               IndexModel("fit_version", name="fit_queue"),
               # A person's jobs: the postings in their countries that have one of their words
               # (`libs.corpus.terms`), newest first in the order the match sorts by, so it reads the
               # newest and stops, rather than every posting with the word, in every country, and then
               # sorts them (`libs.matching`, `filters._fresh_enough`).
               IndexModel([("terms", 1), ("country", 1), ("first_seen_at", DESCENDING), ("_id", DESCENDING)],
                          partialFilterExpression={"closed_at": None}, name=WORDS_INDEX),
               # The same, of the half of them a plan that waits can see as they are found (`lot`, `EARLY`),
               # with the number last: such a plan's share of the newest jobs is read from here, where the
               # words index made it walk past every new job outside its share, four in five of a week's for
               # Free (`libs.matching._read`, 2026-12-24).
               IndexModel([("terms", 1), ("country", 1), ("first_seen_at", DESCENDING), ("_id", DESCENDING),
                           ("lot", 1)], partialFilterExpression={"closed_at": None, "lot": {"$lt": EARLY}},
                          name=EARLY_INDEX),
               # The postings whose words are still to be found, which matching reads the slow way: newest
               # first too, so the two halves of a match merge in order.
               IndexModel([("terms_at", 1), ("first_seen_at", DESCENDING), ("_id", DESCENDING)],
                          name="terms_at_newest"),
               # An open job's title, as the map's search finds it (`libs.corpus.titles`), where a pattern
               # read each of 2.1 million titles, 8.3 s a search (2026-12-12). With its country and when its
               # text was read, so a search among a place's newest reads those alone (`map_routes.live_jobs`):
               # a day's "manager" in Hungary read 9,135 of a copy's 122,000 jobs for its 39, and reads 39, in
               # an index no larger (2026-12-25).
               IndexModel([("title_keys", 1), ("country", 1), ("described_at", DESCENDING)],
                          partialFilterExpression={"closed_at": None}, name=TITLES_INDEX),
               # The newest posted, anywhere or in a country: See it working with nothing typed
               # (`map_routes.live_jobs`). Picked from the last read instead, a run that read 5,695 older
               # jobs put that morning's over that afternoon's (2026-12-25).
               IndexModel([("posted_at", DESCENDING), ("country", 1)],
                          partialFilterExpression={"closed_at": None}, name=POSTED_INDEX))

    id: int | None = None
    url: str
    canonical_url: str | None = None
    content_key: str | None = None
    application_url: str | None = None
    application_canonical_url: str | None = None
    source: str
    title: str
    # Its title as the map's search finds it (`libs.corpus.titles.keys`), made from it whenever it is written
    # (`to_doc`). One stored before is given them by `libs.corpus.repository.read_titles`.
    title_keys: list[str] | None = None
    company: str | None = None
    location: str | None = None
    country: str | None = None
    # The city it is in, as a picked place names it (`libs.corpus.geo.CITIES`), or None.
    city: str | None = None
    is_remote: bool | None = None
    language: str | None = None
    description: str | None = None
    description_fetched_at: datetime | None = None
    # When it first had a whole description: a job is a whole job from then, and alerts wait for it.
    described_at: datetime | None = None
    # Which of everyone's green words it has, anywhere and in its title (`libs.corpus.terms`), and
    # when they were last found: None until they are, and again whenever its text changes.
    terms: list[str] = field(default_factory=list)
    title_terms: list[str] = field(default_factory=list)
    terms_at: datetime | None = None
    # What the fit score reads of it (`libs.fit.job`), written with its text and kept beside it (`CorpusFit`),
    # and by which `libs.fit.VERSION`: one stored before, or by an older version, is given them by
    # `libs.fit.catch_up`.
    fit: dict | None = None
    fit_version: int | None = None
    discovered_via: str | None = None
    describe_failures: int = 0
    # When an admin asked for its text to be read before the newest jobs' (Admin → Pipeline, Text read).
    read_next_at: datetime | None = None
    applicants: int | None = None
    applicants_caption: str | None = None
    easy_apply: bool | None = None
    reposted: bool | None = None
    workplace: str | None = None
    # What the board itself says of its hours and term, in its words ("Part-time", "Teilzeit, befristet"),
    # from its list or the job's own page; and what the job is, of `EMPLOYMENT`, read from them, its title and
    # its text (`libs.corpus.employment`) whenever one of them changes. None: not read yet.
    employment_stated: str | None = None
    employment: list[str] | None = None
    closed_at: datetime | None = None
    # The top of the pay its text states, in euros a year (`libs.corpus.pay`), read when the text is stored:
    # what a person's minimum salary is compared with, in the database. None: none stated, or no period.
    salary_top_eur: float | None = None
    posted_at: datetime | None = None
    fetched_at: datetime | None = None
    first_seen_at: datetime = field(default_factory=now)
    # A number from 0 up to 1, drawn at random once, as it is stored (`CorpusRepository.add`), and never by
    # anything about it: which of the new jobs a plan that waits is shown at once
    # (`libs.membership.Arrival`). None: stored by the code before, in no share until the deploy's schema step
    # draws its number (`libs.corpus.repository.draw_lots`).
    lot: float | None = None
    schema_version: int = 1

    def to_doc(self) -> dict:
        data = super().to_doc()
        data.pop("description")
        data.pop("fit")
        data["title_keys"] = titles.keys(self.title)
        return data

    def beside(self) -> list[Document]:
        return [*([CorpusText(id=self.id, description=self.description)] if self.description else []),
                *([CorpusFit(id=self.id, fit=self.fit)] if self.fit else [])]


@dataclass(kw_only=True)
class CountryCount(Document):
    """How many new postings arrived in one run (`PLATFORM_TICK_MIN`; an hour before 2026-11-05) in one
    country (`country`; None when it cannot be told) from one source: the admin's chart of what is found
    where (`CorpusRepository.add`, `libs.ops.countries`). Kept when the postings themselves are archived, so
    the chart reaches back further than the corpus does. `hour` is when the run's count began."""

    COLLECTION = "country_counts"
    OWNER = None
    INDEXES = (IndexModel("hour", name="hour"),)

    id: str  # the run, the country and the source
    hour: datetime
    country: str | None = None
    # None for a count kept before sources were (2026-11-10) that the corpus could not split
    # (`libs.ops.countries.split_by_source`).
    source: str | None = None
    jobs: int = 0


@dataclass(kw_only=True)
class CountedMap(Document):
    """The world map without a search, counted (`libs.corpus.mapcount`): every job a Jobs page can show, by
    country, and by town as [x, y, jobs]. Counted at the end of each harvest run, not at a look: a count reads
    every open job of the shelf life, 13.6 s at 2.1 million (2026-12-12). Kept in the database, not in a
    process: every process of the API reads the one count."""

    COLLECTION = "counted_maps"
    OWNER = None
    BACKED_UP = False

    id: str  # "all": the one count, of every job
    counted_at: datetime
    countries: dict[str, int]
    spots: list[list[float]]
    # By job site: what the map's filter of job sites offers, each with how many (owner, 2026-12-08).
    sources: dict[str, int] = field(default_factory=dict)
    # Each country's towns as [town, jobs], busiest first: what an alert's places offer, as an alert can
    # reach beyond the person's own list (owner, 2026-12-08). Read a country at a time (`towns_in`): every
    # country's, 33,292 towns in production (2026-12-08), are a megabyte the map never needs.
    towns: dict[str, list[list]] = field(default_factory=dict)


@dataclass(kw_only=True)
class SweptPlace(Document):
    """When a list was last read to its end, so the next read of it reaches back to there: a place's new
    jobs by the LinkedIn pass (`services.harvester.linkedin`), a board's by the harvest (`cycle._gather`).
    And why a board's last read stopped, until it is read to its end again: what Admin says beside a board
    that found nothing, where before only the server's log said it (Reed, eleven days from 2026-12-01). And
    what its last read did, which Admin says beside one that found nothing and gave no reason: web3.career
    and Adzuna said "nothing" for days, listing none or listing jobs nobody had picked the country of."""

    COLLECTION = "swept_places"
    OWNER = None
    BACKED_UP = False

    id: str  # LinkedIn's name for the place, or a board's key
    swept_at: datetime | None = None
    stopped: str | None = None
    # A board's last read: how many jobs it listed, how many were new, and how many in no country picked.
    last_read: dict[str, int] | None = None


@dataclass(kw_only=True)
class Word(Document):
    """A green word the postings have been searched for, so each one says whether it has it. Every
    account's words, without their accounts: what is searched for, not who searches."""

    COLLECTION = "vocabulary"
    OWNER = None
    BACKED_UP = False

    id: str  # the word, as words are compared (`libs.matching.norm`)
    # When every posting that can still be shown had been searched for it; None while that search is under
    # way, a stretch each harvest run (`libs.corpus.terms`), and until then it is matched the slow way.
    indexed_at: datetime | None = field(default_factory=now)
    # How far back, by when the postings were found, the search has reached: it goes on from here.
    searched_to: datetime | None = None
