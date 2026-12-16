"""The corpus repository's behaviour — the storage half of the `store.py` port."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from libs.corpus.repository import CorpusRepository
from libs.db import get
from libs.db.models import CorpusJob


@pytest.fixture()
def repo(db):
    return CorpusRepository(db), db


def _get(s, job_id: int) -> CorpusJob:
    return get(s, CorpusJob, job_id)


def _u(path: str = "") -> str:
    return f"https://boards.greenhouse.io/acme/jobs/{path or uuid.uuid4().hex}"


# ── ingest ────────────────────────────────────────────────────────────────────────────────────

def test_adding_the_same_url_twice_inserts_once(repo):
    r, s = repo
    url = _u()
    first = r.add(url=url, source="greenhouse", title="Backend Engineer", company="Acme")
    second = r.add(url=url, source="greenhouse", title="Backend Engineer", company="Acme")

    assert first is not None
    assert second is None, "second insert must be ignored, not raise and not duplicate"
    assert [row["_id"] for row in s[CorpusJob.COLLECTION].find({"url": url})] == [first]


def test_rediscovering_a_job_never_makes_it_look_new(repo):
    """`first_seen_at` drives recency ordering and the retention sweep."""
    r, s = repo
    url = _u()
    job_id = r.add(url=url, source="greenhouse", title="Backend Engineer", company="Acme")
    original = _get(s, job_id).first_seen_at

    r.add(url=url, source="greenhouse", title="Backend Engineer", company="Acme")

    assert _get(s, job_id).first_seen_at == original, "first_seen_at must never be overwritten"


# ── dedup ─────────────────────────────────────────────────────────────────────────────────────

def test_dedup_matches_on_exact_url(repo):
    r, _s = repo
    url = _u()
    r.add(url=url, source="greenhouse", title="Backend Engineer", company="Acme")

    hit = r.find_duplicate(url, "Backend Engineer", "Acme")
    assert hit is not None
    assert hit.matched_on == "url"


def test_dedup_matches_across_tracking_noise_via_canonical(repo):
    """The same posting linked with `?gh_src=` is not a second job."""
    r, _s = repo
    token = uuid.uuid4().hex
    r.add(url=_u(token), source="greenhouse", title="Backend Engineer", company="Acme")

    hit = r.find_duplicate(_u(token) + "?gh_src=abcd", "Backend Engineer", "Acme")
    assert hit is not None
    assert hit.matched_on == "canonical_url"


def test_dedup_matches_the_same_role_on_an_unrelated_board(repo):
    """LinkedIn and Greenhouse URLs share nothing, so only the content key can see this."""
    r, _s = repo
    company = f"Acme{uuid.uuid4().hex[:8]}"
    r.add(url=_u(), source="greenhouse", title="Backend Engineer", company=company,
          location="London")

    hit = r.find_duplicate("https://www.linkedin.com/jobs/view/4012345678/",
                           "Backend Engineer", company, "London")
    assert hit is not None
    assert hit.matched_on == "content_key"


def test_the_same_role_in_another_city_is_not_a_duplicate(repo):
    """Location is part of the content key on purpose — two cities are two jobs."""
    r, _s = repo
    company = f"Acme{uuid.uuid4().hex[:8]}"
    r.add(url=_u(), source="greenhouse", title="Backend Engineer", company=company,
          location="London")

    assert r.find_duplicate(_u(), "Backend Engineer", company, "Berlin") is None


def test_an_unusable_key_never_matches_another_unusable_key(repo):
    """Fail open."""
    r, _s = repo
    r.add(url="https://example.test/" + uuid.uuid4().hex, source="board", title="Engineer",
          company="")            # no company -> content_key is None

    # A different job, also with no usable content key, must not match the first.
    assert r.find_duplicate("https://example.test/" + uuid.uuid4().hex, "Engineer", "") is None


# ── the apply-URL layer: what canonicalisation actually exists for ────────────────────────────
# The same job arrives from the LinkedIn scrape and from the ATS poll under different URLs.

def test_a_linkedin_listing_resolving_to_a_known_ats_url_is_a_duplicate(repo):
    """LinkedIn arrives second; the Greenhouse row is already in the corpus."""
    r, _s = repo
    token = uuid.uuid4().hex
    r.add(url=_u(token), source="greenhouse", title="Backend Engineer",
          company=f"Acme{uuid.uuid4().hex[:8]}")

    hit = r.find_duplicate(
        "https://www.linkedin.com/jobs/view/4012345678/",
        title="Backend Engineer (Remote) - Growing Startup",   # decorated: content key will differ
        company="Acme Technologies International",             # abbreviated differently
        application_url=_u(token) + "?gh_src=linkedin")
    assert hit is not None
    assert hit.matched_on == "application_url"


def test_an_ats_row_arriving_after_the_linkedin_one_is_a_duplicate(repo):
    """The other direction: the ATS poll arrives second, beaten by a LinkedIn listing."""
    r, _s = repo
    token = uuid.uuid4().hex
    ats_url = _u(token)

    linkedin_id = r.add(url="https://www.linkedin.com/jobs/view/" + uuid.uuid4().hex,
                        source="linkedin", title="Backend Engineer (Remote)",
                        company="Acme Technologies International")
    r.set_application_url(linkedin_id, ats_url)

    hit = r.find_duplicate(ats_url, title="Backend Engineer",
                           company=f"Acme{uuid.uuid4().hex[:8]}")
    assert hit is not None
    assert hit.matched_on == "application_url"
    assert hit.job_id == linkedin_id


def test_an_unresolvable_apply_url_does_not_match_anything(repo):
    """Fail open, same contract as the other layers."""
    r, _s = repo
    r.add(url=_u(), source="greenhouse", title="Backend Engineer",
          company=f"Acme{uuid.uuid4().hex[:8]}")

    assert r.find_duplicate(_u(), "Totally Different Role",
                            f"Other{uuid.uuid4().hex[:8]}", application_url="") is None
    assert r.find_duplicate(_u(), "Totally Different Role",
                            f"Other{uuid.uuid4().hex[:8]}",
                            application_url="not-a-url") is None


# ── description ──────────────────────────────────────────────────────────────────────────────

def test_rewriting_identical_text_is_not_a_change(repo):
    """Re-fetching a posting that did not change is not news; new text is, and is stored."""
    r, s = repo
    job_id = r.add(url=_u(), source="greenhouse", title="Backend Engineer", company="Acme")
    assert r.set_description(job_id, "Go, gRPC, Postgres.") is True

    assert r.set_description(job_id, "Go, gRPC, Postgres.") is False
    assert r.set_description(job_id, "Rust, Kafka, ClickHouse.") is True
    from libs.corpus.texts import texts

    assert texts(s, [job_id]) == {job_id: "Rust, Kafka, ClickHouse."}


def test_a_long_real_world_content_key_is_storable(repo):
    """Regression from the first real harvest cycle."""
    r, s = repo
    job_id = r.add(
        url="https://www.arbeitnow.com/jobs/companies/osnatruck-nutzfahrzeugservice-gmbh/"
            "mitarbeiter-buchhaltung-in-voll-oder-teilzeit-osnabruck-435649",
        source="arbeitnow",
        title="Mitarbeiter Buchhaltung (m/w/d) in Voll- oder Teilzeit",
        company="OsnaTruck Nutzfahrzeugservice GmbH",
        location="Osnabrück")

    job = _get(s, job_id)
    assert job.content_key and len(job.content_key) > 64


def test_a_very_long_title_does_not_break_ingest(repo):
    """No bound at all is the right answer here: any bound is a guess about someone else's data."""
    r, s = repo
    job_id = r.add(url=f"https://example.test/{uuid.uuid4().hex}", source="board",
                   title="Senior " * 60 + "Engineer", company="A" * 300, location="B" * 300)
    assert _get(s, job_id).content_key


