"""Scoring, using the matching rule published with CUAD.

A prediction matches an annotation when the Jaccard overlap of their word sets is at least 0.5 (for ``Parties``, containing
the annotated name also counts). Precision, recall, AUPR and precision at 80% / 90% recall follow the authors' ``evaluate.py``.
"""
from __future__ import annotations

import bisect
import math
from collections import defaultdict
from dataclasses import dataclass

from cuad.taxonomy import CATEGORIES

IOU = 0.5


@dataclass(frozen=True)
class Prediction:
    category: str
    start: int
    end: int
    text: str
    score: float


def words(text: str) -> frozenset[str]:
    for t in ".,;:":
        text = text.replace(t, "")
    return frozenset(text.lower().replace("/", " ").split(" "))


def is_match(category: str, gold: str, pred: str, gw: frozenset | None = None, pw: frozenset | None = None) -> bool:
    gw, pw = gw or words(gold), pw or words(pred)
    return len(gw & pw) / len(gw | pw) >= IOU or (category == "Parties" and gold in pred)


@dataclass
class Scored:
    """For every (contract, category): each gold span's best matching score, and every prediction with whether it matched."""
    gold: dict[str, list[float]]          # category -> best score of a matching prediction, -1 when never matched
    preds: dict[str, list[tuple[float, bool]]]
    exact: dict[str, list[float]]         # category -> best score of a prediction with exactly the same offsets
    presence: dict[str, list[tuple[bool, float]]]  # category -> per contract: annotated?, best score


def match(contracts, predictions: dict[str, list[Prediction]]) -> Scored:
    gold, preds, exact, presence = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    for c in contracts:
        by_cat: dict[str, dict[str, Prediction]] = defaultdict(dict)
        for p in predictions.get(c.title, []):
            old = by_cat[p.category].get(p.text)  # like the authors' script, the same text counts once
            if old is None or p.score > old.score:
                by_cat[p.category][p.text] = p
        ann = defaultdict(list)
        for a in c.annotations:
            ann[a.category].append(a)
        for cat in CATEGORIES:
            ps = [(p, words(p.text)) for p in by_cat[cat].values()]
            hit = [False] * len(ps)
            for a in ann[cat]:
                gw, best, ex = words(a.text), -1.0, -1.0
                for i, (p, pw) in enumerate(ps):
                    if is_match(cat, a.text, p.text, gw, pw):
                        hit[i], best = True, max(best, p.score)
                    if (p.start, p.end) == (a.start, a.end):
                        ex = max(ex, p.score)
                gold[cat].append(best)
                exact[cat].append(ex)
            preds[cat].extend((p.score, h) for (p, _), h in zip(ps, hit, strict=False))
            presence[cat].append((bool(ann[cat]), max((p.score for p, _ in ps), default=0.0)))
    return Scored(gold, preds, exact, presence)


def prf(tp: float, fp: float, fn: float) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(2 * p * r / (p + r), 4) if p + r else 0.0}


def counts(s: Scored, cat: str, threshold: float) -> tuple[int, int, int]:
    tp = sum(g > threshold for g in s.gold[cat])
    return tp, sum(sc > threshold and not ok for sc, ok in s.preds[cat]), len(s.gold[cat]) - tp


def curve(s: Scored, cats=CATEGORIES) -> list[tuple[float, float, float]]:
    """(threshold, precision, recall), thresholds falling, on the 102 steps the authors use."""
    g = sorted(x for c in cats for x in s.gold[c])
    wrong = sorted(sc for c in cats for sc, ok in s.preds[c] if not ok)
    out = []
    for t in [round(0.99 - 0.01 * i, 2) for i in range(99)] + [0.001, 0.0]:
        tp, fp = len(g) - bisect.bisect_right(g, t), len(wrong) - bisect.bisect_right(wrong, t)
        out.append((t, tp / (tp + fp) if tp + fp else math.nan, tp / len(g) if g else 0.0))
    return out


