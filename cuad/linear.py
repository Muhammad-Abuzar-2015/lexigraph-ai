"""The default local extractor: sparse linear models over clause-sized segments.

* 37 clause categories: one-vs-rest logistic regression on word 1-2-grams of a segment plus the words just before it.
* 4 field categories (name, parties, two dates): candidate strings are proposed by rules, then ranked by logistic regression.

A few megabytes, no GPU, milliseconds per page, and every score can be traced to the words that caused it. Stored as plain
arrays and JSON (no pickle), so loading a model file can never run code.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer

from cuad.metrics import Prediction, words
from cuad.segment import segments
from cuad.taxonomy import CLAUSE_CATEGORIES, FIELD_CATEGORIES

TOKEN = r"(?u)\b[a-zA-Z][a-zA-Z'\-]+\b|\$|%|\b\d+\b"
_DIGITS = re.compile(r"\d+")
MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.?"
_BLANK = r"[\d_\[\]*\u2022• ]"
DATE = re.compile(rf"(?:the\s+)?\d{{1,2}}\s?(?:st|nd|rd|th)?\s+day\s+of\s+{MONTH},?\s*(?:in the year\s+)?(?:\d{{4}}|\d{{2}}{_BLANK}*)?|_+\s*day\s+of\s+[_\w]+,?\s*(?:\d{{2,4}}_*|_+)?"
                  rf"|{MONTH}\s*{_BLANK}{{1,6}}(?:st|nd|rd|th)?\s*,?\s*(?:\d{{4}}|\d{{2}}_+)|\b\d{{1,2}}\s+{MONTH},?\s+\d{{4}}|\b\d{{1,2}}[/.\-]\d{{1,2}}[/.\-]\d{{2,4}}\b|\b\d{{4}}-\d{{2}}-\d{{2}}\b", re.I)
_CORP = r"(?:Inc|Corp|Corporation|Incorporated|Company|Co|LLC|L\.L\.C|Ltd|Limited|LLP|L\.P|LP|PLC|plc|N\.A|N\.V|S\.A|B\.V|GmbH|AG|Trust|Bank|Partnership|Association|University|Foundation|Fund|Holdings)\b\.?"
ORG = re.compile(rf"(?:[A-Z][\w&.'\-]*|\d+[A-Z\-]\w*)(?:,?\s+(?:[A-Z&][\w&.'\-]*|of|and|the|for|de)){{0,9}}?,?\s+{_CORP}(?:,?\s*{_CORP})?")
QUOTED = re.compile(r"[\"“']{1,2}([A-Z][^\"”“\n]{1,60}?)[\"”']{1,2}")
PERSON = re.compile(r"(?<![\w.])[A-Z][a-z]+(?:\s+[A-Z]\.)?(?:\s+[A-Z][a-z]+){1,2}(?![\w])")
CAPS = re.compile(r"[A-Z][A-Z0-9&.,'\- ]{3,70}[A-Z.]")
TITLE_WORD = re.compile(r"agreement|contract|amendment|lease|license|addendum|terms|plan|exhibit|memorandum|schedule|letter|statement|order", re.I)


def clause_text(text: str, segs: list[tuple[int, int]], i: int) -> str:
    s, e = segs[i]
    return _DIGITS.sub("0", text[s:e])


def context_text(text: str, segs: list[tuple[int, int]], i: int) -> str:
    """The end of what comes just before: usually the clause heading."""
    s = segs[i][0]
    return _DIGITS.sub("0", text[max(0, s - 160):s])


# ----------------------------------------------------------------------------- field candidates
def candidates(category: str, text: str) -> list[tuple[int, int]]:
    out: set[tuple[int, int]] = set()
    if category == "Document Name":
        head = text[:4000]
        for m in re.finditer(r"[^\n]+", head):
            line = m.group()
            if not TITLE_WORD.search(line):
                continue
            s, e = m.start(), m.end()
            for t in re.finditer(r"[A-Z][A-Za-z&/,'\-()]*(?:\s+(?:[A-Z&][A-Za-z&/,'\-()]*|of|and|for|to|the|in|No\.|#?\d+))*", line):
                piece = t.group()
                if TITLE_WORD.search(piece) and 5 <= len(piece) <= 160:
                    out.add((s + t.start(), s + t.end()))
                    k = re.search(r"(?:agreement|contract|addendum|amendment|lease)\b", piece, re.I)
                    if k and k.end() < len(piece):
                        out.add((s + t.start(), s + t.start() + k.end()))
            if len(line.strip()) <= 160:
                a = s + len(line) - len(line.lstrip())
                out.add((a, a + len(line.strip())))
            _ = e
    elif category in ("Agreement Date", "Effective Date"):
        for m in DATE.finditer(text):
            s, e = m.span()
            if e - s >= 6:
                out.add((s, e))
        if category == "Effective Date":
            for s, e in segments(text):
                if e - s < 500 and re.search(r"effective|commenc", text[s:e], re.I) and re.search(r"date|day|\d{4}", text[s:e], re.I):
                    out.add((s, e))
    else:
        head = min(len(text), 6000)
        for m in ORG.finditer(text, 0, head):
            out.add(m.span())
        for m in QUOTED.finditer(text, 0, head):
            out.add(m.span(1))
        for m in PERSON.finditer(text, 0, min(head, 2500)):
            out.add(m.span())
        for m in CAPS.finditer(text, 0, min(head, 2500)):
            out.add(m.span())
        tail = max(head, len(text) - 2500)
        for m in ORG.finditer(text, tail):
            out.add(m.span())
    return sorted((s, e) for s, e in out if text[s:e].strip())


def candidate_text(text: str, s: int, e: int) -> str:
    """Turn a candidate and its surroundings into tokens a linear model can read."""
    inner = text[s:e]
    left, right = _DIGITS.sub("0", text[max(0, s - 70):s]).lower(), _DIGITS.sub("0", text[e:e + 50]).lower()
    lw, rw = re.findall(r"[a-z]+|[^\sa-z]", left), re.findall(r"[a-z]+|[^\sa-z]", right)
    f = [f"L1={lw[-1] if lw else '^'}", f"L2={'_'.join(lw[-2:])}", f"L3={'_'.join(lw[-3:])}", f"R1={rw[0] if rw else '$'}", f"R2={'_'.join(rw[:2])}", f"R3={'_'.join(rw[:3])}"]
    f += [f"l={w}" for w in lw[-10:]] + [f"r={w}" for w in rw[:8]] + [f"w={w.lower()}" for w in re.findall(r"[A-Za-z]+", inner)[:12]]
    f += [f"pos={int(np.log2(s + 32))}", f"tail={int(min(9, (len(text) - s) // 500))}", f"len={int(np.log2(e - s + 1))}", f"nw={min(8, len(inner.split()))}",
          f"case={'U' if inner.isupper() else 'T' if inner.istitle() else 'm'}", f"line={'a' if text[max(0, s - 1):s] in ('', chr(10)) else 'b'}{'a' if text[e:e + 1] in ('', chr(10)) else 'b'}",
          f"corp={bool(re.search(_CORP + '$', inner))}", f"quoted={text[max(0, s - 1):s] in ('“', chr(34))}", f"seen={min(4, text.count(inner[:80]))}", f"digits={bool(re.search('[0-9]{4}', inner))}"]
    return " ".join(x.replace(" ", "") for x in f)


# --------------------------------------------------------------------------------------- training
def _vec(max_features: int, min_df: int, prefix_tokens: bool = False) -> TfidfVectorizer:
    if prefix_tokens:
        return TfidfVectorizer(token_pattern=r"\S+", lowercase=False, min_df=min_df, max_features=max_features, sublinear_tf=True, dtype=np.float32)
    return TfidfVectorizer(token_pattern=TOKEN, ngram_range=(1, 2), min_df=min_df, max_features=max_features, sublinear_tf=True, dtype=np.float32)


def segment_labels(contract, segs: list[tuple[int, int]]) -> dict[int, set[str]]:
    """A segment carries a category when the annotation covers at least half of it, or it holds at least half of the annotation."""
    out: dict[int, set[str]] = {}
    starts = np.array([s for s, _ in segs])
    for a in contract.annotations:
        if a.category in FIELD_CATEGORIES:
            continue
        i = max(0, int(np.searchsorted(starts, a.start, side="right")) - 1)
        while i < len(segs) and segs[i][0] < a.end:
            s, e = segs[i]
            shared = min(e, a.end) - max(s, a.start)
            if shared > 0 and (shared >= 0.5 * (e - s) or shared >= 0.5 * (a.end - a.start)):
                out.setdefault(i, set()).add(a.category)
            i += 1
    return out


def train(contracts: list, out: Path, C: float = 12.0, log=print) -> dict:
    from sklearn.linear_model import LogisticRegression

    texts, ctx, labels = [], [], []
    for c in contracts:
        segs = segments(c.text)
        lab = segment_labels(c, segs)
        for i in range(len(segs)):
            texts.append(clause_text(c.text, segs, i))
            ctx.append(context_text(c.text, segs, i))
            labels.append(lab.get(i, ()))
    log(f"  {len(texts):,} training segments")
    v1, v2 = _vec(120_000, 3), _vec(30_000, 5)
    X = sparse.hstack([v1.fit_transform(texts), 0.5 * v2.fit_transform(ctx)], format="csr")
    W, b = np.zeros((len(CLAUSE_CATEGORIES), X.shape[1]), dtype=np.float32), np.zeros(len(CLAUSE_CATEGORIES), dtype=np.float32)
    for k, cat in enumerate(CLAUSE_CATEGORIES):
        y = np.fromiter((cat in x for x in labels), dtype=bool)
        m = LogisticRegression(C=C, solver="liblinear", max_iter=200).fit(X, y)
        W[k], b[k] = m.coef_[0], m.intercept_[0]
        log(f"  {cat}: {int(y.sum())} positive segments")
    arrays, vocab = _pack("clause", W, b, 0.02), {"clause": _dump(v1), "context": _dump(v2)}
    for cat in FIELD_CATEGORIES:
        rows, y = [], []
        for c in contracts:
            gold = [a for a in c.annotations if a.category == cat]
            gw = [words(a.text) for a in gold]
            for s, e in candidates(cat, c.text):
                w = words(c.text[s:e])
                rows.append(candidate_text(c.text, s, e))
                y.append(any(len(w & g) / len(w | g) >= 0.5 for g in gw) and any(s < a.end + 1 and e > a.start - 1 or c.text[s:e] == a.text for a in gold))
        v = _vec(40_000, 2, True)
        m = LogisticRegression(C=2.0, solver="liblinear", max_iter=300).fit(v.fit_transform(rows), np.array(y))
        key = cat.lower().replace(" ", "_")
        arrays.update(_pack(key, m.coef_.astype(np.float32), m.intercept_.astype(np.float32), 0.005))
        vocab[key] = _dump(v)
        log(f"  {cat}: {len(rows):,} candidates, {int(np.sum(y))} correct")
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / "weights.npz", **arrays)
    (out / "vocabulary.json").write_text(json.dumps(vocab, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return {"training_segments": len(texts), "features": int(X.shape[1]), "C": C}


def _dump(v: TfidfVectorizer) -> dict:
    terms = sorted(v.vocabulary_, key=v.vocabulary_.get)
    return {"terms": terms, "idf": [round(float(x), 4) for x in v.idf_]}


def _pack(key: str, W: np.ndarray, b: np.ndarray, cut: float) -> dict:
    m = sparse.csr_matrix(np.where(np.abs(W) >= cut, W, 0))
    return {f"{key}.data": m.data.astype(np.float16), f"{key}.indices": m.indices.astype(np.int32), f"{key}.indptr": m.indptr.astype(np.int32),
            f"{key}.shape": np.array(m.shape), f"{key}.bias": b}


# -------------------------------------------------------------------------------------- inference
class LinearExtractor:
    name = "cuad-linear"

    def __init__(self, folder: Path):
        z = np.load(folder / "weights.npz", allow_pickle=False)
        vocab = json.loads((folder / "vocabulary.json").read_text(encoding="utf-8"))
        self.models = {}
        for key in ["clause", *(c.lower().replace(" ", "_") for c in FIELD_CATEGORIES)]:
            W = sparse.csr_matrix((z[f"{key}.data"].astype(np.float32), z[f"{key}.indices"], z[f"{key}.indptr"]), shape=tuple(z[f"{key}.shape"]))
            self.models[key] = (W, z[f"{key}.bias"])
        self.vec = {k: self._restore(d, prefix_tokens=k not in ("clause", "context")) for k, d in vocab.items()}
        self.terms = [*vocab["clause"]["terms"], *(f"before: {t}" for t in vocab["context"]["terms"])]

    @staticmethod
    def _restore(d: dict, prefix_tokens: bool) -> TfidfVectorizer:
        v = _vec(0, 1, prefix_tokens)
        v = TfidfVectorizer(**{**v.get_params(), "max_features": None, "vocabulary": {t: i for i, t in enumerate(d["terms"])}})
        v.idf_ = np.asarray(d["idf"], dtype=np.float32)
        return v

    def _features(self, text: str, segs: list[tuple[int, int]]) -> sparse.csr_matrix:
        a = self.vec["clause"].transform([clause_text(text, segs, i) for i in range(len(segs))])
        b = self.vec["context"].transform([context_text(text, segs, i) for i in range(len(segs))])
        return sparse.hstack([a, 0.5 * b], format="csr")

    def predict(self, text: str, floor: float = 0.003) -> list[Prediction]:
        out: list[Prediction] = []
        segs = segments(text)
        if segs:
            W, b = self.models["clause"]
            P = 1 / (1 + np.exp(-np.clip((self._features(text, segs) @ W.T).toarray() + b, -40, 40)))
            for i, k in zip(*np.nonzero(P > floor), strict=False):
                s, e = segs[i]
                out.append(Prediction(CLAUSE_CATEGORIES[k], s, e, text[s:e], float(P[i, k])))
        for cat in FIELD_CATEGORIES:
            key = cat.lower().replace(" ", "_")
            c = candidates(cat, text)
            if not c:
                continue
            W, b = self.models[key]
            p = 1 / (1 + np.exp(-np.clip((self.vec[key].transform([candidate_text(text, s, e) for s, e in c]) @ W.T).toarray().ravel() + b[0], -40, 40)))
            taken: list[tuple[int, int]] = []
            for j in np.argsort(-p):  # best first; a candidate overlapping a better one is dropped
                s, e = c[j]
                if p[j] > floor and not any(s < y and e > x for x, y in taken):
                    taken.append((s, e))
                    out.append(Prediction(cat, s, e, text[s:e], float(p[j])))
        return out

    def explain(self, category: str, passage: str, before: str = "", k: int = 6) -> list[dict]:
        """The words that pushed the score up most. Exact, not an approximation: the model is a weighted sum."""
        if category not in CLAUSE_CATEGORIES:
            return []
        a = self.vec["clause"].transform([_DIGITS.sub("0", passage)])
        b = self.vec["context"].transform([_DIGITS.sub("0", before[-160:])])
        x = sparse.hstack([a, 0.5 * b], format="csr").tocoo()
        row = self.models["clause"][0][CLAUSE_CATEGORIES.index(category)].toarray().ravel()
        parts = sorted(((float(v * row[j]), self.terms[j]) for j, v in zip(x.col, x.data, strict=False)), reverse=True)
        return [{"words": t, "weight": round(w, 3)} for w, t in parts[:k] if w > 0]
