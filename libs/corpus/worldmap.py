"""Where a job is on the world map (owner, 2026-12-05): a point on a map `WIDTH` units wide, Miller's
projection, from the latitude of Antarctica's coast to the north of Greenland. The one projection: the build
of the map's outlines (`scripts/build_map.py`) and every point the API sends (`services/api/map_routes.py`)
go through `project`, so a town lies inside its country's outline."""
from __future__ import annotations

import gzip
import json
import math
import re
from array import array
from bisect import bisect_left
from functools import cache, lru_cache
from pathlib import Path
from typing import NamedTuple

WIDTH = 1000.0
NORTH, SOUTH = 84.0, -56.0
WORLD_FILE = Path(__file__).with_name("world.json")
TOWNS_FILE = Path(__file__).with_name("towns.tsv.gz")
REGIONS_FILE = Path(__file__).with_name("regions.tsv")

_UNITS = WIDTH / (2 * math.pi)


def _miller(lat: float) -> float:
    return 1.25 * math.log(math.tan(math.pi / 4 + 0.4 * math.radians(lat)))


_TOP = _miller(NORTH)
HEIGHT = round((_TOP - _miller(SOUTH)) * _UNITS, 1)


def project(lat: float, lon: float) -> tuple[float, float]:
    """A place's point on the map, a tenth of a unit close: x from the west, y from the north."""
    lat = max(SOUTH, min(NORTH, lat))
    return round((lon + 180) / 360 * WIDTH, 1), round((_TOP - _miller(lat)) * _UNITS, 1)


@cache
def _towns() -> tuple[bytes, array]:
    """`towns.tsv.gz` as it is written (`scripts/build_places.py`), a town a line in the order of
    `country<TAB>town`, and where each line starts: kept so, as `geo._file` keeps the place names, and not as
    a table of 158,000 towns in the API: 4.8 MB, in 0.03 s."""
    with gzip.open(TOWNS_FILE, "rb") as handle:
        text = handle.read()
    return text, array("I", [0, *(found.end() for found in re.finditer(b"\n", text))][:-1])


@cache
def _centres() -> dict[str, tuple[float, float]]:
    world = json.loads(WORLD_FILE.read_text(encoding="utf-8"))
    return {country["id"]: tuple(country["label"]) for country in world["countries"] if country["id"]}


def centre(country: str | None) -> tuple[float, float] | None:
    """Where a country's name is written on the map: where a new job that names no town is shown arriving.
    Never a job's place: it is not where the job is (owner, 2026-12-05: "the dots ... that mark the exact
    location of the jobs")."""
    return _centres().get(country or "")


@lru_cache(maxsize=16384)
def _town(country: str, town: str) -> tuple[float, float, str] | None:
    """A town's point on the map and the region it is in (`regions`), "" for none; None for a town GeoNames
    does not list under that name in that country."""
    text, starts = _towns()
    wanted = f"{country}\t{town}\t".encode()

    def key(line: int) -> bytes:
        return text[starts[line]:starts[line] + len(wanted)]

    line = bisect_left(range(len(starts)), wanted, key=key)
    if line < len(starts) and key(line) == wanted:
        _, _, lat, lon, region = text[starts[line]:text.index(b"\n", starts[line])].decode().split("\t")
        return *project(float(lat), float(lon)), region
    return None


def where(country: str | None, town: str | None) -> tuple[float, float] | None:
    """A town's point on the map, or None for a town GeoNames does not list under that name in that country,
    or none given. Every town `geo.posting_place` gives a posting is one (`tests/test_map.py`)."""
    found = _town(country, town) if country and town else None
    return found[:2] if found else None


def region_of(country: str | None, town: str | None) -> str | None:
    """The region a town is in, by its code in `regions`, or None where it is in none or not known."""
    found = _town(country, town) if country and town else None
    return found[2] or None if found else None


class Region(NamedTuple):
    """A country's region (GeoNames' first division of it: a county of Hungary, a state of Germany, a region
    of France) as the map shows it: its name in each language the site is read in
    (`libs.languages.LANGUAGES`), the box round its towns on the map, [west, north, east, south], and the
    towns, by name."""
    names: tuple[str, ...]
    box: tuple[float, float, float, float]
    towns: frozenset[str]


@cache
def _region_names() -> dict[tuple[str, str], tuple[str, ...]]:
    lines = REGIONS_FILE.read_text(encoding="utf-8").splitlines()
    return {(row[0], row[1]): tuple(row[2:]) for row in (line.split("\t") for line in lines)}


@lru_cache(maxsize=64)
def regions(country: str) -> dict[str, Region]:
    """A country's regions by code, read from its lines of `towns.tsv.gz` (`scripts/build_places.py`): at
    most a few thousand, for a country, in a few milliseconds."""
    text, starts = _towns()
    wanted = f"{country}\t".encode()
    line = bisect_left(range(len(starts)), wanted, key=lambda at: text[starts[at]:starts[at] + len(wanted)])
    held: dict[str, tuple[list[float], set[str]]] = {}
    while line < len(starts) and text.startswith(wanted, starts[line]):
        _, town, lat, lon, region = text[starts[line]:text.index(b"\n", starts[line])].decode().split("\t")
        line += 1
        if region:
            x, y = project(float(lat), float(lon))
            box, towns = held.setdefault(region, ([x, y, x, y], set()))
            box[:] = min(box[0], x), min(box[1], y), max(box[2], x), max(box[3], y)
            towns.add(town)
    names = _region_names()
    return {region: Region(names.get((country, region), (region,)), tuple(box), frozenset(towns))
            for region, (box, towns) in held.items()}
