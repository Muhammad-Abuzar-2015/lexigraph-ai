"""Read-only views of the CUAD benchmark and the evaluation results. User documents are stored elsewhere and never appear here."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query

from api.deps import get_principal
from cuad import paths
from cuad.extractor import get_extractor, installed
from cuad.metrics import is_match
from cuad.taxonomy import CATEGORIES

router = APIRouter(prefix="/api", dependencies=[Depends(get_principal)])


def _json(path: Path) -> dict | list | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


@lru_cache(maxsize=1)
def _examples() -> list[dict]:
    p = paths.BASE / "knowledge" / "cuad" / "examples.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


@lru_cache(maxsize=1)
def _index() -> list[dict]:
    """Title, split and size of every contract, without holding 27 MB of text in memory."""
    from cuad.prepare import load
    from cuad.splits import read_splits

    where = {t: k for k, v in read_splits().items() if k != "meta" for t in v}
    return [{"id": i, "title": c.title, "split": where.get(c.title, "excluded"), "characters": len(c.text), "annotations": len(c.annotations),
             "categories": sorted({a.category for a in c.annotations}, key=CATEGORIES.index)} for i, c in enumerate(load())]


def _downloaded() -> bool:
    return paths.CONTRACTS.exists() and (paths.SPLITS / "splits.json").exists()


@router.get("/dataset")
def dataset():
    ex = get_extractor()
    valid = _json(paths.METADATA / "validation.json") or {}
    return {"provenance": _json(paths.METADATA / "provenance.json"), "statistics": _json(paths.METADATA / "statistics.json"), "categories": _json(paths.METADATA / "categories.json"),
            "validation": {k: v for k, v in valid.items() if k not in {"examples"}}, "contracts_available": _downloaded(), "active_model": ex.name if ex else None, "installed_models": installed(),
            "example_passages": len(_examples())}


@router.get("/dataset/categories/{name:path}")
def category(name: str, limit: int = Query(12, ge=1, le=60)):
    if name not in CATEGORIES:
        raise HTTPException(404, "Unknown category")
    rows = [x for x in _examples() if x["category"] == name]
    return {"name": name, "examples": rows[:limit], "total": len(rows)}


@router.get("/dataset/contracts")
def contracts(split: str | None = Query(None, pattern="^(train|validation|test|excluded)$"), q: str = "", category: str | None = None, offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100)):
    if not _downloaded():
        return {"available": False, "total": 0, "items": []}
    rows = [r for r in _index() if (not split or r["split"] == split) and q.lower() in r["title"].lower() and (not category or category in r["categories"])]
    return {"available": True, "total": len(rows), "items": rows[offset:offset + limit]}


@router.get("/dataset/contracts/{cid}")
def contract(cid: int, start: int = Query(0, ge=0), length: int = Query(12000, ge=500, le=40000)):
    """A window of one contract with its annotations, and what the installed model finds there when the contract was not used for training."""
    if not _downloaded() or not 0 <= cid < len(_index()):
        raise HTTPException(404, "Contract not available")
    from cuad.prepare import load

    row = _index()[cid]
    c = next(load({row["title"]}))
    end = min(len(c.text), start + length)
    anns = [a.model_dump() for a in c.annotations if a.start < end and a.end > start]
    preds = None
    ex = get_extractor()
    if ex and row["split"] in {"validation", "test"}:
        preds = [{"category": p.category, "start": p.start, "end": p.end, "score": round(p.score, 3),
                  "matches": any(a.category == p.category and is_match(p.category, a.text, p.text) for a in c.annotations)} for p in _predictions(cid) if p.start < end and p.end > start]
    return {**row, "start": start, "end": end, "text": c.text[start:end], "annotations": anns, "predictions": preds, "model": ex.name if ex else None}


@lru_cache(maxsize=16)
def _predictions(cid: int):
    from cuad.prepare import load

    return get_extractor().findings(next(load({_index()[cid]["title"]})).text)


@router.get("/evaluation")
def evaluation():
    """Every benchmark file on disk, without the per-category error quotes (fetched on demand)."""
    from cuad.benchmark import PUBLISHED

    runs = []
    for f in sorted(paths.EVALUATION.glob("cuad-*.json")):
        r = _json(f)
        runs.append({k: v for k, v in r.items() if k != "errors"})
    ex = get_extractor()
    return {"runs": runs, "published": PUBLISHED, "retrieval": _json(paths.EVALUATION / "retrieval.validation.json"), "active_model": ex.name if ex else None, "installed_models": installed(),
            "test_runs": [json.loads(x) for x in (paths.EVALUATION / "test_runs.jsonl").read_text().splitlines()] if (paths.EVALUATION / "test_runs.jsonl").exists() else []}


@router.get("/evaluation/{model}/{split}/errors")
def errors(model: str, split: str, category: str):
    if model not in {"cuad-linear", "cuad-roberta", "cuad-combined"} or split not in {"validation", "test"}:
        raise HTTPException(404, "No such benchmark")
    r = _json(paths.EVALUATION / f"{model}.{split}.json")
    hit = next((e for e in (r or {}).get("errors", []) if e["category"] == category), None)
    if hit is None:
        raise HTTPException(404, "No such benchmark or category")
    return hit
