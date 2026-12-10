"""The looks a CV and a cover letter can have, and the one each person picked.

**A template is a stylesheet over one markup.** Every CV the platform makes carries the same class names
(`cv-header`, `section-title`, `entry`, `entry-date`…), and every letter the same frame (`letter`, from
its greeting to its signature; never a date of its own, a subject line or a block for the company). So a
template is one HTML file in `cv/` or `cover/` whose `<head>` holds its look and nothing else: the writer
fills the body when the document is made, and the template lays it out. Each person has one of each,
`User.cv_template` and `User.cover_template` (owner, 2026-11-07); none picked is `DEFAULT`.

Meridian, the CV everyone had before templates, is the scaffold itself (`SCAFFOLD_CV`): read here, never
written (CLAUDE.md §3a). Why every template is a single column, and what each sector expects, with the
sources: README.md.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)

_HERE = Path(__file__).resolve().parent

# The one base CV a new account is seeded with, and the one every user's own copy descends from.
SCAFFOLD_CV = _HERE.parents[0] / "scaffolds" / "base_cv.html"


@lru_cache(maxsize=64)
def load(path: Path | str) -> str:
    """Read a template file, with newlines normalised."""
    return Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")


STYLE = re.compile(r"(?is)<style\b.*?</style>")
_PAGE_MARGIN = re.compile(r"(?is)@page\s*{[^}]*?\bmargin\s*:\s*([^;}]+)")
# The margin a page is drawn with where its stylesheet names none.
NO_PAGE_MARGIN = "18mm"


def page_margin(css: str) -> str | None:
    """The margin a stylesheet's `@page` rule gives the printed page, None where it gives none. A screen has
    no page, so whatever draws one on a screen pads it by this: a look's picture, and a made document as its
    owner sees it (`services.api.saved_routes`)."""
    match = _PAGE_MARGIN.search(css)
    return match.group(1).strip() if match else None


def split_style(html: str) -> tuple[str, str]:
    """The document without its comments and its first `<style>` block, and that block ("" if none).

    Comments go first. The scaffold's own says "Keep the <style> block intact", and a search starting
    there took the comment's end, `<head>` and the placeholder `<title>` along with the CSS — the model
    never saw `<body>`, and every AI CV came back carrying `[YOUR NAME]`. One definition, where two parts
    of the platform had each found the block their own way.
    """
    html = re.sub(r"(?s)<!--.*?-->", "", html)
    match = STYLE.search(html)
    return (html[:match.start()] + html[match.end():], match.group(0)) if match else (html, "")


# What every look keeps, so an applicant tracking system reads each word whole (README, "Adding a look").
# Here once rather than in each look, so that a new look cannot leave it out, and Meridian, which is the
# scaffold's own stylesheet and never edited (CLAUDE.md §3a), has it too. Measured 2026-11-08, five PDF
# readers over every look:
# - No ligatures. Lato and Carlito draw "fi", "fl" and "ffi" as one glyph, which pypdf and pdfminer read
#   as one character: "certiﬁed", "workﬂow" and "oﬃce", which no search for the word finds.
# - Each part of the contact line moves to the next line whole, and breaks inside only when it is wider
#   than the line (a very long link). Meridian's broke anywhere: a phone came out "91234-" over "5678",
#   which all five read wrongly and poppler as "912345678".
# - A real character between the parts of the contact line (2026-11-14). Five looks had only a gap, which
#   those five readers fill with a space and a reader that takes the characters as they are does not:
#   ResyMatch read "UK+44 7700 900123maya.example@example.com" and took it for the email. A one-point space
#   after each part is a space to every reader and moves nothing on the page by more than half a pixel.
# - A real character between any two words (2026-11-15). Chrome writes none where one block ends and the
#   next begins, or where a line wraps, so the same kind of reader ran 17.6 words together in a CV
#   ("EDUCATIONBSc", "offand"), and ResyMatch counted a posting's word the CV has as missing (the nurse's
#   "Patient Care", "Healthcare" and "Clinical"). Each block now starts with a space that takes no room on
#   the line, and a wrapped line keeps the space it wrapped at (`build.clean` leaves no other white space
#   for it to keep). Over 18 written CVs in each look: 2,538 words run together before, none after.
#   `break-spaces`, not `pre-wrap`: under `pre-wrap` a justified line still wrote no space where it
#   wrapped (Meridian's and Ledger's profile, 74 words left over 144 CVs), which is where a CV now names
#   the job it is for, and ResyMatch read "Looking for a WarehouseOperator role" and found no job title.
#   The space takes its room at the line's end, so a justified line ends its width short (2.5 pt) and now
#   and then a word wraps a line sooner: no CV of the 144 changed its pages or its fit, and pypdf and
#   pdfminer read every one as before. The name has its space too: Ledger draws it after the contact
#   line, and the last link ran into it.
_SPACED_BLOCKS = (".cv-name", ".cv-contact span:first-child", ".profile", ".section-title", ".entry-title",
                  ".entry-date", ".entry-desc", "li", ".letter p")
EVERY_LOOK = ("\n/* Every look (libs/templates EVERY_LOOK): what an ATS needs to read each word whole. */\n"
              "body { font-variant-ligatures: none; }\n"
              ".cv-contact { flex-wrap: wrap; }\n"
              ".cv-contact span { display: inline-block; overflow-wrap: anywhere; }\n"
              ".cv-contact span:not(:last-child)::after "
              '{ content: " "; white-space: pre; font-size: 1pt; }\n'
              + ", ".join(f"{block}::before" for block in _SPACED_BLOCKS)
              + ' { content: " "; display: inline-block; width: 0; white-space: pre; font-size: 1pt; }\n'
              ".profile, .entry-title, .entry-desc, li, .letter p { white-space: break-spaces; }\n")

# A photo on a CV, for the countries whose employers expect one (owner, 2026-12-10), and the platform never
# has it ("we do not want to store personal data, and we avoid it if possible at all times"). A CV made with
# the photo on (`User.cv_photo`) has this box beside its header (`build._header`), drawn in a white stand-in
# of 3 by 4 pixels, and the site puts the photo kept on the person's own device in the stand-in's place as the
# PDF downloads (`web/src/photo.tsx`, which finds it by that size and makes the photo in the same 3:4). Here
# once for every CV look, as `EVERY_LOOK` is, so that Meridian has it too. 21 by 28 mm, a passport photo's
# shape: over the 110 CVs written by the live wordings in all eight looks (2026-12-10), 10 of 880 took a
# second page they had not taken without it, 8 of them in Halcyon, whose page holds the fewest words; 13 at
# 24 by 32 mm. No ATS check read any differently.
PHOTO_STAND_IN = ("iVBORw0KGgoAAAANSUhEUgAAAAMAAAAECAIAAADETxJQAAAAGElEQVR42mP8//8/AwMDAwMDEwMMYGMBAHJW"
                  "AwWQ1tZxAAAAAElFTkSuQmCC")
PHOTO_BOX = ("\n/* A photo (libs/templates PHOTO_BOX): beside the header, filled in on the device. */\n"
             ".cv-top { display: flex; align-items: center; gap: 6mm; }\n"
             ".cv-top > .cv-header { flex: 1; min-width: 0; }\n"
             ".cv-photo { flex: none; width: 21mm; height: 28mm; background: "
             f"url(data:image/png;base64,{PHOTO_STAND_IN}) center / 100% 100% no-repeat; }}\n")

KINDS = ("cv", "cover")
# Where each kind's pick is kept on the account.
FIELD = {"cv": "cv_template", "cover": "cover_template"}

# The sectors the picker groups templates under, in the order it shows them.
SECTORS = (
    "IT and software", "Engineering", "Finance and accounting", "Business and management",
    "Sales and customer service", "Marketing, media and design", "Healthcare and care",
    "Teaching and education", "Science and research", "Law", "Government and charities",
    "Hospitality and retail", "Building, trades and logistics", "Office and admin",
)
POPULAR_TITLE = "Most popular"

# The colours a person can give their CVs and cover letters, one for both, by id (owner, 2026-11-17: "users
# can select colour next to the design choice ... only changing colour, nothing else so design stays"); none
# picked is each look's own. Each is dark enough that a heading in it reads as one in black does, and that
# white reads on it where a look draws a band of its colour (Prism's header, Foundry's headings): 4.5:1
# against white or more, which `tests/test_templates.py` holds every one to. Kept as `User.look_colour`.
COLOURS: dict[str, tuple[str, str]] = {
    "navy": ("Navy", "#1e3a8a"),
    "blue": ("Blue", "#1d4ed8"),
    "teal": ("Teal", "#0f766e"),
    "green": ("Green", "#15803d"),
    "purple": ("Purple", "#6d28d9"),
    "wine": ("Wine", "#9f1239"),
    "rust": ("Rust", "#c2410c"),
    "graphite": ("Graphite", "#374151"),
}


@dataclass(frozen=True)
class Template:
    kind: str
    id: str
    name: str
    sectors: tuple[str, ...]
    path: Path
    # The look's own colours, its main one first: all a colour picked for it takes over (`recolour`). Its
    # words, greys and white stay, so each of these is used in its stylesheet for nothing but its accents.
    accents: tuple[str, ...] = ()
    # The colour it is drawn in, from `COLOURS`; None, its own (`coloured`).
    colour: str | None = None

    @property
    def style(self) -> str:
        """Its `<style>` block, in its colour, with a CV's box for a photo (`PHOTO_BOX`) and ending in what
        every look keeps for an ATS (`EVERY_LOOK`), last so that nothing before it undoes it: what an AI CV is
        given back after the model wrote its text. One block, as every step after expects one."""
        block = split_style(load(self.path))[1]
        if self.colour:
            block = recolour(block, self.accents, self.colour)
        css, end, _ = block.rpartition("</style>")
        return f"{css}{PHOTO_BOX if self.kind == 'cv' else ''}{EVERY_LOOK}{end}" if end else block

    @property
    def page_words(self) -> int | None:
        """About how many words of a CV one page of this look holds, below the header (`PAGE_WORDS`)."""
        return PAGE_WORDS.get(self.id) if self.kind == "cv" else None

    @property
    def page_margin(self) -> str:
        """The margin its `@page` rule gives the printed page. A screen has no page, so a picture pads
        the body by this instead: without it, the shapes run to the very edge of the picture."""
        margin = page_margin(self.style)
        if margin is None:
            logger.warning("template %s/%s has no @page margin; its picture is drawn with %s",
                           self.kind, self.id, NO_PAGE_MARGIN)
        return margin or NO_PAGE_MARGIN


def _rgb(colour: str) -> tuple[int, int, int]:
    digits = colour.lstrip("#")
    if len(digits) == 3:
        digits = "".join(digit * 2 for digit in digits)
    return int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16)


def _shade(main: tuple[int, int, int], accent: tuple[int, int, int], new: tuple[int, int, int]) -> str:
    """What `accent` becomes when `main` becomes `new`: as far toward white, or black, as it was."""
    toward = (255, 255, 255) if sum(accent) > sum(main) else (0, 0, 0)
    span = [end - start for end, start in zip(toward, main, strict=True)]
    moved = [now - start for now, start in zip(accent, main, strict=True)]
    reach = sum(step * step for step in span)
    share = sum(a * b for a, b in zip(span, moved, strict=True)) / reach if reach else 0.0
    share = min(1.0, max(0.0, share))
    return "#{:02x}{:02x}{:02x}".format(*(round(start + share * (end - start))
                                           for start, end in zip(new, toward, strict=True)))


def recolour(css: str, accents: tuple[str, ...], colour: str) -> str:
    """A stylesheet with its accents in `colour`: the main one becomes it, and each other one stands to it as
    it stood to the main (Prism's pale contact line on its band, Halcyon's darker name). In one pass, so a
    colour just written in is never taken for an accent still to change."""
    main, new = _rgb(accents[0]), _rgb(colour)
    shades = {accent.lower(): _shade(main, _rgb(accent), new) for accent in accents}
    pattern = "|".join(re.escape(accent) for accent in sorted(shades, key=len, reverse=True))
    return re.sub(rf"(?i)(?:{pattern})(?![0-9a-f])", lambda found: shades[found.group(0).lower()], css)


def _cv(id_: str, name: str, *sectors: str, accents: tuple[str, ...]) -> Template:
    path = SCAFFOLD_CV if id_ == "meridian" else _HERE / "cv" / f"{id_}.html"
    return Template("cv", id_, name, sectors, path, accents)


def _cover(id_: str, name: str, *sectors: str, accents: tuple[str, ...]) -> Template:
    return Template("cover", id_, name, sectors, _HERE / "cover" / f"{id_}.html", accents)


# Every look, in the order research ranks them (README.md); each sector lists its own in this order.
CATALOGUE: tuple[Template, ...] = (
    _cv("meridian", "Meridian",
        "IT and software", "Engineering", "Business and management", "Sales and customer service",
        "Science and research", "Office and admin",
        accents=("#003399",)),
    _cv("kestrel", "Kestrel",
        "IT and software", "Engineering", "Business and management", "Marketing, media and design",
        "Science and research",
        accents=("#0e7490",)),
    _cv("ledger", "Ledger",
        "Finance and accounting", "Business and management", "Law", "Government and charities",
        accents=("#000",)),
    _cv("prism", "Prism",
        "Marketing, media and design", "Sales and customer service", "Hospitality and retail",
        accents=("#5b21b6", "#7c3aed", "#c4b5fd", "#ede9fe")),
    _cv("tabula", "Tabula",
        "Engineering", "Finance and accounting", "Government and charities",
        "Building, trades and logistics", "Office and admin",
        accents=("#1f4e79", "#e8eef5")),
    _cv("halcyon", "Halcyon",
        "Sales and customer service", "Healthcare and care", "Teaching and education",
        "Government and charities", "Hospitality and retail",
        accents=("#0f766e", "#134e4a", "#f0fdfa")),
    _cv("foundry", "Foundry",
        "Hospitality and retail", "Building, trades and logistics",
        accents=("#1f2937",)),
    _cv("quill", "Quill",
        "Teaching and education", "Science and research", "Law",
        accents=("#7c2d12",)),

    _cover("meridian", "Meridian",
           "IT and software", "Engineering", "Business and management", "Sales and customer service",
           "Teaching and education", "Science and research", "Office and admin",
           accents=("#003399",)),
    _cover("kestrel", "Kestrel",
           "IT and software", "Engineering", "Business and management", "Marketing, media and design",
           "Science and research",
           accents=("#0e7490",)),
    _cover("ledger", "Ledger",
           "Finance and accounting", "Business and management", "Law", "Government and charities",
           accents=("#000",)),
    _cover("tabula", "Tabula",
           "Engineering", "Finance and accounting", "Healthcare and care", "Government and charities",
           "Building, trades and logistics", "Office and admin",
           accents=("#1f4e79",)),
    _cover("halcyon", "Halcyon",
           "Sales and customer service", "Healthcare and care", "Teaching and education",
           "Government and charities", "Hospitality and retail",
           accents=("#0f766e", "#134e4a")),
    _cover("prism", "Prism",
           "Marketing, media and design", "Sales and customer service", "Hospitality and retail",
           accents=("#5b21b6", "#7c3aed", "#ede9fe")),
)

# About how many words of a CV one page of each look holds, below the header: what the CV prompt is told
# a page is (owner, 2026-11-14, so that a CV is written for the look it will be drawn in). Measured that
# day over 91 CVs the prompt had written, each drawn in every look: the words a page holds, by its median,
# are Meridian 420, Kestrel 432, Ledger 415, Prism 376, Tabula 378, Halcyon 331, Foundry 353, Quill 339.
# Meridian's is said as the 400 the prompt has always said, and the others in the same proportion, rounded
# down to a ten. `test_templates.py` holds each number to its look's page.
PAGE_WORDS = {"meridian": 400, "kestrel": 410, "ledger": 390, "prism": 350, "tabula": 360, "halcyon": 310,
              "foundry": 330, "quill": 320}

# What research shows is used most (owner, 2026-11-07: fixed, not counted from picks). README.md has why.
POPULAR = {"cv": ("meridian", "kestrel", "ledger", "prism"),
           "cover": ("meridian", "kestrel", "ledger", "tabula")}
# Somebody who never picked has what everyone had before templates.
DEFAULT = "meridian"


def find(kind: str, template_id: str | None) -> Template | None:
    return next((each for each in CATALOGUE if each.kind == kind and each.id == template_id), None)


def of_kind(kind: str) -> list[Template]:
    return [each for each in CATALOGUE if each.kind == kind]


def chosen(user, kind: str) -> Template:
    """The look this person's documents of `kind` are made in, in the colour they picked for both."""
    picked = getattr(user, FIELD[kind])
    template = find(kind, picked or DEFAULT)
    if template is None:
        # A template taken out of the catalogue after somebody picked it.
        logger.warning("templates: %s picked %s template %r, which is gone; making it in %s",
                       getattr(user, "id", "?"), kind, picked, DEFAULT)
        template = find(kind, DEFAULT)
    return coloured(template, user)


