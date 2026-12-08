"""Build the world map's outlines: `libs/corpus/world.json`.

    .venv/bin/python scripts/build_map.py

`world.json` is what the site's map draws (owner, 2026-12-05): every country's outline from Natural Earth's
1:50m countries (naturalearthdata.com, public domain), put on the map by `libs.corpus.worldmap.project`
and drawn no closer than `TOLERANCE` units, an SVG path a canvas draws as it is, and again no closer than
`FAR` for the world's view (`far`); with its code, its name as the site gives it and its continent
(`countries.tsv`), the point its name is written at (Natural Earth's),
and the box a tap on it zooms to, round its main land and what lies by it (France without French Guiana).
The views a continent zooms to are boxes of latitude and longitude (`VIEWS`), each with its name as the site
gives it (`geo.CONTINENTS`): Russia's whole outline would make Europe a corner of its own view. The lines of
latitude and longitude every 15 degrees are the map's grid.

Where each town lies is `towns.tsv.gz`, written by `scripts/build_places.py` with the towns' names.

Run again only to take newer data; the file it writes is committed.
"""
from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from libs.corpus.geo import CONTINENTS, _countries
from libs.corpus.worldmap import HEIGHT, WIDTH, WORLD_FILE, project

SHAPES = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
          "ne_50m_admin_0_countries.geojson")
# How close an outline is drawn, in units of the map: 0.2 is a pixel and a half at Europe's view on a laptop.
TOLERANCE = 0.2
# How close it is drawn as the world's view lights each continent's coast (`far`, `IntelMap.edges`): under two
# pixels there on a laptop, inside a line five wide, with a sixth of the points (2026-12-07: the fine outlines
# were 80 ms on a slowed phone as the map opened). A ring smaller than `SPECK` square units is not seen there.
FAR = 1.5
SPECK = 1.0
# What a continent's button zooms to: south, west, north, east. Every continent of `geo.CONTINENTS` with jobs.
VIEWS = {"EU": (34, -25, 71.5, 45), "AS": (-11, 25, 56, 150), "AF": (-36, -20, 38, 53),
         "NA": (7, -170, 72, -50), "SA": (-56, -82, 13, -34), "OC": (-48, 110, 0, 180)}


def _simplify(points: list[tuple[float, float]], tolerance: float = TOLERANCE) -> list[tuple[float, float]]:
    """Douglas and Peucker's: the points an outline cannot lose without moving more than `tolerance`."""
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
        if far > tolerance:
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
    coarse = [ring for ring in (_simplify(ring, FAR) for ring in rings)
              if len(ring) >= 4 and _area(ring) > SPECK]
    return {"id": code, "name": _countries()[code][1] if code else "",
            "continent": _countries()[code][0] if code else "",
            "label": list(project(props["LABEL_Y"], props["LABEL_X"])),
            "box": [round(value, 1) for value in
                    _box([ring for ring in rings if _overlaps(_box([ring]), spread)])],
            "path": path, "far": "".join(map(_path, coarse or rings[:1]))}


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
            held["far"] += country["far"]
    assert set(VIEWS) == set(CONTINENTS) - {"AN"}, "a continent with no view, or a view of none"
    continents = [{"id": code, "name": CONTINENTS[code],
                   "box": [*project(north, west), *project(south, east)]}
                  for code, (south, west, north, east) in VIEWS.items()]
    world = {"width": WIDTH, "height": HEIGHT, "continents": continents,
             "grid": {"x": [project(0, lon)[0] for lon in range(-165, 180, 15)],
                      "y": [project(lat, 0)[1] for lat in range(-45, 85, 15)]},
             "countries": sorted(joined.values(), key=lambda country: country["id"])}
    WORLD_FILE.write_text(json.dumps(world, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"{len(world['countries'])} countries, {WORLD_FILE.stat().st_size:,} bytes -> {WORLD_FILE}")


if __name__ == "__main__":
    main()