def test_every_corpus_timestamp_comes_from_one_clock_and_it_is_the_real_one(repo):
    """The defect that made an embed appear to finish before its description arrived."""
    corpus, s = repo
    job_id = corpus.add(url=_u(), source="test", title="Engineer",
                        fetched_at=datetime.now(UTC) - timedelta(seconds=1))
    assert job_id is not None
    corpus.set_description(job_id, "A real description. " * 40)

    row = _get(s, job_id)
    # Every one of these is written by a different statement, and they must be readable in order.
    assert row.fetched_at <= row.first_seen_at <= row.description_fetched_at, (
        "a corpus row's timestamps are out of order — something is reading a clock other than the "
        "wall clock")



def test_a_posting_is_never_recorded_as_published_after_we_found_it(repo):
    """LinkedIn reports age relatively and we read it late."""
    corpus, s = repo
    job_id = corpus.add(url=_u(), source="linkedin", title="Engineer")
    seen = _get(s, job_id).first_seen_at

    # A caption read an hour after ingest, claiming the job went up "just now".
    corpus.set_posting_metadata(job_id, posted_at=seen + timedelta(hours=1))
    assert _get(s, job_id).posted_at <= seen

    # A genuinely older timestamp is kept exactly as given — the clamp is a ceiling, not a rewrite.
    older = seen - timedelta(days=2)
    corpus.set_posting_metadata(job_id, posted_at=older)
    assert _get(s, job_id).posted_at == older


