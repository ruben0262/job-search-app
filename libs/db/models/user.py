"""The account, the config form's contents, and the account's encrypted credentials."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from bson import ObjectId
from pymongo import IndexModel

from libs.db import Document, now

USER_STATUSES = ("pending_verification", "active", "suspended", "deleted")
# "waiting": their bot's token is saved and nobody has pressed Start in it yet.
TELEGRAM_STATUSES = ("unconfigured", "waiting", "connected", "broken")


# What makes an account's document heavy, 18 of its 19 KB, and nothing that reads many accounts at once
# looks at: left behind by those reads (Admin's lists, the notifier's sweeps). `libs.fit.profile` and
# `libs.suggestions` read them, of one account.
LIGHT = {"fit_profile": 0, "suggestions": 0}


@dataclass(kw_only=True)
class User(Document):
    COLLECTION = "users"
    OWNER = None
    CHOICES = {"status": USER_STATUSES, "telegram_status": TELEGRAM_STATUSES}  # noqa: RUF012
    INDEXES = (
        IndexModel("email", unique=True, name="email_unique"),
        # How a payment Stripe reports finds its account, and one account to a Stripe customer.
        IndexModel("stripe_customer_id", unique=True, name="one_customer",
                   partialFilterExpression={"stripe_customer_id": {"$type": "string"}}),
        # How many accounts are active and which of them lost their Telegram, asked by every health check
        # (`libs.ops.health`), and who the harvest reads for (`TenantRepository.active_configs`): from the
        # index, where each read every account whole, 19 KB with its profile.
        IndexModel([("status", 1), ("telegram_status", 1)], name="by_status"),
        # Admin's account list, the first to join first, a page at a time.
        IndexModel([("created_at", 1), ("_id", 1)], name="joined"),
    )
    # Whether the person could open the profile files the setup agents wrote: nothing read it once the
    # file tiles left the site, and the admin's switch for it went on 2026-11-04. And when the account's
    # own LinkedIn search was next due: LinkedIn is read for everybody at once since 2026-11-04.
    # And the switch for the daily email, which each alert has of its own since 2026-11-17 (`Alert.channels`).
    # And when the app was first opened from a home screen, which stopped every phone of theirs being asked to
    # install it: a deleted app was never asked for again (owner, 2026-11-18). A phone tells now.
    # And when their name, links or search last changed, stamped so the setup agents' profile files could be
    # found stale: those files left the tree on 2026-10-30 and nothing read the stamp after (2026-11-27).
    RETIRED = ("profile_files_visible", "linkedin_next_run_at", "email_alerts", "app_opened_at",
               "hard_data_changed_at")

    id: uuid.UUID = field(default_factory=uuid.uuid4)
    email: str
    password_hash: str
    status: str = "pending_verification"
    email_verified_at: datetime | None = None
    full_name: str | None = None
    links: list | None = None
    processing_consent_at: datetime | None = None
    processing_consent_version: str | None = None
    onboarding_completed_at: datetime | None = None
    last_active_at: datetime | None = None
    timezone: str = "UTC"
    # The pause on every alert, which went on 2026-11-19 (owner: each alert's switch is the only one). Nothing
    # reads or writes it now but the step that switched the paused accounts' alerts off
    # (`libs.alerts.paused_for_existing`). Kept declared for one deploy: the notifier still running while that
    # deploy prunes asks for `active: True`, and finding nobody it would move past the jobs it read without
    # alerting anyone. The next change deployed after it retires it (RETIRED), with the `active=` the tests
    # still give (ROADMAP Phase 11).
    active: bool = False
    is_admin: bool = False
    # Per-account overrides of `libs.limits`; a key absent here means the catalogue's default.
    limits: dict = field(default_factory=dict)
    telegram_status: str = "unconfigured"
    telegram_chat_id: str | None = None
    # Their own bot's @name, from Telegram when its token was saved: where the page sends them to press Start.
    telegram_bot_name: str | None = None
    # When their chat was connected: alerts start from then, not with every match already waiting.
    telegram_connected_at: datetime | None = None
    # When their daily email was last sent (`libs.mail.daily`): one a day, since every email shares the
    # mailbox's daily cap with sign-up mail (owner, 2026-11-01).
    email_digest_at: datetime | None = None
    # When they left the list: no daily email and no request for a review (owner, 2026-12-22: everybody gets
    # the daily email, and leaves it from the email or Settings). None: on it, as every account starts. The
    # emails about their account (a confirmation link, a new password) go whatever this says.
    unsubscribed_at: datetime | None = None
    # When they were asked for a review on Trustpilot (`libs.mail.review`), which is once.
    review_asked_at: datetime | None = None
    # The old profile schema: nothing reads it (tests/test_columns_have_producers.py, KNOWN_UNWRITTEN).
    profile: dict | None = None
    documents_changed_at: datetime | None = None
    processed_at: datetime | None = None
    # Green and red words suggested from their documents, with a reason each (`libs.suggestions`).
    suggestions: dict | None = None
    # What the fit score reads of them (`libs.fit.profile`), and when: made again from their documents the
    # first time it is wanted after they change (`documents_changed_at`), by the one function that reads it.
    fit_profile: dict | None = None
    fit_profile_at: datetime | None = None
    # The Jobs page's filters as they left them, so it opens the same (owner, 2026-11-07); `JobFilters` in
    # the API. None until they change one: the defaults.
    job_filters: dict | None = None
    # The look of every CV and of every cover letter made for them: an id in `libs.templates.CATALOGUE`,
    # picked in My documents (owner, 2026-11-07). None until they pick one: `libs.templates.DEFAULT`.
    cv_template: str | None = None
    cover_template: str | None = None
    # The colour both are made in: an id in `libs.templates.COLOURS`, picked beside the looks (owner,
    # 2026-11-17). None until they pick one: each look's own.
    look_colour: str | None = None
    # Whether their CVs carry their photo, switched on beside the looks (owner, 2026-12-10). Only the switch:
    # the photo itself never leaves their device. A CV made with it on has a box for it
    # (`libs.templates.PHOTO_BOX`), which the site fills in as it downloads.
    cv_photo: bool = False
    # Their Discord account, linked from the site (`services/api/discord_routes.py`; owner, 2026-11-19): its
    # id, which Stripe carries for RoleLogic to give the plan's role in the owner's server, and its name, to
    # show them which. None until linked, and again once unlinked.
    discord_id: str | None = None
    discord_name: str | None = None
    # This account's data key, wrapped by the platform key (`libs.secrets`).
    wrapped_dek: bytes | None = None
    # Their membership: a Stripe subscription, seven days free and then billed (owner, 2026-11-11). Stripe is
    # the record; these are its answer when last asked (`billing_synced_at`), written only by
    # `services.api.billing_routes.sync` and read by `libs.membership`. Their customer at Stripe, made the
    # first time the payment form opens for them.
    stripe_customer_id: str | None = None
    # Their newest subscription and Stripe's word for it: trialing, active, past_due, unpaid, paused,
    # canceled, incomplete or incomplete_expired. None: they never had one. Not in CHOICES: the word is
    # Stripe's, and one it adds must still be copied, where it reads as not paying.
    subscription_id: str | None = None
    subscription_status: str | None = None
    # Which plan that subscription is for, by its price at Stripe (`billing_routes.sync`): "starter", or
    # "member" for the whole membership. None: no subscription, or one from before there were two plans,
    # which is the whole membership (`libs.membership`).
    subscription_plan: str | None = None
    # The price at Stripe that subscription is on: the one they joined at, which a new price for their plan
    # does not change (the cards' "Price locked for life"). What they are told they will pay, and what Admin
    # counts them at, is this one's, never the plan's price of the day (`billing_routes.priced`).
    subscription_price: str | None = None
    # The price it moves to when the period paid for ends: a switch to the cheaper plan, booked at Stripe and
    # not made yet (owner, 2026-12-17: "let the month ride it out"). None: nothing is booked.
    subscription_next_price: str | None = None
    trial_ends_at: datetime | None = None
    # The end of the period paid for, or of the trial: when the next payment is taken, unless it ends.
    period_ends_at: datetime | None = None
    # When it stops, because they cancelled it: it runs until then and nothing more is charged.
    cancels_at: datetime | None = None
    # Their last payment that took money (a trial's 0 is not one), in the smallest unit of `currency`.
    last_paid_at: datetime | None = None
    last_paid_amount: int | None = None
    currency: str | None = None
    billing_synced_at: datetime | None = None
    # When an admin let them use the whole site without a membership, whatever Stripe says (owner,
    # 2026-11-11). None: not let in.
    free_access_at: datetime | None = None
    # When they picked the free plan on the page that comes after the email link and before setting up
    # (owner, 2026-11-12; `POST /billing/free`). None: not picked, or picked the membership, whose
    # subscription says so (`libs.membership.choosing`).
    plan_chosen_at: datetime | None = None
    # When an admin made them an affiliate (owner, 2026-12-17): they have the Affiliate page, and codes can be
    # made for them (`services/api/codes_routes.py`). None: not one.
    affiliate_at: datetime | None = None
    # The affiliate's code in the link they signed up through (`/?code=ANNA20`): counted for that affiliate,
    # as a total, and put in the payment form of their first subscription. None: they came without one.
    joined_with: str | None = None
    created_at: datetime = field(default_factory=now)
    updated_at: datetime = field(default_factory=now)


@dataclass(kw_only=True)
class DeletedAccount(Document):
    """What Admin still shows of an account after it is deleted (owner, 2026-12-02: "accounts that have been
    removed ... should stay in the accounts ... that info should be retained, and then deleted after a certain
    period"): who it was, its plan when it went, and who deleted it. Written by `libs.db.delete_account`, the
    one way an account goes, and erased by the database itself at `expires_at`: `deleted_account_keep_days`
    after, as that setting stood that day. Nothing else of the account is kept. The Privacy Policy says so."""

    COLLECTION = "deleted_accounts"
    # Not the account's own: deleting an account must not take this with it.
    OWNER = None
    INDEXES = (IndexModel("expires_at", expireAfterSeconds=0, name="expires"),
               IndexModel([("created_at", 1), ("_id", 1)], name="joined"))

    id: uuid.UUID  # the account's
    email: str
    created_at: datetime | None = None
    email_verified_at: datetime | None = None
    last_active_at: datetime | None = None
    # `libs.membership.plan_of`, as it was, and Stripe's word for their subscription.
    plan: str
    subscription_status: str | None = None
    deleted_at: datetime = field(default_factory=now)
    # The admin's address, or None: they deleted it themselves.
    deleted_by: str | None = None
    expires_at: datetime


@dataclass(kw_only=True)
class UserConfig(Document):
    """The config form's contents: sections of green and red words, places, languages, remote policy."""

    COLLECTION = "user_config"
    INDEXES = (IndexModel("user_id", unique=True, name="one_per_user"),)

    user_id: uuid.UUID
    config: dict
    schema_version: int = 1
    updated_at: datetime = field(default_factory=now)


# The AI accounts a person links in Settings (owner, 2026-11-09): a sign-in to their own Claude,
# ChatGPT (Codex) or Google (Gemini) account, kept as the files that account's own command-line tool
# writes, or an API key. Several of each, one in use (`libs.llm.accounts`).
LOGIN_KINDS = ("claude_login", "codex_login", "gemini_login")
KEY_KINDS = ("claude_api", "openai_api", "gemini_api")
AI_KINDS = (*LOGIN_KINDS, *KEY_KINDS)
# Everything encrypted here: those, and the token of the person's own Telegram bot, which only the
# Telegram setup (`services/api/telegram_routes.py`) stores, one per person.
SECRET_KINDS = (*AI_KINDS, "telegram_bot")


@dataclass(kw_only=True)
class UserSecret(Document):
    """One encrypted credential. Write-only from the site: it is never shown back, not even in part."""

    COLLECTION = "user_secrets"
    CHOICES = {"kind": SECRET_KINDS}  # noqa: RUF012
    # The last four characters were shown back until 2026-11-09 (owner: nothing of a secret is shown).
    RETIRED = ("last_4",)
    INDEXES = (
        IndexModel([("user_id", 1), ("kind", 1)], unique=True, name="one_bot",
                   partialFilterExpression={"kind": "telegram_bot"}),
        # The one AI account their documents are written with.
        IndexModel([("user_id", 1)], unique=True, name="one_in_use",
                   partialFilterExpression={"active": True}),
    )

    id: ObjectId = field(default_factory=ObjectId)
    user_id: uuid.UUID
    kind: str
    ciphertext: bytes
    nonce: bytes
    # What Settings calls an AI account: "Claude Max · name@example.com", "OpenAI key".
    label: str | None = None
    active: bool = False
    validated_at: datetime | None = None
    created_at: datetime = field(default_factory=now)
    updated_at: datetime = field(default_factory=now)
    # Where its plan's limits stood when they were last read from its provider, and when that was
    # (`libs.llm.limits.held`): what a page is answered with for the next few minutes.
    limits: list[dict] | None = None
    limits_at: datetime | None = None
