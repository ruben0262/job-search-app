"""Writing one CV or cover letter for one job: what the model is given, and what is kept of its answer.

**One call a document** (owner, 2026-11-10). The prompt (`libs/prompts/write_cv.md`, `write_cover.md`)
carries the job and everything the person gave us: every CV they switched on, for a letter every cover
letter too, their "About you", their other files and their languages. Then what to do, then a final
check. Code decides everything it can (CLAUDE.md §0): the model writes the middle of the document in the
one markup every look lays out (`libs/templates`), and code writes the rest of it: the header (their name,
contact details and links) and the look they picked. A letter begins at its greeting (owner, 2026-11-26):
no block for the company and its place above it, without which it "would look smoother", and no subject
line, the job named in bold in the letter's own words instead.

What comes back is cleaned to that markup and nothing else, so no style, script or hidden text can reach
an employer. Then it is checked (`problems`): too many pages, a number found nowhere in the person's
documents or the posting, and what a reviewer would send back (`checks`) are said back once (`feedback`)
for a second answer. A few lines alone on a last page are not: the look is drawn slightly smaller to take
them up (`pdf.fitted`).

The profile files the setup agents wrote (`base_cv.html`, `tailor_cv.md`, `tailor_cover.md`, …) are no
longer read: a person's own uploads replaced them (owner, 2026-11-10). They stay where they are, as those
people's work.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape, unescape
from html.parser import HTMLParser

from libs import prompts
from libs.corpus.langfilter import detect_language
from libs.documents.read import LANGUAGE_NAMES, read, texts
from libs.llm import cli
from libs.templates import Template
from services.docgen import checks

logger = logging.getLogger(__name__)

PROMPTS = {"cv": prompts.CV, "cover": "write_cover.md"}
# A GPT model writes a CV from a wording of its own (owner, 2026-12-03: "copy the prompt and name it gpt and
# slightly optimize it so it works for gpt"): under Claude's it left a full record's page a quarter empty and
# said a sentence of the profile again as a bullet (CHANGELOG 2026-12-03). The accounts whose model is one, as
# `libs.settings.DEFAULT_DOCUMENT_MODELS` names them: an OpenAI key, and a ChatGPT sign-in through Codex.
GPT = frozenset({"openai", "codex"})
GPT_PROMPTS = {"cv": prompts.CV_GPT}
# The call that reads an employer's own website where nothing is known of it (`look_up`).
LOOK_UP = "find_company.md"
LOOK_UP_SYSTEM = "You find out what an employer says about itself on its own website, and report only that."
# A plain read, not a piece of writing: Claude thinks little for it.
LOOK_UP_EFFORT = "low"
# What the model's answer is wrapped in: anything around it, its working or a word of its own, is dropped.
TAGS = {"cv": "cv", "cover": "letter"}
# What a whole document has, in the markup: a CV a section, a letter its body. A line of one quoted
# between the tags is not the document.
WHOLE = {"cv": 'class="section', "cover": 'class="letter"'}
# The most pages of A4 a CV or a letter may be: one, the CV too since 2026-12-03 (owner, 2026-12-02: "we need
# to remain on one page"; `write_cv.md` says so, and the two say the same thing or a CV is sent back for doing
# as it was told). More is said back once, for a CV (`ONE_CALL`).
MAX_PAGES = 1

# Room for a document after its thinking, which is spent inside this on an API key (a sign-in's tool sets its
# own). 16,000 was too little for a CV (to 22,275, 2026-11-15; the same ceiling once ended builds with nothing
# written, b7845ed), and 32,000 for a letter at high effort: 23 of 69 that Haiku 5.5 wrote went over, to
# 47,785 (2026-12-01), each a letter an API key would have paid for and never received. Billed by what is
# produced, not by what is allowed. At the slowest rate measured on claude-haiku-5-5, 239 tokens a second,
# this is 268 s of a call's 360 (`libs.llm.client.TIMEOUT_SEC`), and it is inside each provider's own limit
# (Haiku 5.5 and GPT-6 Luna 128,000, Gemini 3.8 Flash 65,536).
MAX_TOKENS = 64_000
# The documents a ChatGPT sign-in writes lean, from this platform's instructions alone and without Codex's own
# and its tools (`libs.llm.cli.CliClient.lean`). A letter: 8,824 tokens in against 19,890, about half the
# person's plan, with both reviewers, the ATS checks and a blind language read level or better (owner,
# 2026-11-19, CHANGELOG). A CV is written plain until it is measured lean.
LEAN = frozenset({"cover"})

# Whether a name found in neither their documents nor the posting is said back for a second call
# (`names_not_in`). Off: the owner, 2026-11-15, "keep the name check just in case but remove it from
# play". Every name it found in 208 written CVs was an abbreviation, which is allowed, and with those
# let through it found nothing; it stays here, tested, for the day a made-up "QuickBooks" is seen.
NAMES_SAID_BACK = False

# The posting, capped. Measured 2026-11-11 over the 27,275 described postings stored here: median 3,678
# characters, longest 13,985. The 6,000 the writer took before cut the end off 17.1% of them; this cuts none.
POSTING_MAX_CHARS = 15_000

SYSTEM = ("You write CVs and cover letters for people applying for jobs, using only what they have told "
          "you about themselves.")

# What the person gave us, by the kind it was uploaded as, under the name the prompt gives it.
OTHER_KINDS = {"linkedin": "LinkedIn profile", "reference": "Reference", "achievement": "Achievement",
               "diploma": "Diploma or certificate", "other": "Other document"}
# A prompt's places to fill: `{{job}}`.
_SLOT = re.compile(r"\{\{(\w+)\}\}")
# A part of a prompt for one case only, its markers on lines of their own: between `{{#case}}` and `{{/case}}`
# it is kept where the case holds, between `{{^case}}` and `{{/case}}` where it does not (`prepare`).
_ONLY = re.compile(r"\{\{([#^])(\w+)\}\}\n(.*?)\{\{/\2\}\}\n", re.S)


# What the writer is told of a company the platform knows no more about than its posting says.
NOTHING_MORE = "Nothing more is known about the company than the posting says."


class BuildFailed(RuntimeError):
    """The model did not return a usable document. Retryable; the worker decides."""


@dataclass(frozen=True)
class Request:
    """One document to write: the filled prompt, and what code puts around the answer."""

    kind: str
    prompt: str
    # Their name, and the header and title of the page, written by code.
    name: str
    header: str
    look: Template
    # Every text a number or a name in the document may come from: their documents and the posting.
    sources: str
    # Their documents alone: the language they are in.
    theirs: str = ""
    # The employer, which a letter's opening names, and the posting, whose own words a letter may quote.
    company: str = ""
    posting: str = ""
    # The prompt file it was filled from (`prompt_for`), whose version is kept with the document.
    wording: str = ""


# What a CV's prompt is told where the posting's language could not be read: the model reads it itself.
ITS_OWN = "the language the posting is written in"


def posting_language(job) -> str:
    """The language a CV for this posting is written in, as its prompt names it: the posting's own, whatever
    their documents are in (owner, 2026-12-03: "whatever language the job is in, can mainly tell from the job
    description ... that's the language the recruiters will read in"). Read off the description, as a written
    CV's is (`checks.language`); a posting too short to tell is as the corpus stored it."""
    return LANGUAGE_NAMES.get(_language(job) or "", (ITS_OWN,))[0]


def _language(job) -> str | None:
    return detect_language(job.description or "") or getattr(job, "language", None)


def another_language(job, theirs: str) -> bool:
    """Whether a CV for this posting is in another language than their documents, so that the prompt says
    how to translate them (its `{{#another_language}}` part). A posting in their own language gets the
    prompt without a word of it: the wording a blind reader ranked first for those (CHANGELOG 2026-12-03).
    A posting whose language could not be read counts as another: the model reads it and follows it."""
    return _language(job) != checks.language(theirs)


def prompt_for(kind: str, provider: str | None = None) -> str:
    """The file a document of `kind` is written with on an account of `provider` (`libs.settings`): the GPT
    models' own where they have one, else the one every other model is written with."""
    return GPT_PROMPTS.get(kind, PROMPTS[kind]) if provider in GPT else PROMPTS[kind]


def prepare(kind: str, *, user, job, documents: dict[str, list[str]], look: Template,
            languages: tuple[str, ...] = (), template: str | None = None,
            today: datetime | None = None, company: str = "", provider: str | None = None,
            photo: bool = False) -> Request:
    """The request for `kind` ("cv" or "cover"): `documents` are their switched-on texts by kind
    (`libs.suggestions.documents_of`), `languages` the job languages their search accepts, and `template`
    a prompt to try in place of the live one (the CV bench's variants). `company` is what the employer says
    of itself beyond this posting (`libs.corpus.companies.about`), for a letter's reason for wanting it,
    `provider` the kind of account that will write it, which decides the wording (`prompt_for`), and
    `photo` whether they put their photo on their CVs (`User.cv_photo`): a CV's header then has its box. A
    letter never has one."""
    facts = read(documents)
    name, header = _header(facts, {"full_name": user.full_name, "links": user.links or []},
                           photo=photo and kind == "cv")
    spoken = [f"From their CV: {', '.join(_names(facts.languages))}."] if facts.languages else []
    if languages:
        spoken.append(f"The jobs they are looking for are in: {', '.join(_names(languages))}.")
    values = {
        "job": _job(job),
        "company": company.strip() or NOTHING_MORE,
        "cvs": _each(texts(documents, "cv"), "CV"),
        "letters": _each(texts(documents, "cover_letter"), "Cover letter"),
        "about": "\n\n".join(texts(documents, "history")) or "(nothing)",
        "other": "\n\n".join(_each(texts(documents, kind_), label, alone=False)
                             for kind_, label in OTHER_KINDS.items() if documents.get(kind_)) or "(none)",
        "languages": " ".join(spoken) or "Not stated.",
        "posting_language": posting_language(job),
        "name": name or "(not given)",
        "today": (today or datetime.now(UTC)).strftime("%d %B %Y"),
        # What a page of the look they picked holds (`templates.PAGE_WORDS`).
        "page_words": str(look.page_words or ""),
    }
    wording = prompt_for(kind, provider)
    theirs = "\n".join(text_ for kind_ in documents for text_ in texts(documents, kind_))
    cases = {"another_language": another_language(job, theirs)}
    parts = _ONLY.sub(lambda part: part.group(3) if (part.group(1) == "#") == cases[part.group(2)] else "",
                      template or prompts.load(wording))
    text = _SLOT.sub(lambda slot: values[slot.group(1)], parts)
    company, place = unescape(job.company or "").strip(), unescape(job.location or "").strip()
    sources = "\n".join([theirs, job.title or "", company, place, job.description or ""])
    return Request(kind=kind, prompt=text, name=name, header=header, look=look, sources=sources,
                   theirs=theirs, company=company, posting=job.description or "", wording=wording)


_NOTE = re.compile(r'(?is)<company_note\s+source\s*=\s*"([^"]*)"\s*>(.*?)</company_note>')


def look_up(client, job, *, model: str) -> tuple[str, str]:
    """What the employer of `job` says of itself on its own website, read by the person's own model with the
    web searched by its provider (owner, 2026-11-28: "we fetch that companies context as well via from their
    own website ... where we can store it"), and the page it was read from: ("", "") where it found nothing
    or the reply has no `<company_note>`. Only a client that `searches` is asked. Whether it is kept is
    `libs.corpus.companies.learned`'s to decide."""
    if not getattr(client, "searches", False):
        return "", ""
    prompt = _SLOT.sub(lambda slot: {"job": _job(job)}.get(slot.group(1), slot.group(0)),
                       prompts.load(LOOK_UP))
    reply = client.complete_text(model=model, system=LOOK_UP_SYSTEM,
                                 messages=[{"role": "user", "content": prompt}], max_tokens=MAX_TOKENS,
                                 effort=LOOK_UP_EFFORT, lean=True, search=True)
    found = _NOTE.findall(str(reply or ""))
    return (found[-1][1].strip(), found[-1][0].strip()) if found else ("", "")


def draft(client, request: Request, *, model: str, effort: str,
          revision: tuple[str, str] | None = None) -> tuple[str, str]:
    """One call: the model's whole reply, and the document in it, cleaned. `revision` is the reply before and
    what was wrong with it: the second call is that conversation, continued. `effort` is how hard Claude
    thinks (`libs.settings.claude_effort`)."""
    messages = [{"role": "user", "content": request.prompt}]
    if revision is not None:
        messages += [{"role": "assistant", "content": revision[0]}, {"role": "user", "content": revision[1]}]
    # Told with the call and never set on the client, which other calls may be using at the same moment.
    lean = {"lean": True} if request.kind in LEAN and isinstance(client, cli.CliClient) else {}
    reply = client.complete_text(model=model, system=SYSTEM, messages=messages, max_tokens=MAX_TOKENS,
                                 effort=effort, **lean)
    body = answer(reply, request.kind)
    if body is None:
        # Never log the reply: it is the person's CV.
        tag, said = TAGS[request.kind], reply or ""
        opened, closed, whole = (("there" if part in said else "missing")
                                 for part in (f"<{tag}>", f"</{tag}>", WHOLE[request.kind]))
        logger.error("docgen: the %s call returned %d chars with no complete <%s> in it (<%s> %s, </%s> %s, "
                     "its body %s)", request.kind, len(said), tag, tag, opened, tag, closed, whole)
        raise BuildFailed(f"the model did not return a complete {'CV' if request.kind == 'cv' else 'letter'}")
    return reply, body


def answer(reply: str | None, kind: str) -> str | None:
    """The document out of the reply, cleaned to the markup: the last complete `<cv>…</cv>` that is a
    whole document (`WHOLE`). A model that thinks aloud may write the tag in its working first, or quote a
    line of its answer between the tags after it: one CV in 44 written for the panel came out as that one
    quoted sentence, and would have been somebody's PDF (2026-11-14)."""
    tag = TAGS[kind]
    found = [body for body in map(clean, re.findall(rf"(?is)<{tag}>(.*?)</{tag}>", reply or ""))
             if WHOLE[kind] in body]
    if not found and kind == "cover" and (bare := _BARE_LETTER.search(reply or "")):
        # A letter written whole and without its <letter> tags (three of some 280 calls over 2026-11-27 and
        # 28, both writers): it is the letter, and sending it back was a second call for nothing.
        found = [clean(bare.group(0))]
    if not found:
        return None
    body = found[-1]
    if kind == "cover":
        # A letter is its greeting to its signature and nothing above them: a subject line or an address a
        # model still writes from habit is left out here, whatever the prompt asked (CLAUDE.md §0).
        body = body[body.index(_LETTER_OPENS):] if _LETTER_OPENS in body else body
        body = _BOLD.sub(lambda title: f"<strong>{in_a_sentence(title.group(1))}</strong>", body)
        return _undated(checks.paragraphs_split(_colon_as_comma(_EMDASH.sub(", ", body))))
    return _years_in_form(_one_profile(strip_prose_emdashes(body)))


# A colon in a sentence of a letter, which `checks.letter` sends back, and what follows it when that is a
# sentence of its own ("…asks for that: you ship the first version"). Before a list or a phrase a comma says
# the same ("My aim is simple, turn up and do the job properly"): 34 of the 39 colons in 929 letters kept by
# the bench read right that way, and each was a second call on the person's plan (2026-11-28). The other
# five are left for the check, because a comma there joins two sentences.
_COLON = re.compile(r"(?<=[^\W\d_])\s*:\s+(?=\S)")
_CLAUSE = re.compile(r"(?i)(?:I|you|we|they|it|he|she|there|this|that|these|those)\b|"
                     r"(?:the|a|an|my|our|your|their)\s+\w+(?:\s+\w+)?\s+"
                     r"(?:is|are|was|were|will|would|can|could|has|have|had|owns?|needs?|does|do|must|should)\b")


def _colon_as_comma(body: str) -> str:
    return _COLON.sub(lambda colon: colon.group(0) if _CLAUSE.match(body, colon.end()) else ", ", body)


# What is written in one call and delivered as it comes (owner, 2026-12-01: "a one shot cover letter
# generation is enough"): a letter at high effort takes about two minutes, and a second call would double it.
# What the checks find in one is logged, never said back; 0 of 25 letters of the wording made live that day
# would have been.
ONE_CALL = frozenset({"cover"})

# A letter sets one thing in bold, the job's title (`write_cover.md`).
_BOLD = re.compile(r"(?s)<strong>(.*?)</strong>")
_BOARD_DASH = re.compile(r"\s+(?:[\u2013\u2014|]|-)\s+")
_BOARD_AND = re.compile(r"\s+(?:&amp;|&)\s+")


def in_a_sentence(title: str) -> str:
    """A job's title as it reads in a sentence (owner, 2026-11-27: "take the punctuation out of the title"): a
    board's dash or bar between its parts is a comma and its "&" an "and", so "Software Engineer – Python &
    Infrastructure Automation" is "Software Engineer, Python and Infrastructure Automation". A hyphen or an
    ampersand inside a word stays ("Part-time", "R&D")."""
    return _BOARD_AND.sub(" and ", _BOARD_DASH.sub(", ", title))


def assemble(request: Request, body: str) -> str:
    """The whole page: the look, the header, then what the model wrote."""
    title = f"{request.name}, {'CV' if request.kind == 'cv' else 'cover letter'}".strip(", ")
    return ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="UTF-8">\n'
            f"<title>{escape(title)}</title>\n{request.look.style}\n</head>\n<body>\n"
            f"{request.header}\n{body}\n</body>\n</html>\n")


