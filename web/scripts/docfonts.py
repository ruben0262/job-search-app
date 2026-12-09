"""The fonts a made CV or cover letter is printed in, as the site's own files: `web/src/docfonts/`.

The site shows a made document as the page its PDF was printed from (`web/src/docview.tsx`). The docgen
worker prints that page in the fonts its image installs (`deploy/docker/Dockerfile.docgen`: Lato, Carlito,
Caladea, the Liberation pair), which no phone has: drawn in a phone's own font the lines break elsewhere, and
a CV that fits its page looks as if it did not. So the site carries the same fonts and the page is drawn in
them.

Run it on a machine with the packages that image installs (`fonts-lato`, `fonts-crosextra-carlito`,
`fonts-crosextra-caladea`, `fonts-liberation`), and commit what it writes:

    .venv/bin/python web/scripts/docfonts.py

Each face is cut down to the alphabets the site's countries write in, a file for Latin and one for Greek and
Cyrillic that a browser fetches only for a document with those letters in it (`unicode-range`): whole, the
three faces of the look everyone starts with were 640 KB, more than the site itself. Every table that sets
where a line breaks is kept (widths, kerning, the line's height). A face cut down is a modified version under
the SIL Open Font License, which these fonts are published under, and may not carry a name its makers
reserved: each file carries a name of its own inside (`FAMILIES`). `faces.css`, which this writes too, says
each family under the look's word for it with `PREFIX` before it ("Doc Lato"), and the opened document asks
for it by that: under the look's bare word, every picture of a look in My documents fetched these files as
well (three of them, measured 2026-12-09), for shapes with nothing written in them. `tests/test_templates.py`
holds every look's font to a face here.
"""
from __future__ import annotations

import io
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

OUT = Path(__file__).resolve().parents[1] / "src" / "docfonts"
FONTS = Path("/usr/share/fonts/truetype")

# Before a look's word for a family, the family as `faces.css` says it and `docview.tsx` asks for it.
PREFIX = "Doc "
# The family as the looks name it, the name its files carry inside, and each face: weight, style, file. The
# four faces any document can ask for (its markup has `strong` and `em`, one inside the other too), and the
# heavier one the looks that use it ask for. A face missing here is drawn by the browser from another, wider
# or narrower than the printed one.
FAMILIES = {
    "Lato": ("Docsans A", [(300, "normal", "lato/Lato-Light.ttf"), (400, "normal", "lato/Lato-Regular.ttf"),
                           (700, "normal", "lato/Lato-Bold.ttf"), (900, "normal", "lato/Lato-Black.ttf"),
                           (400, "italic", "lato/Lato-Italic.ttf"),
                           (700, "italic", "lato/Lato-BoldItalic.ttf")]),
    "Carlito": ("Docsans B", [(400, "normal", "crosextra/Carlito-Regular.ttf"),
                              (700, "normal", "crosextra/Carlito-Bold.ttf"),
                              (400, "italic", "crosextra/Carlito-Italic.ttf"),
                              (700, "italic", "crosextra/Carlito-BoldItalic.ttf")]),
    "Liberation Sans": ("Docsans C", [(400, "normal", "liberation/LiberationSans-Regular.ttf"),
                                      (700, "normal", "liberation/LiberationSans-Bold.ttf"),
                                      (400, "italic", "liberation/LiberationSans-Italic.ttf"),
                                      (700, "italic", "liberation/LiberationSans-BoldItalic.ttf")]),
    "Liberation Serif": ("Docserif A", [(400, "normal", "liberation/LiberationSerif-Regular.ttf"),
                                        (700, "normal", "liberation/LiberationSerif-Bold.ttf"),
                                        (400, "italic", "liberation/LiberationSerif-Italic.ttf"),
                                        (700, "italic", "liberation/LiberationSerif-BoldItalic.ttf")]),
    "Caladea": ("Docserif B", [(400, "normal", "crosextra/Caladea-Regular.ttf"),
                               (700, "normal", "crosextra/Caladea-Bold.ttf"),
                               (400, "italic", "crosextra/Caladea-Italic.ttf"),
                               (700, "italic", "crosextra/Caladea-BoldItalic.ttf")]),
}
# The two files of a face: the letters in each, as a stylesheet's `unicode-range` says them. Latin with its
# accents, punctuation, currency and the few signs a CV uses; then Greek and Cyrillic.
ALPHABETS = {
    "": "U+0020-024F, U+1E00-1EFF, U+2000-206F, U+20A0-20BF, U+2100-214F, U+2190-2193, U+2212, U+25A0-25CF",
    "-x": "U+0370-03FF, U+0400-04FF",
}
# The name-table entries that name the font: family, full name, PostScript name and their typographic twins.
# The copyright and the licence (0, 13, 14) stay as their makers wrote them.
NAMES = (1, 3, 4, 6, 16, 17, 18, 21, 22)


def codepoints(ranges: str) -> list[int]:
    found = []
    for part in ranges.replace("U+", "").split(","):
        first, _, last = part.strip().partition("-")
        found += range(int(first, 16), int(last or first, 16) + 1)
    return found


def cut(path: Path, ranges: str, name: str) -> bytes | None:
    """One face with only these letters, as WOFF2; None when it has none of them."""
    options = subset.Options()
    options.layout_features = ["*"]
    options.name_IDs = ["*"]
    options.name_languages = ["*"]
    options.hinting = False
    options.notdef_outline = True
    # A table of FontForge's own, of no use to a browser, that the cutter cannot keep and says so every time.
    options.drop_tables += ["FFTM"]
    # Saved with the date its makers gave it: stamped with today's, every run wrote 29 new files of one font.
    font = TTFont(path, recalcTimestamp=False)
    wanted = set(codepoints(ranges)) & set(font.getBestCmap())
    if not wanted:
        return None
    cutter = subset.Subsetter(options)
    cutter.populate(unicodes=sorted(wanted))
    cutter.subset(font)
    for record in font["name"].names:
        if record.nameID in NAMES:
            record.string = name.replace(" ", "") if record.nameID == 6 else name
    font.flavor = "woff2"
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rules = ["/* Written by web/scripts/docfonts.py: the fonts a made document is printed in. "
             "Not edited by hand. */"]
    total = 0
    for family, (inside, faces) in FAMILIES.items():
        for weight, style, source in faces:
            for suffix, ranges in ALPHABETS.items():
                italic = style == "italic"
                slug = f"{family.lower().replace(' ', '-')}-{weight}{'i' if italic else ''}{suffix}"
                data = cut(FONTS / source, ranges, f"{inside} {weight}{' Italic' if italic else ''}")
                if data is None:
                    continue
                (OUT / f"{slug}.woff2").write_bytes(data)
                total += len(data)
                # `block`: the page waits a moment for its font, the first time, and is drawn once. Drawn
                # first in the phone's own font, every line moved as the document's arrived.
                rules.append(f'@font-face {{ font-family: "{PREFIX}{family}"; font-weight: {weight}; '
                             f'font-style: {style}; font-display: block; '
                             f'src: url("./{slug}.woff2") format("woff2"); unicode-range: {ranges}; }}')
                print(f"{slug}.woff2  {len(data):,} bytes")
    (OUT / "faces.css").write_text("\n".join(rules) + "\n", encoding="utf-8", newline="\n")
    print(f"{total:,} bytes in all")


if __name__ == "__main__":
    main()
