"""ATS harvester state: tokens, and the ETag cache that makes polling near-free."""
from __future__ import annotations

import uuid

import pytest
from pymongo.errors import DuplicateKeyError

from libs.corpus.ats import AtsRepository
from libs.db.models import AtsEtag, AtsToken


@pytest.fixture()
def r(db):
    return AtsRepository(db)


def _ats_name() -> str:
    return f"gh_{uuid.uuid4().hex[:10]}"


# ── tokens ────────────────────────────────────────────────────────────────────────────────────

def test_tokens_are_deduplicated_and_counted_honestly(r):
    name = _ats_name()
    assert r.add_tokens([(name, "acme"), (name, "globex")]) == 2
    # Re-harvesting an existing company must be free and must not inflate the "new" count.
    assert r.add_tokens([(name, "acme"), (name, "initech")]) == 1
    assert sorted(r.live_tokens(name)) == ["acme", "globex", "initech"]


def test_tokens_are_case_normalised(r):
    """Every ATS API is case-insensitive on the token, so three spellings are one company."""
    name = _ats_name()
    added = r.add_tokens([(name, "Acme"), (name, "ACME"), (name.upper(), " acme ")])
    assert added == 1, "Acme / ACME / ' acme ' are the same board"
    assert r.live_tokens(name) == ["acme"]


def test_a_dead_board_stops_being_polled_but_is_not_forgotten(r):
    """Deleting it would let the next stale apply URL re-harvest and re-poll the same 404."""
    name = _ats_name()
    r.add_tokens([(name, "acme"), (name, "globex")])

    r.record_polls(name, [("globex", None, False)])
    assert r.live_tokens(name) == ["acme"]

    # Not forgotten: re-harvesting it adds nothing, and does not bring it back to life either.
    assert r.add_tokens([(name, "globex")]) == 0
    assert r.live_tokens(name) == ["acme"]


def test_boards_given_up_before_a_failure_was_told_from_a_missing_board_are_asked_again_once(db, r):
    """Until 2026-11-20 a board that failed to answer once was marked dead with the ones that are gone, and
    nothing tells them apart afterwards. So every one is asked again, once ever (the deploy's schema step):
    a board that is gone answers so on the next run and is given up again, and stays so."""
    from libs.corpus.ats import revive_all_once

    name = _ats_name()
    r.add_tokens([(name, "acme"), (name, "globex")])
    r.record_polls(name, [("globex", None, False)])

    assert revive_all_once(db) == 1
    assert sorted(r.live_tokens(name)) == ["acme", "globex"]

    r.record_polls(name, [("globex", None, False)])
    assert revive_all_once(db) == 0
    assert r.live_tokens(name) == ["acme"]


def test_one_board_is_one_document_whoever_writes_it(db):
    """The guarantee `add_tokens` and `record_polls` lean on: a second writer cannot add a twin."""
    db[AtsToken.COLLECTION].insert_one({"ats": "greenhouse", "token": "acme"})
    with pytest.raises(DuplicateKeyError):
        db[AtsToken.COLLECTION].insert_one({"ats": "greenhouse", "token": "acme"})
    db[AtsEtag.COLLECTION].insert_one({"ats": "greenhouse", "token": "acme", "etag": "a"})
    with pytest.raises(DuplicateKeyError):
        db[AtsEtag.COLLECTION].insert_one({"ats": "greenhouse", "token": "acme", "etag": "b"})


def test_teamtailors_stored_validators_are_removed_once_and_every_other_boards_kept(db, r):
    """Teamtailor's boards are read whole, its tag not following its jobs (2026-12-12): the tags stored for
    them are rows nothing reads, removed by the deploy's schema step, once. Another ATS's are still asked
    with."""
    from libs.corpus.ats import forget_teamtailor_tags_once

    other = _ats_name()
    r.record_polls("teamtailor", [("vardaga", 'W/"same"', True)])
    r.record_polls(other, [("acme", 'W/"abc123"', True)])

    assert forget_teamtailor_tags_once(db) >= 1
    assert (r.etags("teamtailor"), r.etags(other)) == ({}, {"acme": 'W/"abc123"'})
    r.record_polls("teamtailor", [("vardaga", 'W/"later"', True)])
    assert forget_teamtailor_tags_once(db) == 0, "once ever"


# ── etags ─────────────────────────────────────────────────────────────────────────────────────

def test_etags_round_trip_in_the_shape_the_poll_loop_expects(r):
    name = _ats_name()
    r.record_polls(name, [("acme", 'W/"abc123"', True)])
    r.record_polls(name, [("globex", 'W/"def456"', True)])
    assert r.etags(name) == {"acme": 'W/"abc123"', "globex": 'W/"def456"'}


def test_a_304_keeps_the_validator(r):
    """A 304 means "unchanged, your validator is still good"."""
    name = _ats_name()
    r.add_tokens([(name, "acme")])
    r.record_polls(name, [("acme", 'W/"abc123"', True)])

    r.record_polls(name, [("acme", 'W/"abc123"', True)])
    assert r.etags(name) == {"acme": 'W/"abc123"'}


def test_a_live_board_with_no_etag_does_not_clear_an_existing_one(r):
    """Some ATS (Ashby, Recruitee, Workable v1) do not send ETags at all."""
    name = _ats_name()
    r.record_polls(name, [("acme", 'W/"abc123"', True)])

    r.record_polls(name, [("acme", None, True)])
    assert r.etags(name) == {"acme": 'W/"abc123"'}


def test_a_dead_board_forgets_its_validator(r):
    """So a board that comes back is fetched in full."""
    name = _ats_name()
    r.add_tokens([(name, "acme")])
    r.record_polls(name, [("acme", 'W/"abc123"', True)])

    r.record_polls(name, [("acme", None, False)])
    assert r.etags(name) == {}
    assert r.live_tokens(name) == []


def test_concurrent_writers_cannot_clobber_each_other(r):
    """The whole reason this store became a collection rather than a file."""
    name = _ats_name()
    for i in range(50):
        r.record_polls(name, [(f"company{i}", f'W/"etag{i}"', True)])

    # Interleave an update to one row with fresh inserts, as two overlapping gathers would.
    r.record_polls(name, [("company7", 'W/"updated"', True)])
    for i in range(50, 60):
        r.record_polls(name, [(f"company{i}", f'W/"etag{i}"', True)])

    got = r.etags(name)
    assert len(got) == 60, "no writer's keys may be lost"
    assert got["company7"] == 'W/"updated"'
    assert got["company0"] == 'W/"etag0"'
    assert got["company59"] == 'W/"etag59"'
