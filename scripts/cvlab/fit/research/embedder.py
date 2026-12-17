"""Candidate signals for the fit score from a small multilingual sentence model, a file run on our own machine
and never a call (owner, 2026-12-16: "could we not use cosine distance, or measurements in an embedder"; item
52 allows "a small model run by us ... if it is extremely fast"). A sentence in Hungarian and its meaning in
English come out as two vectors that lie close, so nothing here reads a word.

Three signals, each one thing a recruiter looks for when reading a CV beside a posting:

- `etitle`, **the same kind of work**: the posting's title against the role lines of their CVs (every line
  they gave, where a CV has no role line the score can find), the closest one.
- `ecover`, **evidence for what is asked**: each line of the posting's text, less what it says about the
  company (`libs.fit.text.working_text`), against every line and sentence of everything they gave, the CV, the
  letter and About you alike; the closest of theirs to each of its lines, averaged over its lines. What a
  posting asks and they show counts; what they show and it does not ask costs nothing.
- `edoc`, **the plain cosine**: the posting's text against everything they gave, each as one vector. The thing
  asked about, measured beside the other two.

**Against their own usual** (`standing`, the signals named `z...`): the model puts two texts of one language
closer than a text and its translation, whatever they say, so a person whose documents are in English sees
every Hungarian posting as far. Each signal is therefore also read as how far it stands above that person's
usual for postings of that language, in that person's own spread: (it - mean) / deviation, over every posting
of the language at hand.

    PYTHONPATH=. python -m scripts.cvlab.fit.research.embedder texts    # out/fit/embed/texts.jsonl
    (then `embed_run.py`, in the environment that holds the model's runtime, writes the vectors)

The model is `intfloat/multilingual-e5-small` (118 million weights, 384 numbers a text, MIT licence).
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from functools import cache

import numpy as np

from libs.fit.roles import role_phrases
from libs.fit.text import working_text
from scripts.cvlab.fit.build import FIT

EMBED = FIT.parent / "out" / "fit" / "embed"
SIGNALS = ("etitle", "ecover", "edoc")
# A language with fewer postings than this is read against every posting.
FEW = 30
# How many lines of a posting, and of a person, are read; and how long a line may be, in words.
JOB_LINES, PERSON_LINES, LINE_WORDS = 30, 150, 45
# A document read as one text: about what 512 tokens hold.
DOC_CHARS = 2_000
_CV_KINDS = ("cv", "linkedin")
_BREAK = re.compile(r"\n+|(?<=[.!?;])\s+")
_MARK = re.compile(r"^[\s•●▪◦○■►▸‣⁃∙·*✓✔➢➤–—-]+")  # noqa: RUF001 - the marks lists are written with


def key(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:20]  # noqa: S324 - a name for a text, no secret


def lines_of(text: str | None, most: int) -> list[str]:
    """A text's lines and sentences that say something: two words or more, cut at `LINE_WORDS`, each once."""
    found: dict[str, None] = {}
    for part in _BREAK.split(text or ""):
        tokens = _MARK.sub("", part).split()
        if len(tokens) >= 2:
            found.setdefault(" ".join(tokens[:LINE_WORDS]))
        if len(found) >= most:
            break
    return list(found)


def job_units(row: dict) -> dict:
    text = working_text(row.get("description"))
    return {"title": row["title"], "lines": lines_of(text, JOB_LINES),
            "doc": f"{row['title']}\n{text}"[:DOC_CHARS]}


def person_units(documents: dict[str, list[str]], name: str | None = None) -> dict:
    """Their role lines, every line of everything they gave (CVs first), and all of it as one text."""
    texts = [text for kind in sorted(documents, key=lambda kind: kind not in _CV_KINDS)
             for text in documents[kind]]
    roles = [phrase for kind in _CV_KINDS for text in documents.get(kind) or ()
             for phrase in role_phrases(text, name)]
    lines = lines_of("\n".join(texts), PERSON_LINES)
    return {"roles": list(dict.fromkeys(roles)) or lines, "lines": lines, "doc": "\n".join(texts)[:DOC_CHARS]}


def texts_of(units: list[dict]) -> list[dict]:
    """Every text these units need a vector for, each once."""
    out: dict[str, dict] = {}
    for unit in units:
        for kind, some in (("line", [unit.get("title"), *unit.get("roles", ()), *unit["lines"]]),
                           ("doc", [unit["doc"]])):
            for text in some:
                if text:
                    out.setdefault(key(text), {"id": key(text), "text": text, "kind": kind})
    return list(out.values())


