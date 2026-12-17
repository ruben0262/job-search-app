"""Marks for pairs of texts from a model that reads the two together, run on this machine: the model is a
file and nobody is called. Run with the environment that holds `onnxruntime` and `tokenizers`, which the
repository's does not:

    ~/.cache/job-search-app/fit-embed/bin/python scripts/cvlab/fit/research/pair_run.py \
        <kind> <model.onnx> <tokenizer.json> <texts.jsonl> <marks.json> [most tokens a pair]

`texts.jsonl` holds `id`, `a` (what is asked with: the person) and `b` (what is read: the posting); the marks
are written as `{id: mark}`, kept as it goes and taken up again if stopped, with how many pairs a second it
read. It imports nothing of the repository's. Three kinds of model:

- `pair`: a reranker that takes the two texts as a pair and gives one number (mMiniLM, mmBERT, BGE, GTE).
- `asked`: Qwen3-Reranker, which is told in words what a match is (`ASKED`) and gives yes against no.
- `marked`: a small language model given the rubric in short (`RUBRIC`) and read at the one place where it
  would write a digit: the mark is the average digit by how likely it holds each, so nothing is generated.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Padding, Tokenizer, Truncation

BATCH = 8
# What a match is, for a model that is told (`asked`), and the frame Qwen3-Reranker was trained with.
ASKED = (
    "The Query is everything one job seeker wrote about themselves (CV, letter, notes). The Document is a "
    "job posting. Judge whether this person is a strong candidate for this job: the same kind of work they "
    "have done or plainly could do, at their level, with the requirements it states met.")
ASKED_FRAME = (
    "<|im_start|>system\nJudge whether the Document meets the requirements based on the Query and the "
    "Instruct provided. Note that the answer can only be \"yes\" or \"no\".<|im_end|>\n"
    "<|im_start|>user\n<Instruct>: {told}\n<Query>: {a}\n<Document>: {b}<|im_end|>\n"
    "<|im_start|>assistant\n<think>\n\n</think>\n\n")
# The bench's rubric (`rubric.md`) in short, on a scale of one digit, for a model that marks (`marked`).
RUBRIC = """\
You are an experienced recruiter. Judge how well one job fits one person, from what the person wrote (CV,
cover letter, notes) and the job posting. Weigh, in this order:
1. The work: is the day-to-day of this job the kind of work they have done, or plainly could do from what
they have done? A shared word is not shared work.
2. The level: does its seniority match their years and the responsibility they have held?
3. What the posting requires (a licence, a qualification, a language, years): missing one they cannot get
soon means at most 3.
4. What it would like.
Ignore location, salary and contract type.
Answer with one digit and nothing else:
9 their own job: same work, same level, every requirement met
8 same work and level, a nice-to-have missing
7 same work, one small gap
6 same field, a clear gap they could bridge
5 a credible stretch: a neighbouring role or a level away
4 a long shot: the same broad field with several gaps
3 a different role where only some skills carry over, or a requirement they cannot meet
2 shares words or a setting with their work but is a different job
1 a different trade with little in common
0 nothing in common"""
MARKED_FRAME = (
    "<|im_start|>system\n{told}<|im_end|>\n<|im_start|>user\nTHE PERSON\n{a}\n\nTHE JOB POSTING\n{b}\n\n"
    "The mark, one digit:<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n")


def table_of(model: str):
    """A larger language model keeps its table of tokens in a file of its own beside it."""
    beside = Path(model).with_name(Path(model).name.replace("decoder_model_merged", "embed_tokens"))
    return ort.InferenceSession(str(beside), providers=["CPUExecutionProvider"]) if beside.exists() else None


def feed_of(session, ids: np.ndarray, mask: np.ndarray, table=None) -> dict:
    """What this model asks for beyond the tokens: empty memory for a language model, places, token kinds."""
    feed = {}
    for each in session.get_inputs():
        if each.name == "input_ids":
            feed[each.name] = ids
        elif each.name == "inputs_embeds":
            feed[each.name] = table.run(None, {"input_ids": ids})[0]
        elif each.name == "attention_mask":
            feed[each.name] = mask
        elif each.name == "token_type_ids":
            feed[each.name] = np.zeros_like(ids)
        elif each.name == "position_ids":  # a model that also reads pictures counts places three ways
            places = np.tile(np.arange(ids.shape[1], dtype=np.int64), (ids.shape[0], 1))
            feed[each.name] = np.stack([places] * 3) if len(each.shape) == 3 else places
        elif each.name == "num_logits_to_keep":
            feed[each.name] = np.array(1, dtype=np.int64)
        elif each.name.startswith("past_"):  # nothing read yet: no memory, and a state of noughts
            shape = [ids.shape[0] if at == 0 else (size if isinstance(size, int) else 0)
                     for at, size in enumerate(each.shape)]
            feed[each.name] = np.zeros(shape, dtype=np.float16 if "float16" in each.type else np.float32)
        else:
            raise SystemExit(f"an input this runner does not know: {each.name} {each.type} {each.shape}")
    return feed


def main(kind: str, model: str, tokenizer: str, texts: str, kept: str, *, most: int = 512) -> None:
    listed = Path(texts).read_text(encoding="utf-8").splitlines()
    out = Path(kept)
    marks = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    rows = [row for row in map(json.loads, filter(None, listed)) if row["id"] not in marks]
    rows.sort(key=lambda row: len(row["a"]) + len(row["b"]))
    session = ort.InferenceSession(model, providers=["CPUExecutionProvider"])
    table = table_of(model) if "inputs_embeds" in {each.name for each in session.get_inputs()} else None
    settings = Tokenizer.from_file(tokenizer)
    if kind == "pair":  # a framed text is never cut: its end is what the model answers at
        settings.truncation = Truncation(max_length=most)
        pad = "<pad>" if settings.compile().token_to_id("<pad>") is not None else "[PAD]"
        settings.padding = Padding(pad_id=settings.compile().token_to_id(pad), pad_token=pad)
    reader = settings.compile()
    digits = [reader.token_to_id(str(digit)) for digit in range(10)] if kind == "marked" else []
    started, done, tokens = time.monotonic(), 0, 0
    step = BATCH if kind == "pair" else 1
    for start in range(0, len(rows), step):
        batch = rows[start:start + step]
        if kind == "pair":
            read = reader.encode_batch([(row["a"], row["b"]) for row in batch])
        else:
            frame, told = (ASKED_FRAME, ASKED) if kind == "asked" else (MARKED_FRAME, RUBRIC)
            read = reader.encode_batch([frame.format(told=told, a=row["a"], b=row["b"]) for row in batch],
                                       add_special_tokens=False)
        ids = np.array([each.ids for each in read], dtype=np.int64)
        mask = np.array([each.attention_mask for each in read], dtype=np.int64)
        said = session.run(None, feed_of(session, ids, mask, table))[0]
        if kind == "marked":  # the last place's guess at the next token, over the ten digits
            last = said[:, -1, :][:, digits].astype(np.float64)
            share = np.exp(last - last.max(axis=1, keepdims=True))
            said = (share / share.sum(axis=1, keepdims=True)) @ np.arange(10.0)
        else:
            said = said.reshape(len(batch), -1)[:, -1]
        marks.update({row["id"]: float(mark) for row, mark in zip(batch, said, strict=True)})
        done, tokens = done + len(batch), tokens + int(mask.sum())
        if (start // step) % 25 == 0:
            took = time.monotonic() - started
            print(f"{done} of {len(rows)}, {done / took:.2f} pairs a second, {tokens / done:.0f} tokens each",
                  flush=True)
            out.write_text(json.dumps(marks), encoding="utf-8")
    out.write_text(json.dumps(marks), encoding="utf-8")
    took = time.monotonic() - started
    if done:
        print(f"{done} pairs read in {took:.0f} s: {done / took:.2f} a second, {took / done:.2f} s a pair, "
              f"{tokens / done:.0f} tokens a pair; {len(marks)} marks in {out}")


if __name__ == "__main__":
    main(*sys.argv[1:6], most=int(sys.argv[6]) if len(sys.argv) > 6 else 512)
