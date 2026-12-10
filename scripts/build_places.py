"""Build `libs/corpus/places.tsv.gz`, `towns.tsv.gz` and `countries.tsv` from GeoNames.

    .venv/bin/python scripts/build_places.py

`places.tsv.gz` is every place name a posting may give, each with every place it can be, best first: a line
`name<TAB>country<TAB>town`, the town empty where the name is the country's own. From GeoNames
(geonames.org, CC BY 4.0): the towns of 1,000 people and more by their own name and its ASCII spelling, the
other names of Europe's towns of 100,000 and more and of the world's of a million ("Warszawa", "New York"),
and every country's name. Of the places one name can be, a European one comes first, then the larger, then
one called by its own name: a posting that names no country is in the first ("Hanover" is Hannover's, not a
town in the US), and one that does is in the first in its country (`libs.corpus.geo.posting_place`), so
"Porto, Portugal" is Porto although Bordeaux, larger, is called "Porto" too. A town of `CITIES` is named as
`CITIES` names it ("Cologne", not "Köln"), so an alert for it and a posting in it say the same. Names under
three letters are left out.

`towns.tsv.gz` is where each of those towns lies, for the world map (`libs.corpus.worldmap.where`): a line
`country<TAB>town<TAB>lat<TAB>lon<TAB>region` in byte order, under the name `places.tsv.gz` gives the town,
and of the towns of one name in a country the largest, as a posting gives only the name. `region` is GeoNames'
first division of the country the town is in (its `admin1` code: a county of Hungary, a state of Germany, a
region of France), empty where GeoNames gives none, and `regions.tsv` names each in every language the site is
read in (`country<TAB>region<TAB>name<TAB>name…`, in the order of `libs.languages.LANGUAGES`): the map's step
between a country and a town (owner, 2026-12-10: "do the county step in the list"). A European region's names
are GeoNames' own in each language, the short one first ("Hajdú-Bihar", "Bajorország"), and elsewhere its one
name, which is GeoNames' English. Hungary's counties, the site's first readers' own, are named alike in each
language from their Hungarian names ("Békés vármegye", "Békés County"), where GeoNames mixes "megye",
"vármegye" and none, and English with Hungarian ("Bekes County", "Baranya"). Written here, from the same read
of the same file, so a town a posting is given is a town the map can place (`tests/test_map.py`); built apart
until 2026-12-05, from a later download, they could disagree.

Towns of 1,000 people and more since 2026-12-05, of 5,000 before: of the dev copy's 43,429 open jobs, 769 more
were given their town ("Föhren", "Környe", "Pazin") and 60 a country they had none of, five of them wrongly (a
"Lucerne" with no country is a village in the US: Switzerland's is "Luzern"). Of 500 and more, 84 more again.

`countries.tsv` is every country's code, continent and name (`code<TAB>continent<TAB>name`). The countries
that lie in Europe and Asia both are counted in Europe, as the site's own list of places counts them.

Run again only to take a newer GeoNames; the files it writes are committed.
"""
from __future__ import annotations

import gzip
import io
import sys
import unicodedata
import zipfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from libs.corpus.geo import CITIES, COUNTRIES_FILE, PLACES_FILE, _fold
from libs.corpus.worldmap import REGIONS_FILE, TOWNS_FILE
from libs.languages import LANGUAGES

SOURCE = "https://download.geonames.org/export/dump/"
TOWNS = "cities1000"
# Other names are taken for the towns this large: in Europe, and anywhere.
OTHER_NAMES_EUROPE = 100_000
OTHER_NAMES_ANYWHERE = 1_000_000
# In Europe and Asia both: in Europe, where My search lists them (`libs.corpus.geo.COUNTRIES`).
EUROPE_TOO = {"AM", "AZ", "CY", "GE", "TR"}
# Retired codes GeoNames still lists: Serbia and Montenegro, the Netherlands Antilles.
RETIRED = {"CS", "AN"}
# Hungary's capital, which is a county of none; and a county by the name it has had since 2020.
BUDAPEST, RENAMED_HU = "05", {"06": "Csongrád-Csanád"}


def _latin(name: str) -> bool:
    """Written in the Latin alphabet, as a European board writes it, and not a code like "WAW"."""
    return not name.isupper() and all(
        char.isascii() or "LATIN" in unicodedata.name(char, "") for char in name if char.isalpha())


def _names(fetch, countries: set[str], wanted: set[str]) -> dict[tuple[str, str], str]:
    """The regions' names in the site's languages, from these countries' GeoNames alternate names: by region
    and language, the short name first, then the one GeoNames prefers, then the first; never one it marks
    colloquial, historic or ended."""
    found: dict[tuple[str, str], tuple[tuple[bool, bool, int], str]] = {}
    for code in sorted(countries):
        with zipfile.ZipFile(io.BytesIO(fetch(f"alternatenames/{code}.zip"))) as archive:
            for order, line in enumerate(archive.read(f"{code}.txt").decode().splitlines()):
                row = line.split("\t")
                if (row[1] in wanted and row[2] in LANGUAGES and row[3] and not any(row[6:8])
                        and not (len(row) > 9 and row[9])):
                    rank = (row[5] != "1", row[4] != "1", order)
                    if (row[1], row[2]) not in found or rank < found[(row[1], row[2])][0]:
                        found[(row[1], row[2])] = (rank, row[3])
    return {key: name for key, (_, name) in found.items()}


