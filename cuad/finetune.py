"""Command behind ``python -m cuad train-transformer``."""
from __future__ import annotations

import json
from pathlib import Path

from cuad import paths
from cuad.prepare import load
from cuad.splits import read_splits

TRANSFORMER = paths.MODELS / "cuad-roberta"


def run(base: str, epochs: int = 2, batch: int = 8) -> dict:
    from cuad import transformer as t

    source = Path(base)
    tok = t.build_tokenizer(source)
    docs = []
    for c in load(set(read_splits()["train"])):
        ids, off = t.encode(tok, c.text)
        docs.append((ids, off, t.token_labels(off, c.annotations)))
    print(f"{len(docs)} training contracts, {sum(len(d[0]) for d in docs):,} tokens", flush=True)
    meta = t.train(docs, TRANSFORMER, source, epochs=epochs, batch=batch, log=lambda m: print(m, flush=True))
    meta["contracts"] = len(docs)
    (TRANSFORMER / "training.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return meta