# Everything between a page's <body> tags, as `assemble` lays it out.
_BODY = re.compile(r"(?s)(?<=<body>\n).*(?=\n</body>\n</html>\n\Z)")


def _body(page: str) -> re.Match:
    found = _BODY.search(page)
    if found is None:
        raise ValueError("this is not a page assemble() made: it has no body")
    return found


def body_of(page: str) -> str:
    """The body of a page `assemble` made: its header and what was written under it."""
    return _body(page).group()


def with_body(page: str, body: str) -> str:
    """A page `assemble` made with another body, and nothing else about it changed: its look, its title and
    the size it is drawn at stay as they were printed."""
    found = _body(page)
    return f"{page[:found.start()]}{body}{page[found.end():]}"


@dataclass(frozen=True)
class Check:
    """What is wrong with a document: its pages, the numbers and names found nowhere in their documents
    or the posting, and what a reviewer would send back."""

    pages_over: int
    invented: tuple[str, ...]
    faults: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.pages_over and not self.invented and not self.faults

    def worse_than(self, other: Check) -> bool:
        def weight(check: Check) -> tuple[int, int, int]:
            return check.pages_over, len(check.invented), len(check.faults)
        return weight(self) > weight(other)


def problems(request: Request, body: str, pages: int | None) -> Check:
    over = max(0, (pages or 0) - MAX_PAGES)
    written = text_of(body)
    # A CV is in its posting's language, whatever their documents are in (`posting_language`). In another
    # language than theirs a faithful translation is in neither their documents nor the posting: a name ("VAT"
    # for "áfa"), a length said in words ("nove anni" is "9 years", `checks.cv`), and so a small number,
    # which their own language may have written out (`_SPELLED` reads English alone).
    translated = request.kind == "cv" and checks.language(written) != checks.language(request.theirs)
    found = (checks.cv(body, request.sources, translated) if request.kind == "cv"
             else checks.letter(body, company=request.company, posting=request.posting))
    invented = numbers_not_in(written, request.sources)
    if translated:
        invented = tuple(each for each in invented if each not in _AS_WORDS)
    elif NAMES_SAID_BACK and request.kind == "cv":
        invented += names_not_in(written, request.sources)
    return Check(pages_over=over, invented=invented, faults=tuple(found))


