"""The 41 CUAD categories, read from the dataset's own ``category_descriptions.csv``."""
from __future__ import annotations

import csv
import json

from agents.cuad import CUAD_TYPES
from cuad import paths

CATEGORIES: list[str] = list(CUAD_TYPES)
# Short facts (a name, a date) rather than whole clauses. They need a different extractor.
FIELD_CATEGORIES = ("Document Name", "Parties", "Agreement Date", "Effective Date")
CLAUSE_CATEGORIES = [c for c in CATEGORIES if c not in FIELD_CATEGORIES]

_CANON = {c.lower(): c for c in CATEGORIES}


def canonical(name: str) -> str | None:
    """Map any CUAD spelling ("ROFR/ROFO/ROFN", "Irrevocable or Perpetual License") to the canonical one."""
    return _CANON.get(" ".join(name.split()).lower())


def _value(cell: str) -> str:
    return cell.split(":", 1)[1].strip() if ":" in cell else cell.strip()


def read_official_descriptions() -> list[dict]:
    rows = []
    with (paths.RAW / "category_descriptions.csv").open(encoding="utf-8-sig", newline="") as f:
        for row in csv.reader(f):
            if not row or not row[0].startswith("Category:"):
                continue
            name = canonical(_value(row[0]))
            if name is None:
                raise ValueError(f"category_descriptions.csv has an unknown category: {row[0]!r}")
            rows.append({"name": name, "description": _value(row[1]), "answer_format": _value(row[2]), "group": _value(row[3]),
                         "kind": "field" if name in FIELD_CATEGORIES else "clause"})
    if sorted(r["name"] for r in rows) != sorted(CATEGORIES):
        raise ValueError("category_descriptions.csv does not contain exactly the 41 expected categories")
    return rows


def write_categories() -> list[dict]:
    rows = read_official_descriptions()
    (paths.METADATA / "categories.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    return rows
