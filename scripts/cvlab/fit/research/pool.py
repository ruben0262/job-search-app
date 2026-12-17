"""The fourth held-out set's postings, pooled: each person's are drawn by several ways of finding their jobs
at once, so that no one way picks the postings it is then judged on (owner, 2026-12-16: jobs their skills fit
under another title, and jobs written in another language than their documents, scored low, and the first
three sets could not show it: every posting in them came from the person's own search words, ten of eighteen
with the word in the title, in the language of their documents).

    PYTHONPATH=. python -m scripts.cvlab.fit.research.pool texts [name,...]  # what the `embed` way reads
    PYTHONPATH=. python -m scripts.cvlab.fit.research.pool draw [name,...]   # out/fit/fresh4/draw.json
    PYTHONPATH=. python -m scripts.cvlab.fit.research.pool freeze            # pairs.jsonl, postings.jsonl

`FIT_SET=fresh5` draws a later set the same way, from its own folder (`out/fit/fresh5`).

**From where.** The postings the site would list for the person's places and languages
(`candidate_conditions`), whatever their words: open, read whole, in a country and a language they ticked.

**By what** (`WAYS`, a few from each, in turn, one posting per company and title):

- `site-title`, `site-text`: their own search words in the title, or only in the text, at random: the first
  three sets' draw.
- `live`: the best by the score the site runs.
- `esco`: the best by the occupation a title names in ESCO, the EU's list, against the occupations their
  documents name, in any language.
- `embed`: the best by an embedder (`embedder.rank`: everything they gave and the posting, each as one text;
  the fifth set has it, the fourth was drawn before an embedder was measured); a person drawn without it is
  given its picks by a second `draw`, which only ever adds.
- `random`: any of them, at random.

Each seeded by the person's name, so a rerun on the same corpus draws the same ones. What every way would have
picked is kept with the pair (`by`), so a way's own picks can be told from the others'.
"""

from __future__ import annotations

import json
import os
import pickle
import random
import sys

from libs import fit
from scripts.cvlab.fit.build import FIT, config, group, read_jsonl
from scripts.cvlab.fit.research import harness as h
from scripts.cvlab.fit.research.variants import kinds_of, name_of

# The set being drawn: its people's searches (`people-*.json`) and its draw are kept in a folder of its own.
OUT = FIT.parent / "out" / "fit" / os.environ.get("FIT_SET", "fresh4")
# How many each way gives a person, in this order, one at a time in turn until each has given its share.
WAYS = {"site-title": 3, "site-text": 2, "live": 5, "esco": 5, "embed": 4, "random": 3}
# How far down its own list a way is read for a posting no other way has given.
DEPTH = 60
FIELDS = ("title", "company", "location", "country", "language", "workplace", "source", "url",
          "first_seen_at", "posted_at")


def specs() -> dict[str, dict]:
    """What each new person would type into My search, as their writers gave it."""
    found: dict[str, dict] = {}
    for path in sorted(OUT.glob("people-*.json")):
        found |= json.loads(path.read_text(encoding="utf-8"))
    return found


def candidates(db, spec: dict) -> list[dict]:
    """Every posting the site would list for their places and languages, whatever their words."""
    from libs.corpus.freshness import platform_windows  # noqa: PLC0415
    from libs.tenant.filters import UserFilters, candidate_conditions  # noqa: PLC0415

    filters = UserFilters.from_config(config(spec), max_age_hours=platform_windows(db).max_age_hours)
    return list(db.corpus.find({"$and": candidate_conditions(filters)}, dict.fromkeys(FIELDS, 1),
                               sort=[("_id", 1)]))


def _texts(db, ids: list[int]) -> dict[int, str]:
    """Each posting's text, from where it is kept (`libs.corpus.texts`), or from inside the posting where the
    local copy still holds it there: half of it does, rows no re-read has reached (2026-12-16)."""
    from libs.corpus.texts import texts  # noqa: PLC0415

    out: dict[int, str] = {}
    for start in range(0, len(ids), 2000):
        some = ids[start:start + 2000]
        out |= {row["_id"]: row["description"] for row in db.corpus.find(
            {"_id": {"$in": some}, "description": {"$type": "string"}}, {"description": 1})}
        out |= texts(db, some)
    return out


