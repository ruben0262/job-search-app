"""A small model taught from the readers' marks and run on our own machine, never a call (owner, 2026-12-16:
"is there a way to train a local modal or to host one ... small and accurate"). The published recipe (Malt,
arXiv 2601.10321) at the size of this bench: the sentence model stays as it is, each pair becomes numbers that
say how the posting's lines sit against the person's lines (`measures`), and a small model learns the readers'
marks from them and from the score's own signals.

Three learners, each set before anything was read and none tuned on the held-out people: least squares over
every number (`linear`), small trees added one at a time (`trees`), and a net of one hidden layer, five of
them averaged (`net`). Beside them the candidate they must beat: the rules-only profile read five letters a
word (`lang.py`) with the sentence model's two signals, weighed by least squares as every candidate before.

    PYTHONPATH=. python -m scripts.cvlab.fit.research.taught held     # the people nothing was chosen on
    PYTHONPATH=. python -m scripts.cvlab.fit.research.taught seen     # the 63, one person left out at a time
    PYTHONPATH=. python -m scripts.cvlab.fit.research.taught curve    # what each further person teaches
"""

from __future__ import annotations

import json
import statistics
import sys

import numpy as np

from scripts.cvlab.fit.research import embedder as model
from scripts.cvlab.fit.research import harness as h
from scripts.cvlab.fit.research import lang, v5

WORLD, READING = "mine+other", "s5"
# Which of `measures` the candidate before read: the title against their role lines, and its lines covered.
BEFORE = (0, 1)
FOLDS, DRAWS, SIZES = 5, 8, (8, 16, 32, 48)


def measures(job: dict, person: dict) -> list[float]:
    """One pair as numbers: how the posting's title and lines sit against their role lines and their lines."""
    none, has = np.zeros((1, 1)), {name: len(each[name]) for each in (job, person) for name in each}
    lines = job["lines"] @ person["lines"].T if has["lines"] and len(job["lines"]) else none
    best, theirs = lines.max(axis=1), np.sort(lines.max(axis=0))[::-1]
    title = np.sort((job["title"] @ person["lines"].T).ravel())[::-1] if has["lines"] else np.zeros(1)
    roles = job["title"] @ person["roles"].T if has["roles"] else none
    asked = person["roles"] @ job["lines"].T if has["roles"] and len(job["lines"]) else none
    return [
        float(roles.max()), float(best.mean()),  # `etitle` and `ecover`, as `embedder.signals` reads them
        float((job["doc"] @ person["doc"].T).max()),
        float(best.std()), float(best.min()), float(best.max()),
        *(float(each) for each in np.quantile(best, (0.1, 0.25, 0.5, 0.75, 0.9))),
        float(np.sort(lines, axis=1)[:, -3:].mean()),  # each line of the posting's: their three closest
        float(theirs[:5].mean()), float(theirs[:15].mean()), float(theirs.mean()),
        float(title[0]), float(title[:3].mean()), float(title[:10].mean()),
        float(roles.mean()), float(asked.max()), float(asked.max(axis=1).mean()),
        float((job["title"] @ person["doc"].T).max()),
        float((person["roles"] @ job["doc"].T).max(initial=0.0)),
    ]


def units(name: str) -> dict:
    return model.person_units(v5.kinds_of(name), v5.name_of(name))


def standing(people: dict, jobs: dict, languages: dict) -> dict:
    """Every pair's measures against that person's usual for postings of the language (`embedder.standing`).
    """
    out, ids = {}, list(jobs)
    groups: dict = {}
    for place, job in enumerate(ids):
        groups.setdefault(languages.get(job), []).append(place)
    for name, person in people.items():
        table = np.array([measures(jobs[job], person) for job in ids])
        for some in groups.values():
            among = table[some] if len(some) >= model.FEW else table
            spread = among.std(axis=0)
            table[some] = (table[some] - among.mean(axis=0)) / np.where(spread > 0, spread, 1.0)
        out.update({(name, job): table[place] for place, job in enumerate(ids)})
    return out


def pairs(bench, names: list[str]) -> tuple[dict, dict, object]:
    """Every pair of `names`: the candidate before's signals, every number a learner reads, the ceiling rule.
    """
    with lang.read_as(READING):
        rules, made, feats = bench.of(names, WORLD)
    found = standing({name: model.read(units(name)) for name in names},
                     {job: model.read(model.job_units(row)) for job, row in bench.postings.items()},
                     {job: row.get("language") for job, row in bench.postings.items()})
    before = {key: [*xs, *(float(found[key][at]) for at in BEFORE)] for key, xs in rules.items()}
    return before, {key: [*xs, *map(float, found[key])] for key, xs in rules.items()}, v5.capped(made, feats)


# ── the learners: each is given rows and marks, and returns what reads rows ─────────────────────────────────

def linear(x: np.ndarray, y: np.ndarray, penalty: float = h.PENALTY):
    mean, spread = x.mean(axis=0), np.where(x.std(axis=0) > 0, x.std(axis=0), 1.0)
    rows = (x - mean) / spread
    w = np.linalg.solve(rows.T @ rows + penalty * np.eye(rows.shape[1]), rows.T @ (y - y.mean()))
    return lambda new: ((new - mean) / spread) @ w + y.mean()


def trees(x: np.ndarray, y: np.ndarray, *, rounds: int = 300, rate: float = 0.05, depth: int = 3,
          leaf: int = 15, bins: int = 24, share: float = 0.7):
    """Small trees added one at a time, each on what the ones before left over, on 70% of the rows."""
    rng = np.random.default_rng(0)
    edges = [np.unique(np.quantile(column, np.linspace(0, 1, bins + 1)[1:-1])) for column in x.T]

    def binned(rows):
        return np.stack([np.searchsorted(edge, column, side="right")
                         for edge, column in zip(edges, rows.T, strict=True)], axis=1)

    def grow(b, r, deep):
        if not deep or len(r) < 2 * leaf:
            return float(r.mean()) if len(r) else 0.0
        best, total, n = None, r.sum(), len(r)
        for at, edge in enumerate(edges):
            if not len(edge):
                continue
            sums = np.bincount(b[:, at], weights=r, minlength=len(edge) + 1).cumsum()[:-1]
            counts = np.bincount(b[:, at], minlength=len(edge) + 1).cumsum()[:-1]
            fine = (counts >= leaf) & (n - counts >= leaf)
            if fine.any():
                gain = np.where(fine, sums ** 2 / np.maximum(counts, 1)
                                + (total - sums) ** 2 / np.maximum(n - counts, 1), -np.inf)
                cut = int(gain.argmax())
                if best is None or gain[cut] > best[0]:
                    best = (float(gain[cut]), at, cut)
        if best is None:
            return float(r.mean())
        _, at, cut = best
        low = b[:, at] <= cut
        return at, cut, grow(b[low], r[low], deep - 1), grow(b[~low], r[~low], deep - 1)

    def read(tree, b):
        if not isinstance(tree, tuple):
            return np.full(len(b), tree)
        at, cut, low, high = tree
        under, out = b[:, at] <= cut, np.empty(len(b))
        out[under], out[~under] = read(low, b[under]), read(high, b[~under])
        return out

    b, said, grown = binned(x), np.full(len(y), y.mean()), []
    for _ in range(rounds):
        some = rng.random(len(y)) < share
        grown.append(grow(b[some], (y - said)[some], depth))
        said += rate * read(grown[-1], b)
    return lambda new: y.mean() + rate * sum(read(tree, binned(new)) for tree in grown)


