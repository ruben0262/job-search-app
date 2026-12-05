"""The site's places on social networks (owner, 2026-11-18): "we need to add socials to the site in
general ... so users can join and share their thoughts as well as their requests to the devs". Written in the
code since 2026-12-05 (`libs.settings.SOCIALS`; owner: "social links ... can be moved to a config")."""
from __future__ import annotations

import os

import pytest


@pytest.fixture()
def http(db, monkeypatch):
    os.environ.setdefault("ACCESS_TOKEN_SECRET", "test-" + "x" * 40)
    monkeypatch.setenv("DISABLE_RATE_LIMIT", "1")

    from fastapi.testclient import TestClient

    from services.api.app import app
    with TestClient(app, base_url="https://testserver") as client:
        yield client


def test_each_network_with_a_link_is_shown_to_anybody_in_its_order_and_an_empty_one_is_not(http, monkeypatch):
    from libs import settings

    monkeypatch.setattr(settings, "SOCIALS", {"discord": "https://discord.gg/abc", "facebook": "",
                                              "tiktok": "https://www.tiktok.com/@site"})

    assert http.get("/socials").json() == [{"network": "discord", "url": "https://discord.gg/abc"},
                                           {"network": "tiktok", "url": "https://www.tiktok.com/@site"}]
