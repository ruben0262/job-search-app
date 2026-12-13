"""Platform source configuration, de-personalised."""
from __future__ import annotations

import os
from collections.abc import Mapping
from uuid import UUID

from libs import settings
from libs.contracts.config import migrate_config
from libs.corpus.geo import allows, continent_of, country_name, wanted_countries
from services.harvester.fetch import NAV_KEY, REED_KEY
from services.harvester.sources import REGISTRY
from services.harvester.sources.http_apis import APPRENTICESHIPS_KEY, WEB3CAREER_KEY

# Removed 2026-08-04, with the measurement that removed them. Arbeitnow and Remote OK came back as feeds on
# 2026-11-22, no board being asked a word since 2026-11-04. The Muse went on 2026-11-23: its public API
# answers every page with its site's "not found", and its developer page no longer names it.
DEFERRED_SOURCES = ("remotive", "dreamjobs", "consider", "getro", "nofluffjobs_hu", "weworkremotely",
                    "themuse")


# The config key each adapter reads for "how many results".
RESULT_KEYS: dict[str, str] = {
    "justjoinit": "per_page",
    "jobicy": "count",
}

# The company boards (ATS), whose ceiling is a count of boards: the sources that read our list of them, by the
# registry's own mark rather than a list beside it.
ATS_SOURCES: frozenset[str] = frozenset(name for name, source in REGISTRY.items() if source.needs_ats_repo)


# How far back to ask a source, when no user has asked for a window and the operator has set none.
DEFAULT_HARVEST_WINDOW_HOURS = 72

# Sources gated on a credential.
KEY_GATED = {
    "findwork": "FINDWORK_API_KEY",
    "adzuna": "ADZUNA_APP_ID",
    "reed": REED_KEY,
    "nav": NAV_KEY,
    "apprenticeships": APPRENTICESHIPS_KEY,
    "web3career": WEB3CAREER_KEY,
}


# Boards that list one country's jobs alone, each read only while somebody has picked that country, the only
# one whose jobs would be kept (owner, 2026-11-04; `cycle._ingest`). The others list many countries at once.
ONE_COUNTRY = {"reed": "GB", "teachingvacancies": "GB", "platsbanken": "SE", "nav": "NO", "feinaactiva": "ES",
               "profession": "HU", "nofluffjobs": "PL", "justjoinit": "PL", "uradprace": "CZ",
               "arbeitsagentur": "DE", "hzz": "HR", "netempregos": "PT",
               "nhsjobs": "GB", "apprenticeships": "GB", "francetravail": "FR",
               "karriere": "AT", "jobbird": "NL", "ejobs": "RO", "helplavoro": "IT"}


def unread(wanted: frozenset[str] | None, env: Mapping[str, str] | None = None) -> dict[str, str]:
    """The boards a run does not read, each with why, as Admin's sources say it (`cycle`): its key not set, or
    nobody having picked a country it reads. A board not read kept the last thing said of it: Helplavoro and
    HZZ showed a connection's failure days old while nobody picked Italy or Croatia (2026-12-13)."""
    env = env if env is not None else os.environ
    out = {source: f"its key, {name}, is not set" for source, name in KEY_GATED.items() if not env.get(name)}
    for source, code in ONE_COUNTRY.items():
        if not allows(code, wanted):
            out.setdefault(source, f"nobody has picked {country_name(code)}")
    if wanted is not None and not adzuna_countries(wanted):
        out.setdefault("adzuna", "nobody has picked a country it serves")
    return out

# Endpoints and rate limits: genuinely platform-level, lifted from the reference's config.yaml.
PLATFORM_DEFAULTS: dict[str, dict] = {
    "himalayas": {"endpoint": "https://himalayas.app/jobs/api"},
    # RemoteOK rate-limits a burst from one IP; the delay is from the reference and is not a guess.
    "workingnomads": {"endpoint": "https://www.workingnomads.com/api/exposed_jobs/"},
    # The direct-ATS family: every board each run, the longest unasked first, in the run's share of time.
    **{
        ats: {"posted_within_hours": 72, "use_harvested": True, "conditional": True}
        for ats in ("greenhouse", "lever", "smartrecruiters", "breezy", "workday", "teamtailor")
    },
    # Ashby sends a board whole, its jobs' text with it, up to 18 MB: its 1,077 boards read 30 at once peaked
    # at 0.84 GB, of the harvester's 1 GB; 6 at once, 0.38 GB in 35 s (2026-11-23).
    "ashby": {"posted_within_hours": 72, "use_harvested": True, "conditional": True, "concurrency": 6},
    # Recruitee answers a burst from one IP with 429s, and sends its offers' text too: 8 at once, 448 of its
    # 627 boards refused and 1.36 GB; 2 at once, every board in 106 s and 0.17 GB (2026-11-23).
    "recruitee": {"posted_within_hours": 72, "use_harvested": True, "conditional": True, "concurrency": 2},
    # Personio refuses the platform's address as a whole: 30 at once over 2,005 boards had 1,325 of 2,418 asks
    # refused (429), and 8 at once 2,719 of 3,283 (2026-11-23).
    "personio": {"posted_within_hours": 72, "use_harvested": True, "conditional": True, "concurrency": 2},
    # Workable more so: 16 at once got 490 refusals of 555, and then even one at a time was refused for
    # hours (2026-11-02). The harvest asked 30 at once.
    "workable": {"posted_within_hours": 72, "use_harvested": True, "conditional": True, "concurrency": 2},
}