class Vectors:
    def __init__(self):
        self.at = {name: place for place, name in enumerate(json.loads((EMBED / "ids.json").read_text()))}
        self.all = np.load(EMBED / "vectors.npy")

    def of(self, texts: list[str]) -> np.ndarray:
        return self.all[[self.at[key(text)] for text in texts]] if texts else np.zeros((0, self.all.shape[1]))


@cache
def vectors() -> Vectors:
    return Vectors()


def read(unit: dict) -> dict:
    """A unit's vectors, looked up once."""
    table = vectors()
    return {name: table.of([unit[name]] if isinstance(unit[name], str) else unit[name])
            for name in ("title", "roles", "lines", "doc") if name in unit}


def signals(job: dict, person: dict) -> dict[str, float]:
    """The three signals for one posting and one person, from their vectors (`read`)."""
    out = dict.fromkeys(SIGNALS, 0.0)
    if len(person["roles"]):
        out["etitle"] = float((job["title"] @ person["roles"].T).max())
    if len(job["lines"]) and len(person["lines"]):
        out["ecover"] = float((job["lines"] @ person["lines"].T).max(axis=1).mean())
    out["edoc"] = float((job["doc"] @ person["doc"].T).max())
    return out


def standing(people: dict[str, dict], jobs: dict, languages: dict) -> dict:
    """Every person's signals for every posting, plain and against their own usual: `{(person, posting):
    {"etitle": .., "zetitle": .., ...}}`. `languages`: each posting's language."""
    out: dict = {}
    for name, person in people.items():
        plain = {job: signals(unit, person) for job, unit in jobs.items()}
        groups: dict = {}
        for job in plain:
            groups.setdefault(languages.get(job), []).append(job)
        for some in groups.values():
            among = some if len(some) >= FEW else list(plain)
            for signal in SIGNALS:
                values = np.array([plain[job][signal] for job in among])
                mean, spread = float(values.mean()), float(values.std()) or 1.0
                for job in some:
                    plain[job][f"z{signal}"] = (plain[job][signal] - mean) / spread
        for job, found in plain.items():
            out[name, job] = found
    return out


# The texts of a set being drawn (`pool.py texts`): every candidate posting and each new person, one text
# each.
POOL = EMBED.parent / "embed-pool"


@cache
def _pool() -> tuple[dict[str, int], np.ndarray] | None:
    if not (POOL / "vectors.npy").exists():
        return None
    ids = json.loads((POOL / "ids.json").read_text())
    return {name: place for place, name in enumerate(ids)}, np.load(POOL / "vectors.npy")


def rank(name: str, spec: dict, rows: list[dict], text: dict[int, str]) -> dict[int, float]:
    """For `pool.draw`: the plain cosine of everything they gave and each candidate posting, each as one text
    (`edoc`). Nothing where the set's texts have not been read by the model."""
    from scripts.cvlab.fit.research.variants import kinds_of, name_of  # noqa: PLC0415

    found = _pool()
    mine = key(person_units(kinds_of(name), name_of(name))["doc"])
    if not found or mine not in found[0]:
        return {}
    at, table = found
    out = {}
    for row in rows:
        doc = key(job_units({"title": row["title"], "description": text.get(row["_id"])})["doc"])
        if doc in at:
            out[row["_id"]] = float(table[at[doc]] @ table[at[mine]])
    return out


def write_texts() -> None:
    from scripts.cvlab.fit.research import v5  # noqa: PLC0415

    bench = v5.Bench()
    names = [*v5.SEEN, *sorted({name for name, _ in bench.twin}), *v5.FRESH4]
    units = [job_units(row) for row in bench.postings.values()]
    units += [person_units(v5.kinds_of(name), v5.name_of(name)) for name in names]
    rows = texts_of(units)
    EMBED.mkdir(parents=True, exist_ok=True)
    (EMBED / "texts.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                                       encoding="utf-8")
    kinds = {kind: sum(row["kind"] == kind for row in rows) for kind in ("line", "doc")}
    print(f"{len(rows)} texts for {len(bench.postings)} postings and {len(names)} people: {kinds}")


if __name__ == "__main__":
    {"texts": write_texts}[sys.argv[1]]()