def feedback(request: Request, check: Check, pages: int | None, spilled: bool = False) -> str:
    """What the second call is told: only what the checks found. `spilled`: only a few lines reach the last
    page and no smaller drawing of the look took them up (`pdf.PdfReport.spilled`), so a few lines are what
    it is asked to cut, and not a part."""
    noun = "CV" if request.kind == "cv" else "letter"
    found = []
    if check.pages_over == 1 and spilled:
        found.append(f"Only a few lines reach page {pages}. Cut the least relevant lines so it ends on page "
                     f"{pages - 1}.")
    elif check.pages_over:
        found.append(f"It came to {pages} pages of A4, and it must fit on {MAX_PAGES}. Cut the "
                     "least relevant parts. Do not shrink anything, and do not drop what matters most.")
    if check.invented:
        found.append(f"These are in neither their documents nor the posting: {', '.join(check.invented)}. "
                     "Take each one out, or use what their documents actually say.")
    found += check.faults
    tag = TAGS[request.kind]
    return (f"Your {noun} needs fixing before it can be used:\n" + "\n".join(f"- {each}" for each in found)
            + f"\n\nFix only that, keep everything else as it is, and answer with the whole {noun} again, "
              f"between <{tag}> and </{tag}>.")


# ── what the model is told ────────────────────────────────────────────────────────────────────

