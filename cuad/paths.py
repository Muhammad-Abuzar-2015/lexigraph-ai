"""Where the dataset lives. Uploaded user documents never go below any of these folders."""
from __future__ import annotations

import os
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = Path(os.getenv("CUAD_DATA_DIR", BASE / "data"))
RAW = DATA / "raw" / "cuad"          # exactly what was downloaded; read-only, never edited
PROCESSED = DATA / "processed"       # rebuilt by `prepare`
SPLITS = DATA / "splits"             # contract titles per split
METADATA = DATA / "metadata"         # provenance, categories, validation report, statistics
EVALUATION = DATA / "evaluation"     # benchmark results
MODELS = Path(os.getenv("CUAD_MODELS_DIR", BASE / "models"))
LINEAR_MODEL = MODELS / "cuad-linear"

CONTRACTS = PROCESSED / "contracts.jsonl"


def ensure() -> None:
    for d in (RAW, PROCESSED, SPLITS, METADATA, EVALUATION, MODELS):
        d.mkdir(parents=True, exist_ok=True)
