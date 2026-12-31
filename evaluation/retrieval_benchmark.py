"""How good is the clause search? Measured on CUAD, not assumed.

Library: annotated passages from the training contracts. Queries: annotated passages from the validation contracts (one per contract
and category). A result counts as relevant when it carries the same CUAD category, which is a proxy for "does the same legal job".

    python -m evaluation.retrieval_benchmark
"""
from __future__ import annotations

import json
import time

import numpy as np

from cuad import paths
from cuad.prepare import load
from cuad.splits import read_splits
from cuad.taxonomy import CLAUSE_CATEGORIES
from rag.embeddings import LsaBackend, TfidfBackend
from rag.search import BM25, ProfileReranker, reciprocal_rank_fusion

K = 5
POOL = 40


def passages(split: str, one_per_contract: bool) -> list[tuple[str, str]]:
    out = []
    for c in load(set(read_splits()[split])):
        seen = set()
        for a in c.annotations:
            if a.category in CLAUSE_CATEGORIES and len(a.text) >= 40 and not (one_per_contract and a.category in seen):
                seen.add(a.category)
                out.append((a.category, a.text[:1200]))
    return out


def measure(rank, queries, labels) -> dict:
    p5, rr, ndcg, started = [], [], [], time.perf_counter()
    ideal = 1 / np.log2(np.arange(2, K + 2))
    for cat, text in queries:
        rel = np.array([labels[i] == cat for i in rank(text)[:K]], dtype=float)
        p5.append(rel.mean())
        rr.append(1 / (np.argmax(rel) + 1) if rel.any() else 0.0)
        ndcg.append((rel * ideal[:len(rel)]).sum() / ideal.sum())
    return {"precision_at_5": round(float(np.mean(p5)), 4), "mrr_at_5": round(float(np.mean(rr)), 4), "ndcg_at_5": round(float(np.mean(ndcg)), 4),
            "ms_per_query": round((time.perf_counter() - started) / len(queries) * 1000, 1)}


def run() -> dict:
    lib, queries = passages("train", False), passages("validation", True)
    labels, texts = [c for c, _ in lib], [t for _, t in lib]
    bm, tf, ls, pr = BM25(texts), TfidfBackend(), LsaBackend(), ProfileReranker(texts)
    tf.fit(texts)
    ls.fit(texts)
    n = len(texts)

    def top(s, k=POOL):
        i = np.argpartition(-s, k)[:k]
        return i[np.argsort(-s[i])]

    def fused(q, *names):
        r = {"bm25": lambda: bm.scores(q), "tfidf": lambda: tf.scores(tf.query(q)), "lsa": lambda: ls.scores(ls.query(q))}
        return top(reciprocal_rank_fusion([top(r[x]()) for x in names], n))

    def reranked(q, *names):
        idx = fused(q, *names)
        order = np.argsort(-pr.scores(q, idx), kind="stable")
        return idx[top(reciprocal_rank_fusion([np.arange(len(idx)), order], len(idx)), len(idx) - 1)]

    def profile_first(q, *names):
        idx = fused(q, *names)
        return idx[np.argsort(-pr.scores(q, idx), kind="stable")]

    methods = {
        "Keyword (BM25)": lambda q: top(bm.scores(q)), "Vector (TF-IDF)": lambda q: top(tf.scores(tf.query(q))), "Vector (LSA)": lambda q: top(ls.scores(ls.query(q))),
        "Hybrid (BM25 + TF-IDF)": lambda q: fused(q, "bm25", "tfidf"), "Hybrid (BM25 + LSA)": lambda q: fused(q, "bm25", "lsa"),
        "Hybrid (BM25 + LSA), fused with reranker": lambda q: reranked(q, "bm25", "lsa"), "Hybrid (BM25 + LSA), then reranked": lambda q: profile_first(q, "bm25", "lsa"),
    }
    out = {"library_passages": n, "library_split": "train", "queries": len(queries), "query_split": "validation", "k": K,
           "relevance": "A result is relevant when it carries the same CUAD category as the query passage.", "results": []}
    for name, f in methods.items():
        out["results"].append({"method": name, **measure(f, queries, labels)})
        print(out["results"][-1], flush=True)
    (paths.EVALUATION / "retrieval.validation.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    run()
