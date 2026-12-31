"""Pick the annotated passages shipped with the app for clause search and the dataset explorer. Training contracts only."""
from __future__ import annotations

import json
import random

from cuad import paths
from cuad.prepare import load
from cuad.splits import SEED, read_splits
from cuad.taxonomy import CATEGORIES

PER_CATEGORY = 60


def export(per: int = PER_CATEGORY) -> int:
    pools: dict[str, dict[str, list]] = {c: {} for c in CATEGORIES}
    for c in load(set(read_splits()["train"])):
        for a in c.annotations:
            if a.category in ("Document Name", "Parties", "Agreement Date", "Effective Date") or 40 <= len(a.text) <= 1200:
                pools[a.category].setdefault(c.title, []).append(a)
    rng, rows = random.Random(SEED), []
    for cat, by_contract in pools.items():
        titles, picked = sorted(by_contract), []
        rng.shuffle(titles)
        while titles and len(picked) < per:  # one per contract per round, so no contract dominates
            for t in list(titles):
                if len(picked) >= per:
                    break
                picked.append((t, by_contract[t].pop(0)))
                if not by_contract[t]:
                    titles.remove(t)
        rows += [{"id": f"cuad-{cat.lower().replace(' ', '-').replace('/', '-')}-{i:02d}", "category": cat, "contract": t, "start": a.start, "end": a.end, "text": a.text} for i, (t, a) in enumerate(picked)]
    out = paths.BASE / "knowledge" / "cuad"
    out.mkdir(parents=True, exist_ok=True)
    (out / "examples.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    (out / "README.md").write_text("# CUAD example passages\n\nAnnotated passages taken unchanged from CUAD v1 (training contracts only), used for clause search and shown in the dataset explorer.\n\n"
                                   "Source: The Atticus Project, *Contract Understanding Atticus Dataset (CUAD) v1*, https://www.atticusprojectai.org/cuad. Licence: CC BY 4.0.\nRebuild with `python -m cuad examples`.\n", encoding="utf-8")
    return len(rows)
