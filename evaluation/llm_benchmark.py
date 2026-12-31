"""Score the configured language model on CUAD contracts, alone and together with the local CUAD model.

    LLM_API_KEY=... python -m evaluation.llm_benchmark --contracts 10

Uses validation contracts by default, sends their (public) text to the configured provider, and writes the provider, model and sample size
next to every number. With ``LLM_PROVIDER=mock`` it measures the offline rules engine, and says so.
"""
from __future__ import annotations

import argparse
import json
import random

from agents.classification_agent import _chunks, _classify_chunk, _ground
from agents.cuad_agent import SEP
from core.llm import get_gateway
from core.settings import BASE_DIR, get_settings
from cuad.extractor import get_extractor
from cuad.metrics import Prediction, counts, match, prf
from cuad.prepare import load
from cuad.splits import SEED, read_splits
from cuad.taxonomy import CATEGORIES

PAGE = 3000


def pages_of(text: str) -> list[dict]:
    """Cut a contract into page-sized pieces that join back to exactly the same offsets."""
    out, at = [], 0
    while at < len(text):
        end = min(len(text), at + PAGE)
        if end < len(text):
            cut = text.rfind(SEP, at + PAGE // 2, end)
            end = cut if cut > 0 else end
        out.append({"page": len(out) + 1, "text": text[at:end], "offset": at})
        at = end + (len(SEP) if text[end:end + len(SEP)] == SEP else 0)
    return out


def read(text: str) -> tuple[list[Prediction], int, int]:
    s, pages = get_settings(), pages_of(text)
    by_no, start = {p["page"]: p["text"] for p in pages}, {p["page"]: p["offset"] for p in pages}
    results = [_classify_chunk((c, False)) for c in _chunks(pages, s.pages_per_chunk, s.chunk_overlap_pages, None)]
    good, bad = _ground([i for r in results for i in r["items"]], by_no, [], set(by_no))
    preds = [Prediction(t, start[c["evidence"]["page"]] + c["evidence"]["char_start"], start[c["evidence"]["page"]] + c["evidence"]["char_end"], c["evidence"]["quote"], c["confidence"])
             for c in good for t in c["clause_types"]]
    return preds, len(good) + len(bad), len(bad)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--contracts", type=int, default=10)
    ap.add_argument("--split", choices=["validation", "test"], default="validation")
    a = ap.parse_args()
    titles = sorted(read_splits()[a.split])
    random.Random(SEED).shuffle(titles)
    contracts, ex, info = list(load(set(titles[:a.contracts]))), get_extractor(), get_gateway().info()
    llm, local, proposed, invented = {}, {}, 0, 0
    for i, c in enumerate(contracts, 1):
        llm[c.title], n, x = read(c.text)
        local[c.title] = ex.findings(c.text) if ex else []
        proposed, invented = proposed + n, invented + x
        print(f"  {i}/{len(contracts)} {c.title[:60]}", flush=True)
    both = {t: llm[t] + local[t] for t in llm}
    out = {"provider": info["provider"], "model": info["model"], "offline_rules_engine": info["mock"], "split": a.split, "contracts": len(contracts),
           "annotations": sum(len(c.annotations) for c in contracts), "quotes_proposed": proposed, "quotes_not_in_the_document": invented}
    for name, preds in (("language_model", llm), (ex.name if ex else "local_model", local), ("both_together", both)):
        s = match(contracts, preds)
        tp, fp, fn = (sum(x) for x in zip(*(counts(s, k, -1) for k in CATEGORIES), strict=True))
        out[name] = {**prf(tp, fp, fn), "tp": tp, "fp": fp, "fn": fn}
        print(name, out[name])
    f = BASE_DIR / "evaluation" / "results" / f"cuad-{info['model'].replace('/', '-')}.{a.split}.json"
    f.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("written to", f.relative_to(BASE_DIR))


if __name__ == "__main__":
    main()
