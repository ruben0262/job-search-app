"""What affiliates were paid (owner, 2026-12-17). What they earned is worked out from Stripe each time it is
asked (`services/api/codes_routes.py`); that the operator sent them the money is known nowhere else."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from bson import ObjectId
from pymongo import IndexModel

from libs.db import Document, now


@dataclass(kw_only=True)
class Payout(Document):
    """One code's month paid to its affiliate, in one currency, as the statement said it then. Not the
    affiliate's own: a record of a payment is kept when the account goes, as accounting law asks."""

    COLLECTION = "payouts"
    OWNER = None
    INDEXES = (IndexModel([("code_id", 1), ("month", 1), ("currency", 1)], unique=True, name="once"),)

    id: ObjectId = field(default_factory=ObjectId)
    # The code at Stripe, which says whose it is, and its month: "2027-02".
    code_id: str
    month: str
    # In the currency's smallest unit.
    currency: str
    amount: int
    paid_at: datetime = field(default_factory=now)
    # The admin who marked it.
    paid_by: uuid.UUID
