"""What a job posting's own page says, past what the source's listing API told us."""
from __future__ import annotations

import contextlib
import datetime as dt
import html
import json
import logging
import re
import time
from typing import Any
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import httpx

from libs.corpus.geo import read_country
from libs.corpus.repository import MIN_DESCRIPTION
from libs.corpus.site_limits import LINKEDIN_BACKOFF, LINKEDIN_LINK_TRIES, LINKEDIN_RETRIES

logger = logging.getLogger(__name__)


class ProxyUnusable(RuntimeError):
    """The proxy itself refused, so no retry and no other job will fare any better."""


def _proxy_refused(exc: Exception, refused: int) -> None:
    """A connection the site proxy would not open, the `refused`th try in a row for this page. A 407 is the
    proxy refusing us at every address alike, its password or its traffic: no try will fare better.
    Anything else is the one address this connection left from (2026-11-05: two of six answered 503 to
    every connection while four worked, and stopping at the first stopped every text for the run), and
    the next try leaves from another. Every try refused is the proxy itself."""
    if str(exc).startswith("407") or refused >= LINKEDIN_RETRIES:
        raise ProxyUnusable(str(exc)) from exc

try:
    from lxml import etree
except ImportError:  # pragma: no cover - the harvester's and the API's images install it, docgen's not
    etree = None  # type: ignore[assignment]

# What a page read sends: the harvest's and a pasted link's, one definition for both services.
PAGE_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


# Answers a fresh IP cannot change.
TERMINAL_STATUSES = frozenset({400, 404, 410})

# Trust a source's own snippet at this length rather than spending a fetch.
MIN_SNIPPET = 200

# On LinkedIn's own site, and No Fluff Jobs' on its. Looked for anywhere in an address, a page on any site
# with `/jobs/view/<number>` in its path was read from LinkedIn and kept as LinkedIn's with that site's
# address, so a card said "Apply on LinkedIn" and led elsewhere (2026-11-20).
_LINKEDIN_ID = re.compile(r"^https?://(?:[\w-]+\.)*linkedin\.com/jobs/view/(\d+)")
# A No Fluff Jobs posting's slug, which its API answers for.
_NOFLUFF_SLUG = re.compile(r"^https?://(?:www\.)?nofluffjobs\.com/(?:[a-z]{2}/)?job/([^/?#]+)")
# A Platsbanken ad's number, which JobTech's API answers for (`services.harvester.sources.http_apis`), and a
# Reed job's, which Reed's does.
_PLATSBANKEN_ID = re.compile(r"^https?://(?:www\.)?arbetsformedlingen\.se/platsbanken/annonser/(\d+)")
_REED_ID = re.compile(r"^https?://(?:www\.)?reed\.co\.uk/jobs/[^/?#]+/(\d+)")
# A Workday job: its company, its server, its site and its path, as its own job-board API names them.
_WORKDAY_JOB = re.compile(
    r"^https://([^./]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/?#]+)(/job/[^?#]+)")
# A NAV ad's id, which its feed's entry answers for.
_NAV_ID = re.compile(r"^https?://arbeidsplassen\.nav\.no/stillinger/stilling/([0-9a-f-]{36})")
_LINKEDIN_HOSTS = {"linkedin.com", "www.linkedin.com"}

_APPLICANTS = re.compile(r"num-applicants__caption[^>]*>\s*([^<]+)<")
_POSTED = re.compile(r"posted-time-ago__text[^>]*>\s*([^<]+)<")
# LinkedIn's own word for a job's hours and term, under its text: "Full-time", "Part-time", "Contract",
# "Temporary".
_EMPLOYMENT = re.compile(r"Employment type\s*</h3>\s*<span[^>]*>\s*([^<]+?)\s*<")
_CLOSED = re.compile(r"no longer accepting applications", re.I)

_JLT_RE = re.compile(r'"jobLocationType"\s*:\s*"([^"]+)"', re.I)
# The workplace pill as LinkedIn renders it: bracketed in the title, or middot-separated below it.
_WP_REMOTE_RE = re.compile(r"\((?:fully\s+)?remote\)|[·|•]\s*remote\b|\bfully\s+remote\b", re.I)
_WP_HYBRID_RE = re.compile(r"\(hybrid\)|[·|•]\s*hybrid\b", re.I)
_WP_ONSITE_RE = re.compile(r"\(on-?site\)|[·|•]\s*on-?site\b", re.I)

# Known ATS job-page shapes.
_ATS_APPLY_RE = re.compile(
    r"https?://(?:job-boards|boards)\.greenhouse\.io/[A-Za-z0-9_-]+/jobs/\d+"
    r"|https?://jobs\.(?:eu\.)?lever\.co/[A-Za-z0-9_-]+/[A-Fa-f0-9-]{16,}"
    r"|https?://jobs\.ashbyhq\.com/[A-Za-z0-9_.-]+/[A-Fa-f0-9-]{16,}"
    r"|https?://[A-Za-z0-9_-]+\.wd\d+\.myworkdayjobs\.com/[^\s\"'<>]*?/job/[^\s\"'<>]+"
    r"|https?://jobs\.smartrecruiters\.com/[A-Za-z0-9_-]+/\d{9,}"
    r"|https?://[A-Za-z0-9-]+\.recruitee\.com/o/[A-Za-z0-9-]+"
    r"|https?://[A-Za-z0-9-]+\.breezy\.hr/p/[A-Za-z0-9-]+"
    r"|https?://[A-Za-z0-9-]+\.jobs\.personio\.(?:de|com)/job/\d+"
    r"|https?://apply\.workable\.com/[A-Za-z0-9-]+/j/[A-Za-z0-9]+")



