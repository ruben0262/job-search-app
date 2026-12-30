"""Full-time, part-time or a contract, read from what a job's board, title and text say
(`libs.corpus.employment`; owner, 2026-12-09: "make sure we can recognise and track all jobs and categorise
them"). Every board's field for it, read whole, and samples of every board's texts were checked by hand:
CHANGELOG 2026-12-09."""
from __future__ import annotations

import pytest

from libs.corpus.employment import read

F, P, C = "full_time", "part_time", "contract"


@pytest.mark.parametrize(("stated", "title", "text", "kinds"), [
    # The board's own words for it, in its language or its codes, over its title and text.
    ("PART_TIME, TEMPORARY", "Science Teacher", None, [P, C]),
    ("Teilzeit, befristet", "Pflegefachkraft", None, [P, C]),
    ("zkrácený úvazek, na dobu určitou", "Uklízeč", None, [P, C]),
    ("Részmunkaidő, Alkalmazotti jogviszony", "Eladó", None, [P]),
    ("Viena vesela slodze, Darbinieka amats uz noteiktu laiku", "Māsa", None, [F, C]),
    ("Viena vesela slodze, Darbinieka amats uz nenoteiktu laiku", "Māsa", None, [F]),
    ("Full-time, Permanent", "Interim Finance Manager", None, [F]),
    ("Full-time", "Engineer", "This is a part-time role.", [F]),
    ("Contract", "Data Engineer", None, [F, C]),
    ("b2b", "PHP Developer", None, [F, C]),
    ("Indefinite contract (unbefristeter arbeitsvertrag), manager", "Engineer", None, [F]),
    # Work as it is needed: part-time and a contract, or a contract beside the hours the board gives.
    ("Behovsanställning", "Undersköterska", None, [P, C]),
    ("Full time, Bank", "Staff Nurse", None, [F, C]),
    # Where the board says nothing, the title, over the text.
    (None, "Part-time Barista", "Full-time hours in term time.", [P]),
    (None, "Maternity Cover Accountant", None, [F, C]),
    (None, "Store Manager (Contractual)", None, [F, C]),
    # Then the text: a labelled line, the hours a week, a phrase that means nothing else.
    (None, "Engineer", "Job type: Part-time\nWe build things.", [P]),
    (None, "Engineer", "You will work 37.5 hours per week.", [F]),
    (None, "Engineer", "You will work 16 hours per week.", [P]),
    (None, "Engineer", "This is a 12 month fixed-term contract.", [F, C]),
    (None, "Analyst", "This is not a full-time role.", [P]),
    # What only looks like one: a benefit, a probation, a check, a privacy notice.
    (None, "Engineer", "We offer comprehensive maternity cover, dental and vision.", [F]),
    (None, "Ingénieur", "CDI, avec 3 mois de période d'essai.", [F]),
    (None, "Analyst", "You will run customer due diligence (CDD) checks.", [F]),
    (None, "Manager", "Privacy Policy for Employees, Job Applicants, and Independent Contractors", [F]),
    # Nothing said at all: full-time, and not a contract.
    (None, "Engineer", "We build things.", [F]),
])
def test_a_job_is_what_its_board_then_its_title_then_its_text_says_it_is(stated, title, text, kinds):
    assert read(stated, title, text) == kinds