def _job(job) -> str:
    workplace = {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site", "on-site": "On-site"}.get(
        (getattr(job, "workplace", None) or "").lower(), "")
    place = ", ".join(each for each in (unescape(job.location or "").strip(), workplace) if each)
    language = getattr(job, "language", None)
    # As a person reads them: a board's "R&amp;D" is "R&D", in the prompt and so in the document.
    posting = unescape(job.description or "").strip() or "(no description was captured for this posting)"
    if len(posting) > POSTING_MAX_CHARS:
        posting = posting[:POSTING_MAX_CHARS] + f"\n[cut at {POSTING_MAX_CHARS} characters]"
    lines = [f"Job title: {unescape(job.title or '')}",
             f"Company: {unescape(job.company or '') or 'not given'}",
             f"Location: {place or 'not given'}"]
    if language:
        lines.append(f"The posting is written in: {LANGUAGE_NAMES.get(language, (language,))[0]}")
    return "\n".join([*lines, "", posting])


def _names(codes) -> list[str]:
    return [LANGUAGE_NAMES.get(code, (code,))[0] for code in codes]


def _each(found: list[str], label: str, *, alone: bool = True) -> str:
    """Each document under its own heading, numbered when there are several."""
    if not found:
        return "(none)"
    if len(found) == 1 and alone:
        return found[0].strip()
    return "\n\n".join(f"=== {label} {index} of {len(found)} ===\n{text.strip()}"
                       for index, text in enumerate(found, start=1))