def net(x: np.ndarray, y: np.ndarray, *, hidden: int = 16, decay: float = 0.01, steps: int = 600,
        rate: float = 0.01, copies: int = 5):
    """One hidden layer, five of them from different starts, averaged."""
    mean, spread = x.mean(axis=0), np.where(x.std(axis=0) > 0, x.std(axis=0), 1.0)
    rows, target, made = (x - mean) / spread, y - y.mean(), []
    for seed in range(copies):
        rng = np.random.default_rng(seed)
        p = [rng.normal(0, rows.shape[1] ** -0.5, (rows.shape[1], hidden)), np.zeros(hidden),
             rng.normal(0, hidden ** -0.5, hidden), np.zeros(1)]
        m, v = [np.zeros_like(each) for each in p], [np.zeros_like(each) for each in p]
        for step in range(1, steps + 1):
            inner = np.tanh(rows @ p[0] + p[1])
            miss = (inner @ p[2] + p[3] - target) / len(target)
            back = np.outer(miss, p[2]) * (1 - inner ** 2)
            slopes = [rows.T @ back + decay * p[0], back.sum(axis=0), inner.T @ miss + decay * p[2],
                      np.array([miss.sum()])]
            for at, slope in enumerate(slopes):  # Adam
                m[at] = 0.9 * m[at] + 0.1 * slope
                v[at] = 0.999 * v[at] + 0.001 * slope ** 2
                size = np.sqrt(v[at] / (1 - 0.999 ** step)) + 1e-8
                p[at] = p[at] - rate * (m[at] / (1 - 0.9 ** step)) / size
        made.append(p)
    return lambda new: y.mean() + np.mean(
        [np.tanh(((new - mean) / spread) @ p[0] + p[1]) @ p[2] + p[3] for p in made], axis=0)


LEARNERS = {"linear": linear, "trees": trees, "net": net}


# ── judged ──────────────────────────────────────────────────────────────────────────────────────────────

def taught(x: dict, bench, train: list, judged: list, *, learner, post, steps: bool = False) -> dict:
    """`judged` pairs scored by a learner taught on `train` pairs. With `steps`, what it says is shown as the
    mark readers gave at that place (`harness.by_rank`), the places taken from pairs it was not taught on."""
    truth = bench.data.truth
    rows, marks = np.array([x[key] for key in train]), np.array([truth[key] for key in train])
    reads = learner(rows, marks)
    said = reads(np.array([x[key] for key in judged]))
    if steps:
        people = sorted({key[0] for key in train})
        apart = np.empty(len(train))
        for fold in range(FOLDS):
            out = np.array([people.index(key[0]) % FOLDS == fold for key in train])
            apart[out] = learner(rows[~out], marks[~out])(rows[out])
        ladder = h.by_rank(list(apart), list(marks))
        said = [h.stepped(ladder, raw) + 1e-3 * raw for raw in said]
    return {key: post(key, float(min(10.0, max(1.0, value))), x[key])
            for key, value in zip(judged, said, strict=True)}


def apart_from(x: dict, bench, train_names, judged_names) -> tuple[list, list]:
    """The pairs to teach on and to judge, no posting of a judged person's (or a copy of one) taught on."""
    judged = [key for key in x if key[0] in judged_names]
    classes = {bench.copy[key[1]] for key in judged}
    return [key for key in x if key[0] in train_names and bench.copy[key[1]] not in classes], judged


def held() -> None:
    bench = v5.Bench()
    twins = sorted({name for name, _ in bench.twin})
    before, wide, post = pairs(bench, [*v5.SEEN, *twins, *v5.FRESH4])
    base = h.holdout(before, bench.data, [*v5.SEEN, *twins], v5.FRESH4, post=post)
    h.absolute("before (rules + two signals)", base, bench.truth, v5.FRESH4)
    train, judged = apart_from(wide, bench, [*v5.SEEN, *twins], v5.FRESH4)
    print(f"taught on {len(train)} pairs of {len({key[0] for key in train})} people, "
          f"{len(next(iter(wide.values())))} numbers a pair; judged on {len(judged)}")
    for name, learner in LEARNERS.items():
        scored = taught(wide, bench, train, judged, learner=learner, post=post, steps=True)
        h.show(f"{name} - before", scored, base, bench.truth, v5.FRESH4)
        v5._groups(name, scored, bench, judged)
    v5._groups("before", base, bench, judged)


def seen() -> None:
    """Order only (rho, pairs, top5): what a learner says is not set to the readers' marks here."""
    bench = v5.Bench()
    before, wide, post = pairs(bench, v5.SEEN)
    base = h.lopo(before, bench.data, v5.SEEN, post=post)
    h.absolute("before (rules + two signals)", base, bench.truth, v5.SEEN)
    for name, learner in LEARNERS.items():
        scored = {}
        for person in v5.SEEN:
            train, judged = apart_from(wide, bench, [each for each in v5.SEEN if each != person], [person])
            scored.update(taught(wide, bench, train, judged, learner=learner, post=post))
        h.show(f"{name} - before", scored, base, bench.truth, v5.SEEN)


