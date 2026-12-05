"""Build the world map's data: `libs/corpus/world.json` and `libs/corpus/towns.tsv.gz`.

    .venv/bin/python scripts/build_map.py

`world.json` is what the site's map draws (owner, 2026-12-05): every country's outline from Natural Earth's
1:50m countries (naturalearthdata.com, public domain), put on the map by `libs.corpus.worldmap.project`
and drawn no closer than `TOLERANCE` units, an SVG path a canvas draws as it is; with its code, its name as
the site gives it and its continent (`countries.tsv`), the point its name is written at (Natural Earth's),
and the box a tap on it zooms to, round its main land and what lies by it (France without French Guiana).
The views a continent zooms to are boxes of latitude and longitude (`VIEWS`), each with its name as the site
gives it (`geo.CONTINENTS`): Russia's whole outline would make Europe a corner of its own view. The lines of
latitude and longitude every 15 degrees are the map's grid.

`towns.tsv.gz` is where each town a posting can be in lies (`country<TAB>town<TAB>lat<TAB>lon`, in byte
order, for `worldmap.where` to halve): GeoNames' towns of 5,000 people and more (geonames.org, CC BY 4.0),
the largest of a name in its country, and each town of `CITIES` under the name the site gives it, as
`scripts/build_places.py` names it in `places.tsv.gz`.

Run again only to take newer data; the files it writes are committed.
"""
from __future__ import annotations

import gzip
import io
import itertools
import json
import sys
import zipfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from libs.corpus.geo import CITIES, CONTINENTS, _countries, _fold
from libs.corpus.worldmap import HEIGHT, TOWNS_FILE, WIDTH, WORLD_FILE, project

SHAPES = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
          "ne_50m_admin_0_countries.geojson")
TOWNS = "https://download.geonames.org/export/dump/cities5000.zip"
# How close an outline is drawn, in units of the map: 0.2 is a pixel and a half at Europe's view on a laptop.
TOLERANCE = 0.2
# What a continent's button zooms to: south, west, north, east. Every continent of `geo.CONTINENTS` with jobs.
VIEWS = {"EU": (34, -25, 71.5, 45), "AS": (-11, 25, 56, 150), "AF": (-36, -20, 38, 53),
         "NA": (7, -170, 72, -50), "SA": (-56, -82, 13, -34), "OC": (-48, 110, 0, 180)}


def _simplify(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Douglas and Peucker's: the points an outline cannot lose without moving more than `TOLERANCE`."""
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        (x1, y1), (x2, y2) = points[first], points[last]
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        far, at = 0.0, 0
        for index in range(first + 1, last):
            x, y = points[index]
            gap = (abs((y2 - y1) * x - (x2 - x1) * y + x2 * y1 - y2 * x1) / length if length
                   else ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5)
            if gap > far:
                far, at = gap, index
        if far > TOLERANCE:
            keep[at] = True
            stack += [(first, at), (at, last)]
    return [point for point, kept in zip(points, keep, strict=True) if kept]


def _area(ring: list[tuple[float, float]]) -> float:
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in itertools.pairwise([*ring, ring[0]]))) / 2


def _number(tenths: int) -> str:
    """A tenth of a unit as a path writes it shortest: "-.4", "12.5", "3"."""
    text = f"{tenths / 10:g}"
    return text.replace("0.", ".", 1) if text.startswith(("0.", "-0.")) else text


def _path(ring: list[tuple[float, float]]) -> str:
    """A ring as an SVG path: its first point, then each step from the one before, shorter to send."""
    points = [(round(x * 10), round(y * 10)) for x, y in ring[:-1]]
    steps = "".join(("" if step.startswith("-") else " ") + step
                    for (x0, y0), (x1, y1) in itertools.pairwise(points)
                    for step in (_number(x1 - x0), _number(y1 - y0)))
    return f"M{_number(points[0][0])} {_number(points[0][1])}l{steps.lstrip()}z"


def _box(rings: list[list[tuple[float, float]]]) -> list[float]:
    xs = [x for ring in rings for x, _ in ring]
    ys = [y for ring in rings for _, y in ring]
    return [min(xs), min(ys), max(xs), max(ys)]


def _overlaps(box: list[float], near: list[float]) -> bool:
    return box[0] <= near[2] and near[0] <= box[2] and box[1] <= near[3] and near[1] <= box[3]


