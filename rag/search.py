"""Ranking pieces for hybrid search: BM25, vector similarity, reciprocal rank fusion and reranking. All local by default."""
from __future__ import annotations

import re

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import CountVectorizer

_WORD = r"(?u)\b[a-zA-Z][a-zA-Z\-]+\b"


class BM25:
    """Exact-term ranking (Robertson/Zaragoza), stored as one sparse matrix so a query is a single product."""

    def __init__(self, texts: list[str], k1: float = 1.4, b: float = 0.6):
        self.vec = CountVectorizer(token_pattern=_WORD, stop_words="english", dtype=np.float32)
        tf = self.vec.fit_transform(texts).tocsr()
        n, df = tf.shape[0], np.bincount(tf.indices, minlength=tf.shape[1])
        idf = np.log(1 + (n - df + 0.5) / (df + 0.5))
        length = np.asarray(tf.sum(1)).ravel()
        rows = np.repeat(np.arange(n), np.diff(tf.indptr))
        norm = k1 * (1 - b + b * length / max(1.0, length.mean()))
        tf.data = idf[tf.indices] * tf.data * (k1 + 1) / (tf.data + norm[rows])
        self.m = tf.astype(np.float32)

    def scores(self, query: str) -> np.ndarray:
        q = self.vec.transform([query])
        q.data[:] = 1
        return np.asarray((self.m @ q.T).todense()).ravel()


def reciprocal_rank_fusion(rankings: list[np.ndarray], n: int, k: int = 60) -> np.ndarray:
    """Combine rankings without having to compare their scores. ``rankings`` hold document indices, best first."""
    out = np.zeros(n, dtype=np.float64)
    for r in rankings:
        out[r] += 1.0 / (k + 1 + np.arange(len(r)))
    return out


class ProfileReranker:
    """Second look at the short list: how similar are two passages in the eyes of the CUAD model?

    Every passage gets a 37-number profile (the model's probability per clause category). Passages that do the same legal
    job have similar profiles even when they share few words.
    """

    def __init__(self, texts: list[str]):
        from cuad.extractor import get_extractor
        from cuad.linear import LinearExtractor

        ex = get_extractor("cuad-linear")
        if ex is None or not isinstance(ex.model, LinearExtractor):
            raise RuntimeError("the linear CUAD model is not installed")
        self._model = ex.model
        self.profiles = self._profile(texts)

    def _profile(self, texts: list[str]) -> np.ndarray:
        W, b = self._model.models["clause"]
        x = self._model.vec["clause"].transform([re.sub(r"\d+", "0", t) for t in texts])
        x = sparse.hstack([x, sparse.csr_matrix((x.shape[0], W.shape[1] - x.shape[1]))], format="csr")
        p = np.sqrt(1 / (1 + np.exp(-np.clip((x @ W.T).toarray() + b, -30, 30))))
        return (p / np.linalg.norm(p, axis=1, keepdims=True)).astype(np.float32)

    def scores(self, query: str, idx: np.ndarray) -> np.ndarray:
        return self.profiles[idx] @ self._profile([query])[0]
