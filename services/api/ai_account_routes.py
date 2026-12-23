"""The AI accounts a person links in Settings (owner, 2026-11-09): sign-ins to their own Claude or ChatGPT
(Codex) account, and API keys. Several, one in use, never shown back (`libs.llm.accounts`). Without one in
use, no CV or cover letter is made.

A sign-in runs in the broker (`services/oauthbroker`), which hands the finished login here to be sealed.
"""
from __future__ import annotations

import logging
import os
import uuid as _uuid
from datetime import datetime
from typing import Literal

import httpx
from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from pymongo.database import Database

from libs import settings
from libs.credentials import validate_credential
from libs.llm import accounts
from libs.llm import limits as plan_limits
from libs.obs import audit
from libs.secrets import SecretStore, redacting
from services.api.deps import current_user, get_db, get_store, rate_limit

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ai-accounts", tags=["ai accounts"])

# What can be linked. Not Gemini, a sign-in or a key (owner, 2026-11-22: "its not configured and it probably
# won't be"): one linked before is still listed, so it can be removed (`AiAccount.kind`).
LoginKind = Literal["claude_login", "codex_login"]
KeyKind = Literal["claude_api", "openai_api"]

# The broker owns the sign-in processes; see `services/oauthbroker`.
BROKER = os.environ.get("OAUTH_BROKER_URL", "http://oauthbroker:8100")
# Longer than the broker's own waits, so a timeout surfaces as the broker's message.
BROKER_TIMEOUT = 75.0


class AiAccount(BaseModel):
    id: str
    kind: Literal["claude_login", "codex_login", "gemini_login", "claude_api", "openai_api", "gemini_api"]
    # "Claude Max · name@example.com", "OpenAI API key": nothing of the secret.
    label: str
    # The one their CVs and cover letters are written with.
    in_use: bool
    linked_at: datetime
    # The models it writes with, the ones the platform picked for its provider (owner, 2026-11-10: chosen in
    # Admin, never by the person): a CV's and a cover letter's, which may differ (owner, 2026-11-30).
    cv_model: str
    cover_model: str
    # Whether its plan's limits can be read (`libs.llm.limits.LIMITED_KINDS`): a Claude or ChatGPT sign-in.
    plan_limits: bool


class AiAccounts(BaseModel):
    accounts: list[AiAccount]


def _listing(db: Database, user_id: _uuid.UUID) -> AiAccounts:
    # What the docgen worker asks (`settings.document_model`), so the page cannot name another model.
    chosen = settings.snapshot(db)
    return AiAccounts(accounts=[
        AiAccount(id=each.id, kind=each.kind, label=each.label, in_use=each.in_use, linked_at=each.created_at,
                  cv_model=settings.document_model(chosen, accounts.PROVIDER[each.kind], "cv"),
                  cover_model=settings.document_model(chosen, accounts.PROVIDER[each.kind], "cover"),
                  plan_limits=each.kind in plan_limits.LIMITED_KINDS)
        for each in accounts.listing(db, user_id)])


@router.get("")
def list_accounts(db: Database = Depends(get_db),
                  user_id: _uuid.UUID = Depends(current_user)) -> AiAccounts:
    """Their AI accounts, newest first."""
    return _listing(db, user_id)


class KeyBody(BaseModel):
    kind: KeyKind
    value: str = Field(min_length=8, max_length=4096)
    # A key the provider could not be reached to check is kept unchecked, not refused: an outage must
    # not stop someone linking the key they know is right.
    allow_unvalidated: bool = False


@router.post("/keys")
def add_key(body: KeyBody, request: Request, *, db: Database = Depends(get_db),
            store: SecretStore = Depends(get_store),
            user_id: _uuid.UUID = Depends(current_user)) -> AiAccounts:
    """Link an API key, once the provider has said it works. It goes in use at once."""
    rate_limit(request, f"credential:{user_id}", limit=20, per_seconds=3600)
    value = body.value.strip()
    with redacting(value):
        result = validate_credential(body.kind, value)
        if not result.ok and not body.allow_unvalidated:
            # 422: the request was well-formed, the key was not.
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=result.detail)
        account = store.add(user_id, body.kind, value, label=accounts.KIND_NAMES[body.kind],
                            validated=result.ok)
    accounts.use(db, user_id, str(account))
    audit(logger, "ai_accounts.key_linked", user=user_id, kind=body.kind)
    return _listing(db, user_id)


def _broker(path: str, payload: dict) -> dict:
    """Call the broker, turning its failures into ones a person can act on."""
    try:
        response = httpx.post(f"{BROKER}{path}", json=payload, timeout=BROKER_TIMEOUT)
    except httpx.HTTPError as exc:
        logger.error("ai_accounts: the sign-in broker could not be reached (%s)", type(exc).__name__)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Signing in is unavailable right now. Please try again in a minute."
                            ) from exc
    if response.status_code >= 400:
        raise HTTPException(response.status_code, detail=response.json().get("detail", "the sign-in failed"))
    return response.json()


