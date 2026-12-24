"""`python -m libs.db [--prune]`: apply the schema to `MONGODB_URI`/`MONGODB_DB` and say what is there.

What a deploy runs before it restarts anything, so a rule or index the database refuses stops the
deploy rather than a service at start-up. `--prune` also drops indexes this code no longer declares:
only the deploy passes it, from an image of the commit being deployed.

First the AI accounts linked before 2026-11-09 are settled (`libs.llm.accounts.settle`), which does nothing
once done: under the rules they were written with, since the new ones refuse any change to a row of a kind
they no longer allow, and the prune changes every row it removes a retired field from. Then the chart's counts
kept before 2026-11-10 are split by source (`libs.ops.countries.split_by_source`), which also does nothing
once done. Then every account from before memberships began is given free access, once ever
(`libs.membership.free_for_existing`), and every account from before alerts were named its "My search" alert,
once ever (`libs.alerts.alerts_for_existing`): before the prune, which removes the switch it reads. And every
alert of an account that had paused them all is switched off, once ever (`libs.alerts.paused_for_existing`),
the pause having gone. And every alert stored before 2026-12-08 is put in the shape of a list's filters
(`libs.alerts.reshaped`), before the prune, which removes the old fields it reads, and the daily email taken
off every alert, since it is everybody's (`libs.alerts.no_email_channel`). And every company board
given up before a failed poll was told from a missing board is asked again, once ever
(`libs.corpus.ats.revive_all_once`), and Teamtailor's stored validators, which its boards are no longer
asked with, are removed, once ever (`libs.corpus.ats.forget_teamtailor_tags_once`). And every stored posting's
country and town is read again, once for each reader of places (`libs.corpus.repository.read_places`), and its
hours and term, once for each version of their reader (`libs.corpus.repository.read_employment`), and its
title's keys for the map's search, once for each version of their maker
(`libs.corpus.repository.read_titles`), before the schema step indexes them. And every stored Profession.hu
and Reed posting's canonical address made its number, once ever (`libs.corpus.repository.canonical_once`).
And Workday's jobs in no country never read, stored from its whole lists before they were asked by country,
deleted once ever (`libs.corpus.archive.workday_elsewhere_once`). And every stored Profession.hu posting
abroad put in its country, once ever (`libs.corpus.repository.profession_abroad_once`), and every Net-Empregos
one (`libs.corpus.repository.net_empregos_abroad_once`), and every Workday job in no country put in the one
its address names (`libs.corpus.repository.workday_addresses_once`). And every stored job with no number of
its own is given the one that says which plans see it at once (`libs.corpus.repository.draw_lots`).
And with `--prune`, the stored rows of settings removed since
(`libs.settings.drop_removed`).
"""
from __future__ import annotations

import sys

from libs.alerts import alerts_for_existing, no_email_channel, paused_for_existing, reshaped
from libs.corpus.archive import workday_elsewhere_once
from libs.corpus.ats import forget_teamtailor_tags_once, revive_all_once
from libs.corpus.repository import (
    canonical_once,
    draw_lots,
    net_empregos_abroad_once,
    profession_abroad_once,
    read_employment,
    read_places,
    read_titles,
    workday_addresses_once,
)
from libs.db import database, ensure_schema
from libs.db.models import MODELS
from libs.llm.accounts import settle
from libs.membership import free_for_existing, prices_from_environment
from libs.ops.countries import split_by_source
from libs.settings import drop_removed


def main() -> int:
    db = database()
    settle(db)
    for step, said in (
            (split_by_source, "country_counts: {} count(s) kept before sources were, split by source"),
            (free_for_existing, "users: {} account(s) from before memberships given free access"),
            (prices_from_environment, "platform_settings: {} plan price(s) moved from server.env into Admin"),
            (alerts_for_existing, "alerts: {} account(s) given their My search alert"),
            (paused_for_existing, "alerts: every alert switched off for {} account(s) that had paused them"),
            (reshaped, "alerts: {} alert(s) given the filters a list has"),
            (no_email_channel, "alerts: {} alert(s) no longer send to the daily email, which is everybody's"),
            (revive_all_once, "ats_tokens: {} board(s) given up before 2026-11-20 are asked again"),
            (forget_teamtailor_tags_once,
             "ats_etags: {} Teamtailor validator(s) removed, its boards being read whole"),
            (read_places, "corpus: {} posting(s) given another town or country by a new reader of places"),
            (read_employment, "corpus: {} posting(s) read again as full-time, part-time or a contract"),
            (read_titles, "corpus: {} posting(s) given their title's keys for the map's search"),
            (canonical_once, "corpus: {} Profession.hu and Reed posting(s) known by their number"),
            (workday_elsewhere_once,
             "corpus: {} Workday posting(s) in no country, never read, from before its lists were asked by "
             "country, deleted"),
            (profession_abroad_once,
             "corpus: {} Profession.hu posting(s) abroad, put in Hungary by its reader before, put in their "
             "country"),
            (net_empregos_abroad_once,
             "corpus: {} Net-Empregos posting(s) abroad, put in Portugal by its reader before, put in their "
             "country"),
            (workday_addresses_once,
             "corpus: {} Workday posting(s) in no country put in the one their address names"),
            (draw_lots, "corpus: {} posting(s) given the number that says which plans see them at once")):
        if done := step(db):
            print(said.format(done))
    prune = "--prune" in sys.argv[1:]
    ensure_schema(db, prune=prune)
    if prune and (gone := drop_removed(db)):
        print(f"platform_settings: the rows of {', '.join(gone)}, settings no longer kept, removed")
    for model in MODELS:
        indexes = len(list(db[model.COLLECTION].list_indexes()))
        print(f"{model.COLLECTION:22} {db[model.COLLECTION].estimated_document_count():>8} documents, "
              f"{indexes} index(es)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