# ── page → text ───────────────────────────────────────────────────────────────────────────────

# Where the page breaks a line. Not whitespace, so folding the page's own spaces keeps it; a character of
# Unicode's private use, as a tree's text takes no "\0".
_BREAK = "\ue000"
# Elements set apart from what surrounds them. A list item is a line of its own, marked "•".
_BLOCKS = ("p", "div", "section", "article", "header", "footer", "ul", "ol", "table", "tr",
           "blockquote", "pre", "h1", "h2", "h3", "h4", "h5", "h6")
# A page read as the text it was decoded to, whatever its own `<meta charset>` says; nothing fetched.
_PARSER = etree.HTMLParser(encoding="utf-8", no_network=True) if etree else None
# Where lxml stops reading a page, and a browser does not: what follows is still shown.
_PAGE_END = re.compile(r"</(?:body|html)\s*>", re.IGNORECASE)


def page_tree(page: str):
    """A page as lxml's tree: `None` for one with nothing in it, or that it cannot read (logged). Read past
    its `</html>`, as a browser reads it: lxml leaves out all that follows (five pages of 411, 2026-12-13)."""
    try:
        return etree.fromstring(_PAGE_END.sub("", page).encode("utf-8", "replace"), _PARSER)
    except (etree.LxmlError, ValueError) as exc:
        logger.warning("a page of %d characters did not parse (%s): read without its markup", len(page), exc)
        return None


def words(node, between: str = "") -> str:
    """What an element says, each of its parts' spaces trimmed, joined by `between`."""
    return between.join(part.strip() for part in node.itertext() if part.strip())


def strip_html(text: str, selector_class: str | None = None) -> str:
    """Visible text, optionally from one element, laid out as the page shows it: paragraphs apart,
    each list item a "•" line. It used to be one run-on line, which is how every card read
    (owner, 2026-11-02). Falls back to a tag strip without lxml (docgen)."""
    if "<" not in text and "&lt;" in text:
        # Escaped markup, as some boards put it in their JSON-LD.
        text = html.unescape(text)
    if "<" not in text:
        # Plain text already, whose line breaks are its layout.
        return _layout(text.split("\n"))
    root = page_tree(text) if etree else None
    if root is None:
        return _layout([re.sub(r"<[^>]+>", " ", text)])
    picked = next((each for each in root.iter() if re.search(selector_class, each.get("class") or "")),
                  None) if selector_class else None
    return _laid_out(root if picked is None else picked)


def _laid_out(node) -> str:
    """`node`'s text as `strip_html` lays it out: its scripts and styles left out, as a browser shows none.
    Each break goes in as an element of its own, so the page's own text is never written back: a tree takes
    no control character, and a page's text may hold one (netempregos' list, every run, 2026-12-14)."""
    etree.strip_elements(node, "script", "style", "template", with_tail=False)
    for each in list(node.iterdescendants("br", "li", *_BLOCKS)):
        if each.tag == "br":
            _mark(each, _BREAK)
        elif each.tag == "li":
            _mark(each, _BREAK + "• ", before=True)
        elif next(each.iterancestors("li"), None) is None:    # inside a list item, part of its line
            _mark(each, _BREAK * 2, before=True)
            _mark(each, _BREAK * 2)
    return _layout("".join(node.itertext()).split(_BREAK))


def _mark(element, text: str, *, before: bool = False) -> None:
    """`text` put just before `element`, or at the end of what it says, as an element of its own."""
    mark = element.makeelement("mark")
    mark.text = text
    if before:
        element.addprevious(mark)
    else:
        element.append(mark)


def _layout(lines: list[str]) -> str:
    """Each line's spaces folded, a bullet with nothing after it dropped, one blank line at most."""
    folded = (" ".join(line.split()) for line in lines)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line for line in folded if line != "•")).strip()


# A page's JSON-LD blocks, found without making the page into a tree: a script's text is read as it stands, to
# the first `</script`, as a browser reads it. Its type's "+" written as a character reference too
# ("ld&#x2B;json"), as some boards' pages write it.
_JSONLD = re.compile(r"""<script\b[^>]*?\btype\s*=\s*["']?application/ld(?:\+|&#x0*2b;|&#0*43;)json"""
                     r"""["']?[^>]*>(.*?)</script""", re.IGNORECASE | re.DOTALL)