def test_the_earliest_of_linkedins_readings_is_kept_and_a_date_with_no_time_gives_way(repo):
    """LinkedIn rounds a job's age down, so each "N ago" is at or after the truth and the earliest is the
    nearest: the list's "39 minutes ago", read as the job was found, over its page's "1 hour ago" read 80
    minutes on, which is 20 minutes late. A date with no time says less than either."""
    corpus, s = repo
    listed = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=39)
    exact = corpus.add(url=_u(), source="linkedin", title="Engineer", posted_at=listed)
    corpus.set_posting_metadata(exact, posted_at=listed + timedelta(minutes=80 + 39) - timedelta(hours=1))
    assert _get(s, exact).posted_at == listed

    dated = corpus.add(url=_u(), source="linkedin", title="Engineer II",
                       posted_at=listed.replace(hour=0, minute=0, second=0))
    page = _get(s, dated).first_seen_at - timedelta(hours=2)
    corpus.set_posting_metadata(dated, posted_at=page)
    assert _get(s, dated).posted_at == page


# ── the working arrangement, classified when the text arrives (ROADMAP 6aj) ───────────────────


def test_a_description_arriving_classifies_the_working_arrangement(repo):
    """The filter that was barely running."""
    repo, s = repo
    job_id = repo.add(url=f"https://example.com/{uuid.uuid4()}", source="linkedin",
                      title="Backend Engineer", company="Acme", location="Berlin")
    assert _get(s, job_id).workplace is None, "nothing to classify from yet"

    repo.set_description(job_id, "We are a fully remote team and this role is remote. " * 8)

    assert _get(s, job_id).workplace == "remote"


def test_the_page_s_own_tag_is_never_overwritten_by_the_guess(repo):
    """LinkedIn's workplace pill and schema.org's `jobLocationType` are the real tag on the page."""
    repo, s = repo
    job_id = repo.add(url=f"https://example.com/{uuid.uuid4()}", source="linkedin",
                      title="Backend Engineer", company="Acme", location="Berlin")
    repo.set_posting_metadata(job_id, workplace="onsite")

    repo.set_description(job_id, "This is a fully remote position, work from anywhere. " * 8)

    assert _get(s, job_id).workplace == "onsite"


