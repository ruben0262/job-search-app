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

WIDTH = 1000.0
NORTH, SOUTH = 84.0, -56.0
WORLD_FILE = Path(__file__).with_name("world.json")
TOWNS_FILE = Path(__file__).with_name("towns.tsv.gz")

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
def where(country: str | None, town: str | None) -> tuple[float, float] | None:
    """A town's point on the map, or None for a town GeoNames does not list under that name in that country,
    or none given. Every town `geo.posting_place` gives a posting is one (`tests/test_map.py`)."""
    if not (country and town):
        return None
    text, starts = _towns()
    wanted = f"{country}\t{town}\t".encode()

    def key(line: int) -> bytes:
        return text[starts[line]:starts[line] + len(wanted)]

    line = bisect_left(range(len(starts)), wanted, key=key)
    if line < len(starts) and key(line) == wanted:
        _, _, lat, lon = text[starts[line]:text.index(b"\n", starts[line])].decode().split("\t")
        return project(float(lat), float(lon))
    return None