def _jsonld_objects(html_text: str) -> list[dict]:
    """Every schema.org JobPosting object embedded in a page, one inside a `@graph` too: Profession.hu's are,
    and none of its pages' texts was read from it until 2026-12-01. Found by `_JSONLD`: made into a tree
    first, twice a page, the page was most of what reading a job's text cost, 36 of its 60 ms (2026-12-13)."""
    found = []
    for block in _JSONLD.findall(html_text or ""):
        try:
            data = json.loads(block)
        except Exception:
            continue
        for obj in (data if isinstance(data, list) else [data]):
            for each in (obj.get("@graph") or [obj]) if isinstance(obj, dict) else []:
                if isinstance(each, dict) and "JobPosting" in str(each.get("@type", "")):
                    found.append(each)
    return found


def jsonld_description(html_text: str) -> str | None:
    """The JD out of the page's JSON-LD, which most ATS and boards embed."""
    for obj in _jsonld_objects(html_text):
        clean = strip_html(obj.get("description") or "")
        if len(clean) >= 100:
            return clean
    return None


# A town in a page's schema.org microdata, beside its JSON-LD.
_LOCALITY = re.compile(r'itemprop="addressLocality"[^>]*>\s*([^<]+?)\s*<')


def jsonld_employment(html_text: str) -> str | None:
    """What a page's JSON-LD says of the job's hours and term (`employmentType`), a word or several:
    "FULL_TIME", "PART_TIME, TEMPORARY", "Alkalmazotti jogviszony"."""
    for obj in _jsonld_objects(html_text):
        kinds = obj.get("employmentType")
        kinds = kinds if isinstance(kinds, list) else [kinds]
        return ", ".join(str(each) for each in kinds if each) or None
    return None


def jsonld_posting(html_text: str) -> dict | None:
    """Title, company, location, description and when it went up from a page's JSON-LD, or None if absent. Its
    town from the page's microdata where the JSON-LD names none: Profession.hu's hybrid and remote ads give it
    only their country, and "Hibrid • Budapest" on the page, in microdata; 1,187 of the dev copy's 4,415 open
    jobs in Hungary were in no town (2026-12-05). Its country as the page names it, mostly a code ("AT",
    "it"): a board's town alone is no country ("UTRECHT" on Jobbird)."""
    for obj in _jsonld_objects(html_text):
        org = obj.get("hiringOrganization") or {}
        company = org.get("name") if isinstance(org, dict) else (org if isinstance(org, str) else "")
        location = obj.get("jobLocation")
        if isinstance(location, list):
            location = location[0] if location else {}
        address = location.get("address") if isinstance(location, dict) else None
        address = address if isinstance(address, dict) else {}
        town = _LOCALITY.search(html_text)
        place = (address.get("addressLocality") or (town and html.unescape(town.group(1)))
                 or address.get("addressRegion") or address.get("addressCountry") or "")
        if isinstance(place, list):     # Djinni's: each town the job may be done in
            place = place[0]
        if isinstance(place, dict):
            place = place.get("name", "")
        country = address.get("addressCountry") or ""
        return {"title": (obj.get("title") or "").strip(),
                "company": (company or "").strip(),
                "location": (place or "").strip(),
                "country": str(country.get("name", "") if isinstance(country, dict) else country).strip(),
                "description": strip_html(obj.get("description") or ""),
                "posted": str(obj.get("datePosted") or "") or None,
                "employment": jsonld_employment(html_text)}
    return None


# ── the LinkedIn signals ──────────────────────────────────────────────────────────────────────

def parse_applicants(html_text: str) -> int | None:
    """The number out of LinkedIn's caption: "68 applicants", "Over 200 applicants"."""
    caption = _APPLICANTS.search(html_text)
    if not caption:
        return None
    number = re.search(r"(\d+)", caption.group(1))
    return int(number.group(1)) if number else None


def applicants_caption(html_text: str) -> str | None:
    """The caption verbatim, for a card that would rather say "Over 200" than "200"."""
    caption = _APPLICANTS.search(html_text)
    return caption.group(1).strip() if caption else None


_UNIT_DELTA = {"minute": "minutes", "hour": "hours", "day": "days", "week": "weeks",
               "month": "days"}


def posted_from(caption: str, *, now: dt.datetime | None = None) -> dt.datetime | None:
    """LinkedIn's "39 minutes ago" as a time, `now` being when it was read. LinkedIn gives no posting time
    anywhere else: its list dates a job with no time, and neither of a job's pages has one (seen
    2026-11-06). It rounds the age down, in minutes under an hour, hours under a day, then days, so this is
    never earlier than the job went up, and the earliest reading of a job is the nearest."""
    match = re.search(r"(\d+)\s*(minute|hour|day|week|month)", caption.strip().lower())
    if not match:
        return None
    count, unit = int(match.group(1)), match.group(2)
    delta = {_UNIT_DELTA[unit]: count * 30 if unit == "month" else count}
    return (now or dt.datetime.now(dt.UTC)) - dt.timedelta(**delta)


def parse_posted_at(html_text: str, *, now: dt.datetime | None = None) -> dt.datetime | None:
    """A job page's "Posted 2 days ago" as a time (`posted_from`)."""
    caption = _POSTED.search(html_text)
    return posted_from(caption.group(1), now=now) if caption else None


def parse_reposted(html_text: str) -> bool | None:
    """Whether LinkedIn is showing "Reposted" rather than "Posted"."""
    caption = _POSTED.search(html_text)
    if not caption or "repost" not in caption.group(1).lower():
        return None
    return True