def _called(names: dict[str, str | None], default: str, country: str, region: str, language: str) -> str:
    """A region's name in a language, GeoNames' own where it gives none. A county of Hungary is a "vármegye"
    in Hungarian, as it is called since 1 January 2023, and a "County" in English, of its Hungarian name."""
    name = names.get(language) or default
    if country != "HU" or region == BUDAPEST:
        return name
    base = RENAMED_HU.get(region) or (names.get("hu") or default).removesuffix(" vármegye").removesuffix(
        " megye").removesuffix(" County")
    return {"hu": f"{base} vármegye", "en": f"{base} County"}.get(language, name)


def _write_regions(fetch, used: set[tuple[str, str]], continent: dict[str, str]) -> tuple[set, int]:
    """`regions.tsv`: the regions the towns are in, each named in every language the site is read in. Those
    named, and how many names GeoNames gave in a language."""
    regions = []
    for row in (line.split("\t") for line in fetch("admin1CodesASCII.txt").decode().splitlines() if line):
        code, region = row[0].split(".", 1)
        if (code, region) in used:
            regions.append((code, region, row[1], row[3]))
    names = _names(fetch, {code for code, *_ in regions if continent[code] == "EU"},
                   {geonameid for *_, geonameid in regions})
    lines = []
    for code, region, name, geonameid in sorted(regions):
        own = {language: names.get((geonameid, language)) for language in LANGUAGES}
        called = (_called(own, name, code, region, language) for language in LANGUAGES)
        lines.append("\t".join([code, region, *called]) + "\n")
    REGIONS_FILE.write_text("".join(lines), encoding="utf-8")
    return {(code, region) for code, region, *_ in regions}, len(names)


def main() -> None:
    def fetch(name: str) -> bytes:
        return httpx.get(SOURCE + name, timeout=120).raise_for_status().content

    countries = [line.split("\t") for line in fetch("countryInfo.txt").decode().splitlines()
                 if line and not line.startswith("#") and line.split("\t")[0] not in RETIRED]
    continent = {row[0]: "EU" if row[0] in EUROPE_TOO else row[8] for row in countries}
    # Each name's places, and how good a reading each is: (in Europe, people, its own name).
    found: dict[str, dict[tuple[str, str], tuple[bool, int, bool]]] = {}
    # Where each town lies, the largest of its name in its country: (people, latitude, longitude, region).
    points: dict[tuple[str, str], tuple[int, float, float, str]] = {}

    def offer(name: str, code: str, town: str, rank: tuple[bool, int, bool]) -> None:
        key = _fold(name)
        if len(key) >= 3:
            held = found.setdefault(key, {})
            held[(code, town)] = max(held.get((code, town), rank), rank)

    for row in countries:
        offer(row[4], row[0], "", (continent[row[0]] == "EU", 10**12, True))
    with zipfile.ZipFile(io.BytesIO(fetch(f"{TOWNS}.zip"))) as archive:
        for line in archive.read(f"{TOWNS}.txt").decode().splitlines():
            row = line.split("\t")
            code, people, own = row[8], int(row[14] or 0), {row[1], row[2]}
            if code not in continent:
                continue
            european = continent[code] == "EU"
            if points.get((code, row[1]), (-1,))[0] < people:
                region = "" if row[10] == "00" else row[10]  # "00" is GeoNames' "not known".
                points[(code, row[1])] = (people, float(row[4]), float(row[5]), region)
            other = set()
            if people >= (OTHER_NAMES_EUROPE if european else OTHER_NAMES_ANYWHERE):
                other = {name for name in row[3].split(",") if name and _latin(name)} - own
            for name in own | other:
                offer(name, code, row[1], (european, people, name in own))

    # A town of `CITIES` under the name the site gives it: the place its own name reads as, in its country.
    renamed = {}
    for place in CITIES.values():
        (code,) = place.countries
        held = found.get(_fold(place.label), {})
        town = next((town for (each, town), _ in sorted(held.items(), key=lambda item: item[1], reverse=True)
                     if each == code and town), None)
        if town is None:
            raise SystemExit(f"{place.label} is not a town of {code} in {TOWNS}")
        renamed[(code, town)] = place.label

    lines = []
    for key in sorted(found):
        for (code, town), _ in sorted(found[key].items(), key=lambda item: item[1], reverse=True):
            lines.append(f"{key}\t{code}\t{renamed.get((code, town), town)}\n")
    PLACES_FILE.write_bytes(gzip.compress("".join(lines).encode(), compresslevel=9, mtime=0))
    named, names = _write_regions(fetch, {(code, region) for (code, _), (*_, region) in points.items()},
                                  continent)
    # A region GeoNames no longer names (a code retired since) is none.
    towns = sorted(f"{code}\t{renamed.get((code, town), town)}\t{lat:.2f}\t{lon:.2f}\t"
                   f"{region if (code, region) in named else ''}\n".encode()
                   for (code, town), (_, lat, lon, region) in points.items() if "\t" not in town)
    TOWNS_FILE.write_bytes(gzip.compress(b"".join(towns), compresslevel=9, mtime=0))
    COUNTRIES_FILE.write_text("".join(f"{row[0]}\t{continent[row[0]]}\t{row[4]}\n"
                                      for row in sorted(countries)), encoding="utf-8")
    size = PLACES_FILE.stat().st_size
    print(f"{len(found):,} names, {len(lines):,} places, {size:,} bytes -> {PLACES_FILE}")
    print(f"{len(towns):,} towns, {TOWNS_FILE.stat().st_size:,} bytes -> {TOWNS_FILE}")
    print(f"{len(named):,} regions, {names:,} names in {', '.join(LANGUAGES)} -> {REGIONS_FILE}")
    print(f"{len(countries)} countries -> {COUNTRIES_FILE}")


if __name__ == "__main__":
    main()