def summary(pts: list[tuple[float, float, float]]) -> dict:
    p, r = [1.0] + [0.0 if math.isnan(x[1]) else x[1] for x in pts], [0.0] + [x[2] for x in pts]
    for i in range(len(p) - 2, -1, -1):
        p[i] = max(p[i], p[i + 1])  # interpolated precision, as in the authors' script
    area = sum((r[i + 1] - r[i]) * (p[i + 1] + p[i]) / 2 for i in range(len(p) - 1))

    def at(x: float) -> float:
        return next((pi for pi, ri in zip(p, r, strict=False) if ri >= x), 0.0)

    return {"aupr": round(area, 4), "precision_at_80_recall": round(at(0.8), 4), "precision_at_90_recall": round(at(0.9), 4)}


def best_threshold(s: Scored, cat: str, floor: float = 0.01) -> float:
    """The cut-off with the highest F1 for one category. Only ever called on validation data."""
    if not s.gold[cat]:
        return 0.5
    cands = sorted({round(x, 3) for x, _ in s.preds[cat] if x > floor}) or [0.5]
    if len(cands) > 200:
        cands = cands[:: len(cands) // 200]
    scored = [(prf(*counts(s, cat, t - 1e-6))["f1"], t) for t in cands]
    return round(max(scored)[1], 3)


def calibration(s: Scored, bins: int = 10) -> dict:
    rows, n, err = [], 0, 0.0
    everything = [x for c in CATEGORIES for x in s.preds[c] if x[0] >= 0.05]
    for b in range(bins):
        part = [(sc, ok) for sc, ok in everything if b / bins <= sc < (b + 1) / bins or (b == bins - 1 and sc == 1)]
        if part:
            conf, acc = sum(x[0] for x in part) / len(part), sum(x[1] for x in part) / len(part)
            rows.append({"from": b / bins, "to": (b + 1) / bins, "predictions": len(part), "mean_confidence": round(conf, 4), "correct": round(acc, 4)})
            err += abs(conf - acc) * len(part)
            n += len(part)
    return {"bins": rows, "expected_calibration_error": round(err / n, 4) if n else None}


def full_report(s: Scored, thresholds: dict[str, float]) -> dict:
    per, tot, ptot, etot = [], [0, 0, 0], [0, 0, 0, 0], [0, 0, 0]
    for cat in CATEGORIES:
        t = thresholds.get(cat, 0.5) - 1e-6
        tp, fp, fn = counts(s, cat, t)
        n_pred = sum(sc > t for sc, _ in s.preds[cat])
        ex = sum(x > t for x in s.exact[cat])
        pres = s.presence[cat]
        a = sum(y and x > t for y, x in pres)
        b = sum(not y and x > t for y, x in pres)
        c = sum(y and x <= t for y, x in pres)
        d = sum(not y and x <= t for y, x in pres)
        per.append({"category": cat, "threshold": round(t + 1e-6, 3), "annotations": tp + fn, "predictions": n_pred, "tp": tp, "fp": fp, "fn": fn, **prf(tp, fp, fn),
                    "aupr": summary(curve(s, [cat]))["aupr"], "exact": prf(ex, n_pred - ex, tp + fn - ex),
                    "presence": {"tp": a, "fp": b, "fn": c, "tn": d, **prf(a, b, c)}})
        tot = [x + y for x, y in zip(tot, (tp, fp, fn), strict=False)]
        ptot = [x + y for x, y in zip(ptot, (a, b, c, d), strict=False)]
        etot = [x + y for x, y in zip(etot, (ex, n_pred - ex, tp + fn - ex), strict=False)]
    have = [x for x in per if x["annotations"]]

    def macro(get) -> dict:
        return {k: round(sum(get(x)[k] for x in have) / len(have), 4) for k in ("precision", "recall", "f1")}

    pts = curve(s)
    return {**summary(pts),
            "spans": {"micro": {**prf(*tot), "tp": tot[0], "fp": tot[1], "fn": tot[2]}, "macro": macro(lambda x: x)},
            "exact_spans": {"micro": prf(*etot), "macro": macro(lambda x: x["exact"])},
            "presence": {"micro": {**prf(*ptot[:3]), "tp": ptot[0], "fp": ptot[1], "fn": ptot[2], "tn": ptot[3]}, "macro": macro(lambda x: x["presence"])},
            "calibration": calibration(s), "curve": [{"threshold": t, "precision": None if math.isnan(p) else round(p, 4), "recall": round(r, 4)} for t, p, r in pts],
            "per_category": per}