def parse_workplace(html_text: str) -> str | None:
    """`remote` | `hybrid` | `onsite` | None, in that order of evidence."""
    if not html_text:
        return None
    kind = _JLT_RE.search(html_text)
    if kind and "telecommute" in kind.group(1).lower():
        return "remote"
    head = html_text[:6000]
    if _WP_ONSITE_RE.search(head):
        return "onsite"
    if _WP_HYBRID_RE.search(head):
        return "hybrid"
    if _WP_REMOTE_RE.search(head):
        return "remote"
    return None


def parse_accepting(html_text: str) -> bool:
    """False once the posting says "No longer accepting applications"."""
    return not bool(_CLOSED.search(html_text))


# ── the apply target ──────────────────────────────────────────────────────────────────────────

def extract_ats_url(html_text: str) -> str | None:
    """The first known-ATS job URL in a page. Hrefs are HTML-escaped, hence the unescape."""
    match = _ATS_APPLY_RE.search(html_text or "")
    return match.group(0).replace("&amp;", "&") if match else None


def normalise_apply_url(href: str) -> str | None:
    """A LinkedIn apply redirect resolved to the external URL behind it, or None."""
    href = (href or "").strip()
    if not href:
        return None
    full = urljoin("https://www.linkedin.com", href)
    parsed = urlparse(full)
    if parsed.scheme not in ("http", "https"):
        return None
    if parsed.netloc.lower() not in _LINKEDIN_HOSTS:
        return full
    query = parse_qs(parsed.query)
    for key in ("url", "redirectUrl", "redirect_url"):
        values = query.get(key)
        if not values:
            continue
        target = unquote(values[0]).strip()
        parsed_target = urlparse(target)
        if (parsed_target.scheme in ("http", "https")
                and parsed_target.netloc.lower() not in _LINKEDIN_HOSTS):
            return target
    return None


def parse_apply_signal(html_text: str) -> tuple[bool | None, str | None]:
    """LinkedIn's main apply control as `(is_easy_apply, candidate_url)`."""
    if (root := page_tree(html_text) if etree else None) is not None:
        candidates: list[tuple[int, str, str]] = []
        for anchor in root.iter("a"):
            if anchor.get("href") is None:
                continue
            href = anchor.get("href").strip()
            classes = " ".join((anchor.get("class") or "").split())
            combined = " ".join(
                (words(anchor, " "), anchor.get("aria-label") or "", classes)
            ).strip().lower()
            if not combined and "jobs-apply" not in href:
                continue
            if "easy apply" in combined or "easyapply" in combined:
                candidates.append((3, combined, href))
            elif ("apply on company website" in combined or "company website" in combined
                  or "jobs-apply" in href or "topcard__button" in classes.lower()):
                candidates.append((2, combined, href))
            elif re.search(r"\bapply\b", combined):
                candidates.append((1, combined, href))
        if candidates:
            candidates.sort(key=lambda item: item[0], reverse=True)
            _, combined, href = candidates[0]
            if "easy apply" in combined or "easyapply" in combined:
                return True, None
            return False, normalise_apply_url(href)

    low = html_text.lower()
    if "apply on company website" in low or "apply-link-offsite" in low:
        return False, None
    if "easy apply" in low or "easyapply" in low:
        return True, None
    return None, None