def test_an_unreadable_description_leaves_the_arrangement_unknown(repo):
    """Unknown means keep, here as everywhere else."""
    repo, s = repo
    job_id = repo.add(url=f"https://example.com/{uuid.uuid4()}", source="test",
                      title="Backend Engineer", company="Acme", location="Berlin")

    repo.set_description(job_id, "We build things. You will build things with us. " * 8)

    assert _get(s, job_id).workplace is None


# ── full-time, part-time, a contract (2026-12-09) ─────────────────────────────────────────────

def test_a_jobs_hours_and_term_are_read_as_it_is_found_and_again_as_its_text_and_page_arrive(repo):
    """What the Jobs page and alerts filter on (`libs.corpus.employment`): its board's words first, then its
    text for what they leave out, then its own page's words over its text."""
    repo, s = repo
    said = repo.add(url=_u(), source="test", title="Engineer", employment_stated="Part-time")
    unsaid = repo.add(url=_u(), source="test", title="Engineer")
    assert (_get(s, said).employment, _get(s, unsaid).employment) == (["part_time"], ["full_time"])

    for job_id in (said, unsaid):
        repo.set_description(job_id, "A 12 month fixed-term contract, 37.5 hours per week. " * 4)
    assert _get(s, said).employment == ["part_time", "contract"], "the board's hours, its text's term"
    assert _get(s, unsaid).employment == ["full_time", "contract"]

    repo.set_posting_metadata(unsaid, employment_stated="Part-time, Permanent")
    assert _get(s, unsaid).employment == ["part_time"]


def test_every_stored_job_is_read_again_once_for_each_version_of_the_reader(repo, monkeypatch, tmp_path):
    """The deploy's schema step (`python -m libs.db`) reads every stored job again with a reader that has
    changed, its file's bytes being its version: the jobs stored before it, and those it reads better. And
    on every deploy the jobs with no reading, stored by the code before while the deploy ran."""
    from libs.corpus import employment
    from libs.corpus.repository import read_employment

    repo, s = repo
    job_id = repo.add(url=_u(), source="test", title="Part-time Barista")
    s[CorpusJob.COLLECTION].update_one({"_id": job_id}, {"$set": {"employment": ["full_time"]}})

    assert read_employment(s) == 1 and _get(s, job_id).employment == ["part_time"]
    s[CorpusJob.COLLECTION].update_one({"_id": job_id}, {"$set": {"employment": ["full_time"]}})
    assert read_employment(s) == 0, "every job once for a reader"
    s[CorpusJob.COLLECTION].update_one({"_id": job_id}, {"$unset": {"employment": ""}})
    assert read_employment(s) == 1 and _get(s, job_id).employment == ["part_time"], "one with none, always"
    s[CorpusJob.COLLECTION].update_one({"_id": job_id}, {"$set": {"employment": ["full_time"]}})
    newer = tmp_path / "employment.py"
    newer.write_bytes(Path(employment.__file__).read_bytes() + b"\n")
    monkeypatch.setattr(employment, "__file__", str(newer))
    assert read_employment(s) == 1 and _get(s, job_id).employment == ["part_time"], "every job for a new one"


def test_a_new_row_carries_the_country_it_was_read_from(repo):
    """The column exists so the filter is an indexed equality, not a regex per user per job."""
    repo, s = repo
    job_id = repo.add(url=f"https://example.com/{uuid.uuid4()}", source="test",
                      title="Backend Engineer", company="Acme", location="Berlin, Germany")

    assert _get(s, job_id).country == "DE"


def test_a_posting_that_names_no_place_stores_no_country(repo):
    """NULL is the value that passes every filter, and 16% of the corpus has it."""
    repo, s = repo
    job_id = repo.add(url=f"https://example.com/{uuid.uuid4()}", source="test",
                      title="Backend Engineer", company="Acme", location="Remote")

    assert _get(s, job_id).country is None


