"""Which jobs a person sees: green words pick them, red words veto them, the order is explainable."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from libs.matching import found, green_words, pattern
from tests.conftest import needs_db


def test_a_green_word_matches_whole_words_and_ignores_case_spaces_and_hyphens():
    regex = pattern(green_words({"sections": [{"keywords": ["Java", "front end"]}]}))
    assert regex.search("Senior JAVA developer")
    assert regex.search("Front-End Engineer")
    assert not regex.search("JavaScript developer")


def test_the_words_found_are_said_as_they_are_compared():
    regex = pattern(["backend engineer", "python"])
    assert found(regex, "Backend-Engineer, Python and PYTHON") == {"backend engineer", "python"}
    assert found(regex, "Nurse") == set()


@pytest.mark.parametrize(("text", "minimum", "currency", "dropped"), [
    ("Pays €40,000 - €45,000 per year.", 50_000, "EUR", True),
    ("Pays €40,000 - €55,000 per year.", 50_000, "EUR", False),
    # Converted before it is compared: £40k a year is about €47k.
    ("Salary £40,000 per year.", 50_000, "EUR", True),
    ("Salary £40,000 per year.", 45_000, "EUR", False),
    # The minimum is converted too: £40k is about €47k, which €45k does not reach.
    ("Pays €45,000 per year.", 40_000, "GBP", True),
    # A month is twelve of them: 1.2M forint a month is about €36k a year.
    ("Bruttó 1 200 000 Ft havi.", 40_000, "EUR", True),
    # Unknown is kept: no salary, or no period to tell a month from a year.
    ("Competitive salary and equity.", 50_000, "EUR", False),
    ("Pays €3,000.", 50_000, "EUR", False),
    # And no minimum means nothing is ever dropped for pay.
    ("Pays €10,000 per year.", None, "EUR", False),
])
@needs_db
def test_a_job_is_dropped_for_pay_only_when_its_stated_top_is_known_and_below(
        account, text, minimum, currency, dropped):
    """The pay a posting states is read once, when its text is stored (`libs.corpus.pay`), and a minimum is
    compared with it in the database, so a match never reads a description for it."""
    from libs.corpus.repository import CorpusRepository
    from libs.matching import matching_jobs

    db, user = account
    _search(db, user, {"sections": [{"platform": "all", "keywords": ["backend engineer"]}],
                       "min_salary": minimum, "salary_currency": currency})
    corpus = CorpusRepository(db)
    job = corpus.add(url=f"https://example.com/{uuid.uuid4()}", source="test", title="Backend Engineer")
    corpus.set_description(job, f"{text} We build services for shops and the people who run them. " * 4)

    assert (job not in {match.job.id for match in matching_jobs(db, user)}) is dropped


@pytest.fixture()
def account(db, user):
    """One person searching for "backend engineer", with "senior" as a red word."""

    _search(db, user, {"sections": [{"platform": "all", "keywords": ["backend engineer"],
                                     "exclude_keywords": ["senior"]}]})
    return db, user


def _search(db, user, config: dict) -> None:
    from libs.tenant.repository import TenantRepository

    TenantRepository(db).save_config(user.id, config, schema_version=2)


def _jobs(db, *rows):
    from libs.db import insert, now
    from libs.db.models import CorpusJob

    moment = now()
    return [insert(db, CorpusJob(url=f"https://example.com/{uuid.uuid4()}", source="test", title=title,
                                 description=text, is_remote=remote, posted_at=moment,
                                 first_seen_at=moment - timedelta(minutes=age),
                                 described_at=moment - timedelta(minutes=age)))
            for title, text, remote, age in rows]


@needs_db
def test_green_words_pick_jobs_red_words_veto_them_and_titles_rank_first(account):
    from libs.matching import matching_jobs

    db, user = account
    _jobs(db,
          ("Platform Engineer", "You are a backend engineer at heart", True, 1),
          ("Backend Engineer", "Build APIs", True, 2),
          ("Senior Backend Engineer", "Lead the team", True, 3),
          ("Registered Nurse", "Ward rounds", True, 4))

    found = matching_jobs(db, user)

    assert [(m.job.title, m.in_title) for m in found] == [
        ("Backend Engineer", ("backend engineer",)), ("Platform Engineer", ())]
    assert found[0].words == found[1].words == ("backend engineer",)


@needs_db
def test_remote_only_drops_jobs_known_to_be_on_site_but_keeps_unknown_ones(account):
    from libs.matching import matching_jobs

    db, user = account
    _search(db, user, {"sections": [{"platform": "all", "keywords": ["backend engineer"],
                                     "workplaces": ["remote"]}]})
    # Stored as the harvest stores them: the way of working is read once, when the text is, and a board
    # saying "not remote" with nothing else to go on is on site (`CorpusRepository.set_description`).
    from libs.corpus.repository import CorpusRepository

    corpus = CorpusRepository(db)
    for title, remote in (("Backend Engineer A", False), ("Backend Engineer B", None)):
        job_id = corpus.add(url=f"https://example.com/{uuid.uuid4()}", source="test", title=title,
                            is_remote=remote)
        corpus.set_description(job_id, "We build services for shops and the people who run them. " * 5)

    assert [m.job.title for m in matching_jobs(db, user)] == ["Backend Engineer B"]


@needs_db
def test_no_green_words_means_no_jobs_rather_than_every_job(account):
    from libs.matching import matching_jobs, their_jobs

    db, user = account
    _search(db, user, {"sections": [{"platform": "all", "keywords": []}]})
    _jobs(db, ("Backend Engineer", "", True, 1))

    assert matching_jobs(db, user) == []
    # And the Jobs page's own list, which answered 500 here: a plain list has no `cut` (2026-11-11).
    listed = their_jobs(db, user)
    assert listed == [] and listed.cut is False


@needs_db
def test_linkedin_jobs_are_matched_like_any_other_board(account):
    """Fetched through the site's proxy since 2026-11-01, so no proxy of a person's own is needed to see
    them (decision D3, retired)."""
    from libs.matching import matching_jobs

    db, user = account
    linkedin, board = _jobs(db, ("Backend Engineer", "", True, 1), ("Backend Engineer", "", True, 2))
    db.corpus.update_one({"_id": linkedin.id}, {"$set": {"source": "linkedin"}})

    assert {m.job.id for m in matching_jobs(db, user)} == {linkedin.id, board.id}


@needs_db
def test_a_word_anywhere_in_the_description_finds_the_job(account):
    """The whole text is read (owner, 2026-11-02). Only the first 2,500 characters were, which
    missed requirements written below a long introduction: 233 jobs found where the whole finds 300."""
    from libs.matching import matching_jobs

    db, user = account
    deep, = _jobs(db, ("Developer", "About the company. " * 200 + "You are a backend engineer.", True, 1))

    assert [(m.job.id, m.words) for m in matching_jobs(db, user)] == [(deep.id, ("backend engineer",))]


@needs_db
def test_more_of_their_words_ranks_a_job_higher_and_a_title_breaks_the_tie(account):
    """The more of their words a job has, the better it probably is. A title used to outrank
    everything, so one word in a title beat three in the text."""
    from libs.matching import matching_jobs

    db, user = account
    _search(db, user, {"sections": [{"platform": "all",
                                     "keywords": ["backend engineer", "python", "postgres"]}]})
    one_titled, three, one_text = _jobs(db, ("Backend Engineer", "", True, 1),
                                        ("Developer", "Backend engineer: Python, Postgres.", True, 2),
                                        ("Developer", "Some Python.", True, 3))

    assert [m.job.id for m in matching_jobs(db, user)] == [three.id, one_titled.id, one_text.id]


@needs_db
def test_the_text_stays_in_the_database(account):
    """The jobs page needs the words, not the text, and the text was most of what crossed the network.
    What shows a text reads it by the job's id (`libs.corpus.texts`)."""
    from libs.matching import matching_jobs

    db, user = account
    _jobs(db, ("Backend Engineer", "Pays €70,000 per year.", True, 1))

    assert [m.job.description for m in matching_jobs(db, user)] == [None]