def resolve_apply_url(url: str, client: httpx.Client) -> str | None:
    """Follow an apply link and keep it only if it lands somewhere external and alive."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    if parsed.netloc.lower() in _LINKEDIN_HOSTS:
        return None
    try:
        response = client.get(url)
    except Exception:
        return None
    if response.status_code >= 400:
        return None
    final = str(response.url)
    if (urlparse(final).netloc or "").lower() in _LINKEDIN_HOSTS:
        return None
    return final


def parse_application_url(html_text: str, client: httpx.Client) -> str | None:
    """The external apply URL, when the posting has one and it resolves."""
    easy_apply, candidate = parse_apply_signal(html_text)
    if easy_apply is not False or not candidate:
        return None
    return resolve_apply_url(candidate, client)


# ── the fetches ───────────────────────────────────────────────────────────────────────────────

def linkedin_id(url: str) -> str | None:
    """The numeric job id in a LinkedIn URL, or None for anything else."""
    match = _LINKEDIN_ID.match((url or "").strip())
    return match.group(1) if match else None


def _guest_url(job_id: str) -> str:
    return f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"


class Posting(dict):
    """What came off the page. A dict so a caller can pass it straight into the repository."""

    @property
    def description(self) -> str:
        return self.get("description") or ""


# ── a link somebody pasted ────────────────────────────────────────────────────────────────────

# Wherever LinkedIn puts a job's number in an address a person copies: `/jobs/view/<number>`,
# `/jobs/view/<title>-at-<company>-<number>`, or `?currentJobId=<number>` from a search or the feed.
_LINKEDIN_PASTED = re.compile(r"/jobs/view/(?:[^/?#]*-)?(\d+)|[?&]currentJobId=(\d+)")



def job_link(url: str) -> str | None:
    """A pasted address the way the corpus keeps it, or None if it is not a web address. A LinkedIn job
    is kept as `/jobs/view/<number>`, as the harvest stores it, however it was copied."""
    url = (url or "").strip()
    if url and "://" not in url:
        url = f"https://{url}"
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or "." not in host:
        return None
    pasted = _LINKEDIN_PASTED.search(url)
    if pasted and (host == "linkedin.com" or host.endswith(".linkedin.com")):
        return f"https://www.linkedin.com/jobs/view/{pasted.group(1) or pasted.group(2)}"
    return url


def read_link(url: str, client: httpx.Client) -> dict[str, Any]:
    """What a job's own page says, for somebody who pasted its link (`job_link`): its title, company,
    place and text, whether it has closed, and whether the page said all of that in a form code can
    rely on (`complete`): JSON-LD, LinkedIn's job card, or No Fluff Jobs' API. Anything else is a
    guess from the page's title and main text, for the person to look over before it is kept."""
    found: dict[str, Any] = {"title": "", "company": "", "location": "", "description": "",
                             "workplace": None, "posted_at": None, "closed": False, "complete": False}
    job_id = linkedin_id(url)
    nofluff = _NOFLUFF_SLUG.search(url)
    host = urlparse(url).hostname
    response = None
    for _ in range(LINKEDIN_LINK_TRIES if job_id else 1):
        try:
            response = client.get(_guest_url(job_id) if job_id
                                  else f"https://nofluffjobs.com/api/posting/{nofluff.group(1)}" if nofluff
                                  else url)
        except httpx.HTTPError as exc:
            logger.warning("link: %s could not be read, the person fills it in: %s", host, exc)
            return found
        if response.status_code != 429:
            break
    if response.status_code in (404, 410):
        found["closed"] = True
        return found
    if response.status_code != 200:
        logger.warning("link: %s answered %d, the person fills it in", host, response.status_code)
        return found

    structured = True
    if nofluff:
        found.update(_nofluff_card(response.json()))
    elif job_id:
        found.update(_linkedin_card(response.text), posted_at=parse_posted_at(response.text),
                     description=strip_html(response.text, "show-more-less-html__markup"))
    else:
        posting = jsonld_posting(response.text)
        structured = posting is not None
        found.update(posting or _page_guess(response.text))
    if not nofluff:
        found.update(closed=not parse_accepting(response.text), workplace=parse_workplace(response.text))
    found["complete"] = bool(structured and found["title"] and found["company"]
                             and len(found["description"]) >= MIN_DESCRIPTION)
    return found


def _linkedin_card(page: str) -> dict[str, str]:
    """The title, company and place off LinkedIn's guest job page, which carries no JSON-LD."""
    if (root := page_tree(page) if etree else None) is None:
        return {}

    def text(name: str) -> str:
        return next((words(each, " ") for each in with_class(root, name)), "")

    return {"title": text("topcard__title"), "company": text("topcard__org-name-link"),
            "location": text("topcard__flavor--bullet")}


def _nofluff_card(posting: dict) -> dict[str, Any]:
    """A No Fluff Jobs posting from its API: its page is script and menus (`_fetch_nofluff`)."""
    places = (posting.get("location") or {}).get("places") or []
    place = next((each for each in places if each.get("city")), {})
    country = place.get("country")
    return {"title": posting.get("title") or "", "company": (posting.get("company") or {}).get("name") or "",
            "location": ", ".join(part for part in (
                place.get("city"), country.get("name") if isinstance(country, dict) else country) if part),
            "description": _nofluff_text(posting), "closed": posting.get("status") not in (None, "PUBLISHED")}


def _page_guess(page: str) -> dict[str, str]:
    """A page with no JobPosting in it: its title less the site's name after a "|", the site's own name
    for the company, and the text of its main part rather than its menus."""
    if (root := page_tree(page) if etree else None) is None:
        return {"description": strip_html(page)}

    def meta(name: str) -> str:
        tag = root.find(f".//meta[@property='{name}']")
        return (tag.get("content") or "").strip() if tag is not None else ""

    heading = next(root.iter("title"), None)
    title = meta("og:title") or ("".join(heading.itertext()) if heading is not None else "")
    main = next(root.iter("main"), next(root.iter("article"), None))
    return {"title": title.split(" | ")[0].strip(), "company": meta("og:site_name"),
            "description": _laid_out(root if main is None else main)}


def with_class(root, name: str, tag: str = "*") -> list:
    """The `tag` elements under `root` with `name` among their classes, in the page's order."""
    return root.xpath(f".//{tag}[contains(concat(' ', normalize-space(@class), ' '), ' {name} ')]")


# A sentence's end, then the next one's start.
_SENTENCE_END = re.compile(r"(?<=[a-z0-9)][.!?])\s+(?=[A-Z\"“(•])")
# A paragraph ends with the sentence that takes it past this: two or three sentences of a job's
# prose, and a long heading run into its first sentence on its own.
PARAGRAPH_CHARS = 300


def paragraphs(text: str) -> str:
    """A description that is one line, in paragraphs. Every one stored before 2026-11-02 was read that
    way (The Muse's among them), and so is the odd page whose JSON-LD has no markup. A text with any
    line break in it is laid out already, and comes back as it is."""
    if "\n" in text:
        return text
    laid_out = [""]
    for sentence in _SENTENCE_END.split(text.strip()):
        laid_out[-1] = f"{laid_out[-1]} {sentence}".strip()
        if len(laid_out[-1]) >= PARAGRAPH_CHARS:
            laid_out.append("")
    return "\n\n".join(part for part in laid_out if part)