def curve() -> None:
    """The order (rho) on the held-out 12 and on the seen people not taught on, by how many people taught it:
    the mean of `DRAWS` draws and their spread. A curve still rising says more marks would buy more."""
    bench = v5.Bench()
    twins = sorted({name for name, _ in bench.twin})
    before, wide, post = pairs(bench, [*v5.SEEN, *twins, *v5.FRESH4])
    rng = np.random.default_rng(0)
    draws = {size: [list(rng.choice(v5.SEEN, size, replace=False)) for _ in range(DRAWS)] for size in SIZES}
    draws |= {len(v5.SEEN): [list(v5.SEEN)], len(v5.SEEN) + len(twins): [[*v5.SEEN, *twins]]}
    for title, x, learner in (("before", before, linear), ("linear", wide, linear), ("trees", wide, trees)):
        for size, some in draws.items():
            fresh, rest = [], []
            for names in some:
                for into, others in ((fresh, v5.FRESH4), (rest, [n for n in v5.SEEN if n not in names])):
                    if others:
                        train, judged = apart_from(x, bench, names, others)
                        scored = taught(x, bench, train, judged, learner=learner, post=post)
                        into.append(h.summary(h.per_person(scored, bench.truth, others), others)["rho"])
            said = [f"{statistics.fmean(each):.3f} ± {statistics.pstdev(each):.3f}" if each else "-"
                    for each in (fresh, rest)]
            print(f"{title:8s} taught on {size:2d} people: held-out {said[0]}   the other seen {said[1]}",
                  flush=True)


# ── ready-made models that read the two texts together (`pair_run.py`), taught nothing ─────────────────────

PAIR = model.EMBED.parent / "pair"
# What a short reader (512 tokens a pair) is asked, three ways: their role lines of the posting, the posting's
# title of their documents, and the start of their documents of the posting.
ASKED = ("roles", "title", "whole")
START = 800
# What a long reader is given: About you, then the CV, then whatever else they gave, each to this many
# letters; and the posting's title and text to `POSTING`.
SHARE, POSTING = {"history": 700, "cv": 1_600}, 2_000
ELSE = 300
# The seen people a slow reader also marks, so that its marks can be weighed beside the score's own.
SOME = 20


def everything(name: str) -> str:
    """What a person gave, About you first: a long reader's view of them."""
    kinds = v5.kinds_of(name)
    parts = [f"{kind.upper()}\n" + "\n".join(kinds[kind])[:most]
             for kind, most in SHARE.items() if kinds.get(kind)]
    rest = "\n".join(text for kind in sorted(kinds) if kind not in SHARE for text in kinds[kind])
    return "\n\n".join([*parts, *([f"OTHER\n{rest[:ELSE]}"] if rest else [])])