def colour_of(user) -> str | None:
    """The id of the colour their CVs and letters are made in; None for each look's own, or for a colour
    taken out of `COLOURS` after they picked it, which is said."""
    picked = getattr(user, "look_colour", None)
    if picked and picked not in COLOURS:
        logger.warning("templates: %s picked the colour %r, which is gone; making each look in its own",
                       getattr(user, "id", "?"), picked)
    return picked if picked in COLOURS else None


def coloured(template: Template, user) -> Template:
    """The look in the colour this person picked, or in its own."""
    picked = colour_of(user)
    return replace(template, colour=COLOURS[picked][1]) if picked else template


def groups(kind: str) -> list[tuple[str, list[str]]]:
    """What the picker shows, in order: the most popular, then each sector with its templates."""
    shelf = [(POPULAR_TITLE, list(POPULAR[kind]))]
    for sector in SECTORS:
        ids = [each.id for each in of_kind(kind) if sector in each.sectors]
        if ids:
            shelf.append((sector, ids))
    return shelf


# ── the picture of a look ─────────────────────────────────────────────────────────────────────

# Every shape in a picture: a rounded block in its element's own colour, sized by its own type. Lines of
# writing are faint; names, headings, titles and dates are solid. A contact line's separators are drawn as
# gaps, never as characters.
_PICTURE_STYLE = ("<style>@media screen { html { background: #fff; } body { padding: %s; } "
                  "i { display: inline-block; vertical-align: middle; height: 0.75em; "
                  "border-radius: 0.375em; background: currentColor; } i.t { opacity: 0.22; } "
                  '.cv-contact span::before { content: "" !important; } }</style>')


