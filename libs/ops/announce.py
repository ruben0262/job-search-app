"""Each health problem told to the operators once, when it starts (owner, 2026-12-05: "when ... the health
of the application is critical ... or any issue arises"), by the 15-minute health check
(`deploy/scripts/check_health.py`).

Apart from `libs.ops`, which the harvester imports too: telling reaches browsers (`libs.notify.push`), and
only the API's and the notifier's images and the health check's Python have what it takes.
"""
from __future__ import annotations

from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from libs.db import insert
from libs.db.models import OpenAlert
from libs.notify.admins import NEEDS_YOU_NOW, NEEDS_YOU_TODAY, tell_admins
from libs.ops.alerts import Alert


def announce(db: Database, alerts: list[Alert]) -> int:
    """The alerts that hold now, each new one told; one that has cleared is forgotten, so it is told again if
    it comes back. How many were told."""
    db[OpenAlert.COLLECTION].delete_many({"_id": {"$nin": sorted({alert.key for alert in alerts})}})
    told = 0
    for alert in alerts:
        try:
            insert(db, OpenAlert(id=alert.key, severity=alert.severity, text=alert.text))
        except DuplicateKeyError:
            continue
        tell_admins(db, NEEDS_YOU_NOW if alert.pages else NEEDS_YOU_TODAY, f"{alert.text} {alert.action}",
                    wait=True)
        told += 1
    return told