def texts() -> None:
    """`texts.jsonl`: the three short ways, every pair. `long.jsonl`: everything they gave against the
    posting, every pair; `back.jsonl` the other way round; `long-some.jsonl` the held-out 12 and `SOME` seen
    people, for a reader too slow for every pair."""
    bench = v5.Bench()
    short, long_, back, some = [], [], [], []
    picked = {*v5.FRESH4, *sorted(v5.SEEN)[::max(1, len(v5.SEEN) // SOME)][:SOME]}
    for name in sorted({key[0] for key in bench.data.truth}):
        person, whole = units(name), everything(name)
        for job in sorted(key[1] for key in bench.data.truth if key[0] == name):
            posting = model.job_units(bench.postings[job])
            row = bench.postings[job]
            advert = f"{row['title']}\n{model.working_text(row.get('description'))}"[:POSTING]
            for how, a, b in (("roles", "; ".join(person["roles"][:6]), posting["doc"]),
                              ("title", posting["title"], person["doc"]),
                              ("whole", person["doc"][:START], posting["doc"])):
                short.append({"id": f"{how}|{name}|{job}", "a": a, "b": b})
            long_.append({"id": f"long|{name}|{job}", "a": whole, "b": advert})
            back.append({"id": f"back|{name}|{job}", "a": advert, "b": whole})
            if name in picked:
                some.append(long_[-1])
    PAIR.mkdir(parents=True, exist_ok=True)
    for file, rows in (("texts", short), ("long", long_), ("back", back), ("long-some", some)):
        (PAIR / f"{file}.jsonl").write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
        letters = statistics.fmean(len(row["a"]) + len(row["b"]) for row in rows)
        print(f"{file}: {len(rows)} pairs, {letters:.0f} letters a pair")


def ordered(title: str, new: dict, old: dict, truth: dict, names: list[str]) -> None:
    """Order only (rank agreement a person, and the paired gain), for marks not on the readers' scale."""
    per = [h.per_person(scored, truth, names) for scored in (new, old)]
    both = [name for name in names if all(name in each and each[name]["rho"] is not None for each in per)]
    gains = np.array([per[0][name]["rho"] - per[1][name]["rho"] for name in both])
    low, high = np.quantile(np.random.default_rng(1).choice(gains, (2000, len(gains))).mean(axis=1),
                            (0.025, 0.975))
    print(f"{title:44s} rho {statistics.fmean(per[0][name]['rho'] for name in both):.3f} {gains.mean():+.3f} "
          f"[{low:+.3f},{high:+.3f}] {int((gains > 0).sum())}/{int((gains < 0).sum())}", flush=True)


def reader(file: str, hows: str) -> None:
    """A reader's marks (`file`, the ways it was asked in `hows`) on the held-out 12: alone, set beside the
    score with no weighing (each made a place among that person's postings, the two places averaged), and,
    where it marked the people to weigh them on, weighed beside the score's signals; then the same on the 63
    where it marked them all."""
    bench = v5.Bench()
    marks = json.loads((PAIR / file).read_text(encoding="utf-8"))
    which = tuple(hows.split(","))
    twins = sorted({name for name, _ in bench.twin})
    before, _, post = pairs(bench, [*v5.SEEN, *twins, *v5.FRESH4])
    has = {key for key in before if all(f"{how}|{key[0]}|{key[1]}" in marks for how in which)}
    said = {key: [marks[f"{how}|{key[0]}|{key[1]}"] for how in which] for key in has}
    base = h.holdout(before, bench.data, [*v5.SEEN, *twins], v5.FRESH4, post=post)
    held = [key for key in base if key in has]
    print(f"{file} {hows}: marks for {len(has)} of {len(before)} pairs, {len(held)} of {len(base)} held-out")
    h.absolute("the score (before), held-out", base, bench.truth, v5.FRESH4)
    for at, how in enumerate(which):
        alone = {key: said[key][at] for key in held}
        ordered(f"{how} alone - the score", alone, base, bench.truth, v5.FRESH4)
    placed = {}
    for name in v5.FRESH4:
        mine = [key for key in held if key[0] == name]
        for values in ([base[key] for key in mine], [sum(said[key]) for key in mine]):
            order = np.argsort(np.argsort(values))
            for key, place in zip(mine, order, strict=True):
                placed[key] = placed.get(key, 0.0) + float(place)
    ordered("places averaged - the score", placed, base, bench.truth, v5.FRESH4)
    taught_on = [name for name in (*v5.SEEN, *twins) if any(key[0] == name for key in has)]
    if len(taught_on) >= SOME:
        x = {key: [*before[key], *said[key]] for key in has}
        less = {key: before[key] for key in has}
        ours = h.holdout(less, bench.data, taught_on, v5.FRESH4, post=post)
        h.show(f"weighed on {len(taught_on)} people - the score on them",
               h.holdout(x, bench.data, taught_on, v5.FRESH4, post=post), ours, bench.truth, v5.FRESH4)
    if all(key in has for key in before if key[0] in v5.SEEN):
        seen_base = h.lopo(before, bench.data, v5.SEEN, post=post)
        x = {key: [*before[key], *said[key]] for key in has}
        judged, written = h.lopo(x, bench.data, v5.SEEN, post=post), lang.written_in(v5.SEEN)
        h.show("weighed, the 63", judged, seen_base, bench.truth, v5.SEEN)
        for title, names in (("their documents in English", [n for n in v5.SEEN if written[n] == "en"]),
                             ("in another language", [n for n in v5.SEEN if written[n] != "en"])):
            h.show(f"weighed, {title} ({len(names)})", judged, seen_base, bench.truth, names)
        alone = {key: sum(said[key]) for key in seen_base}
        ordered("alone, the 63 - the score", alone, seen_base, bench.truth, v5.SEEN)


# ── a sentence model made for job titles (`titles_run.py`): the posting's title against the titles they held
# and the ones they search for ─────────────────────────────────────────────────────────────────────────

TITLES = model.EMBED.parent / "titles"


def theirs(name: str, asked: dict) -> list[str]:
    """The job titles a person gave: the role lines of their CVs and the words of My search."""
    kinds = v5.kinds_of(name)
    roles = [phrase for kind in ("cv", "linkedin") for text in kinds.get(kind) or ()
             for phrase in model.role_phrases(text, v5.name_of(name))]
    return list(dict.fromkeys([*roles, *asked[name]["words"]]))


def title_signals(bench, names: list[str], asked: dict) -> tuple[dict, dict]:
    """Every pair's two signals from the title model, each against that person's usual for postings of the
    language: the posting's title against the titles they gave; and against what they wrote, read as the
    skills of a job, their five closest lines."""
    at = {name: place for place, name in enumerate(json.loads((TITLES / "ids.json").read_text()))}
    table = np.load(TITLES / "vectors.npy")
    jobs = {job: table[at[model.key(row["title"])]] for job, row in bench.postings.items()}
    groups: dict = {}
    for job, row in bench.postings.items():
        groups.setdefault(row.get("language"), []).append(job)
    listed = json.loads((TITLES / "theirs" / "ids.json").read_text())
    lines_at = {name: place for place, name in enumerate(listed)}
    lines = np.load(TITLES / "theirs" / "vectors.npy")
    found, can = {}, {}
    for name in names:
        mine = table[[at[model.key(text)] for text in theirs(name, asked)]]
        said = lines[[lines_at[model.key(line)] for line in units(name)["lines"]]]
        plain = {job: float((mine @ vector).max()) if len(mine) else 0.0 for job, vector in jobs.items()}
        shown = {job: float(np.sort(said @ vector)[-5:].mean()) if len(said) else 0.0
                 for job, vector in jobs.items()}
        found.update(usual(name, plain, groups))
        can.update(usual(name, shown, groups))
    return found, can


def likeness(bench, names: list[str], asked: dict) -> tuple[dict, dict, dict]:
    """Every pair's likeness as the title model gives it, nothing done to it: the posting's title against
    the closest title they gave; against the closest role line of their CVs alone; and against the closest
    word of My search alone."""
    at = {name: place for place, name in enumerate(json.loads((TITLES / "ids.json").read_text()))}
    table = np.load(TITLES / "vectors.npy")
    jobs = {job: table[at[model.key(row["title"])]] for job, row in bench.postings.items()}
    any_, held, wanted = {}, {}, {}
    for name in names:
        words = set(asked[name]["words"])
        given = theirs(name, asked)
        mine = table[[at[model.key(text)] for text in given]] if given else np.zeros((0, table.shape[1]))
        typed = np.array([text in words for text in given], dtype=bool)
        for job, vector in jobs.items():
            near = mine @ vector
            any_[name, job] = float(near.max()) if len(near) else 0.0
            held[name, job] = float(near[~typed].max()) if (~typed).any() else 0.0
            wanted[name, job] = float(near[typed].max()) if typed.any() else 0.0
    return any_, held, wanted


def shown_as(title: str, judged: dict, truth: dict, people: list[str]) -> None:
    """How many of the readers' good fits a candidate shows as one, and of their poor fits."""
    rows = [(truth[key], round(shown)) for key, shown in judged.items() if key in truth and key[0] in people]
    good, poor = [shown for mark, shown in rows if mark >= 7], [shown for mark, shown in rows if mark <= 3]
    print(f"   {title}: of {len(good)} good fits (7+), shown 7+ {sum(shown >= 7 for shown in good)}, shown 4 "
          f"or less {sum(shown <= 4 for shown in good)}; of {len(poor)} poor fits (3 or less), shown 7+ "
          f"{sum(shown >= 7 for shown in poor)}")


def usual(name: str, each: dict, groups: dict) -> dict:
    """One person's number for every posting, against their usual for postings of the language."""
    out = {}
    for some in groups.values():
        among = [each[job] for job in (some if len(some) >= model.FEW else each)]
        mean, spread = statistics.fmean(among), statistics.pstdev(among) or 1.0
        out.update({(name, job): (each[job] - mean) / spread for job in some})
    return out


def on_twins(title: str, bench, x: dict, post) -> None:
    """What a document's language alone does to a candidate: each translated twin against its person on the
    postings they share, fitted on everyone else (`v5.twins`)."""
    names = sorted({name for name, _ in bench.twin})
    owner = {name: name.rsplit(".", 1)[0] for name in names}
    twin_keys = list(bench.twin)
    person_keys = [(owner[name], job) for name, job in twin_keys]
    judged = {}
    for person in sorted(set(owner.values())):
        held_out = {person, *(name for name in names if owner[name] == person)}
        classes = {bench.copy[job] for name, job in x if name in held_out}
        train = [key for key in x if key[0] not in held_out and bench.copy[key[1]] not in classes]
        fitted = h.fit_linear(x, bench.data.truth, train)
        judged.update({key: post(key, fitted.score(x[key]), x[key]) for key in x if key[0] in held_out})
    v5._twin_line(f"{title}, the person", [round(judged[key]) for key in person_keys], bench, twin_keys)
    v5._twin_line(f"{title}, their twin", [round(judged[key]) for key in twin_keys], bench, twin_keys)


def raw(bench, names: list[str], twins: list[str], *, rules: dict, found: dict, post, asked: dict) -> None:
    """The title model's likeness as it is against the same number set against the person's usual: the 63,
    their language groups, the held-out 12, the translated twins, and how many good fits are shown as one."""
    any_, held, wanted = likeness(bench, names, asked)
    written = lang.written_in(v5.SEEN)
    people = (("the 63", v5.SEEN), ("English (41)", [n for n in v5.SEEN if written[n] == "en"]),
              ("another language (22)", [n for n in v5.SEEN if written[n] != "en"]))
    seen_base = h.lopo(rules, bench.data, v5.SEEN, post=post)
    held_base = h.holdout(rules, bench.data, [*v5.SEEN, *twins], v5.FRESH4, post=post)
    h.absolute("the rules, the 63", seen_base, bench.truth, v5.SEEN)
    h.absolute("the rules, held-out", held_base, bench.truth, v5.FRESH4)
    shown_as("the rules, the 63", seen_base, bench.truth, v5.SEEN)
    shown_as("the rules, held-out", held_base, bench.truth, v5.FRESH4)
    on_twins("the rules", bench, {key: xs for key, xs in rules.items() if key[0] not in v5.FRESH4}, post)
    for title, x in (
            ("+ against their usual", {key: [*xs, found[key]] for key, xs in rules.items()}),
            ("+ as it is", {key: [*xs, any_[key]] for key, xs in rules.items()}),
            ("+ both", {key: [*xs, any_[key], found[key]] for key, xs in rules.items()}),
            ("+ as it is, held and wanted apart",
             {key: [*xs, held[key], wanted[key]] for key, xs in rules.items()})):
        judged = h.lopo(x, bench.data, v5.SEEN, post=post)
        for group, some in people:
            h.show(f"{title}, {group}", judged, seen_base, bench.truth, some)
        apart = h.holdout(x, bench.data, [*v5.SEEN, *twins], v5.FRESH4, post=post)
        h.show(f"{title}, held-out", apart, held_base, bench.truth, v5.FRESH4)
        shown_as(f"{title}, the 63", judged, bench.truth, v5.SEEN)
        shown_as(f"{title}, held-out", apart, bench.truth, v5.FRESH4)
        on_twins(title, bench, {key: xs for key, xs in x.items() if key[0] not in v5.FRESH4}, post)


def asks(bench, names: list[str], twins: list[str], *, rules: dict, post, asked: dict) -> None:
    """What a posting asks for, line by line, read by the side of the title model taught on the skills of a
    job (`titles/asked`), against the titles the person gave: the five lines closest to any of their titles,
    averaged. For the posting whose title says nothing ("Team Member", "Festive Colleague"). Beside the
    rules with the title's likeness as it is."""
    at = {name: place for place, name in enumerate(json.loads((TITLES / "ids.json").read_text()))}
    table = np.load(TITLES / "vectors.npy")
    listed = json.loads((TITLES / "asked" / "ids.json").read_text())
    line_at = {name: place for place, name in enumerate(listed)}
    lines = np.load(TITLES / "asked" / "vectors.npy")
    said = {job: lines[[line_at[model.key(line)] for line in model.job_units(row)["lines"]]]
            for job, row in bench.postings.items()}
    groups: dict = {}
    for job, row in bench.postings.items():
        groups.setdefault(row.get("language"), []).append(job)
    any_, _, _ = likeness(bench, names, asked)
    plain, against = {}, {}
    for name in names:
        given = theirs(name, asked)
        mine = table[[at[model.key(text)] for text in given]] if given else np.zeros((0, table.shape[1]))
        each = {job: float(np.sort((some @ mine.T).max(axis=1))[-5:].mean()) if len(some) and len(mine)
                else 0.0 for job, some in said.items()}
        plain.update({(name, job): value for job, value in each.items()})
        against.update(usual(name, each, groups))
    written = lang.written_in(v5.SEEN)
    people = (("the 63", v5.SEEN), ("English (41)", [n for n in v5.SEEN if written[n] == "en"]),
              ("another language (22)", [n for n in v5.SEEN if written[n] != "en"]))
    seen_base = h.lopo(rules, bench.data, v5.SEEN, post=post)
    held_base = h.holdout(rules, bench.data, [*v5.SEEN, *twins], v5.FRESH4, post=post)
    for title, x in (
            ("+ title", {key: [*xs, any_[key]] for key, xs in rules.items()}),
            ("+ title + what it asks", {key: [*xs, any_[key], plain[key]] for key, xs in rules.items()}),
            ("+ title + what it asks, against their usual",
             {key: [*xs, any_[key], against[key]] for key, xs in rules.items()}),
            ("+ what it asks alone", {key: [*xs, plain[key]] for key, xs in rules.items()})):
        judged = h.lopo(x, bench.data, v5.SEEN, post=post)
        for group, some in people:
            h.show(f"{title}, {group}", judged, seen_base, bench.truth, some)
        apart = h.holdout(x, bench.data, [*v5.SEEN, *twins], v5.FRESH4, post=post)
        h.show(f"{title}, held-out", apart, held_base, bench.truth, v5.FRESH4)
        shown_as(f"{title}, the 63", judged, bench.truth, v5.SEEN)
        shown_as(f"{title}, held-out", apart, bench.truth, v5.FRESH4)
        on_twins(title, bench, {key: xs for key, xs in x.items() if key[0] not in v5.FRESH4}, post)


def plan(bench, names: list[str], twins: list[str], *, rules: dict, post, asked: dict) -> None:
    """The site's score as shipped beside the two fast steps: the rules-only profile read five letters a
    word, then the title model's likeness as it is. Each against the site today, paired a person."""
    live, made, feats = bench.of(names, "live")
    site = v5.shipped(live, made, feats, list(live))
    any_, _, _ = likeness(bench, names, asked)
    written = lang.written_in(v5.SEEN)
    people = (("the 63", v5.SEEN), ("English (41)", [n for n in v5.SEEN if written[n] == "en"]),
              ("another language (22)", [n for n in v5.SEEN if written[n] != "en"]),
              ("held-out", v5.FRESH4))
    for group, some in people:
        h.absolute(f"the site today, {group}", site, bench.truth, some)
    shown_as("the site today, the 63", site, bench.truth, v5.SEEN)
    shown_as("the site today, held-out", site, bench.truth, v5.FRESH4)
    owner = {name: name.rsplit(".", 1)[0] for name in twins}
    v5._twin_line("the site today, the person", [round(site[owner[name], job]) for name, job in bench.twin],
                  bench, list(bench.twin))
    v5._twin_line("the site today, their twin", [round(site[key]) for key in bench.twin], bench,
                  list(bench.twin))
    for title, x in (("the rules", rules),
                     ("+ the title model", {key: [*xs, any_[key]] for key, xs in rules.items()})):
        judged = {**h.lopo(x, bench.data, v5.SEEN, post=post),
                  **h.holdout(x, bench.data, [*v5.SEEN, *twins], v5.FRESH4, post=post)}
        for group, some in people:
            h.show(f"{title}, {group}", judged, site, bench.truth, some)
        shown_as(f"{title}, the 63", judged, bench.truth, v5.SEEN)
        shown_as(f"{title}, held-out", judged, bench.truth, v5.FRESH4)
        on_twins(title, bench, {key: xs for key, xs in x.items() if key[0] not in v5.FRESH4}, post)


def titles(step: str) -> None:
    """`titles texts` lists every title to read; `titles judged` weighs the title model's signals beside the
    score's: in place of the sentence model's title signal, added to it, and with the rules alone; `titles
    twins` reads the same on the translated twins; `titles raw` weighs the likeness as the model gives it
    against the same set against the person's usual (`raw`); `titles asks` weighs the posting's lines read as
    what the job asks for (`asks`); `titles plan` sets the site today beside the two fast steps (`plan`)."""
    bench, asked = v5.Bench(), v5.searches()
    twins = sorted({name for name, _ in bench.twin})
    names = [*v5.SEEN, *twins, *v5.FRESH4]
    if step == "texts":
        every = {row["title"] for row in bench.postings.values()}
        every |= {title for name in names for title in theirs(name, asked)}
        TITLES.mkdir(parents=True, exist_ok=True)
        (TITLES / "texts.jsonl").write_text(
            "".join(json.dumps({"id": model.key(text), "text": text}, ensure_ascii=False) + "\n"
                    for text in sorted(every)), encoding="utf-8")
        print(f"{len(every)} titles in {TITLES}")
        return
    found, can = title_signals(bench, names, asked)
    before, _, post = pairs(bench, names)
    if step == "twins":
        rules = {key: xs[:-2] for key, xs in before.items() if key[0] not in v5.FRESH4}
        on_twins("the rules", bench, rules, post)
        on_twins("+ titles", bench, {key: [*xs, found[key]] for key, xs in rules.items()}, post)
        on_twins("+ titles + cover", bench,
                 {key: [*xs, found[key], before[key][-1]] for key, xs in rules.items()}, post)
        return
    if step == "plan":
        plan(bench, names, twins, rules={key: xs[:-2] for key, xs in before.items()}, post=post, asked=asked)
        return
    if step == "asks":
        asks(bench, names, twins, rules={key: xs[:-2] for key, xs in before.items()}, post=post, asked=asked)
        return
    if step == "raw":
        raw(bench, names, twins, rules={key: xs[:-2] for key, xs in before.items()}, found=found, post=post,
            asked=asked)
        return
    seen_base = h.lopo(before, bench.data, v5.SEEN, post=post)
    held_base = h.holdout(before, bench.data, [*v5.SEEN, *twins], v5.FRESH4, post=post)
    h.absolute("before, the 63", seen_base, bench.truth, v5.SEEN)
    h.absolute("before, held-out", held_base, bench.truth, v5.FRESH4)
    swapped = {key: [*xs[:-2], found[key], xs[-1]] for key, xs in before.items()}
    for title, x in (("in place of the title signal", swapped),
                     ("added", {key: [*xs, found[key]] for key, xs in before.items()}),
                     ("the rules and it alone", {key: [*xs[:-2], found[key]] for key, xs in before.items()}),
                     ("the rules, it, and their lines as skills",
                      {key: [*xs[:-2], found[key], can[key]] for key, xs in before.items()}),
                     ("all of them", {key: [*xs, found[key], can[key]] for key, xs in before.items()}),
                     ("the rules alone", {key: xs[:-2] for key, xs in before.items()})):
        h.show(f"{title}, the 63", h.lopo(x, bench.data, v5.SEEN, post=post), seen_base, bench.truth, v5.SEEN)
        h.show(f"{title}, held-out", h.holdout(x, bench.data, [*v5.SEEN, *twins], v5.FRESH4, post=post),
               held_base, bench.truth, v5.FRESH4)


def stack(*files: str) -> None:
    """The pieces together, against the rules alone: the rules with the title model's title signal; then the
    sentence model's cover signal; then every mark in `files` (each `file:how,how`). The 63 one left out at
    a time, their language groups, and the held-out 12."""
    bench, asked = v5.Bench(), v5.searches()
    twins = sorted({name for name, _ in bench.twin})
    names = [*v5.SEEN, *twins, *v5.FRESH4]
    found, _ = title_signals(bench, names, asked)
    before, _, post = pairs(bench, names)
    marks = []
    for each in files:
        file, hows = each.split(":")
        kept = json.loads((PAIR / file).read_text(encoding="utf-8"))
        marks += [(kept, how) for how in hows.split(",")]
    written = lang.written_in(v5.SEEN)
    groups = (("the 63", v5.SEEN), ("English (41)", [n for n in v5.SEEN if written[n] == "en"]),
              ("another language (22)", [n for n in v5.SEEN if written[n] != "en"]))
    rules = {key: xs[:-2] for key, xs in before.items()}
    seen_base = h.lopo(rules, bench.data, v5.SEEN, post=post)
    held_base = h.holdout(rules, bench.data, [*v5.SEEN, *twins], v5.FRESH4, post=post)
    h.absolute("the rules, the 63", seen_base, bench.truth, v5.SEEN)
    h.absolute("the rules, held-out", held_base, bench.truth, v5.FRESH4)
    steps = [("+ titles", {key: [*xs, found[key]] for key, xs in rules.items()})]
    steps.append(("+ titles + cover", {key: [*xs, before[key][-1]] for key, xs in steps[-1][1].items()}))
    if marks:
        steps.append((f"+ titles + cover + {len(marks)} marks",
                      {key: [*xs, *(kept[f"{how}|{key[0]}|{key[1]}"] for kept, how in marks)]
                       for key, xs in steps[-1][1].items()}))
    for title, x in steps:
        judged = h.lopo(x, bench.data, v5.SEEN, post=post)
        for group, people in groups:
            h.show(f"{title}, {group}", judged, seen_base, bench.truth, people)
        h.show(f"{title}, held-out", h.holdout(x, bench.data, [*v5.SEEN, *twins], v5.FRESH4, post=post),
               held_base, bench.truth, v5.FRESH4)


# ── the title model on the person's side only: it lists the titles akin to theirs once, the list is read
# into their profile as words, and every posting is scored by the rules as today, no model near it ──────

AKIN = TITLES / "akin"
# How many titles are listed for a person, how alike one must be to theirs, and from where it counts as their
# own job under another name (below that, a job near theirs: `v5.WRITTEN`).
MOST, FLOOR, OWN = 30, 0.75, 0.90


def akin(step: str, most: int = MOST, floor: float = FLOOR, own: float = OWN) -> None:
    """`akin look`: three seen people's nearest titles, to see what the numbers mean. `akin judged`: the rules
    with the list against the rules without, the 63 one left out at a time and the held-out 12."""
    bench, asked = v5.Bench(), v5.searches()
    twins = sorted({name for name, _ in bench.twin})
    names = [*v5.SEEN, *twins, *v5.FRESH4]
    known = json.loads((AKIN / "known.json").read_text(encoding="utf-8"))
    ids = json.loads((AKIN / "ids.json").read_text())
    every = np.load(AKIN / "vectors.npy")
    at = {name: place for place, name in enumerate(json.loads((TITLES / "ids.json").read_text()))}
    table = np.load(TITLES / "vectors.npy")
    (AKIN / "roles").mkdir(exist_ok=True)
    for name in names:
        held = theirs(name, asked)
        alike = (every @ table[[at[model.key(text)] for text in held]].T).max(axis=1) if held else np.zeros(0)
        speaks, lists, listed = set(asked[name]["languages"]), {}, 0
        for place in np.argsort(-alike):
            if alike[place] < floor or listed >= most:
                break
            each = known[ids[place]]
            spoken = {language: n for language, n in each["languages"].items() if language in speaks}
            if spoken and each["title"].lower() not in {text.lower() for text in held}:
                kind = "own" if alike[place] >= own else "near"
                lists.setdefault(max(spoken, key=spoken.get), {}).setdefault(kind, []).append(each["title"])
                listed += 1
                if step == "look" and name in v5.SEEN[:60:20]:
                    print(f"{name:22s} {alike[place]:.2f} {kind:4s} {each['title']}")
        (AKIN / "roles" / f"{name}.json").write_text(json.dumps({"languages": lists}, ensure_ascii=False),
                                                     encoding="utf-8")
    if step == "look":
        return
    v5.ROLES = AKIN / "roles"
    with lang.read_as(READING):
        base, made, feats = bench.of(names, WORLD)
        post = v5.capped(made, feats)
        x, made, feats = bench.of(names, "mine+other+list")
    with_list = v5.capped(made, feats)
    print(f"a list of at most {most}, alike {floor} or more, their own from {own}")
    for title, judge in (("the 63", lambda some, rule: h.lopo(some, bench.data, v5.SEEN, post=rule)),
                         ("held-out", lambda some, rule: h.holdout(some, bench.data, [*v5.SEEN, *twins],
                                                                   v5.FRESH4, post=rule))):
        people = v5.SEEN if title == "the 63" else v5.FRESH4
        old = judge(base, post)
        h.absolute(f"the rules, {title}", old, bench.truth, people)
        h.show(f"the rules with the list, {title}", judge(x, with_list), old, bench.truth, people)


# ── a list written once for a person (`v5.ROLES`: the jobs a reader would search for on their behalf), read
# by the rules as words and by the title model as titles; every posting is still read once, by rules ───────

LISTED = TITLES / "listed"


def written_for(name: str, folder) -> dict[str, list[str]]:
    """The titles of a person's written list by kind (`v5.WRITTEN`), every language together."""
    path = folder / f"{name}.json"
    given = (json.loads(path.read_text(encoding="utf-8")).get("languages") or {}) if path.exists() else {}
    return {kind: list(dict.fromkeys(title for found in given.values() if isinstance(found, dict)
                                     for title in found.get(kind) or () if isinstance(title, str)))
            for kind in v5.WRITTEN}


def listed(step: str, label: str, folder: str | None = None) -> None:
    """`listed texts <label> [folder]` lists a set of written lists' titles for the title model; `listed
    judged <label> [folder]` weighs the lists: read by the rules, by the title model, and by both, against
    the rules alone and the rules with the title model. The 63 one left out at a time, their language groups,
    and the held-out 12."""
    from pathlib import Path  # noqa: PLC0415

    bench, asked = v5.Bench(), v5.searches()
    twins = sorted({name for name, _ in bench.twin})
    names = [*v5.SEEN, *twins, *v5.FRESH4]
    v5.ROLES = Path(folder) if folder else v5.ROLES
    lists = {name: written_for(name, v5.ROLES) for name in names}
    kept = LISTED / label
    if step == "texts":
        every = {title for each in lists.values() for found in each.values() for title in found}
        kept.mkdir(parents=True, exist_ok=True)
        (kept / "texts.jsonl").write_text(
            "".join(json.dumps({"id": model.key(text), "text": text}, ensure_ascii=False) + "\n"
                    for text in sorted(every)), encoding="utf-8")
        print(f"{len(every)} titles of {sum(1 for each in lists.values() if any(each.values()))} people's "
              f"lists in {kept}")
        return
    at = {name: place for place, name in enumerate(json.loads((TITLES / "ids.json").read_text()))}
    table = np.load(TITLES / "vectors.npy")
    list_at = {name: place for place, name in enumerate(json.loads((kept / "ids.json").read_text()))}
    list_table = np.load(kept / "vectors.npy")
    jobs = {job: table[at[model.key(row["title"])]] for job, row in bench.postings.items()}
    groups: dict = {}
    for job, row in bench.postings.items():
        groups.setdefault(row.get("language"), []).append(job)
    found, _ = title_signals(bench, names, asked)
    wide, near = {}, {}
    for name in names:
        own = table[[at[model.key(text)] for text in theirs(name, asked)]]
        same = list_table[[list_at[model.key(text)] for text in lists[name]["own"]]]
        beside = list_table[[list_at[model.key(text)] for kind in ("near", "up")
                             for text in lists[name][kind]]]
        mine = np.vstack([own, same]) if len(own) + len(same) else np.zeros((0, table.shape[1]))
        wide.update(usual(name, {job: float((mine @ v).max()) if len(mine) else 0.0
                                 for job, v in jobs.items()}, groups))
        near.update(usual(name, {job: float((beside @ v).max()) if len(beside) else 0.0
                                 for job, v in jobs.items()}, groups))
    with lang.read_as(READING):
        base, made, feats = bench.of(names, WORLD)
        post = v5.capped(made, feats)
        more, made, feats = bench.of(names, "mine+other+list")
        post_list = v5.capped(made, feats)
    written = lang.written_in(v5.SEEN)
    people = (("the 63", v5.SEEN), ("English (41)", [n for n in v5.SEEN if written[n] == "en"]),
              ("another language (22)", [n for n in v5.SEEN if written[n] != "en"]))
    seen_base = h.lopo(base, bench.data, v5.SEEN, post=post)
    held_base = h.holdout(base, bench.data, [*v5.SEEN, *twins], v5.FRESH4, post=post)
    h.absolute("the rules, the 63", seen_base, bench.truth, v5.SEEN)
    h.absolute("the rules, held-out", held_base, bench.truth, v5.FRESH4)
    for title, x, rule in (
            ("+ title model", {key: [*xs, found[key]] for key, xs in base.items()}, post),
            ("the list read by the rules", more, post_list),
            ("the list read by the rules, + title model",
             {key: [*xs, found[key]] for key, xs in more.items()}, post_list),
            ("+ title model, the list's own names among theirs",
             {key: [*xs, wide[key]] for key, xs in base.items()}, post),
            ("+ title model with the list's own names, and its near names",
             {key: [*xs, wide[key], near[key]] for key, xs in base.items()}, post),
            ("the list read by both",
             {key: [*xs, wide[key], near[key]] for key, xs in more.items()}, post_list)):
        judged = h.lopo(x, bench.data, v5.SEEN, post=rule)
        for group, some in people:
            h.show(f"{title}, {group}", judged, seen_base, bench.truth, some)
        h.show(f"{title}, held-out", h.holdout(x, bench.data, [*v5.SEEN, *twins], v5.FRESH4, post=rule),
               held_base, bench.truth, v5.FRESH4)


# ── a larger sentence model told what the comparison is for (`whole_run.py`): everything a person gave
# against the whole posting, one vector each ────────────────────────────────────────────────────────────────

WHOLE = model.EMBED.parent / "whole"


def whole(step: str, label: str = "") -> None:
    """`whole texts` lists every person and posting of `long.jsonl` once; `whole judged <label>` weighs that
    model's one signal (in `whole/<label>`) beside the rules and the title model, and beside the small
    sentence model's cover signal."""
    if step == "texts":
        rows = [json.loads(line) for line in (PAIR / "long.jsonl").read_text(encoding="utf-8").splitlines()]
        people = {row["id"].split("|")[1]: row["a"] for row in rows}
        jobs = {row["id"].split("|")[2]: row["b"] for row in rows}
        WHOLE.mkdir(parents=True, exist_ok=True)
        (WHOLE / "texts.jsonl").write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in (
                *({"id": f"p|{name}", "text": text, "ask": True} for name, text in sorted(people.items())),
                *({"id": f"j|{job}", "text": text} for job, text in sorted(jobs.items())))), encoding="utf-8")
        print(f"{len(people)} people and {len(jobs)} postings in {WHOLE}")
        return
    bench, asked = v5.Bench(), v5.searches()
    twins = sorted({name for name, _ in bench.twin})
    names = [*v5.SEEN, *twins, *v5.FRESH4]
    at = {name: place for place, name in enumerate(json.loads((WHOLE / label / "ids.json").read_text()))}
    table = np.load(WHOLE / label / "vectors.npy")
    groups: dict = {}
    for job, row in bench.postings.items():
        groups.setdefault(row.get("language"), []).append(job)
    near = {}
    for name in names:
        mine = table[at[f"p|{name}"]]
        near.update(usual(name, {job: float(mine @ table[at[f"j|{job}"]]) for job in bench.postings}, groups))
    found, _ = title_signals(bench, names, asked)
    before, _, post = pairs(bench, names)
    written = lang.written_in(v5.SEEN)
    people = (("the 63", v5.SEEN), ("English (41)", [n for n in v5.SEEN if written[n] == "en"]),
              ("another language (22)", [n for n in v5.SEEN if written[n] != "en"]))
    rules = {key: xs[:-2] for key, xs in before.items()}
    seen_base = h.lopo(rules, bench.data, v5.SEEN, post=post)
    held_base = h.holdout(rules, bench.data, [*v5.SEEN, *twins], v5.FRESH4, post=post)
    h.absolute("the rules, the 63", seen_base, bench.truth, v5.SEEN)
    h.absolute("the rules, held-out", held_base, bench.truth, v5.FRESH4)
    for title, x in (
            ("+ whole", {key: [*xs, near[key]] for key, xs in rules.items()}),
            ("+ titles", {key: [*xs, found[key]] for key, xs in rules.items()}),
            ("+ titles + cover", {key: [*xs, found[key], before[key][-1]] for key, xs in rules.items()}),
            ("+ titles + whole", {key: [*xs, found[key], near[key]] for key, xs in rules.items()}),
            ("+ titles + cover + whole",
             {key: [*xs, found[key], before[key][-1], near[key]] for key, xs in rules.items()})):
        judged = h.lopo(x, bench.data, v5.SEEN, post=post)
        for group, some in people:
            h.show(f"{title}, {group}", judged, seen_base, bench.truth, some)
        h.show(f"{title}, held-out", h.holdout(x, bench.data, [*v5.SEEN, *twins], v5.FRESH4, post=post),
               held_base, bench.truth, v5.FRESH4)


if __name__ == "__main__":
    if sys.argv[1] == "whole":  # whole texts | whole judged <label>
        whole(*sys.argv[2:4])
    elif sys.argv[1] == "listed":  # listed texts|judged <label> [folder of lists]
        listed(*sys.argv[2:5])
    elif sys.argv[1] == "akin":  # akin look | akin judged [most] [floor] [own]
        given = zip((int, float, float), sys.argv[3:6], strict=False)
        akin(sys.argv[2], *(kind(value) for kind, value in given))
    elif sys.argv[1] == "reader":  # reader <marks file in out/fit/pair> <how,how>
        reader(*sys.argv[2:4])
    elif sys.argv[1] == "stack":  # stack [marks file:how,how] ...
        stack(*sys.argv[2:])
    elif sys.argv[1] == "titles":  # titles texts | titles judged
        titles(sys.argv[2])
    else:
        {"held": held, "seen": seen, "curve": curve, "texts": texts}[sys.argv[1]]()