def features(db, rows: list[dict]) -> dict[int, dict]:
    """`libs.fit.job` for each posting, kept on disk: three people read the same country's."""
    path = OUT / "features.pickle"
    kept: dict[int, dict] = pickle.loads(path.read_bytes()) if path.exists() else {}  # noqa: S301 - our own file
    missing = [row for row in rows if row["_id"] not in kept]
    if missing:
        text = _texts(db, [row["_id"] for row in missing])
        for row in missing:
            kept[row["_id"]] = fit.job(row["title"], text.get(row["_id"]), row.get("language"))
        path.write_bytes(pickle.dumps(kept))
    return {row["_id"]: kept[row["_id"]] for row in rows}


def by_live(made: dict, feats: dict[int, dict]) -> dict[int, float]:
    """The score the site runs, for every candidate."""
    model = fit.model()
    weights = [model["weights"][name] for name in fit.SIGNALS] + [model["weights"]["const"]]
    arrays = fit._arrays(made)
    out = {}
    for job, each in feats.items():
        raw = h.raw_of(weights, h.py_signals(made, each, arrays))
        value = h.stepped(model["steps"], raw) + 1e-3 * raw
        barred = (any(not set(alt) & set(made["has"]) for alt in each["req"]) or each["staff"]
                  or (each["student"] and not made["student"]))
        out[job] = min(value, fit.CEILING) if barred else value
    return out


def by_site(spec: dict, rows: list[dict], text: dict[int, str]) -> tuple[list[int], list[int]]:
    """Their own words in the title, and only in the text: the postings their list holds today."""
    from libs.corpus.words import words_in  # noqa: PLC0415
    from libs.matching import found, green_words, pattern  # noqa: PLC0415

    words = green_words(config(spec))
    regex = pattern(words)
    titled, in_text = [], []
    for row in rows:
        if words_in(row["title"], words):
            titled.append(row["_id"])
        elif found(regex, text.get(row["_id"])):
            in_text.append(row["_id"])
    return titled, in_text


def draw(db, name: str, spec: dict, *, before: list[dict]) -> list[dict]:
    """This person's pairs: what `before` holds already, and what each way adds to it."""
    rows = candidates(db, spec)
    by_id = {row["_id"]: row for row in rows}
    feats = features(db, rows)
    made = fit.person(kinds_of(name), name_of(name))
    seed = random.Random(f"fit4-{name}")  # noqa: S311 - a seeded draw, not a secret
    text = _texts(db, list(by_id))
    titled, in_text = by_site(spec, rows, text)
    orders: dict[str, list[int]] = {
        "site-title": seed.sample(titled, len(titled)), "site-text": seed.sample(in_text, len(in_text)),
        "random": seed.sample(sorted(by_id), len(by_id)),
    }
    live = by_live(made, feats)
    orders["live"] = sorted(live, key=lambda job: (-live[job], job))
    for way, module in (("esco", "esco"), ("embed", "embedder")):
        try:
            ranker = __import__(f"scripts.cvlab.fit.research.{module}", fromlist=["rank"]).rank
        except (ImportError, AttributeError) as error:
            print(f"  {way}: not drawn ({error})")
            continue
        scored = ranker(name, spec, rows, text)
        if scored:
            orders[way] = sorted(scored, key=lambda job: (-scored[job], job))
    # A person who reads two languages is drawn from both by every way, two postings in the first they named
    # (their country's) to one in the other: left to itself a way gave a Pole with an English CV one Polish
    # posting in thirteen, and the set is there to show the other twelve.
    if len(spec["languages"]) > 1:
        local = spec["languages"][0]
        orders = {way: _mixed(order, lambda job: by_id[job].get("language") == local)
                  for way, order in orders.items()}
    chosen = {pair["job"]: pair for pair in before}
    groups = {group(by_id[job]) if job in by_id else None for job in chosen}
    given = {way: sum(pair["drawn"] == way for pair in before) for way in WAYS}
    at = dict.fromkeys(WAYS, 0)
    moving = True
    while moving:
        moving = False
        for way, share in WAYS.items():
            order = orders.get(way) or []
            while given[way] < share and at[way] < min(len(order), DEPTH if way in ("live", "esco", "embed")
                                                        else len(order)):
                job = order[at[way]]
                at[way] += 1
                if job not in chosen and group(by_id[job]) not in groups:
                    chosen[job] = {"person": name, "job": job, "drawn": way}
                    groups.add(group(by_id[job]))
                    given[way] += 1
                    moving = True
                    break
    top = {way: set(order[:10]) for way, order in orders.items() if way in ("live", "esco", "embed")}
    for job, pair in chosen.items():
        pair["by"] = sorted(way for way, best in top.items() if job in best)
    print(f"{name:20s} from {len(rows):5d} ({len(titled)} titled, {len(in_text)} in the text)  "
          f"drawn {len(chosen)}: {given}")
    return list(chosen.values())


