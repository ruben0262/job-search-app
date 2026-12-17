"""Vectors for whole texts from a larger sentence model that is told what the comparison is for
(Qwen3-Embedding, Apache-2.0, as `onnx-community/Qwen3-Embedding-0.6B-ONNX`), run on this machine. With the
environment that holds `onnxruntime`:

    ~/.cache/job-search-app/fit-embed/bin/python scripts/cvlab/fit/research/whole_run.py \
        <model.onnx> <tokenizer.json> <texts.jsonl> <folder to write to> [most tokens]

Reads `id`, `text` and `ask` a line: a text that asks (a person) is given the model's one-sentence
instruction (`TOLD`) in the frame it was taught with, a text that is looked for (a posting) is read as it
is. Writes `ids.json` and `vectors.npy`, one unit vector a text (the model's last place), kept as it goes
and taken up again if stopped. One text at a time, so nothing is padded. It imports nothing of the
repository's.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer, Truncation

TOLD = ("Given everything one job seeker wrote about themselves (CV, letter, notes), retrieve the job "
        "postings this person is a strong candidate for")
FRAME = "Instruct: {told}\nQuery:{text}"
EVERY = 50


def feed_of(session, ids: np.ndarray) -> dict:
    """The tokens, their places, and an empty memory: the model is a language model read once."""
    feed = {}
    for each in session.get_inputs():
        if each.name == "input_ids":
            feed[each.name] = ids
        elif each.name == "attention_mask":
            feed[each.name] = np.ones_like(ids)
        elif each.name == "position_ids":
            feed[each.name] = np.arange(ids.shape[1], dtype=np.int64)[None, :]
        elif each.name.startswith("past_"):
            shape = [1 if at == 0 else (size if isinstance(size, int) else 0)
                     for at, size in enumerate(each.shape)]
            feed[each.name] = np.zeros(shape, dtype=np.float16 if "float16" in each.type else np.float32)
        else:
            raise SystemExit(f"an input this runner does not know: {each.name} {each.type} {each.shape}")
    return feed


def main(model: str, tokenizer: str, texts: str, kept: str, most: int = 1_024) -> None:
    out = Path(kept)
    out.mkdir(parents=True, exist_ok=True)
    ids_path, vectors_path = out / "ids.json", out / "vectors.npy"
    ids: list[str] = json.loads(ids_path.read_text(encoding="utf-8")) if ids_path.exists() else []
    made = list(np.load(vectors_path)) if vectors_path.exists() else []
    known = set(ids)
    listed = Path(texts).read_text(encoding="utf-8").splitlines()
    rows = [row for row in map(json.loads, filter(None, listed)) if row["id"] not in known]
    session = ort.InferenceSession(model, providers=["CPUExecutionProvider"])
    settings = Tokenizer.from_file(tokenizer)
    settings.truncation = Truncation(max_length=most)
    reader = settings.compile()
    started, tokens = time.monotonic(), 0
    for done, row in enumerate(rows, start=1):
        text = FRAME.format(told=TOLD, text=row["text"]) if row.get("ask") else row["text"]
        read = np.array([reader.encode(text).ids], dtype=np.int64)
        last = session.run(["last_hidden_state"], feed_of(session, read))[0][0, -1].astype(np.float32)
        made.append(last / np.linalg.norm(last))
        ids.append(row["id"])
        tokens += read.shape[1]
        if done % EVERY == 0 or done == len(rows):
            np.save(vectors_path, np.array(made))
            ids_path.write_text(json.dumps(ids), encoding="utf-8")
            took = time.monotonic() - started
            print(f"{done} of {len(rows)}, {took / done:.2f} s a text, {tokens / done:.0f} tokens each",
                  flush=True)
    print(f"{len(ids)} vectors in {out}")


if __name__ == "__main__":
    main(*sys.argv[1:5], *(int(value) for value in sys.argv[5:6]))
