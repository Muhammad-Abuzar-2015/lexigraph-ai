"""Turn the transformer's token probabilities into passages."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from cuad.metrics import Prediction
from cuad.segment import segments
from cuad.taxonomy import CATEGORIES, CLAUSE_CATEGORIES, FIELD_CATEGORIES


def field_runs(p: np.ndarray, offsets: np.ndarray, floor: float) -> list[tuple[int, int, float]]:
    """Runs of neighbouring tokens above half their local peak: right for names and dates, which are shorter than a sentence."""
    out, i, n = [], 0, len(p)
    while i < n:
        if p[i] <= floor:
            i += 1
            continue
        j = i
        while j < n and p[j] > floor:
            j += 1
        peak = float(p[i:j].max())
        keep = np.nonzero(p[i:j] >= 0.5 * peak)[0]
        a, b = i + int(keep[0]), i + int(keep[-1])
        out.append((int(offsets[a, 0]), int(offsets[b, 1]), float(p[a:b + 1].mean())))
        i = j
    return out


def decode(text: str, probs: np.ndarray, offsets: np.ndarray, floor: float = 0.02) -> list[Prediction]:
    out: list[Prediction] = []
    if not len(offsets):
        return out
    segs = segments(text)
    lo = np.searchsorted(offsets[:, 1], [s for s, _ in segs], side="right")
    hi = np.searchsorted(offsets[:, 0], [e for _, e in segs], side="left")
    clause_idx = [CATEGORIES.index(c) for c in CLAUSE_CATEGORIES]
    P = probs[:, clause_idx]
    for (s, e), a, b in zip(segs, lo, hi, strict=False):
        if b <= a:
            continue
        mean = P[a:b].mean(0)
        for k in np.nonzero(mean > floor)[0]:
            out.append(Prediction(CLAUSE_CATEGORIES[k], s, e, text[s:e], float(mean[k])))
    for cat in FIELD_CATEGORIES:
        for s, e, score in field_runs(probs[:, CATEGORIES.index(cat)], offsets, 0.05):
            piece = text[s:e]
            cut = len(piece) - len(piece.lstrip())
            piece = piece.strip()
            if piece:
                out.append(Prediction(cat, s + cut, s + cut + len(piece), piece, score))
    return out


class TransformerExtractor:
    name = "cuad-roberta"

    def __init__(self, folder: Path):
        from cuad import transformer

        self._t = transformer
        self.model, self.tokenizer = transformer.load(folder)

    def predict(self, text: str) -> list[Prediction]:
        ids, offsets = self._t.encode(self.tokenizer, text)
        return decode(text, self._t.predict_tokens(self.model, ids), offsets)


class CombinedExtractor:
    """Weighted average of the transformer and the linear model. Both score the same segments, so their scores can simply be added.

    The two make different mistakes. The weight was set once (0.65 for the transformer) and checked on validation.
    """

    name = "cuad-combined"
    WEIGHT = 0.65

    def __init__(self, transformer_folder: Path, linear_folder: Path):
        from cuad.linear import LinearExtractor

        self.transformer, self.linear = TransformerExtractor(transformer_folder), LinearExtractor(linear_folder)

    def predict(self, text: str) -> list[Prediction]:
        total: dict[tuple[str, int, int], float] = {}
        for model, weight in ((self.transformer, self.WEIGHT), (self.linear, 1 - self.WEIGHT)):
            for p in model.predict(text):
                key = (p.category, p.start, p.end)
                total[key] = total.get(key, 0.0) + weight * p.score
        return [Prediction(c, s, e, text[s:e], v) for (c, s, e), v in total.items()]
