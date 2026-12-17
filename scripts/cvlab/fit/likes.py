"""The title model's part of every pair of the evaluation (`likes.json`), made by the model as the site runs
it (`libs.titlemodel`). In the environment that holds the model's packages, which is not the gates':

    .venv/bin/python -m scripts.cvlab.fit.model asked                       # asked.json: every title
    <python with onnxruntime> -m scripts.cvlab.fit.likes <the model's folder>   # likes.json, from it

A posting keeps the place of the reference title its own is most like, as on the site; a person their byte at
each place a posting of theirs has, which is all of their table a score of the evaluation reads. It imports
nothing of the repository's but the model.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from libs.titlemodel import Model

HERE = Path(__file__).parent
ASKED, LIKES = HERE.parent / "out" / "fit" / "asked.json", HERE / "likes.json"


def main(folder: str) -> None:
    asked = json.loads(ASKED.read_text(encoding="utf-8"))
    model = Model(folder, threads=os.cpu_count() or 1)
    numbers = dict(zip(asked["postings"], model.numbers(list(asked["postings"].values())), strict=True))
    likes = {}
    for person, titles in asked["people"].items():
        table = model.table(titles)
        places = sorted({numbers[str(job)] for name, job in asked["pairs"] if name == person})
        likes[person] = {str(place): table[place] for place in places}
    LIKES.write_text(json.dumps({"references": asked["references"], "numbers": numbers, "likes": likes},
                                separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(numbers)} postings and {len(likes)} people read; written {LIKES}")


if __name__ == "__main__":
    main(sys.argv[1])