def test_a_job_stored_under_another_address_for_its_number_is_stored(repo):
    """A Reed job's address on its site and in its API differ where its title has an "&", and a Profession
    ad's changes when it is edited: by its number it is the job already stored, and is neither read nor
    stored again (2026-12-01)."""
    corpus, _session = repo
    corpus.add(url="https://www.reed.co.uk/jobs/cook-amp-cleaner/57630504", source="reed", title="Cook")

    asked = ["https://www.reed.co.uk/jobs/cook-cleaner/57630504", "https://www.reed.co.uk/jobs/cook-cleaner/1"]
    assert corpus.stored_urls(asked) == {asked[0]}


def test_a_board_listing_more_addresses_than_one_question_holds_is_still_asked_which_are_stored(repo):
    """Jobbird dated some 90,000 of its listings anew in a morning, and the one question asking which were
    stored was 17.6 MB, past the 16 MB MongoDB takes: every read of it stopped there for hours (2026-12-16).
    Here 100,000 addresses, two of them stored, the last two of the list."""
    corpus, _session = repo
    page = "https://www.jobbird.com/nl/vacature/{}-medewerker-klantenservice-in-de-regio-utrecht"
    asked = [page.format(26_000_000 + n) for n in range(100_000)]
    for url in asked[-2:]:
        corpus.add(url=url, source="jobbird", title="Medewerker klantenservice")

    assert corpus.stored_urls(asked) == set(asked[-2:])


def test_each_czech_labour_office_ad_is_its_own_job_though_all_share_one_page(repo):
    """Czechia's labour office shows every ad at one address, its number after the "#": two of its ads are two
    jobs, and one read again is the one stored (2026-12-02)."""
    corpus, _session = repo
    page = "https://up.gov.cz/volna-mista-v-cr#/volna-mista-detail/"
    corpus.add(url=f"{page}67314810", source="uradprace", title="Svářeč", company="RONELT s.r.o.")

    assert corpus.stored_urls([f"{page}67314810", f"{page}67306284"]) == {f"{page}67314810"}


def test_each_croatian_employment_service_ad_is_its_own_job_though_all_share_one_page(repo):
    """Croatia's employment service prints every ad at one address, its number after the "?" (2026-12-02)."""
    corpus, _session = repo
    page = "https://burzarada.hzz.hr/RadnoMjesto_Ispis.aspx?WebSifra="
    corpus.add(url=f"{page}168557479", source="hzz", title="Bravar", company="Šoštarić")

    assert corpus.stored_urls([f"{page}168557479", f"{page}168557480"]) == {f"{page}168557479"}


def test_a_stored_profession_posting_abroad_is_put_in_its_country_once_ever(repo):
    """Profession.hu's reader added Hungary to every place until 2026-12-14, so its jobs abroad were in
    Hungary: "Svájc, Hungary", Wien's offices. Read again without it, one naming another country and nowhere
    in Hungary is put there; one in Hungary, or naming it, and another board's place, are left as they
    were."""
    from libs.corpus.repository import profession_abroad_once
    from libs.db.models import CorpusJob

    corpus, session = repo
    places = {"Svájc, Hungary": "CH", "1130 Wien, Hietzinger Kai 131., Hungary (Hybrid)": "AT",
              "Čulenova 5, 811 09 Bratislava-Staré Mesto, Szlovákia, Hungary": "SK",
              "Kecskemét, Hungary": "HU", "Budapest, Pest megye, Szerbia, Szlovákia, Hungary": "HU"}
    stored = {place: corpus.add(url=f"https://www.profession.hu/allas/job-{n}", source="profession",
                                title="Job", location=place) for n, place in enumerate(places)}
    other = corpus.add(url="https://example.com/job", source="arbeitnow", title="Job",
                       location="Svájc, Hungary")
    session[CorpusJob.COLLECTION].update_many({}, {"$set": {"country": "HU"}})  # as its reader stored them

    assert profession_abroad_once(session) == 3 and profession_abroad_once(session) == 0
    rows = {row["_id"]: row for row in session[CorpusJob.COLLECTION].find()}
    assert {place: rows[job]["country"] for place, job in stored.items()} == places
    assert rows[stored["1130 Wien, Hietzinger Kai 131., Hungary (Hybrid)"]]["location"] == (
        "1130 Wien, Hietzinger Kai 131. (Hybrid)")
    assert rows[other]["country"] == "HU", "another board's place says what that board wrote"


