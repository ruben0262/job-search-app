"""The email section of the API (`libs.mail`): leaving the list from an email, the switch for it in Settings,
and Admin → Emails, which lists every email and sends an admin a test of each."""
from __future__ import annotations

import logging
import uuid as _uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from pymongo.database import Database

from libs.db import get
from libs.db.models import User
from libs.mail import EmailSender, MailError, catalogue, send_within_cap, unsubscribe
from libs.obs import audit
from services.api.admin_routes import require_admin
from services.api.deps import current_user, get_db, get_mailer

logger = logging.getLogger(__name__)
router = APIRouter(tags=["email"])


class OnList(BaseModel):
    # Whether they get the daily email and, once, the request for a review.
    daily_email: bool


@router.post("/unsubscribe")
def leave(u: str = Query(max_length=64), t: str = Query(max_length=64),
          db: Database = Depends(get_db)) -> OnList:
    """Take the account a link names off the list, without signing in: the button on the page the email's
    "Stop these emails" opens, and a mail app's own Unsubscribe button (`List-Unsubscribe`), whose body says
    nothing more and is not read."""
    user_id = unsubscribe.owner(u, t)
    if user_id is None or get(db, User, user_id) is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=(
            "That link doesn't work. Sign in and switch the daily email off in Settings."))
    unsubscribe.on_list(db, user_id, False)
    audit(logger, "email.unsubscribed", user=user_id, by="link")
    return OnList(daily_email=False)


@router.put("/account/daily-email")
def daily_email(body: OnList, db: Database = Depends(get_db),
                user_id: _uuid.UUID = Depends(current_user)) -> OnList:
    """The switch in Settings: on the list, or off it."""
    unsubscribe.on_list(db, user_id, body.daily_email)
    audit(logger, "email.list", user=user_id, on=body.daily_email)
    return body


class EmailRow(BaseModel):
    key: str
    name: str
    when: str
    # The setting that switches it on, where one does: Admin's switch writes it.
    switch: str | None


@router.get("/admin/emails")
def emails(admin: User = Depends(require_admin)) -> list[EmailRow]:
    """Every email the platform sends to people (`libs.mail.catalogue.EMAILS`)."""
    return [EmailRow(**vars(email)) for email in catalogue.EMAILS]


class TestSent(BaseModel):
    to: str


@router.post("/admin/emails/{key}/test")
def test(key: str, db: Database = Depends(get_db), admin: User = Depends(require_admin),
         mailer: EmailSender = Depends(get_mailer)) -> TestSent:
    """Send the email `key` names to the admin who asked, as they would get it (`catalogue.sample`): only ever
    to their own address, so the button cannot send anybody else anything."""
    if key not in {email.key for email in catalogue.EMAILS}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="There is no such email.")
    try:
        subject, text, html, headers = catalogue.sample(db, key, admin)
    except catalogue.NothingToSend as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    try:
        send_within_cap(db, mailer, admin.email, f"[Test] {subject}", text, purpose="test", html=html,
                        headers=headers)
    except MailError as exc:
        logger.warning("admin: the test of %s to %s did not go", key, admin.id, exc_info=True)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY,
                            detail="The mail server did not take it. Try again in a minute.") from exc
    audit(logger, "admin.email_test", user=admin.id, email=key)
    return TestSent(to=admin.email)
