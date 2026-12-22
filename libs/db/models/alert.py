"""A person's alerts: what each one follows and where it sends what it finds (`libs.alerts`)."""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

from pymongo import IndexModel

from libs.db import Document, now

# Where an alert can send a job: the bell on the site, this person's browsers and phones (Web Push) and their
# Telegram chat. The daily email was one until 2026-12-22, when it became everybody's, with the new jobs on
# their Jobs page (owner: "remove it"; `libs.mail.daily`); `libs.alerts.no_email_channel` took it off every
# alert.
CHANNELS = ("bell", "push", "telegram")


@dataclass(kw_only=True)
class Alert(Document):
    """One named alert: the person's Jobs list with words of its own, narrowed by the filters a list has
    (owner, 2026-12-08: "configured the same way as the filters are on the jobs page"). Every filter it is
    given must hold for a job, and any one of a filter's values will do: "LEGO" and "Denmark" is LEGO's jobs
    in Denmark. A filter left empty asks nothing."""

    COLLECTION = "alerts"
    SEQUENCE = True
    CHOICES = {"min_fit": (*range(1, 11), None)}  # noqa: RUF012
    INDEXES = (IndexModel("user_id", name="by_user"),)
    # Before 2026-12-08: a switch for the Jobs list, typed words looked for anywhere, places by My search's
    # names, job sites and companies by other names. `libs.alerts.reshaped` carried each into what is below.
    # "employment": job type, an alert's own filter for a day before it moved to My search (2026-12-10).
    RETIRED = ("search", "keywords", "places", "sources", "companies", "employment")

    id: int | None = None
    user_id: uuid.UUID
    name: str
    # The words one of which a job must have, as My search's are matched (`libs.corpus.words`), in place of My
    # search's: changing them changes this alert alone (owner, 2026-12-08). None: My search's own, as they are
    # now, which every account's first alert follows. Empty: no word asked for, the filters alone deciding.
    words: list[str] | None = None
    # The lowest match score sent, as a card shows it (`libs.fit.shown`). None: any.
    min_fit: int | None = None
    # The filters a list has, as `libs.matching.narrowing` takes them. Its places stand in for My search's
    # countries, as its words for My search's, so it can reach beyond them (owner, 2026-12-08: "alerts can
    # reach beyond my search keywords and countries"). `country` None: My search's countries, as they are
    # now, with no continent or town of its own; a list, even an empty one, is its own: none is everywhere.
    remote: bool = False
    continent: list[str] = field(default_factory=list)
    country: list[str] | None = None
    city: list[str] = field(default_factory=list)
    source: list[str] = field(default_factory=list)
    company: list[str] = field(default_factory=list)
    channels: list[str] = field(default_factory=lambda: ["bell", "push", "telegram"])
    on: bool = True
    # Alerts announce what is new: a job reaches this alert only if it joined the person's list after this.
    created_at: datetime = field(default_factory=now)

    def looks_for(self, mine: Iterable[str]) -> list[str]:
        """The words it looks for, given My search's: its own, or My search's where it keeps them."""
        return list(mine) if self.words is None else self.words

    @property
    def own_places(self) -> bool:
        """Whether it names its own places, in place of My search's countries."""
        return self.country is not None


@dataclass(kw_only=True)
class AlertCursor(Document):
    """How far the alerts have read, per wait (`libs.alerts.route`): the newest `described_at` already
    looked at for the accounts whose jobs reach them `id` hours after that. Nothing else keeps it, so a
    stopped notifier carries on from here rather than from the moment it starts again."""

    COLLECTION = "alert_cursors"
    OWNER = None
    BACKED_UP = False

    id: str
    at: datetime
