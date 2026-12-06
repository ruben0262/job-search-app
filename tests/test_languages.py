"""The languages the site is read in (owner, 2026-12-05: Hungarian first, then German), as the server knows
them (`libs.languages`): the landing page at an address of its own in each, named by the others for a search
engine, and the emails that sign a person up in the language of the page they asked from. The words of the
site are its own (`web/src/i18n`), each language checked against English when it is built."""
from __future__ import annotations

import os
import pathlib
import re
import uuid
from datetime import timedelta

import pytest

from libs import languages
from libs.mail import templates

WEB = pathlib.Path(__file__).resolve().parents[1] / "web"


def test_the_server_and_the_site_are_read_in_the_same_languages():
    """A language the site offers that the server does not know has no landing page a search engine is told
    of, and English emails; one the server knows that the site lacks is a page nobody can read. A list on each
    side of the API, since neither imports the other: this holds them together, with a dictionary for each."""
    source = (WEB / "src" / "i18n" / "index.ts").read_text(encoding="utf-8")
    listed = re.search(r"export const LANGUAGES = \[([^\]]*)\]", source)
    assert listed and re.findall(r'"(\w+)"', listed.group(1)) == list(languages.LANGUAGES)
    for language in languages.LANGUAGES:
        assert (WEB / "src" / "i18n" / f"{language}.tsx").is_file(), language
        assert templates.verification_email("u", timedelta(hours=1), language)[0], language
    assert set(languages.DESCRIPTIONS) == set(languages.LANGUAGES) - {"en"}


@pytest.mark.parametrize(("asked", "language"), [
    ("hu", "hu"), ("hu-HU,hu;q=0.9,en;q=0.8", "hu"), ("en", "en"), ("en-GB,hu;q=0.9", "en"),
    ("de-AT", "en"), ("", "en"), (None, "en")])
def test_a_request_is_in_the_language_it_asks_for_where_the_site_is_read_in_it(asked, language):
    assert languages.of(asked) == language


@pytest.fixture()
def client(db, running, monkeypatch):
    monkeypatch.setenv("DISABLE_RATE_LIMIT", "1")
    os.environ.setdefault("ACCESS_TOKEN_SECRET", "test-" + "x" * 40)
    from libs.legal import LEGAL_VERSION
    from libs.mail import ConsoleSender
    from services.api import deps
    from services.api.app import app

    mailer = ConsoleSender()
    app.dependency_overrides[deps.get_mailer] = lambda: mailer
    running.cookies.clear()

    def sign_up(email: str, **headers: str):
        return running.post("/auth/signup", headers=headers, json={
            "email": email, "password": "correct horse battery", "consent_version": LEGAL_VERSION})

    try:
        yield running, mailer, sign_up
    finally:
        app.dependency_overrides.clear()


def test_a_page_read_in_hungarian_is_followed_by_its_sign_up_emails_in_hungarian(client):
    """The page says the language it is read in with every request (`web/src/api.ts`); the email confirming
    the address, and the reset link, come in it. Asked in English, or by anything that says no language, they
    are English as before."""
    http, mailer, sign_up = client
    hungarian = {"accept-language": "hu"}
    email = f"{uuid.uuid4()}@example.com"

    assert sign_up(email, **hungarian).status_code < 300
    _, subject, body = mailer.sent[-1]
    assert subject == templates.verification_email("", timedelta(hours=1), "hu")[0]
    assert subject != templates.verification_email("", timedelta(hours=1), "en")[0]
    assert "/verify#token=" in body, "the same link, whatever the language"

    http.post("/auth/forgot", json={"email": email}, headers=hungarian)
    assert mailer.sent[-1][1] == templates.reset_email("", timedelta(hours=1), "hu")[0]

    sign_up(other := f"{uuid.uuid4()}@example.com")
    assert mailer.sent[-1][0] == other
    assert mailer.sent[-1][1] == templates.verification_email("", timedelta(hours=1), "en")[0]