def _header(facts, identity: dict, *, photo: bool = False) -> tuple[str, str]:
    """Their name and contact line: what they typed in "Your name and links", else what their CV says.
    With `photo`, beside them the box their photo goes in (`templates.PHOTO_BOX`), which only ever holds its
    stand-in here: the photo is put in on their device as the PDF downloads."""
    name = (identity.get("full_name") or facts.name or "").strip()
    links = [link.get("url") if isinstance(link, dict) else str(link)
             for link in identity.get("links") or []] or list(facts.links)
    # The phone and the email before the place: with the place first, Affinda's resume parser read no
    # phone number in 4 of 4 CVs ("Greater Manchester 07700 900236"), and all three with it last
    # (2026-11-14).
    contact = [escape(facts.phone)] if facts.phone else []
    if facts.email:
        contact.append(f'<a href="mailto:{escape(facts.email)}">{escape(facts.email)}</a>')
    if facts.location:
        contact.append(escape(facts.location))
    contact += [f'<a href="{escape(url if "://" in url else f"https://{url}")}">'
                f'{escape(re.sub(r"^(?:https?://)?(?:www[.])?|/$", "", url))}</a>' for url in links if url]
    spans = "".join(f"<span>{each}</span>" for each in contact)
    header = (f'<div class="cv-header">\n<div class="cv-name">{escape(name)}</div>\n'
              f'<div class="cv-contact">{spans}</div>\n</div>')
    if photo:
        header = f'<div class="cv-top">\n{header}\n<div class="cv-photo"></div>\n</div>'
    return name, f'{header}\n<hr class="header-rule">'