def _country(feature: dict) -> dict | None:
    props = feature["properties"]
    code = props.get("ISO_A2_EH") or props.get("ISO_A2")
    code = code if code in _countries() else ""
    if code == "AQ":
        return None
    geometry = feature["geometry"]
    polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    rings = []
    for polygon in polygons:
        ring = _simplify([project(lat, lon) for lon, lat in polygon[0]])
        if len(ring) >= 4:
            rings.append(ring)
    if not rings:
        return None
    rings.sort(key=_area, reverse=True)
    # The rest dropped where smaller than a speck, but a country's main land always kept.
    rings = rings[:1] + [ring for ring in rings[1:] if _area(ring) > 0.02]
    main = _box(rings[:1])
    spread = [main[0] - (main[2] - main[0]) / 2, main[1] - (main[3] - main[1]) / 2,
              main[2] + (main[2] - main[0]) / 2, main[3] + (main[3] - main[1]) / 2]
    path = "".join(map(_path, rings))
    return {"id": code, "name": _countries()[code][1] if code else "",
            "continent": _countries()[code][0] if code else "",
            "label": list(project(props["LABEL_Y"], props["LABEL_X"])),
            "box": [round(value, 1) for value in
                    _box([ring for ring in rings if _overlaps(_box([ring]), spread)])],
            "path": path}


def main() -> None:
    def fetch(url: str) -> bytes:
        return httpx.get(url, timeout=180, follow_redirects=True).raise_for_status().content

    countries = [found for found in map(_country, json.loads(fetch(SHAPES))["features"]) if found]
    # The countries Natural Earth draws in parts of their own (Norway's Svalbard, France's islands) are one.
    joined: dict[str, dict] = {}
    for country in countries:
        held = joined.get(country["id"]) if country["id"] else None
        if held is None:
            joined[country["id"] or f"-{len(joined)}"] = country
        else:
            held["path"] += country["path"]
    assert set(VIEWS) == set(CONTINENTS) - {"AN"}, "a continent with no view, or a view of none"
    continents = [{"id": code, "name": CONTINENTS[code],
                   "box": [*project(north, west), *project(south, east)]}
                  for code, (south, west, north, east) in VIEWS.items()]
    world = {"width": WIDTH, "height": HEIGHT, "continents": continents,
             "grid": {"x": [project(0, lon)[0] for lon in range(-165, 180, 15)],
                      "y": [project(lat, 0)[1] for lat in range(-45, 85, 15)]},
             "countries": sorted(joined.values(), key=lambda country: country["id"])}
    WORLD_FILE.write_text(json.dumps(world, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")

    best: dict[tuple[str, str], tuple[int, float, float]] = {}
    named: dict[tuple[str, str], tuple[int, float, float]] = {}
    with zipfile.ZipFile(io.BytesIO(fetch(TOWNS))) as archive:
        for line in archive.read("cities5000.txt").decode().splitlines():
            row = line.split("\t")
            code, people, lat, lon = row[8], int(row[14] or 0), float(row[4]), float(row[5])
            if best.get((code, row[1]), (-1,))[0] < people:
                best[(code, row[1])] = (people, lat, lon)
            for name in {row[1], row[2], *row[3].split(",")}:
                if name and named.get((code, _fold(name)), (-1,))[0] < people:
                    named[(code, _fold(name))] = (people, lat, lon)
    for place in CITIES.values():
        (code,) = place.countries
        found = named.get((code, _fold(place.label)))
        if found is None:
            raise SystemExit(f"{place.label} is not a town of {code} in cities5000")
        best[(code, place.label)] = found
    lines = sorted((f"{code}\t{town}\t{lat:.2f}\t{lon:.2f}\n".encode() for (code, town), (_, lat, lon) in
                    best.items() if "\t" not in town))
    TOWNS_FILE.write_bytes(gzip.compress(b"".join(lines), compresslevel=9, mtime=0))
    print(f"{len(world['countries'])} countries, {WORLD_FILE.stat().st_size:,} bytes -> {WORLD_FILE}")
    print(f"{len(lines):,} towns, {TOWNS_FILE.stat().st_size:,} bytes -> {TOWNS_FILE}")


if __name__ == "__main__":
    main()
