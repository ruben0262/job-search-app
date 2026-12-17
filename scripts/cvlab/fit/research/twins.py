"""Twins: a person's documents translated into another language, every fact kept, with a line saying they
speak both (`v5.py` says what they measure). The translations are written by an agent into one file, a
document after another under a `=== <person>.<language>/<file> ===` line; this cuts that file into
`scripts/cvlab/fit/twins/<person>.<language>/`, with the person's `candidate.json` and both languages in it.

    PYTHONPATH=. python -m scripts.cvlab.fit.research.twins <file> [<file> ...]
"""

from __future__ import annotations

import json
import pathlib
import re
import sys

from scripts.cvlab.fit.build import FIT, PANEL

TWINS = FIT / "twins"
_HEAD = re.compile(r"^=== ([\w-]+\.[a-z]{2})/([\w-]+\.txt) ===\s*$", re.M)


def cut(path: pathlib.Path) -> None:
    text = path.read_text(encoding="utf-8")
    heads = list(_HEAD.finditer(text))
    for head, after in zip(heads, [*heads[1:], None], strict=True):
        folder, filename = head.groups()
        person, language = folder.rsplit(".", 1)
        body = text[head.end():after.start() if after else len(text)].strip()
        if not (PANEL / person / filename).exists():
            raise SystemExit(f"{folder}/{filename}: {person} has no {filename}")
        (TWINS / folder).mkdir(parents=True, exist_ok=True)
        (TWINS / folder / filename).write_text(body + "\n", encoding="utf-8")
        candidate = json.loads((PANEL / person / "candidate.json").read_text(encoding="utf-8"))
        candidate["languages"] = list(dict.fromkeys([*candidate.get("languages", []), language]))
        (TWINS / folder / "candidate.json").write_text(json.dumps(candidate, ensure_ascii=False) + "\n",
                                                       encoding="utf-8")
    for folder in sorted({head.group(1) for head in heads}):
        person = folder.rsplit(".", 1)[0]
        have = {each.name for each in (TWINS / folder).glob("*.txt")}
        want = {each.name for each in (PANEL / person).glob("*.txt")}
        words = sum(len(each.read_text(encoding="utf-8").split()) for each in (TWINS / folder).glob("*.txt"))
        was = sum(len(each.read_text(encoding="utf-8").split()) for each in (PANEL / person).glob("*.txt"))
        print(f"{folder:24s} {len(have)} file(s), {words} words (theirs: {was})"
              + (f"  MISSING {sorted(want - have)}" if want - have else ""))


if __name__ == "__main__":
    for name in sys.argv[1:]:
        cut(pathlib.Path(name))
