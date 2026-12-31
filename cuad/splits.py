"""Contract-level splits.

* ``test`` is CUAD's own test set, untouched, so results can be compared with the paper.
* ``validation`` is carved out of the official training contracts. All tuning uses it.
* Training contracts that nearly duplicate a test contract are set aside (``excluded``), and near-duplicates
  inside the training data always land on the same side.
"""
from __future__ import annotations

import json
import random

from cuad import paths
from cuad.prepare import load

SEED = 20211021
VALIDATION_SHARE = 0.2


def group(titles: list[str], pairs: list[tuple[str, str]]) -> list[list[str]]:
    parent = {t: t for t in titles}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in pairs:
        if a in parent and b in parent:
            parent[find(a)] = find(b)
    out: dict[str, list[str]] = {}
    for t in titles:
        out.setdefault(find(t), []).append(t)
    return list(out.values())


def make_splits(train: list[str], test: list[str], pairs: list[tuple[str, str]], seed: int = SEED, share: float = VALIDATION_SHARE) -> dict:
    test_set = set(test)
    excluded = {x for a, b in pairs for x, y in ((a, b), (b, a)) if y in test_set and x not in test_set}
    usable = sorted(t for t in train if t not in excluded)
    groups = sorted(group(usable, pairs))
    random.Random(seed).shuffle(groups)
    want, validation, training = round(len(usable) * share), [], []
    for g in groups:
        (validation if len(validation) + len(g) <= want else training).extend(g)
    return {"train": sorted(training), "validation": sorted(validation), "test": sorted(test), "excluded": sorted(excluded)}


def split() -> dict:
    official = {c.title: c.official_split for c in load()}
    dup = json.loads((paths.METADATA / "validation.json").read_text(encoding="utf-8"))["near_duplicates"]
    s = make_splits([t for t, k in official.items() if k == "train"], [t for t, k in official.items() if k == "test"], [(p["a"], p["b"]) for p in dup])
    s["meta"] = {"seed": SEED, "validation_share": VALIDATION_SHARE, "unit": "contract",
                 "rule": "Official test set kept. Validation drawn from the official training set. Training contracts that nearly duplicate a test contract are excluded."}
    (paths.SPLITS / "splits.json").write_text(json.dumps(s, indent=1, ensure_ascii=False), encoding="utf-8")
    return s


def read_splits() -> dict:
    p = paths.SPLITS / "splits.json"
    if not p.exists():
        raise FileNotFoundError("Splits have not been made. Run: python -m cuad split")
    return json.loads(p.read_text(encoding="utf-8"))