@needs_db
def test_a_country_shows_every_job_in_it_and_an_old_city_reads_as_its_country(account):
    """My search picks countries (owner, 2026-11-02); a config that still says Berlin means Germany."""
    from libs.corpus.repository import CorpusRepository
    from libs.matching import matching_jobs

    db, user = account
    corpus = CorpusRepository(db)
    berlin, munich, nowhere, kielce = (corpus.add(url=f"https://example.com/{uuid.uuid4()}", source="test",
                                                  title="Backend Engineer", location=place)
                                       for place in ("Berlin, Germany", "München, Bayern, Germany", "Remote",
                                                     "Kielce"))
    for job_id in (berlin, munich, nowhere, kielce):
        corpus.set_description(job_id, "We build backend systems. " * 10)

    def shown(*places: str) -> set[int]:
        _search(db, user, {"sections": [{"platform": "all", "keywords": ["backend engineer"],
                                         "locations": list(places), "workplaces": []}]})
        return {match.job.id for match in matching_jobs(db, user)}

    assert shown("germany") == {berlin, munich, nowhere}, "a job that names no place is never ruled out"
    assert shown("berlin") == {berlin, munich, nowhere}
    assert shown("hungary") == {nowhere}
    # A posting that names only its town is still in its country, and kept from everybody else's.
    assert shown("poland") == {kielce, nowhere}