def fetch_job(url: str, *, client: httpx.Client, snippet: str = "", title: str = "",
              stats: dict | None = None) -> Posting:
    """The description and every posting signal the page will give up."""
    def tally(key: str) -> None:
        if stats is not None:
            stats[key] = stats.get(key, 0) + 1

    snippet = (snippet or "").strip()
    job_id = linkedin_id(url)
    out = Posting(description="", applicants=None, reposted=None, workplace=None,
                  posted_at=None, application_url=None, easy_apply=None, accepting=None, employment=None)

    for board, posting_address, api, read in _FROM_API:
        if (found := posting_address.search(url or "")) is not None:
            return _from_api(board, api.format(*found.groups()), read, client=client, snippet=snippet,
                             title=title, out=out, tally=tally)
    if not job_id:
        return _fetch_board(url, client=client, snippet=snippet, title=title, out=out, tally=tally)

    return _fetch_linkedin(job_id, client=client, snippet=snippet, title=title, out=out,
                           tally=tally)


def _no_answer(status: int) -> bool:
    """A refusal (429) or the server's own failure (5xx): no word about the posting. Counted against it, two
    in a row gave up on a live job for good: 1,398 of server_db's 2,417 Workday jobs, whose pages all read
    whole when asked again (2026-12-01). A 403 is counted: a board that refuses us for good."""
    return status == 429 or status >= 500


# A board whose page holds its posting in one element, read from that alone: the rest is the site's menus and
# its foot, 40% of a Feina Activa offer's page (2026-11-23). Without it there, the whole page is read.
_PAGE_PART = {"feinaactiva.gencat.cat": "content-detail"}


def _fetch_board(url: str, *, client: httpx.Client, snippet: str, title: str,
                 out: Posting, tally) -> Posting:
    """Anything that is not LinkedIn: one request, JSON-LD preferred, page strip as the fallback."""
    if len(snippet) >= MIN_SNIPPET:
        tally("snippet")
        out["description"] = snippet
        return out
    try:
        if url:
            response = client.get(url)
            # Gone, said by the server. 404 and 410 only: a 403 or a 429 is the board refusing us,
            # not the posting ending, and treating those as closed would hide live jobs.
            if response.status_code in (404, 410):
                out["accepting"] = False
                tally(f"generic_http_{response.status_code}")
                tally("closed")
                out["description"] = snippet or title
                return out
            if response.status_code == 200:
                # Free while the page is open: the ATS link, and the JSON-LD workplace type.
                out["accepting"] = parse_accepting(response.text)
                out["application_url"] = extract_ats_url(response.text)
                out["workplace"] = parse_workplace(response.text)
                out["employment"] = jsonld_employment(response.text)
                body = jsonld_description(response.text)
                text = body or strip_html(response.text, _PAGE_PART.get(httpx.URL(url).host))
                if len(text) > len(snippet):
                    tally("jsonld_ok" if body else "generic_ok")
                    out["description"] = text
                    return out
            tally(f"generic_http_{response.status_code}")
            out["throttled"] = _no_answer(response.status_code)
    except httpx.HTTPError:
        # A timeout, a refused connection, a name the resolver gave up on: the same. Only these: a page that
        # answered and could not be read is the reader's fault, said by the describer, where it was taken for
        # the site refusing us, unsaid, and the site's other jobs left for the pass (2026-12-14).
        tally("generic_error")
        out["throttled"] = True
    tally("thin")
    out["description"] = snippet or title
    return out


# What a board's API answers for a posting it has taken down, beside a 404 or a 410: the status, and what the
# answer says. Workday's is a 403 of its own, in JSON, where its wall's is a page: the eight met in 538
# waiting jobs' details were each gone from their company's list (2026-12-09). Read as a refusal, one stopped
# its company's other jobs for the pass, and every pass for a day.
_TAKEN_DOWN = {"workday": (403, "permission denied")}


def _from_api(board: str, address: str, read, *, client: httpx.Client, snippet: str, title: str,
              out: Posting, tally) -> Posting:
    """A posting from its board's API, for a board whose page holds no text to rely on (`_FROM_API`). `read`
    turns the answer into the text, or `None` for a posting the board no longer has, as a 404 or a 410 says
    too, or the board's own words for it (`_TAKEN_DOWN`). A text no longer than the one stored stays as it
    is: a short one is not shown."""
    try:
        response = client.get(address)
        text = read(json.loads(response.text), out) if response.status_code == 200 else None
        status, said = _TAKEN_DOWN.get(board, (None, ""))
        if (response.status_code in (404, 410) or (response.status_code == 200 and text is None)
                or (response.status_code == status and said in response.text)):
            out["accepting"] = False
            tally(f"{board}_gone")
        elif text is not None and len(text) > len(snippet):
            tally(f"{board}_ok")
            out["description"] = text
            return out
        else:
            tally(f"{board}_same" if text is not None else f"{board}_http_{response.status_code}")
            # A 403 from a board's API is its limit, not the posting: 158 of a run's Reed jobs, each read
            # whole when asked again an hour later (2026-12-01).
            out["throttled"] = _no_answer(response.status_code) or response.status_code == 403
    except (httpx.HTTPError, json.JSONDecodeError):
        # No answer, or one that is not the API's (a wall's page): the board's, said by the describer when
        # `read` cannot read what the API did answer, as `_fetch_board` leaves a page to it.
        tally(f"{board}_error")
        out["throttled"] = True
    out["description"] = snippet or title
    return out