# ── what is kept of the answer ────────────────────────────────────────────────────────────────

# The markup every look lays out (libs/templates/README.md), and nothing else.
_TAGS = frozenset({"p", "div", "span", "ul", "li", "strong", "em", "b", "i", "a", "br"})
_CLASSES = frozenset({"profile", "section", "competencies", "section-title", "entry", "entry-head",
                      "entry-title", "entry-date", "entry-desc", "plain-list", "letter", "closing",
                      "signature"})
# What code writes above the model's part (`_header`): in a whole page's body, which a person edits and sends
# back (`clean(whole=True)`), and never in a model's answer.
_HEADER_TAGS = frozenset({"hr"})
# The photo's box (`_header`) is kept through a change made on the site, and is only a box: what fills it
# comes from the look's stylesheet, never from a page sent back, which can bring in no picture (`img` is not a
# tag of these).
_HEADER_CLASSES = frozenset({"cv-header", "cv-name", "cv-contact", "header-rule", "cv-top", "cv-photo"})
# Tags with nothing inside them and no end.
_VOID = frozenset({"br", "hr"})
_LETTER_OPENS = '<div class="letter">'
# A letter's body from its opening to the end of the block its signature is in: whole without the tags.
_BARE_LETTER = re.compile(rf'(?is){re.escape(_LETTER_OPENS)}.*class="signature".*?</div>')
# Gone with everything inside them.
_DROPPED = frozenset({"script", "style", "head", "title", "template", "noscript", "svg", "math", "iframe",
                      "object", "header", "footer", "nav"})
_ZERO_WIDTH = re.compile("[\u200b-\u200f\u2060-\u2064\ufeff\u202a-\u202e]")