@needs_db
def test_a_match_reads_the_newest_postings_with_the_words_and_never_the_older_ones(account):
    """What a match reads grows with the postings recent enough to show, not with all those stored.
    Asked as one question with an "or", at 1.5 million postings the database read every posting with a
    person's words, up to 586,000, and took over three minutes (2026-11-04)."""
    from libs.db import now
    from libs.db.models import CorpusJob
    from libs.matching import matching_jobs

    db, user = account
    # Older than any job stays (thirty days, owner 2026-11-12), and recent.
    old, recent = now() - timedelta(days=35), now() - timedelta(hours=1)
    db[CorpusJob.COLLECTION].insert_many([
        {"_id": 900_000 + n, "url": f"https://example.com/old/{n}", "source": "test",
         "title": "Backend Engineer", "description": "Build APIs", "first_seen_at": old,
         "posted_at": old, "closed_at": None,
         "describe_failures": 0, "terms": ["backend engineer"], "title_terms": ["backend engineer"],
         "terms_at": old} for n in range(400)])
    _jobs(db, *[("Backend Engineer", "Build APIs", True, 60) for _ in range(5)])
    db.vocabulary.insert_one({"_id": "backend engineer", "indexed_at": recent})

    found, read = _read_for(db, lambda watched: matching_jobs(watched, user))
    assert len(found) == 5
    assert read <= 5, f"read {read} postings to show 5: the 400 older ones were read too"


@needs_db
def test_a_list_longer_than_its_budget_is_read_newest_first_and_no_further(account):
    """A read stops at its budget (`libs.settings.list_most`): the database reads the words index newest first
    and stops there, however many more match. With the posting's text let go between the question and the
    newest, it read every match and sorted them: at 2.1 million postings 177,000 for a list of 60,000, a Jobs
    page of 31 s (2026-12-12)."""
    from libs.db import now
    from libs.db.models import CorpusJob
    from libs.matching import matching_jobs

    db, user = account
    _search(db, user, {"sections": [{"platform": "all", "keywords": ["backend engineer"],
                                     "locations": ["germany"], "workplaces": []}]})
    recent = now() - timedelta(hours=1)
    db[CorpusJob.COLLECTION].insert_many([
        {"_id": 900_000 + n, "url": f"https://example.com/{n}", "source": "test", "title": "Backend Engineer",
         "country": "DE", "first_seen_at": recent - timedelta(minutes=n), "posted_at": recent,
         "described_at": recent, "closed_at": None, "describe_failures": 0, "terms": ["backend engineer"],
         "title_terms": ["backend engineer"], "terms_at": recent} for n in range(40)])
    db.vocabulary.insert_one({"_id": "backend engineer", "indexed_at": recent})

    found, read = _read_for(db, lambda watched: matching_jobs(watched, user, scan=5))
    assert sorted(match.job.id for match in found) == [900_000 + n for n in range(5)], "the newest five"
    assert read <= 5, f"read {read} postings for a budget of 5: every match was read"


@needs_db
def test_many_words_in_many_countries_are_read_newest_first_and_no_further(account):
    """Past 200 ranges of the words index, a word in a country each, the database no longer reads them newest
    first and merged: it read every match and sorted them, 632,335 for one account's 8 words in 31 countries
    in production, 7.5 s (2026-12-12). Ten words across Europe are past it here."""
    from libs.db import now
    from libs.db.models import CorpusJob
    from libs.matching import matching_jobs

    db, user = account
    words = [f"skill{n}" for n in range(10)]
    _search(db, user, {"sections": [{"platform": "all", "keywords": words, "locations": ["europe"],
                                     "workplaces": []}]})
    recent = now() - timedelta(hours=1)
    db[CorpusJob.COLLECTION].insert_many([
        {"_id": 900_000 + n, "url": f"https://example.com/{n}", "source": "test", "title": "Engineer",
         "country": "DE", "first_seen_at": recent - timedelta(minutes=n), "posted_at": recent,
         "described_at": recent, "closed_at": None, "describe_failures": 0, "terms": [words[n % 10]],
         "title_terms": [], "terms_at": recent} for n in range(60)])
    db.vocabulary.insert_many([{"_id": word, "indexed_at": recent} for word in words])

    found, read = _read_for(db, lambda watched: matching_jobs(watched, user, scan=5))
    assert sorted(match.job.id for match in found) == [900_000 + n for n in range(5)], "the newest five"
    assert read <= 15, f"read {read} postings for a budget of 5: every match was read"