def _platsbanken_ad(ad: dict, _out: Posting) -> str | None:
    """An ad from JobTech's API, which may mark one removed."""
    return None if ad.get("removed") else strip_html((ad.get("description") or {}).get("text") or "")


def _nav_ad(entry: dict, out: Posting) -> str | None:
    """An ad from NAV's feed entry, which keeps one it has withdrawn as INACTIVE, with no ad: its text, when
    it went up (an ad without the time is kept all the same) and its own link to apply."""
    ad = entry.get("ad_content") or {}
    if entry.get("status") != "ACTIVE" or not ad:
        return None
    if str(ad.get("applicationUrl") or "").startswith("http"):
        out["application_url"] = ad["applicationUrl"]
    with contextlib.suppress(KeyError, TypeError, ValueError):
        out["posted_at"] = dt.datetime.fromisoformat(ad["published"]).astimezone(dt.UTC)
    out["employment"] = ", ".join(str(ad[key]) for key in ("extent", "engagementtype") if ad.get(key)) or None
    return strip_html(ad.get("description") or "")


def _reed_job(job: dict, out: Posting) -> str | None:
    """A job from Reed's details API, which answers one it no longer has with a blank job numbered 0
    (2026-11-23), and names where an outside one is applied to."""
    if not job.get("jobId"):
        return None
    out["application_url"] = job.get("externalUrl") or None
    out["employment"] = reed_employment(job) or None
    return strip_html(job.get("jobDescription") or "")


def reed_employment(job: dict) -> str:
    """A Reed job's hours and term in words, as its details API gives them: "Full-time, Permanent". Its search
    gives none, and its site's list, which gave them, is walled (2026-12-12)."""
    hours = [word for word, field in (("Full-time", "fullTime"), ("Part-time", "partTime"))
             if str(job.get(field)).lower() == "true"]
    return ", ".join([*hours, job["contractType"]] if job.get("contractType") else hours)


def _workday_job(answer: dict, out: Posting) -> str | None:
    """A job from Workday's own job-board API, the one its list is read from: `None` for one it no longer
    has. Its hours as the company says them ("Full time"), and its country, a name or one inside an object
    ("descriptor"), where its list's place and address name none (`JobLink.page_country`)."""
    info = answer.get("jobPostingInfo") or {}
    out["employment"] = info.get("timeType") or None
    country = info.get("country")
    out["country"] = read_country(country.get("descriptor") if isinstance(country, dict) else country)
    return strip_html(info.get("jobDescription") or "") if info else None


def _nofluff_text(posting: dict, out: Posting | None = None) -> str:
    """A No Fluff Jobs posting as one text: the pay first, so the salary is read off it, then the job,
    what it asks for and what the days hold. And the kinds of contract it pays under ("b2b, permanent")."""
    def section(heading: str, items: list) -> str:
        lines = [f"• {item}" for item in items if item]
        return f"{heading}\n\n" + "\n".join(lines) if lines else ""

    salary = (posting.get("essentials") or {}).get("originalSalary") or {}
    if out is not None:
        out["employment"] = ", ".join(salary.get("types") or {}) or None
    pay = [f"Salary: {pay['range'][0]:g} - {pay['range'][-1]:g} {salary.get('currency', '')} per "
           f"{str(pay.get('period') or 'month').lower()} ({kind.upper() if len(kind) <= 3 else kind})"
           for kind, pay in (salary.get("types") or {}).items() if pay.get("range")]
    needs = posting.get("requirements") or {}
    return "\n\n".join(part for part in (
        "\n".join(pay),
        strip_html(((posting.get("details") or {}).get("description")) or ""),
        section("Requirements:", [each.get("value") for each in needs.get("musts") or []]),
        strip_html(needs.get("description") or ""),
        section("Nice to have:", [each.get("value") for each in needs.get("nices") or []]),
        section("Daily tasks:", (posting.get("specs") or {}).get("dailyTasks") or []),
    ) if part)


