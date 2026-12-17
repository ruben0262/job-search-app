"""What a person's own taps are worth to the score (owner, 2026-12-16: "otherwise we need another idea").
The site already keeps what each person saved, applied for and skipped (`libs/db/models/tenant.py`). Here the
readers' marks stand in for those taps: a few of a person's postings marked 7 or more are taken as saved, a
few marked 3 or less as skipped, and every other posting of theirs is scored with two things more: how like
the nearest saved one it is and how like the nearest skipped one, its title's words and its text's words
apart, read as the score reads them. Nothing is taught and nobody is called; `model` adds the sentence model's
reading of the same two things beside its own two signals.

A posting listed again in another city is never both tapped and judged, and every candidate is judged on the
same postings, the ones not tapped, one person left out at a time.

    PYTHONPATH=. python -m scripts.cvlab.fit.research.taps
"""

from __future__ import annotations

import statistics

import numpy as np

from scripts.cvlab.fit.research import embedder as model
from scripts.cvlab.fit.research import harness as h
from scripts.cvlab.fit.research import lang, taught, v5

DRAWS = 6
TAPPED = ((1, 0), (1, 1), (3, 0), (0, 3), (3, 3))  # saved, skipped
LIKED, LEFT = 7, 3


def alike(one: dict, other: dict, which: str) -> float:
    """Two postings' title words (`t`) or text words (`v`), as the score keeps them: their cosine."""
    a = dict(zip(one[which + "h"], one[which + "w"], strict=True))
    b = dict(zip(other[which + "h"], other[which + "w"], strict=True))
    size = (sum(w * w for w in a.values()) * sum(w * w for w in b.values())) ** 0.5
    return sum(w * b.get(place, 0.0) for place, w in a.items()) / size if size else 0.0


def nearest(job: str, tapped: list[str], feats: dict, vectors: dict) -> list[float]:
    """How like the nearest tapped posting this one is: title words, text words, then the sentence model's
    title and text."""
    if not tapped:
        return [0.0] * 4
    return [max(alike(feats[job], feats[each], which) for each in tapped) for which in "tv"] + [
        max(float((vectors[job][part] @ vectors[each][part].T).max()) for each in tapped)
        for part in ("title", "doc")]


def main() -> None:
    bench = v5.Bench()
    truth = bench.truth
    with lang.read_as(taught.READING):
        rules, _, feats = bench.of(v5.SEEN, taught.WORLD)
    before, _, post = taught.pairs(bench, v5.SEEN)
    vectors = {job: model.read(model.job_units(row)) for job, row in bench.postings.items()}
    rng = np.random.default_rng(0)
    for saved_n, skipped_n in TAPPED:
        rhos: dict = {}
        for _ in range(DRAWS):
            x = {"rules": {}, "rules+taps": {}, "model": {}, "model+taps": {}}
            for name in v5.SEEN:
                mine = sorted(key[1] for key in rules if key[0] == name)
                good = [job for job in mine if truth[name, job] >= LIKED]
                bad = [job for job in mine if truth[name, job] <= LEFT]
                saved, skipped = ([some[at] for at in rng.choice(len(some), min(n, len(some)), replace=False)]
                                  for some, n in ((good, saved_n), (bad, skipped_n)))
                shown = {bench.copy[job] for job in (*saved, *skipped)}
                for job in mine:
                    if bench.copy[job] in shown:
                        continue
                    like, unlike = (nearest(job, some, feats, vectors) for some in (saved, skipped))
                    key = (name, job)
                    x["rules"][key] = rules[key]
                    x["rules+taps"][key] = [*rules[key], *like[:2], *unlike[:2]]
                    x["model"][key] = before[key]
                    x["model+taps"][key] = [*before[key], *like, *unlike]
            for title, some in x.items():
                per = h.per_person(h.lopo(some, bench.data, v5.SEEN, post=post), truth, v5.SEEN)
                for name, row in per.items():
                    if row["rho"] is not None:
                        rhos.setdefault(title, {}).setdefault(name, []).append(row["rho"])
        mean = {title: {name: statistics.fmean(each) for name, each in some.items()}
                for title, some in rhos.items()}
        print(f"{saved_n} saved, {skipped_n} skipped ({DRAWS} draws):", flush=True)
        for base, new in (("rules", "rules+taps"), ("model", "model+taps")):
            names = sorted(mean[base].keys() & mean[new].keys())
            gains = np.array([mean[new][name] - mean[base][name] for name in names])
            again = np.random.default_rng(1).choice(gains, (2000, len(gains))).mean(axis=1)
            low, high = np.quantile(again, (0.025, 0.975))
            print(f"    {base:6s} rho {statistics.fmean(mean[base][n] for n in names):.3f} -> with taps "
                  f"{statistics.fmean(mean[new][n] for n in names):.3f}  {gains.mean():+.3f} "
                  f"[{low:+.3f},{high:+.3f}]  better for {int((gains > 0).sum())} of {len(names)}",
                  flush=True)


if __name__ == "__main__":
    main()