def _shape(width: str, line: bool = False) -> str:
    return f'<i{' class="t"' if line else ""} style="width: {width}"></i>'


def _lines(*widths: str) -> str:
    return "<br>".join(_shape(width, line=True) for width in widths)


def _items(*widths: str) -> str:
    return "".join(f"<li>{_shape(width, line=True)}</li>" for width in widths)


def _entry(title: str, date: str, *bullets: str) -> str:
    items = f"<ul>{_items(*bullets)}</ul>" if bullets else ""
    return (f'<div class="entry"><div class="entry-head"><span class="entry-title">{_shape(title)}</span>'
            f'<span class="entry-date">{_shape(date)}</span></div>{items}</div>')


def _section(width: str, *body: str) -> str:
    return f'<div class="section"><div class="section-title">{_shape(width)}</div>{"".join(body)}</div>'


_HEADER = ('<div class="cv-header"><div class="cv-name">' + _shape("58mm") + '</div><div class="cv-contact">'
           + "".join(f"<span>{_shape(width)}</span>" for width in ("16mm", "20mm", "28mm", "24mm"))
           + '</div></div><hr class="header-rule">')

# The same few parts for every look, in the markup every document carries. Each look's own stylesheet
# lays them out, so a picture shows its colours, type sizes, rules and spacing, and nothing else.
_SKETCH = {
    "cv": _HEADER + f'<p class="profile">{_lines("94%", "86%", "48%")}</p>'
          + _section("30mm", _entry("62%", "22mm", "92%", "84%", "88%"),
                     _entry("54%", "22mm", "86%", "74%", "90%"), _entry("46%", "22mm", "80%", "68%"),
                     _entry("52%", "22mm", "88%", "72%"))
          + _section("24mm", _entry("64%", "16mm"), _entry("56%", "16mm"))
          + _section("18mm", f'<p class="entry-desc">{_lines("96%", "62%")}</p>')
          + _section("22mm", f'<ul class="plain-list"><li>{_shape("54%", line=True)}</li></ul>'),
    "cover": _HEADER + '<div class="letter">'
             + f'<p>{_shape("24%", line=True)}</p><p>{_lines("96%", "90%", "58%")}</p>'
             + f'<p>{_lines("94%", "40%")}</p>'
             + f'<ul>{_items("84%", "76%", "88%")}</ul>'
             + f'<p>{_lines("92%", "66%")}</p><p class="closing">{_shape("18%", line=True)}</p>'
             + f'<p class="signature">{_shape("26%")}</p></div>',
}


def picture(template: Template) -> str:
    """The look drawn, as the picker shows it (owner, 2026-11-07): abstract shapes in the look's own
    colours and sizes, with no word, letter or character in it, not even a title. A screen has no page,
    so the page's margins pad the body.

    A page's `<head>` and `<body>`, which the site parses into an `<html>` of its own in a shadow root
    (`web/src/templates.tsx`): the look's stylesheet applies there exactly as in a page of its own, and
    the site's cannot reach it."""
    return (f"<head>{template.style}{_PICTURE_STYLE % template.page_margin}</head>"
            f"<body>{_SKETCH[template.kind]}</body>")
