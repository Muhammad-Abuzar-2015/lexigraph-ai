"""Run an extractor over a split and write a benchmark report.

Thresholds are chosen on validation only and saved with the model. The test split is scored with those frozen thresholds;
each test run is appended to ``data/evaluation/test_runs.jsonl`` so repeated peeking would be visible.
"""
from __future__ import annotations

import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

from cuad import paths
from cuad.metrics import Prediction, best_threshold, full_report, is_match, match
from cuad.prepare import load
from cuad.splits import read_splits
from cuad.taxonomy import CATEGORIES

# From Table 2 of the CUAD paper (arXiv 2103.06268). Quoted for context, not run here.
PUBLISHED = [
    {"model": "BERT-base", "aupr": 0.324, "precision_at_80_recall": 0.082},
    {"model": "RoBERTa-base", "aupr": 0.426, "precision_at_80_recall": 0.311},
    {"model": "RoBERTa-large", "aupr": 0.482, "precision_at_80_recall": 0.381},
    {"model": "DeBERTa-xlarge", "aupr": 0.478, "precision_at_80_recall": 0.440},
]


def _errors(contracts, preds: dict[str, list[Prediction]], thresholds: dict[str, float], per: int = 3) -> list[dict]:
    """A few concrete misses and false alarms per category, quoted from the public dataset."""
    out = []
    for cat in CATEGORIES:
        missed, false = [], []
        for c in contracts:
            gold = [a for a in c.annotations if a.category == cat]
            ps = [p for p in preds[c.title] if p.category == cat and p.score >= thresholds.get(cat, 0.5)]
            for a in gold:
                if len(missed) < per and not any(is_match(cat, a.text, p.text) for p in ps):
                    near = max((p.score for p in preds[c.title] if p.category == cat and p.start < a.end and p.end > a.start), default=0.0)
                    missed.append({"contract": c.title, "text": a.text[:260], "best_score": round(near, 3)})
            for p in ps:
                if len(false) < per and not any(is_match(cat, a.text, p.text) for a in gold):
                    false.append({"contract": c.title, "text": p.text[:260], "score": round(p.score, 3), "category_annotated_elsewhere": bool(gold)})
        out.append({"category": cat, "missed": missed, "false_alarms": false})
    return out


def run(model, split: str, folder: Path, training: dict | None = None, log=print) -> dict:
    contracts = list(load(set(read_splits()[split])))
    started, preds = time.perf_counter(), {}
    for i, c in enumerate(contracts):
        preds[c.title] = model.predict(c.text)
        if i % 20 == 19:
            log(f"  {i + 1}/{len(contracts)} contracts")
    seconds = time.perf_counter() - started
    s = match(contracts, preds)
    tfile = folder / "thresholds.json"
    if split == "validation":
        thresholds = {c: best_threshold(s, c) for c in CATEGORIES}
        tfile.write_text(json.dumps(thresholds, indent=1), encoding="utf-8")
    else:
        thresholds = json.loads(tfile.read_text(encoding="utf-8"))  # frozen: never refitted here
    rep = {"model": model.name, "split": split, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "contracts": len(contracts),
           "annotations": sum(len(c.annotations) for c in contracts), "seconds": round(seconds, 1), "seconds_per_contract": round(seconds / len(contracts), 3),
           "hardware": f"{platform.machine()} CPU, no GPU", "thresholds_from": "validation", "training": training or {},
           "matching": "Word-set Jaccard overlap of at least 0.5, as in the CUAD authors' evaluate.py", **full_report(s, thresholds),
           "errors": _errors(contracts, preds, thresholds)}
    (paths.EVALUATION / f"{model.name}.{split}.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    if split == "test":
        with (paths.EVALUATION / "test_runs.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({k: rep[k] for k in ("model", "created_at", "aupr", "precision_at_80_recall")}) + "\n")
    return rep
