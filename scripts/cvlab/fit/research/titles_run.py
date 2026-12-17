"""Vectors for job titles from a sentence model made for job titles (TechWolf's JobBERT-v3, MIT licence, as
`GrishaKushnir/jobbert-onnx`), run on this machine. With the environment that holds `onnxruntime`:

    ~/.cache/job-search-app/fit-embed/bin/python scripts/cvlab/fit/research/titles_run.py \
        <the model's folder> <texts.jsonl> <folder to write to> [anchor|positive]

Reads `id` and `text` a line, writes `ids.json` and `vectors.npy`, one unit vector a text: the model's token
vectors averaged, then one of its two last layers, read from its file by hand since nothing here reads that
format: `anchor` for a job title, `positive` for what the model was taught to set beside a title, the skills
a job asks for. It imports nothing of the repository's.
"""

from __future__ import annotations

import json
import struct
import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Padding, Tokenizer, Truncation

TOKENS, BATCH = 64, 64


def last_layer(folder: Path):
    """A last layer's weights and what it does after them, from its safetensors file and its settings."""
    raw = (folder / "model.safetensors").read_bytes()
    size = struct.unpack("<Q", raw[:8])[0]
    parts = {}
    for name, each in json.loads(raw[8:8 + size]).items():
        if name != "__metadata__":
            start, end = each["data_offsets"]
            kind = {"F32": np.float32, "F16": np.float16}[each["dtype"]]
            parts[name.rsplit(".", 1)[-1]] = np.frombuffer(
                raw[8 + size + start:8 + size + end], dtype=kind).reshape(each["shape"]).astype(np.float32)
    settings = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    tanh = "Tanh" in settings.get("activation_function", "")
    return parts["weight"], parts.get("bias"), np.tanh if tanh else (lambda x: x)


def main(model: str, texts: str, kept: str, side: str = "anchor") -> None:
    folder, out = Path(model), Path(kept)
    rows = [json.loads(line) for line in Path(texts).read_text(encoding="utf-8").splitlines() if line]
    session = ort.InferenceSession(str(folder / "onnx" / "model.onnx"), providers=["CPUExecutionProvider"])
    wanted = {each.name for each in session.get_inputs()}
    settings = Tokenizer.from_file(str(folder / "tokenizer.json"))
    settings.truncation = Truncation(max_length=TOKENS)
    pad = "<pad>"  # the model's filler token, not a secret
    settings.padding = Padding(pad_id=settings.compile().token_to_id(pad), pad_token=pad)
    reader = settings.compile()
    weight, bias, after = last_layer(folder / "2_Router" / f"{side}_0_Dense")
    made, started = [], time.monotonic()
    for start in range(0, len(rows), BATCH):
        read = reader.encode_batch([row["text"] for row in rows[start:start + BATCH]])
        feed = {"input_ids": np.array([each.ids for each in read], dtype=np.int64),
                "attention_mask": np.array([each.attention_mask for each in read], dtype=np.int64)}
        if "token_type_ids" in wanted:
            feed["token_type_ids"] = np.zeros_like(feed["input_ids"])
        hidden = next(each for each in session.run(None, feed) if each.ndim == 3)
        mask = feed["attention_mask"][:, :, None].astype(np.float32)
        mean = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
        vector = after(mean @ weight.T + (bias if bias is not None else 0.0))
        made.append((vector / np.linalg.norm(vector, axis=1, keepdims=True)).astype(np.float32))
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "vectors.npy", np.concatenate(made))
    (out / "ids.json").write_text(json.dumps([row["id"] for row in rows]), encoding="utf-8")
    took = time.monotonic() - started
    print(f"{len(rows)} texts read as {side} in {took:.0f} s, {len(rows) / took:.0f} a second; kept in {out}")


if __name__ == "__main__":
    main(*sys.argv[1:5])
