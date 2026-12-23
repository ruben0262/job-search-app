"""How alike two job titles are, in any language it was taught, from a sentence model made for job titles
(TechWolf's JobBERT-v3, MIT licence, in the form `GrishaKushnir/jobbert-onnx`). Run by us, in the describer's
own process and nowhere else: `deploy/docker/Dockerfile.harvester` puts its files in that image,
`services.harvester.describer` is its one user, and no call leaves the machine. It reads titles alone, never
a person and a posting together.

A title becomes a unit vector: the model's token vectors averaged, then its last layer for a title. Nothing is
kept at that size. A posting keeps the place of the reference title its own is most like (`numbers`), one
small number; a person keeps how like each reference title the titles they gave are (`table`), one byte a
reference. A score then looks one byte up (`libs.fit.expression`).

    python -m libs.titlemodel <the model's folder> <reference titles .json>

writes the reference titles' vectors beside the model (`REFERENCES`), which an image does once.

`onnxruntime` and `tokenizers` are in the harvester's image alone, so they are imported where the model is
loaded and not at the top. Nothing of the repository's is imported: the evaluation runs this file as it is.
"""
from __future__ import annotations

import json
import os
import struct
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np

# The most of a title the model reads, in its own pieces of words, and how many titles it reads at once: as
# every number kept for it was measured (`scripts/cvlab/fit/research/titles_run.py`).
TOKENS, BATCH = 64, 64
# One of the describer's two processors (`deploy/compose.yml`), the other left to its reading of texts
# (owner, 2026-12-18: "so they are separate").
THREADS = 1
REFERENCES = "references.npy"
# How like a title is, 0 to 1, as one byte.
BYTE = 255


def _last_layer(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """The weights of the model's last layer for a title, from its safetensors file, read by hand: eight
    bytes of length, a JSON header saying where each part lies, then the parts."""
    raw = path.read_bytes()
    size = struct.unpack("<Q", raw[:8])[0]
    parts = {}
    for name, each in json.loads(raw[8:8 + size]).items():
        if name != "__metadata__":
            start, end = each["data_offsets"]
            kind = {"F32": np.float32, "F16": np.float16}[each["dtype"]]
            parts[name.rsplit(".", 1)[-1]] = np.frombuffer(
                raw[8 + size + start:8 + size + end], dtype=kind).reshape(each["shape"]).astype(np.float32)
    return parts["weight"], parts["bias"]


def nearest(vectors: np.ndarray, references: np.ndarray) -> list[int]:
    """The place of the reference title each of these is most like."""
    return (vectors @ references.T).argmax(axis=1).tolist() if len(vectors) else []


def likeness(vectors: np.ndarray, references: np.ndarray) -> bytes:
    """How like each reference title the closest of these is, a byte a reference: 0 for none, or unlike."""
    if not len(vectors):
        return bytes(len(references))
    like = (vectors @ references.T).max(axis=0)
    return np.rint(np.clip(like, 0.0, 1.0) * BYTE).astype(np.uint8).tobytes()


class Model:
    """The model, loaded: 1.6 GB of memory for as long as it is held, and 1.85 GB for the moment it loads, as
    its file is read (2026-12-17, one thread)."""

    def __init__(self, folder: str | Path, threads: int = THREADS):
        import onnxruntime  # noqa: PLC0415 - in the harvester's image alone
        from tokenizers import Padding, Tokenizer, Truncation  # noqa: PLC0415 - the same

        folder = Path(folder)
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        # Without its own pool of memory: 1.6 GB held after reading, not 1.7, the vectors the same.
        options.enable_cpu_mem_arena = False
        self._session = onnxruntime.InferenceSession(str(folder / "onnx" / "model.onnx"), options,
                                                     providers=["CPUExecutionProvider"])
        self._typed = "token_type_ids" in {each.name for each in self._session.get_inputs()}
        settings = Tokenizer.from_file(str(folder / "tokenizer.json"))
        settings.truncation = Truncation(max_length=TOKENS)
        pad = "<pad>"  # the model's filler token, not a secret
        settings.padding = Padding(pad_id=settings.compile().token_to_id(pad), pad_token=pad)
        self._reader = settings.compile()
        self._weight, self._bias = _last_layer(folder / "2_Router" / "anchor_0_Dense" / "model.safetensors")
        kept = folder / REFERENCES
        self.references: np.ndarray | None = np.load(kept) if kept.exists() else None

    def read(self, titles: Sequence[str]) -> np.ndarray:
        """A unit vector a title."""
        made = [np.zeros((0, len(self._weight)), dtype=np.float32)]
        for start in range(0, len(titles), BATCH):
            read = self._reader.encode_batch(list(titles[start:start + BATCH]))
            feed = {"input_ids": np.array([each.ids for each in read], dtype=np.int64),
                    "attention_mask": np.array([each.attention_mask for each in read], dtype=np.int64)}
            if self._typed:
                feed["token_type_ids"] = np.zeros_like(feed["input_ids"])
            hidden = next(each for each in self._session.run(None, feed) if each.ndim == 3)
            mask = feed["attention_mask"][:, :, None].astype(np.float32)
            mean = (hidden * mask).sum(axis=1) / mask.sum(axis=1)
            # The layer's own settings say Tanh after it.
            vector = np.tanh(mean @ self._weight.T + self._bias)
            made.append((vector / np.linalg.norm(vector, axis=1, keepdims=True)).astype(np.float32))
        return np.concatenate(made)

    def numbers(self, titles: Sequence[str]) -> list[int]:
        """For each title, the place of the reference title it is most like."""
        return nearest(self.read(titles), self.references)

    def table(self, titles: Sequence[str]) -> bytes:
        """How like each reference title the titles a person gave are (`likeness`)."""
        return likeness(self.read(titles), self.references)


if __name__ == "__main__":
    where, listed = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    # Half the machine's processors, never all: an image is built beside the running site, and all four held
    # the server at its limit while this ran (owner, 2026-12-23).
    np.save(where / REFERENCES, Model(where, threads=max(THREADS, (os.cpu_count() or 2) // 2)).read(listed))
    print(f"{len(listed)} reference titles read; their vectors kept in {where / REFERENCES}")