# Boards whose pages hold no text to rely on, each with the API that holds its postings: the board, a
# posting's address, the API's, and how its answer reads (`_from_api`). No Fluff Jobs builds its pages with a
# script ("JavaScript is required…" was stored as the text until 2026-11-02). Platsbanken's are a script and a
# cookie notice, 1,720 characters of which were read as a short ad's text (2026-11-22), and look the same for
# an ad that has gone. Reed's `/jobs/` are closed to crawlers by its `robots.txt`, and its key opens its API
# (`services.harvester.fetch`). NAV's feed is what its terms let a job site read, its token what opens it.
_FROM_API = (
    ("nofluff", _NOFLUFF_SLUG, "https://nofluffjobs.com/api/posting/{}", _nofluff_text),
    ("platsbanken", _PLATSBANKEN_ID, "https://jobsearch.api.jobtechdev.se/ad/{}", _platsbanken_ad),
    ("reed", _REED_ID, "https://www.reed.co.uk/api/1.0/jobs/{}", _reed_job),
    ("nav", _NAV_ID, "https://pam-stilling-feed.nav.no/api/v1/feedentry/{}", _nav_ad),
    # Its job page is a whole site for one text, and Workday's Cloudflare refused it (429) to 37 jobs every
    # run (2026-12-07): its details, the JSON its own pages read, are the text alone. Answered to the session
    # the company's list opened, so asked the moment it is read (`services.harvester.sources.ats._wd_texts`).
    ("workday", _WORKDAY_JOB, "https://{0}.{1}.myworkdayjobs.com/wday/cxs/{0}/{2}{3}", _workday_job),
)


def _fetch_linkedin(job_id: str, *, client: httpx.Client, snippet: str, title: str,
                    out: Posting, tally) -> Posting:
    """The guest endpoint, retried — each try on a new connection, so from the site proxy's next
    address (`services.harvester.fetch._mounts`)."""
    refused = 0
    for _ in range(LINKEDIN_RETRIES):
        try:
            response = client.get(_guest_url(job_id))
        except httpx.ProxyError as exc:
            tally("li_proxy_error")
            refused += 1
            _proxy_refused(exc, refused)
            continue
        except Exception:
            tally("li_error")
            time.sleep(LINKEDIN_BACKOFF)
            continue
        if response.status_code == 200:
            # The guest page's values beat the scrape's on every field it carries.
            out["accepting"] = parse_accepting(response.text)
            out["applicants"] = parse_applicants(response.text) or out["applicants"]
            # The caption, because "first 25" is fewer than 25 and "over 200" is a ceiling.
            out["applicants_caption"] = applicants_caption(response.text)
            out["reposted"] = parse_reposted(response.text)
            out["workplace"] = parse_workplace(response.text)
            out["posted_at"] = parse_posted_at(response.text)
            out["application_url"] = parse_application_url(response.text, client)
            out["employment"] = (said := _EMPLOYMENT.search(response.text)) and html.unescape(said.group(1))
            text = strip_html(response.text, "show-more-less-html__markup")
            if len(text) >= 100:
                tally("li_ok")
                out["description"] = text
                return out
            # A 200 with no description body is an answer, not a failure.
            tally("li_empty")
            break
        if response.status_code in TERMINAL_STATUSES:
            # The posting is gone. A fresh IP cannot bring it back, and this was six requests.
            # 400 is in that set because the guest endpoint answers it for a retired id, so it says
            # the same thing 404 does — the row will never describe, embed or score again.
            out["accepting"] = False
            tally(f"li_http_{response.status_code}")
            break
        tally(f"li_http_{response.status_code}")
        time.sleep(LINKEDIN_BACKOFF)
    else:
        # Every try throttled or failed in transit: no answer about the posting at all.
        out["throttled"] = True

    tally("li_giveup")
    out["description"] = snippet or title
    return out


def fetch_meta(url: str, *, client: httpx.Client, stats: dict | None = None) -> Posting:
    """Live metadata only — no description."""
    def tally(key: str) -> None:
        if stats is not None:
            stats[key] = stats.get(key, 0) + 1

    out = Posting(applicants=None, applicants_caption=None, posted_at=None, easy_apply=None,
                  accepting=None, reposted=None, application_url=None, workplace=None)
    job_id = linkedin_id(url)
    if not job_id:
        tally("non_li")
        return out

    refused = 0
    for _ in range(LINKEDIN_RETRIES):
        try:
            response = client.get(_guest_url(job_id))
        except httpx.ProxyError as exc:
            tally("li_proxy_error")
            refused += 1
            _proxy_refused(exc, refused)
            continue
        except Exception:
            tally("li_error")
            time.sleep(LINKEDIN_BACKOFF)
            continue
        if response.status_code == 200 and len(response.text) > 200:
            out["applicants"] = parse_applicants(response.text)
            out["applicants_caption"] = applicants_caption(response.text)
            out["posted_at"] = parse_posted_at(response.text)
            out["accepting"] = parse_accepting(response.text)
            out["reposted"] = parse_reposted(response.text)
            out["workplace"] = parse_workplace(response.text)
            # Easy Apply is on no page a logged-out fetch can reach, so it stays unknown rather than guessed.
            out["application_url"] = parse_application_url(response.text, client)
            tally("li_ok")
            return out
        if response.status_code in TERMINAL_STATUSES:
            # Gone, as the harvest's own read takes these answers (`_fetch_linkedin`): no other address
            # brings it back. It was asked for six times, two seconds apart, with the person waiting for
            # their CV, and the CV then written for a job that is not there (2026-11-20).
            out["accepting"] = False
            tally(f"li_http_{response.status_code}")
            return out
        tally(f"li_http_{response.status_code}" if response.status_code != 200 else "li_empty")
        time.sleep(LINKEDIN_BACKOFF)

    tally("li_giveup")
    return out
