"""What the world map counts (owner, 2026-12-05): the jobs it shows, by country, by town and by job site.
Every open job is counted once a harvest run, at its end (`recount`, `services.harvester`), and kept
(`CountedMap`); the map, its list and an alert's places read what was kept (`services.api.map_routes`). The
page that found the count a run old counted it again until 2026-12-12: 13.6 s for that page at 2.1 million
jobs, and every page that asked in those seconds counted it too."""
from __future__ import annotations

from pymongo.database import Database

from libs.corpus import worldmap
from libs.corpus.freshness import platform_windows
from libs.db import now
from libs.db.models import CorpusJob, CountedMap
from libs.tenant.filters import UserFilters, candidate_conditions


def shown(db: Database, narrow: list[dict]) -> list[dict]:
    """The jobs the map shows, as conditions: those a Jobs page can show anybody, read by its own rule with
    nobody's own filters (`candidate_conditions`: open, read, in the shelf life, not one somebody added for
    themselves), narrowed as asked (`services.api.map_routes.narrowed`)."""
    return [*candidate_conditions(UserFilters(max_age_hours=platform_windows(db).max_age_hours)), *narrow]


def count(db: Database, conditions: list[dict], *, sources: bool = False,
          newest: list[dict] | None = None) -> tuple[
        dict[str, int], list[list[float]], dict[str, list[list]], dict[str, int], list[dict]]:
    """These jobs by country; by town as [x, y, jobs], busiest first; each country's towns by name as [town,
    jobs], busiest first; asked for, by job site; and what `newest` makes of them, the stages giving the
    newest few. One read of them: a search that named 140,000 jobs took 2.9 s to count them and 2.6 s more
    to find its newest in a second read (2026-12-12)."""
    countries: dict[str, int] = {}
    spots: dict[tuple[float, float], int] = {}
    towns: dict[str, list[list]] = {}
    facets = {"towns": [{"$group": {"_id": {"country": "$country", "city": "$city"}, "n": {"$sum": 1}}}],
              **({"sources": [{"$sortByCount": "$source"}]} if sources else {}),
              **({"newest": newest} if newest else {})}
    [made] = db[CorpusJob.COLLECTION].aggregate([{"$match": {"$and": conditions}}, {"$facet": facets}])
    for row in made["towns"]:
        country, town, jobs = row["_id"].get("country"), row["_id"].get("city"), row["n"]
        if country:
            countries[country] = countries.get(country, 0) + jobs
            if town:
                towns.setdefault(country, []).append([town, jobs])
        if (point := worldmap.where(country, town)) is not None:
            spots[point] = spots.get(point, 0) + jobs
    return (countries, [[x, y, jobs] for (x, y), jobs in sorted(spots.items(), key=lambda spot: -spot[1])],
            {code: sorted(named, key=lambda each: (-each[1], each[0])) for code, named in towns.items()},
            {row["_id"]: row["count"] for row in made.get("sources", [])}, made.get("newest", []))


def recount(db: Database) -> CountedMap:
    """Every job the map shows without a search, counted and kept."""
    countries, spots, towns, sources, _ = count(db, shown(db, []), sources=True)
    kept = CountedMap(id="all", counted_at=now(), countries=countries, spots=spots, sources=sources,
                      towns=towns)
    db[CountedMap.COLLECTION].replace_one({"_id": kept.id}, kept.to_doc(), upsert=True)
    return kept