def _from_sections(config: Mapping, field: str) -> list[str]:
    """One repeated field, from wherever a config actually keeps it."""
    stored = config or {}
    values = list(stored.get(field) or [])
    for section in stored.get("sections") or []:
        values += list((section or {}).get(field) or [])
    return values


def union_locations(configs: Mapping[UUID, Mapping]) -> list[str]:
    """Every active user's locations, deduplicated, lowercased. Read as the current places
    (`migrate_config`): a city picked before My search picked countries is its country."""
    locations = {
        str(loc).strip().lower()
        for config in configs.values()
        for loc in _from_sections(migrate_config(dict(config or {})), "locations")
        if str(loc).strip()
    }
    return sorted(locations)


def kept_countries(locations: list[str], *, everywhere: bool) -> frozenset[str] | None:
    """The countries a run reads and keeps jobs in, LinkedIn and every board: those the active accounts picked
    (`union_locations`), in Europe alone unless Admin says every country (`settings.read_everywhere`). `None`
    where nobody picked one, which My search lets nobody do: nothing is narrowed then."""
    wanted = wanted_countries(locations)
    if wanted is None or everywhere:
        return wanted
    return frozenset(code for code in wanted if continent_of(code) == "EU")


def build_source_configs(
    configs: Mapping[UUID, Mapping],
    *,
    env: Mapping[str, str] | None = None,
    freshness: Mapping[str, int] | None = None,
    results: Mapping[str, int] | None = None,
    queries: Mapping[str, int] | None = None,
    everywhere: bool = True,
) -> dict[str, dict]:
    """Platform defaults plus the union-derived filters, for every enabled source."""
    env = env if env is not None else os.environ
    wanted = kept_countries(union_locations(configs), everywhere=everywhere)

    # Every board in `HARVEST_SOURCES`, the one list, which Admin's per-source controls read too, with an
    # adapter here: LinkedIn is a pass of its own. A board needing a key only with it: one that 401s every
    # cycle drowns real failures. Here as a second, hand-kept list until 2026-11-06, which only care kept
    # agreeing, and the key alone switched a board on even once that list had dropped it (Jooble, 2026-08).
    # None that `unread` names: without its key, or while nobody has picked a country it reads.
    left = unread(wanted, env)
    active = [name for name in settings.HARVEST_SOURCES if name in REGISTRY and name not in left]

    # The widest window any active user asked for.
    windows = []
    for stored in configs.values():
        config = stored or {}
        windows.append(int(config.get("posted_within_hours") or 0))
        windows += [int(section.get("posted_within_hours") or 0)
                    for section in config.get("sections") or []]
    max_age = max((window for window in windows if window > 0),
                  default=0) or DEFAULT_HARVEST_WINDOW_HOURS

    out: dict[str, dict] = {}
    for source in active:
        cfg = dict(PLATFORM_DEFAULTS.get(source, {}))
        cfg["enabled"] = True
        _apply_window(cfg, int((freshness or {}).get(source) or 0) or max_age)
        # How deep one query reaches, under whichever key this adapter reads.
        depth = (results or {}).get(source)
        if depth and source in RESULT_KEYS:
            cfg[RESULT_KEYS[source]] = int(depth)
        if source == "adzuna":
            cfg["countries"] = adzuna_countries(wanted)
            # `queries_per_cycle`, not `results_per_query`: this is how many calls the source may make,
            # which is what the free tier meters.
            if max_queries := (queries or {}).get("adzuna"):
                cfg["max_queries"] = int(max_queries)
        out[source] = cfg
    return out


def _apply_window(cfg: dict, window: int) -> None:
    """One harvest window, under every key an adapter might read it as."""
    cfg["max_age_hours"] = window
    # `ats.JobFilter` prefers `posted_within_hours`, and PLATFORM_DEFAULTS silently outranked this.
    if "posted_within_hours" in cfg:
        cfg["posted_within_hours"] = window


def adzuna_countries(wanted: frozenset[str] | None) -> list[str]:
    """The Adzuna country codes of the countries read (`kept_countries`).

    `libs.corpus.geo` is the one place that turns a place into countries, and it is reused here
    rather than restated: a second mapping is the defect this project ships most often. Adzuna
    serves a subset, so the result is intersected with what the vendor answers for.
    """
    from services.harvester.sources.http_apis import ADZUNA_COUNTRIES  # noqa: PLC0415

    return sorted({code.lower() for code in wanted or ()} & ADZUNA_COUNTRIES)
