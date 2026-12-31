"""Runtime access to the CUAD-trained extractor.

``get_extractor()`` returns the best model available on this machine: transformer and linear model together when the
transformer is installed, otherwise the bundled linear model, otherwise ``None``. Nothing is downloaded and nothing leaves the computer.
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path

from cuad import paths
from cuad.metrics import Prediction

_lock = threading.Lock()
_loaded: dict[str, "Loaded | None"] = {}
CHOICES = ("auto", "cuad-combined", "cuad-roberta", "cuad-linear", "off")


@dataclass
class Loaded:
    name: str
    model: object
    thresholds: dict[str, float]
    quality: dict[str, dict]  # category -> validation precision / recall, shown next to findings

    def findings(self, text: str, slack: float = 1.0) -> list[Prediction]:
        """Predictions at or above each category's validated cut-off (``slack`` below 1 lets near misses through)."""
        return [p for p in self.model.predict(text) if p.score >= self.thresholds.get(p.category, 0.5) * slack]


def _quality(name: str) -> dict[str, dict]:
    f = paths.MODELS / name / "validation_summary.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _load(name: str) -> Loaded | None:
    folder: Path = paths.MODELS / name
    if not (folder / "thresholds.json").exists():
        return None
    try:
        if name == "cuad-linear":
            from cuad.linear import LinearExtractor

            model: object = LinearExtractor(folder)
        elif (paths.MODELS / "cuad-roberta" / "tagger.safetensors").exists():
            from cuad.decode import CombinedExtractor, TransformerExtractor

            model = TransformerExtractor(folder) if name == "cuad-roberta" else CombinedExtractor(paths.MODELS / "cuad-roberta", paths.LINEAR_MODEL)
        else:
            return None
    except (ImportError, OSError, KeyError, ValueError):  # torch not installed, or a damaged model folder: fall back
        return None
    return Loaded(name, model, json.loads((folder / "thresholds.json").read_text(encoding="utf-8")), _quality(name))


def installed() -> list[str]:
    roberta, linear = (paths.MODELS / "cuad-roberta" / "tagger.safetensors").exists(), (paths.LINEAR_MODEL / "weights.npz").exists()
    try:
        import torch  # noqa: F401
    except ImportError:
        roberta = False
    return [n for n, ok in (("cuad-combined", roberta and linear), ("cuad-roberta", roberta), ("cuad-linear", linear)) if ok]


def get_extractor(choice: str | None = None) -> Loaded | None:
    choice = (choice or os.getenv("CUAD_EXTRACTOR", "auto")).lower()
    if choice == "off":
        return None
    order = ["cuad-combined", "cuad-linear"] if choice == "auto" else [choice]
    with _lock:
        for name in order:
            if name not in _loaded:
                _loaded[name] = _load(name)
            if _loaded[name]:
                return _loaded[name]
    return None


def reset() -> None:
    with _lock:
        _loaded.clear()