def test_a_stored_net_empregos_job_abroad_is_put_in_its_country_once_ever(repo):
    """Net-Empregos' reader put every job in Portugal until 2026-12-14, its zones abroad too: one whose zone
    or title names another country is put there; one naming none, or in Portugal, is left as it was."""
    from libs.corpus.repository import net_empregos_abroad_once
    from libs.db.models import CorpusJob

    corpus, session = repo
    jobs = {("Outros Locais - Estrangeiro, Portugal", "Soldadores - Holanda"): ("Netherlands", "NL"),
            ("Estrangeiro - Angola, Portugal", "Contabilista"): ("Angola", "AO"),
            ("Outros Locais - Estrangeiro, Portugal", "Diretor de Obra - Coimbra"): None,
            ("Outros Locais - Estrangeiro, Portugal", "Estofadores"): None,
            ("Porto, Portugal", "Motorista - França"): None}
    stored = {job: corpus.add(url=f"https://www.net-empregos.com/{n}/job/", source="netempregos",
                              title=job[1], location=job[0]) for n, job in enumerate(jobs)}

    assert net_empregos_abroad_once(session) == 2 and net_empregos_abroad_once(session) == 0
    rows = {row["_id"]: row for row in session[CorpusJob.COLLECTION].find()}
    assert {job: (rows[stored[job]]["location"], rows[stored[job]]["country"]) for job in jobs} == {
        job: placed or (job[0], "PT") for job, placed in jobs.items()}


def test_a_stored_workday_job_in_no_country_is_put_in_the_one_its_address_names_once_ever(repo):
    """18,830 of Workday's open jobs were in no country and shown to everyone (server_db, 2026-12-15): each is
    put in the one its address names, and one in a country, or naming none, is left as it was."""
    from libs.corpus.repository import workday_addresses_once
    from libs.db.models import CorpusJob

    corpus, session = repo
    jobs = {("/job/Budapest/Analyst_R1", "2 Locations"): ("2 Locations, Hungary", "HU"),
            ("/job/Cambridge-MA/Scientist_R2", "Headquarters"): ("Headquarters, United States", "US"),
            ("/job/Main-Campus/Porter_R3", "Main Campus"): ("Main Campus", None),
            ("/job/Madrid/Seller_R4", "Barcelona, Spain"): ("Barcelona, Spain", "ES")}
    stored = {job: corpus.add(url=f"https://acme.wd3.myworkdayjobs.com/careers{job[0]}", source="workday",
                              title="Job", location=job[1]) for job in jobs}

    assert workday_addresses_once(session) == 2 and workday_addresses_once(session) == 0
    rows = {row["_id"]: row for row in session[CorpusJob.COLLECTION].find()}
    assert {job: (rows[stored[job]]["location"], rows[stored[job]].get("country")) for job in jobs} == jobs


def test_a_stored_number_board_posting_is_known_by_its_number_once_ever(repo):
    """Postings stored before 2026-12-01 kept the words of their address in their canonical one."""
    from libs.corpus.repository import canonical_once
    from libs.db.models import CorpusJob

    corpus, session = repo
    job_id = corpus.add(url="https://www.profession.hu/allas/welder-acme-budapest-3060326/sponsored",
                        source="profession", title="Welder")
    old = "profession.hu/allas/welder-3060326/sponsored"
    session[CorpusJob.COLLECTION].update_one({"_id": job_id}, {"$set": {"canonical_url": old}})

    assert canonical_once(session) == 1 and canonical_once(session) == 0
    row = session[CorpusJob.COLLECTION].find_one({"_id": job_id})
    assert row["canonical_url"] == "profession.hu/job/3060326"