@needs_db
@pytest.mark.parametrize("words, places", [(1, "germany"), (10, "europe")])
def test_a_plan_that_waits_reads_its_share_of_the_new_jobs_and_opens_none_of_the_rest(account, words, places):
    """Free sees one new job in five at once and the rest a week late (`libs.membership.Arrival`). Its list
    is its share of the new jobs and then the newest that waited, and reading it opens those and no others:
    the share from the index of the jobs a plan that waits can see at once, the rest from a week back. Asked
    the plan's rule of each posting in the words index, the read opened every new job outside the share on
    its way: at 2,100,000 jobs 270 ms for the busiest account, where a member's list took 165 (2026-12-23).
    Ten words across Europe are past the 200 ranges the database reads in order, where a list is read a few
    words at a time."""
    from libs.db import now
    from libs.db.models import CorpusJob
    from libs.matching import matching_jobs

    db, user = account
    db.users.update_one({"_id": user.id}, {"$set": {"subscription_status": None}})
    names = [f"skill{n}" for n in range(words)]
    _search(db, user, {"sections": [{"platform": "all", "keywords": names, "locations": [places],
                                     "workplaces": []}]})
    new, waited = now() - timedelta(hours=1), now() - timedelta(days=9)

    def job(number: int, found, lot: float) -> dict:
        return {"_id": number, "url": f"https://example.com/{number}", "source": "test", "title": "Engineer",
                "country": "DE", "first_seen_at": found, "posted_at": found, "described_at": found,
                "closed_at": None, "describe_failures": 0, "terms": [names[number % words]],
                "title_terms": [], "terms_at": found, "lot": lot}

    # A hundred new jobs, every fifth run of them in Free's share and the rest in Starter's or in nobody's,
    # over sixty a week old and more.
    inside = [n for n in range(100) if n // words % 5 == 0]
    db[CorpusJob.COLLECTION].insert_many(
        [job(900_000 + n, new - timedelta(minutes=n), 0.1 if n in inside else (0.3, 0.9)[n % 2])
         for n in range(100)] + [job(800_000 + n, waited - timedelta(minutes=n), 0.9) for n in range(60)])
    db.vocabulary.insert_many([{"_id": name, "indexed_at": new} for name in names])

    found, read = _read_for(db, lambda watched: matching_jobs(watched, user, scan=30))
    assert sorted(match.job.id for match in found) == sorted(
        [800_000 + n for n in range(30 - len(inside))] + [900_000 + n for n in inside]
    ), "its share of the new jobs, then the newest that waited"
    # One question each for the share and the rest: the list and no more. A few words at a time, every job
    # of the share and every one that waited can be read once on the way to the list.
    most = 30 if words == 1 else len(inside) + 60 + 30
    assert read <= most, f"read {read} postings for a list of 30: the new jobs outside its share too"


def _read_for(db, ask) -> tuple:
    """What `ask` answers of the database it is given, and how many postings the database read for it, by its
    own account of each question (`explain`), asked as it was asked: each aggregate and find of them."""
    import os

    from pymongo import MongoClient, monitoring

    from libs.db.models import CorpusJob

    asked: list[dict] = []

    class Aggregates(monitoring.CommandListener):
        def started(self, event):
            # The postings' questions: who is a member (`libs.membership`) is asked of the accounts.
            if event.command.get(event.command_name) == CorpusJob.COLLECTION and event.command_name in (
                    "aggregate", "find"):
                asked.append(event.command)

        def succeeded(self, event):
            pass

        def failed(self, event):
            pass

    watched = MongoClient(os.environ["MONGODB_URI"], uuidRepresentation="standard", tz_aware=True,
                          event_listeners=[Aggregates()])[db.name]
    try:
        found = ask(watched)
        read = 0
        for command in asked:
            kept = ("aggregate", "pipeline", "find", "filter", "projection", "sort", "limit", "hint")
            plan = watched.command("explain", {key: command[key] for key in kept if key in command}
                                   | ({"cursor": {}} if "aggregate" in command else {}),
                                   verbosity="executionStats")
            read += plan.get("stages", [plan])[0].get("$cursor", plan)["executionStats"]["totalDocsExamined"]
    finally:
        watched.client.close()
    return found, read
