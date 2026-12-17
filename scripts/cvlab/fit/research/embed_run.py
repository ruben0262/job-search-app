"""Vectors for the texts `embedder.py` lists, from a small multilingual sentence model run on this machine
(no call to anybody: the model is a file). Run with the environment that holds `onnxruntime` and
`tokenizers`, which the repository's does not:

    ~/.cache/job-search-app/fit-embed/bin/python scripts/cvlab/fit/research/embed_run.py \
        <model.onnx> <tokenizer.json> scripts/cvlab/out/fit/embed

Reads `<folder>/texts.jsonl` (`id`, `text`, `kind`: a `line` is read to 128 tokens, a `doc` to 512), and
writes `<folder>/ids.json` and `<folder>/vectors.npy`, one unit vector a text, keeping the ones already
there. It imports nothing of the repository's, so it runs in an environment that has none of it.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Padding, Tokenizer, Truncation

# multilingual-e5 was trained with this in front of a text compared with another of its kind.
PREFIX = "query: "
TOKENS = {"line": 128, "doc": 512}
BATCH = {"line": 64, "doc": 8}


def main(model: str, tokenizer: str, folder: str) -> None:
    root = Path(folder)
    listed = (root / "texts.jsonl").read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in listed if line]
    ids_path, vectors_path = root / "ids.json", root / "vectors.npy"
    ids: list[str] = json.loads(ids_path.read_text(encoding="utf-8")) if ids_path.exists() else []
    kept = [np.load(vectors_path)] if vectors_path.exists() else []
    known = set(ids)
    session = ort.InferenceSession(model, providers=["CPUExecutionProvider"])
    wanted = {each.name for each in session.get_inputs()}
    started, done = time.monotonic(), 0
    for kind, limit in TOKENS.items():
        todo = sorted((row for row in rows if row["kind"] == kind and row["id"] not in known),
                      key=lambda row: len(row["text"]))
        if not todo:
            continue
        # tokenizers 1.0: settings are set on the editable tokenizer, and a compiled copy of it encodes.
        settings = Tokenizer.from_file(tokenizer)
        settings.truncation = Truncation(max_length=limit)
        pad = "<pad>"  # the model's filler token, not a secret
        settings.padding = Padding(pad_id=settings.compile().token_to_id(pad), pad_token=pad)
        reader = settings.compile()
        for start in range(0, len(todo), BATCH[kind]):
            batch = todo[start:start + BATCH[kind]]
            read = reader.encode_batch([PREFIX + row["text"] for row in batch])
            feed = {"input_ids": np.array([each.ids for each in read], dtype=np.int64),
                    "attention_mask": np.array([each.attention_mask for each in read], dtype=np.int64)}
            if "token_type_ids" in wanted:
                feed["token_type_ids"] = np.zeros_like(feed["input_ids"])
            hidden = session.run(None, feed)[0]
            mask = feed["attention_mask"][:, :, None].astype(np.float32)
            mean = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
            kept.append((mean / np.linalg.norm(mean, axis=1, keepdims=True)).astype(np.float32))
            ids += [row["id"] for row in batch]
            done += len(batch)
            if (start // BATCH[kind]) % 50 == 0:
                rate = done / (time.monotonic() - started)
                print(f"{kind}: {start + len(batch)} of {len(todo)}, {rate:.0f} texts a second", flush=True)
    if kept:
        np.save(vectors_path, np.concatenate(kept))
        ids_path.write_text(json.dumps(ids), encoding="utf-8")
    print(f"{done} texts read in {time.monotonic() - started:.0f} s; {len(ids)} vectors kept in {root}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
