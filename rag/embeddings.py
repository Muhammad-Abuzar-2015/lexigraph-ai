"""Embedding backends behind one interface.

* ``tfidf`` (default): local, no network, no key. Sparse TF-IDF vectors with cosine similarity.
* ``lsa``: local, no network, no key. Dense 200-dimension vectors derived from TF-IDF.
* ``openai`` / ``ollama``: LangChain ``Embeddings`` classes (optional, require configuration).
"""
from __future__ import annotations

import os
from typing import Protocol

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer


class VectorBackend(Protocol):
    name: str

    def fit(self, texts: list[str]) -> None: ...
    def query(self, text: str) -> "np.ndarray | sparse.spmatrix": ...
    def scores(self, query_vec, mask: np.ndarray | None = None) -> np.ndarray: ...


class TfidfBackend:
    name = "tfidf"

    def __init__(self):
        self.vectorizer = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), min_df=1, sublinear_tf=True,
                                          stop_words="english", max_features=60000)
        self.matrix = None

    def fit(self, texts: list[str]) -> None:
        self.matrix = self.vectorizer.fit_transform(texts) if texts else None

    def query(self, text: str):
        return self.vectorizer.transform([text])

    def scores(self, query_vec, mask=None) -> np.ndarray:
        if self.matrix is None:
            return np.zeros(0)
        sims = (self.matrix @ query_vec.T).toarray().ravel()  # rows are L2-normalised -> cosine
        if mask is not None:
            sims = np.where(mask, sims, -1.0)
        return sims


class LsaBackend:
    """Local dense vectors: TF-IDF reduced to 200 dimensions, so related words land near each other. No download, no network."""

    name = "lsa"

    def __init__(self, dims: int = 200):
        self.dims, self.tfidf, self.matrix = dims, TfidfBackend(), None

    def fit(self, texts: list[str]) -> None:
        if not texts:
            return
        from sklearn.decomposition import TruncatedSVD

        self.tfidf.fit(texts)
        self.svd = TruncatedSVD(min(self.dims, max(2, min(self.tfidf.matrix.shape) - 1)), random_state=0)
        m = self.svd.fit_transform(self.tfidf.matrix)
        self.matrix = m / np.clip(np.linalg.norm(m, axis=1, keepdims=True), 1e-9, None)

    def query(self, text: str):
        v = self.svd.transform(self.tfidf.query(text))[0]
        return v / max(float(np.linalg.norm(v)), 1e-9)

    def scores(self, query_vec, mask=None) -> np.ndarray:
        if self.matrix is None:
            return np.zeros(0)
        sims = self.matrix @ query_vec
        return np.where(mask, sims, -1.0) if mask is not None else sims


class DenseBackend:
    """LangChain Embeddings wrapper (OpenAI-compatible or Ollama)."""

    def __init__(self, embeddings, name: str):
        self.emb = embeddings
        self.name = name
        self.matrix: np.ndarray | None = None

    def fit(self, texts: list[str]) -> None:
        if not texts:
            return
        vecs = []
        for i in range(0, len(texts), 64):
            vecs.extend(self.emb.embed_documents(texts[i:i + 64]))
        m = np.asarray(vecs, dtype="float32")
        self.matrix = m / np.clip(np.linalg.norm(m, axis=1, keepdims=True), 1e-9, None)

    def query(self, text: str):
        v = np.asarray(self.emb.embed_query(text), dtype="float32")
        return v / max(float(np.linalg.norm(v)), 1e-9)

    def scores(self, query_vec, mask=None) -> np.ndarray:
        if self.matrix is None:
            return np.zeros(0)
        sims = self.matrix @ query_vec
        return np.where(mask, sims, -1.0) if mask is not None else sims


def make_backend(provider: str) -> VectorBackend:
    provider = (provider or "tfidf").lower()
    if provider == "tfidf":
        return TfidfBackend()
    if provider == "lsa":
        return LsaBackend()
    if provider == "openai":
        from langchain_openai import OpenAIEmbeddings

        return DenseBackend(OpenAIEmbeddings(model=os.getenv("EMBEDDINGS_MODEL", "text-embedding-3-small"),
                                             api_key=os.getenv("EMBEDDINGS_API_KEY") or os.getenv("LLM_API_KEY"),
                                             base_url=os.getenv("EMBEDDINGS_BASE_URL") or None), "openai")
    if provider == "ollama":
        from langchain_ollama import OllamaEmbeddings

        return DenseBackend(OllamaEmbeddings(model=os.getenv("EMBEDDINGS_MODEL", "nomic-embed-text"),
                                             base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")), "ollama")
    raise ValueError(f"Unknown EMBEDDINGS_PROVIDER '{provider}'")