class SignInCancel(BaseModel):
    session_id: str = Field(min_length=8, max_length=128)


@router.post("/signin/cancel")
def cancel_signin(body: SignInCancel, user_id: _uuid.UUID = Depends(current_user)) -> dict:
    """Back out. Cheap, and it ends the tool rather than leaving it to the TTL. Declared before
    `/signin/{kind}`, which would otherwise take "cancel" for a kind."""
    del user_id
    _broker("/cancel", {"session_id": body.session_id})
    return {"status": "cancelled"}


class SignInStarted(BaseModel):
    session_id: str
    # Where the person signs in.
    url: str
    # Codex's one-time code, entered on OpenAI's page; none where a code is pasted back here.
    code: str | None = None


@router.post("/signin/{kind}")
def start_signin(kind: LoginKind, request: Request, *,
                 user_id: _uuid.UUID = Depends(current_user)) -> SignInStarted:
    """Begin a sign-in to their own account, and hand back the page to open."""
    rate_limit(request, f"oauth:{user_id}", limit=10, per_seconds=3600)
    body = _broker("/start", {"user_id": str(user_id), "kind": kind})
    return SignInStarted(session_id=body["session_id"], url=body["url"], code=body.get("code"))


class SignInFinish(BaseModel):
    session_id: str = Field(min_length=8, max_length=128)
    # The code Claude's page shows. None for Codex, whose code is entered on OpenAI's page.
    code: str | None = Field(default=None, min_length=4, max_length=512)


class SignInResult(BaseModel):
    # "waiting": Codex has not been told the code on OpenAI's page yet; the page asks again.
    status: Literal["done", "waiting"]
    accounts: AiAccounts | None = None


@router.post("/signin/{kind}/finish")
def finish_signin(kind: LoginKind, body: SignInFinish, *, db: Database = Depends(get_db),
                  store: SecretStore = Depends(get_store),
                  user_id: _uuid.UUID = Depends(current_user)) -> SignInResult:
    """Finish a sign-in, and seal the account it leaves. It goes in use at once."""
    answer = _broker("/finish", {"user_id": str(user_id), "session_id": body.session_id, "code": body.code})
    if answer["status"] == "waiting":
        return SignInResult(status="waiting")
    with redacting(answer["secret"]):
        account = store.add(user_id, kind, answer["secret"], label=answer["label"], validated=True)
    accounts.use(db, user_id, str(account))
    audit(logger, "ai_accounts.signed_in", user=user_id, kind=kind)
    return SignInResult(status="done", accounts=_listing(db, user_id))


class InUse(BaseModel):
    in_use: bool


@router.put("/{account_id}")
def switch(account_id: str, body: InUse, db: Database = Depends(get_db),
           user_id: _uuid.UUID = Depends(current_user)) -> AiAccounts:
    """Put an account in use, which takes every other one out of it, or take it out of use."""
    done = accounts.use(db, user_id, account_id) if body.in_use else accounts.stop(db, user_id, account_id)
    if not done:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="That account is not linked here.")
    audit(logger, "ai_accounts.switched", user=user_id, account=account_id, in_use=body.in_use)
    return _listing(db, user_id)


class LimitWindow(BaseModel):
    """One limit of a plan: how much of it is used, and when it starts again."""
    id: str
    label: str
    # 0 to 100.
    percent: float
    resets_at: datetime | None


class Limits(BaseModel):
    # Empty when there are none to show: an API key has no plan, and a sign-in not used for some hours
    # shows them again after the next document (`libs.llm.limits`).
    windows: list[LimitWindow]


@router.get("/{account_id}/limits")
def limits(account_id: str, db: Database = Depends(get_db), user_id: _uuid.UUID = Depends(current_user),
           store: SecretStore = Depends(get_store)) -> Limits:
    """Where this account's plan limits stand: the 5-hour window and the weekly one (owner, 2026-11-14). As
    its provider said within the last few minutes, or as it says now (`libs.llm.limits.held`)."""
    try:
        account = ObjectId(account_id)
    except (InvalidId, TypeError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="That account is not linked here.") from None
    windows = plan_limits.held(db, user_id, account)
    if windows is None:
        secret = store.reveal_account(user_id, account)
        if secret is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="That account is not linked here.")
        windows = plan_limits.read(secret.kind, secret.reveal())
        plan_limits.hold(db, user_id, account, windows)
    return Limits(windows=[LimitWindow(id=each.id, label=each.label, percent=each.percent,
                                       resets_at=each.resets_at) for each in windows])


@router.delete("/{account_id}")
def unlink(account_id: str, db: Database = Depends(get_db),
           user_id: _uuid.UUID = Depends(current_user)) -> AiAccounts:
    """Forget an account and its secret."""
    if not accounts.unlink(db, user_id, account_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="That account is not linked here.")
    audit(logger, "ai_accounts.unlinked", user=user_id, account=account_id)
    return _listing(db, user_id)
