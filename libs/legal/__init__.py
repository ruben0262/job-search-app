"""The legal pages: the version a person agrees to at sign-up. Who receives a person's data and what a
device keeps are in `libs.legal.disclosure`; the pages themselves in `libs.legal.documents`."""

# The version of the legal pages — the Terms of Service and the Privacy, Cookie and Data Use policies — that
# the sign-up box agrees to (`services/api/auth_routes.py`), recorded on the account with the moment it was
# given (`processing_consent_*`). Agreed once, at sign-up, and never asked again inside the site (owner,
# 2026-11-18: "that's something users accept on sign up and that's it"): changed terms reach existing accounts
# by email, 30 days ahead (Terms 19). Date-stamped, so a stored agreement says when it was given and to what.
# - 2026-10-28: Google and OpenAI added; Anthropic's purpose documents only.
# - 2026-11-01: the site's one proxy. 2026-11-11: Stripe.
# - 2026-11-12: the cookies, agreed to at sign-up with the rest (owner: "a box to confirm the privacy policy
#   and cookies of the site before signing up").
# - 2026-11-18: the four pages written as a set, and the box agrees to the Terms. Cloudflare named, which
#   carries every visit. The proxy dropped: since 2026-11-04 it reads LinkedIn by country, with nothing of
#   anybody's search. CVs and letters only on the person's own AI account (2026-11-09).
# - 2026-11-19: a Discord account may be linked: Discord and RoleLogic named, and Stripe receives its ID.
# - 2026-12-02: a deleted account's short record, kept `deleted_account_keep_days` (owner: "that info should
#   be retained, and then deleted after a certain period").
# - 2026-12-17: switching plans as Stripe's portal does it (`billing_routes.PORTAL_FEATURES`), when a locked
#   price is kept and when it ends, discount and partner codes (Terms 8.4-8.10), and `PAY_WITHIN_DAYS` to pay
#   one that failed. The Privacy Policy keeps a subscription's code, and the code of the partner's link an
#   account signed up through. The Affiliate Terms are a page of their own, agreed with each affiliate in
#   writing, not by the sign-up box.
# - 2026-12-18: the match score is worked out by fixed rules and by a small job-title model run on our own
#   server (`libs.titlemodel`), no longer "not by AI": the Privacy Policy (3), the Terms (5) and the Data
#   Use Policy (its short version and 3.2). No outside AI service sees anybody's data for it. The same day,
#   after it was pushed, ESCO's credit line in the Data Use Policy (3.2), as ESCO's terms ask of a service
#   that uses it (owner: "add the ESCO line to the legals"). The version kept: the line changes nothing a
#   person agrees to, and a new one would date every page tomorrow (`documents.facts`, "updated").
# - 2026-12-22: the daily email of new jobs goes to everybody, switched off in Settings or from the email, and
#   once a request for a review; alerts no longer email (Terms 5, the Privacy Policy's Emails and its line on
#   Zoho). The owner: "you can push the new terms and conditions too and other legals".
# - 2026-12-23: Free and Starter are shown a share of the new jobs as they are found, one in five and one in
#   two, and every new job after their wait, the share picked at random (Terms 5.1); alerts are called
#   notifications in the Terms (5.1), the Privacy Policy (3 and what is needed) and the Data Use Policy (6.1),
#   and in the Telegram and service worker lines. The owner: "we should update the terms and legal version as
#   well, and rename alerts to notifications ... and the legals too".
#   On 2026-12-24 the operator's address was filled in, and the registration number, tax number, phone and
#   hosting provider taken off the pages (owner: "remove from the legal form info that we don't need like
#   hosting, phone, tax number, or registration number"). The version kept: who runs the site is not something
#   a person agrees to, and a new version would date every page again.
LEGAL_VERSION = "2026-12-23"

# Each page's address on the site (`/terms` …) and its title. Here, with nothing imported, so the docgen
# worker can know the public pages (`libs.pages`) without the sign-in code `documents` needs (argon2).
DOCUMENTS = {
    "terms": "Terms of Service",
    "privacy": "Privacy Policy",
    "cookies": "Cookie Policy",
    "data": "Data Use Policy",
    # Public, linked from the Terms (8.10) and not from the footer (owner, 2026-12-17: "it can just exist
    # somewhere ... the footer is full").
    "affiliates": "Affiliate Terms",
}

# Who runs the site, as the law requires it be said before anybody signs up or pays (Hungary's e-commerce
# act, the EU's consumer rights rules, the GDPR): the Terms and the Privacy Policy name them (`documents`),
# and the request for a review names the maker (`libs.mail.review`). Here since 2026-12-05, as Admin had them
# (owner: "we can actually write the legal details into the files"); one left empty reads as
# `documents.NOT_SET`. The name and the address only (owner, 2026-12-24: no registration number, tax number,
# phone or hosting provider). In this file, with nothing imported, so the notifier can name the maker without
# the sign-in code (argon2).
OPERATOR: dict[str, str] = {
    "name": "FlowSolutions",
    "address": "11-13, Vágóhíd utca, Középső-Ferencváros, Budapest, 1097, Hungary",
}