class _Clean(HTMLParser):
    def __init__(self, whole: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skipping = 0
        self.tags = _TAGS | _HEADER_TAGS if whole else _TAGS
        self.classes = _CLASSES | _HEADER_CLASSES if whole else _CLASSES

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _DROPPED:
            self.skipping += 1
        if self.skipping or tag not in self.tags:
            return
        if tag == "br":
            self.out.append("<br>")
            return
        kept = ""
        values = dict(attrs)
        classes = [name for name in (values.get("class") or "").split() if name in self.classes]
        if classes:
            kept += f' class="{" ".join(classes)}"'
        href = (values.get("href") or "").strip()
        if tag == "a" and re.match(r"(?i)(?:https?://|mailto:)", href):
            kept += f' href="{escape(href)}"'
        self.out.append(f"<{tag}{kept}>")

    def handle_endtag(self, tag: str) -> None:
        if tag in _DROPPED:
            self.skipping = max(0, self.skipping - 1)
            return
        if not self.skipping and tag in self.tags and tag not in _VOID:
            self.out.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if not self.skipping:
            # One space wherever the model left white space: a line break in its markup is not one on the
            # page, and every look keeps the white space it is given (`templates.EVERY_LOOK`).
            # Decoded once more: a model that writes "&amp;amp;" means "&", and the page would show
            # "&amp;" (owner, 2026-11-15: that must not occur).
            self.out.append(escape(unescape(_SPACES.sub(" ", _ZERO_WIDTH.sub("", data))), quote=False))


_SPACES = re.compile(r"\s+")
# The white space the markup is laid out with, either side of a paragraph's, a box's or a list's tag: none
# of it is text.
_AROUND_A_BLOCK = re.compile(r" ?(</?(?:p|div|ul|li|br|hr)\b[^>]*>) ?")


def clean(fragment: str, whole: bool = False) -> str:
    """Only the markup's own tags and class names, links that are links, and the text, with one space
    between words: no style, script, comment or invisible character. Whatever hid text in a document
    cannot survive this. `whole`: all of a page's body, with the header code wrote above the model's part,
    as a person sends it back changed (`run.edit`): what a browser's editing left in it goes the same way."""
    parser = _Clean(whole)
    parser.feed(fragment)
    parser.close()
    return _AROUND_A_BLOCK.sub(r"\1", "".join(parser.out).strip())


def text_of(html: str) -> str:
    return checks.text(html)


def headings(body: str) -> tuple[str, ...]:
    """The CV's section titles, in order: what the ATS check looks for in its PDF."""
    return tuple(" ".join(text_of(each).split()) for each in re.findall(
        r'(?is)<div class="section-title">(.*?)</div>', body))


_PROFILE_P = re.compile(r'(?is)\s*<p class="profile">(.*?)</p>')


def _one_profile(body: str) -> str:
    """One profile paragraph, as every look lays it out: written as several, they are joined."""
    parts = _PROFILE_P.findall(body)
    if len(parts) < 2:
        return body
    first = _PROFILE_P.search(body)
    joined = " ".join(part.strip() for part in parts)
    return f'{body[:first.start()]}\n<p class="profile">{joined}</p>{_PROFILE_P.sub("", body[first.end():])}'


# A number as a person writes it: 40, 1,200, 3.5, 2021, 10k. Compared without its thousands commas, and a
# "10k" as the 10,000 it is: a letter wrote "10,000 records" for a CV's "10k+" and was sent back for it
# (2026-11-11).
_NUMBER = re.compile(r"(\d+(?:[.,]\d+)*)(?:\s?([kKmM])(?![a-zA-Z]))?")
# Thousands set apart by a space, as Polish, French or Hungarian write them: "1 100" is one number, the
# "1,100" an English letter makes of a Polish CV's "ok. 1 100 osób" (2026-11-19). Only from a group of one
# to three figures: "2019 120 clients" is a year and a count. And never from figures that end a word: "p95
# 240 ms" is a percentile and a time, read as 95,240 in a Polish CV and said back (2026-12-03).
_SPACED = re.compile(r"(?<!\w)(\d{1,3})((?:[ \u00a0\u202f]\d{3})+)(?!\d)")


_SPELLED = re.compile(rf"(?i)\b({'|'.join(checks.NUMBER_WORDS)})\b(\s+and\s+a\s+half\b)?")
# The figures a person may have written as a word in any language: the ones `_SPELLED` reads in English.
_AS_WORDS = frozenset(str(figure) for figure in range(1, len(checks.NUMBER_WORDS) + 1))


def numbers_not_in(text: str, sources: str) -> tuple[str, ...]:
    """The numbers in `text` that appear nowhere in `sources`, each once: the fabrication a reader cannot
    see and an interviewer will ask about. A number is theirs however its language writes it: "1 100",
    "1.100" and "1,100" are one number, and so are "3,5" and "3.5"."""
    def forms(digits: str, scale: str) -> set[str]:
        plain = digits.replace(",", "")
        found = {plain}
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", digits):
            found.add(digits.replace(".", ""))
        if re.fullmatch(r"\d+,\d{1,2}", digits):
            found.add(digits.replace(",", "."))
        if not scale:
            return found
        try:
            value = float(plain) * (1_000 if scale in "kK" else 1_000_000)
        except ValueError:
            return found
        return found | {str(int(value)) if value.is_integer() else str(value)}

    def joined(part: str) -> str:
        return _SPACED.sub(lambda found: found.group(1) + re.sub(r"\D", "", found.group(2)), part)

    written = _NUMBER.findall(sources) + _NUMBER.findall(joined(sources))
    known = set().union(*(forms(*each) for each in written))
    # A date written with dots is read as one number ("07.02.2029", "2028.05.16.", and a job's "05.2019",
    # which a CV in English writes "May 2019"): its year is theirs too.
    known |= {part for digits, _ in _NUMBER.findall(sources) if "." in digits
              for part in digits.split(".") if len(part) == 4}
    # A number they wrote as a word is theirs as a figure too: "two days a week" is "2 days", and "four and a
    # half years" is "4.5", which a Polish CV writes "4,5" and was said back for (2026-12-02). English words,
    # one to twelve: a title line is written in figures, and each of these was a second call for nothing.
    for word, half in _SPELLED.findall(sources):
        figure = checks.NUMBER_WORDS.index(word.lower()) + 1
        known |= {str(figure)} | ({f"{figure}.5"} if half else set())
    return tuple(dict.fromkeys(match.group(0) for match in _NUMBER.finditer(joined(text))
                               if not forms(match.group(1), match.group(2) or "") & known))


# A name as a tool, a method or a qualification is written: three characters or more, with a capital
# after its first letter or a figure after it ("DevOps", "QuickBooks", "GA4"). A word that only starts
# with a capital is any word at the start of a line, and in German any noun. Capitals alone, or with a
# plural's "s", are an abbreviation, and abbreviations are allowed (owner, 2026-11-15).
_NAME_PARTS = re.compile(r"[\s,;:()\[\]/&·\u2013\u2014-]+")


def names_not_in(text: str, sources: str) -> tuple[str, ...]:
    """The names in `text` that appear nowhere in `sources`, each once: a tool or a method the model
    brought in itself, as it can a number.

    An abbreviation is not one of them (owner, 2026-11-15: "abbreviations are allowed"). Every name this
    found in 208 written CVs was one: "AGM" for their "annual general meeting", "KPIs", "CRM" over
    HubSpot, and once "ROAS" in "ROAS bidding", which that marketer had never done but whose letter does
    say "return on ad spend". Each cost a second call, 12 of 108 panel CVs, and no reviewer counted one
    untrue. What is left is a name with a small letter or a figure in it, which nothing has yet been
    caught by."""
    # As they wrote it, and without its full stops: a "B.Sc." is a "BSc".
    known = sources.casefold()
    known = f"{known}\n{known.replace('.', '')}"

    def said(name: str) -> bool:
        forms = {name, name[:-1]} if name.endswith("s") and len(name) > 3 else {name}
        return any(re.search(rf"(?<![^\W_]){re.escape(form.casefold())}s?(?![^\W_])", known)
                   for form in forms)

    names = (part.strip(".'\"\u201c\u201d\u2018\u2019!?") for part in _NAME_PARTS.split(text))
    return tuple(dict.fromkeys(
        name for name in names
        if len(name) >= 3 and name[0].isalpha() and name.isalnum()
        and any(ch.isupper() or ch.isdigit() for ch in name[1:])
        and not _abbreviation(name) and not said(name)))


def _abbreviation(name: str) -> bool:
    letters = name[:-1] if name.endswith("s") else name
    return letters.isalpha() and letters.isupper()


_EMDASH = re.compile(r"\s*(?:—|&mdash;|&#8212;)\s*")

# A range of years as people write it in a job's or a course's dates: "2023–24", "2019-2021", "2022 to
# 2023". A parser takes "2023 – 2024" (`write_cv.md`; the bench's ATS check): of the 2,493 dates in the CVs
# the bench had kept on 2026-12-02, 182 were in no such form, the commonest of them these, copied from the
# person's own CV by every writer now and then.
_YEAR_RANGE = re.compile(r'(?i)(<span class="entry-date">)\s*(\d{4})\s*(?:[-\u2013\u2014]|to)\s*'
                         r'(\d{4}|\d{2})\s*(</span>)')


def _years_in_form(body: str) -> str:
    """A CV's dates that are a range of years, in the one form: "2023 – 2024". The years stay theirs: a
    short end takes its century from the start, and the next one where it would run backwards ("1999–00").
    Any other date is left as written."""
    def form(found: re.Match[str]) -> str:
        start, end = found.group(2), found.group(3)
        if len(end) == 2:
            full = int(start[:2] + end)
            end = str(full if full >= int(start) else full + 100)
        return f"{found.group(1)}{start} \u2013 {end}{found.group(4)}"

    return _YEAR_RANGE.sub(form, body)


def strip_prose_emdashes(html: str) -> str:
    """Em-dashes out of bullets and the profile paragraph, left alone in entry titles."""
    def fix(match: re.Match[str]) -> str:
        return _EMDASH.sub(", ", match.group(0))

    html = re.sub(r"(?is)<li\b[^>]*>.*?</li>", fix, html)
    return re.sub(r'(?is)<p\b[^>]*class="[^"]*profile[^"]*"[^>]*>.*?</p>', fix, html)


# A line that is a date and nothing else, the way a letter is dated: "8 November 2026", "November 8,
# 2026", "8. November 2026", "8 de novembro de 2026", "08/11/2026", "2026-11-08", after a place or a
# weekday ("Lisbon, 8 November 2026"). A date inside a sentence is never a line of its own.
_MONTH = r"[^\W\d_]{3,12}\.?"
_DATE_LINE = re.compile(
    r"(?:[^\W\d_]+(?:[ '-][^\W\d_]+)*,\s*|[^\W\d_]{3,12}\s+)?"
    rf"(?:\d{{1,2}}(?:st|nd|rd|th|\.)?\s+(?:de\s+)?{_MONTH}\s+(?:de\s+)?\d{{4}}"
    rf"|{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}"
    r"|\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{4}-\d{2}-\d{2})")
# A paragraph or a box with no other paragraph or box inside it.
_INNERMOST = re.compile(r"(?is)<(p|div)\b[^>]*>((?:(?!<(?:p|div)\b).)*?)</\1>")
_BR_TAG = re.compile(r"(?i)<br\s*/?>")


def _undated(letter: str) -> str:
    """The letter without the day it was made (owner, 2026-11-08): each line that is only a date goes, and
    a paragraph left with nothing in it goes with it. The rest of a paragraph stays."""
    def line_text(part: str) -> str:
        return " ".join(unescape(re.sub(r"<[^>]+>", " ", part)).split())

    def without(match: re.Match) -> str:
        lines = _BR_TAG.split(match.group(2))
        kept = [part for part in lines if not _DATE_LINE.fullmatch(line_text(part))]
        if len(kept) == len(lines):
            return match.group(0)
        if not any(line_text(part) for part in kept):
            return ""
        opening = match.group(0)[:match.start(2) - match.start(0)]
        return f"{opening}{'<br>'.join(kept)}</{match.group(1)}>"

    return _INNERMOST.sub(without, letter)