def _mixed(order: list[int], local) -> list[int]:
    """`order` with two postings in the local language to one in another, each kind in the order it had."""
    here, there = [job for job in order if local(job)], [job for job in order if not local(job)]
    out: list[int] = []
    while here or there:
        out += here[:2] + there[:1]
        here, there = here[2:], there[1:]
    return out


def main(command: str, names: list[str] | None = None) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "draw.json"
    drawn: dict[str, list[dict]] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if command == "draw":
        from libs.db import database  # noqa: PLC0415

        db = database()
        for name, spec in specs().items():
            if not names or name in names:
                drawn[name] = draw(db, name, spec, before=drawn.get(name, []))
        path.write_text(json.dumps(drawn, ensure_ascii=False, indent=1), encoding="utf-8")
    elif command == "texts":
        # What the `embed` way reads: each of these people and every candidate of theirs as one text, for
        # `embed_run.py` (the folder `embedder.POOL`).
        from libs.db import database  # noqa: PLC0415
        from scripts.cvlab.fit.research import embedder  # noqa: PLC0415

        db, units = database(), {}
        for name, spec in specs().items():
            if names and name not in names:
                continue
            rows = candidates(db, spec)
            text = _texts(db, [row["_id"] for row in rows])
            mine = embedder.person_units(kinds_of(name), name_of(name))["doc"]
            units[embedder.key(mine)] = mine
            for row in rows:
                doc = embedder.job_units({"title": row["title"], "description": text.get(row["_id"])})["doc"]
                units[embedder.key(doc)] = doc
        embedder.POOL.mkdir(parents=True, exist_ok=True)
        (embedder.POOL / "texts.jsonl").write_text("".join(
            json.dumps({"id": key, "text": doc, "kind": "doc"}, ensure_ascii=False) + "\n"
            for key, doc in units.items()), encoding="utf-8")
        print(f"{len(units)} texts in {embedder.POOL}")
    elif command == "freeze":
        from libs.db import database  # noqa: PLC0415

        db = database()
        postings = {row["id"]: row for row in read_jsonl(FIT / "postings.jsonl")}
        pairs = read_jsonl(FIT / "pairs.jsonl")
        have = {(pair["person"], pair["job"]) for pair in pairs}
        new = [pair for each in drawn.values() for pair in each if (pair["person"], pair["job"]) not in have]
        ids = sorted({pair["job"] for pair in new} - set(postings))
        text = _texts(db, ids)
        for row in db.corpus.find({"_id": {"$in": ids}}, dict.fromkeys(FIELDS, 1)):
            value = {field: row.get(field) for field in FIELDS}
            postings[row["_id"]] = {"id": row["_id"], "group": group(row), **{
                field: each.isoformat() if hasattr(each, "isoformat") else each
                for field, each in value.items()},
                "description": text.get(row["_id"])}
        _write(FIT / "postings.jsonl", [_ordered(postings[key]) for key in sorted(postings)])
        _write(FIT / "pairs.jsonl", pairs + new)
        print(f"{len(new)} new pairs, {len(ids)} new postings; {len(pairs) + len(new)} pairs in all")


def _ordered(row: dict) -> dict:
    """A posting's fields in the order the first sets wrote them, its text before its dates."""
    first = ("id", "group", "title", "company", "location", "country", "language", "workplace", "source",
             "url", "description", "first_seen_at", "posted_at")
    return {key: row.get(key) for key in first}


def _write(path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2].split(",") if len(sys.argv) > 2 else None)
