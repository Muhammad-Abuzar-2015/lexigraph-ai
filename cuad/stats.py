"""Dataset statistics, computed from the processed contracts."""
from __future__ import annotations

import json
import statistics as st

from cuad import paths
from cuad.prepare import load
from cuad.splits import read_splits
from cuad.taxonomy import CATEGORIES


def _q(xs: list[int]) -> dict:
    xs = sorted(xs)
    if not xs:
        return {}
    return {"min": xs[0], "median": int(st.median(xs)), "p90": xs[int(0.9 * (len(xs) - 1))], "max": xs[-1], "mean": round(st.fmean(xs), 1)}


def compute() -> dict:
    s = read_splits()
    where = {t: k for k in ("train", "validation", "test", "excluded") for t in s[k]}
    cats = {c: {"name": c, "annotations": 0, "contracts": 0, "lengths": [], "by_split": {k: {"annotations": 0, "contracts": 0} for k in ("train", "validation", "test", "excluded")}} for c in CATEGORIES}
    lengths, per_contract, words = [], [], 0
    splits = {k: {"contracts": 0, "annotations": 0} for k in ("train", "validation", "test", "excluded")}
    multi = 0
    for c in load():
        k = where[c.title]
        lengths.append(len(c.text))
        words += len(c.text.split())
        per_contract.append(len(c.annotations))
        splits[k]["contracts"] += 1
        splits[k]["annotations"] += len(c.annotations)
        spans: dict[tuple[int, int], set[str]] = {}
        for a in c.annotations:
            d = cats[a.category]
            d["annotations"] += 1
            d["by_split"][k]["annotations"] += 1
            d["lengths"].append(a.end - a.start)
            spans.setdefault((a.start, a.end), set()).add(a.category)
        multi += sum(len(v) > 1 for v in spans.values())
        for cat in {a.category for a in c.annotations}:
            cats[cat]["contracts"] += 1
            cats[cat]["by_split"][k]["contracts"] += 1
    n = len(lengths)
    out = {"contracts": n, "annotations": sum(per_contract), "categories": len(CATEGORIES), "words": words,
           "contract_characters": _q(lengths), "annotations_per_contract": _q(per_contract), "spans_with_several_categories": multi, "splits": splits,
           "per_category": [{**{k: v for k, v in d.items() if k != "lengths"}, "share_of_contracts": round(d["contracts"] / n, 4), "characters": _q(d["lengths"])} for d in cats.values()]}
    (paths.METADATA / "statistics.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    return out
