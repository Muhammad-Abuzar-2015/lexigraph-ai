"""Knowledge collections + retrieval.

Three kinds of collection, kept strictly separate:

* ``cuad_library``  - annotated passages from CUAD's *training* contracts (a dataset, not law). Validation and test
  passages never enter it, and neither do uploaded documents.
* ``general``       - operator-provided playbooks / guidance in ``knowledge/general`` (not jurisdiction specific).
* ``jurisdiction:<code>`` - operator-provided legal sources in ``knowledge/jurisdictions/<code>/`` with a
  ``sources.json`` describing each file (title, jurisdiction, verified flag). Nothing is shipped here: if the
  operator has not added sources the agent reports that no verified source is available and never invents law.

Search is hybrid: BM25 and vector rankings are fused, then the short list is reranked. ``evaluation/retrieval_benchmark.py``
measures each step. Files are read through LangChain loaders and splitters, and any collection is available as a LangChain retriever.
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.document_loaders import BaseLoader
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from core.logging import get_logger
from core.settings import BASE_DIR, Settings, get_settings
from rag.embeddings import make_backend
from rag.search import BM25, ProfileReranker, reciprocal_rank_fusion

log = get_logger("legallens.rag")
_SPLITTER = RecursiveCharacterTextSplitter(chunk_size=900, chunk_overlap=120, separators=["\n\n", "\n", ". ", " "])


@dataclass
class Chunk:
    chunk_id: str
    source_id: str
    source_name: str
    text: str
    metadata: dict = field(default_factory=dict)


class Collection:
    POOL = 40  # how many candidates each ranking contributes

    def __init__(self, name: str, chunks: list[Chunk], provider: str, verified: bool):
        self.name = name
        self.chunks = chunks
        self.verified = verified
        texts = [c.text for c in chunks]
        # LSA needs enough text to learn from; tiny operator folders stay on plain TF-IDF
        self.backend = make_backend("tfidf" if provider == "lsa" and len(chunks) < 50 else provider)
        self.backend.fit(texts)
        self.bm25 = BM25(texts) if chunks else None
        self.reranker = None
        if name == "cuad_library" and chunks:
            try:
                self.reranker = ProfileReranker(texts)
            except RuntimeError as exc:
                log.info("reranker off: %s", exc)

    def describe(self) -> dict:
        return {"passages": len(self.chunks), "verified": bool(self.verified), "keyword_index": "BM25", "vectors": self.backend.name,
                "reranker": "CUAD model profile" if self.reranker else None}

    def search(self, query: str, k: int = 5, metadata_filter: dict | None = None, rerank: bool = True) -> list[tuple[Chunk, float]]:
        """Best ``k`` passages. The score is the vector similarity (0 to 1), so it means the same thing with or without reranking."""
        if not self.chunks or not query.strip():
            return []
        mask = np.ones(len(self.chunks), dtype=bool)
        if metadata_filter:
            mask = np.array([all(c.metadata.get(key) == val for key, val in metadata_filter.items()) for c in self.chunks])
            if not mask.any():
                return []
        vector, keyword = self.backend.scores(self.backend.query(query)), self.bm25.scores(query)
        rankings = []
        for s in (keyword, vector):
            s = np.where(mask, s, 0.0)
            order = np.argsort(-s, kind="stable")[: self.POOL]
            rankings.append(order[s[order] > 0])
        fused = reciprocal_rank_fusion(rankings, len(self.chunks))
        idx = np.argsort(-fused, kind="stable")[: int((fused > 0).sum())][: self.POOL]
        if rerank and self.reranker is not None and len(idx) > 1:
            idx = idx[np.argsort(-self.reranker.scores(query, idx), kind="stable")]
        return [(self.chunks[i], float(max(0.0, min(1.0, vector[i])))) for i in idx[:k]]

    def as_retriever(self, k: int = 5) -> "CollectionRetriever":
        return CollectionRetriever(collection=self, k=k)


class CollectionRetriever(BaseRetriever):
    """The same hybrid search behind LangChain's retriever interface."""

    collection: Collection
    k: int = 5
    model_config = {"arbitrary_types_allowed": True}

    def _get_relevant_documents(self, query: str, *, run_manager: CallbackManagerForRetrieverRun) -> list[Document]:
        return [Document(page_content=c.text, metadata={**c.metadata, "chunk_id": c.chunk_id, "source": c.source_name, "score": s}) for c, s in self.collection.search(query, self.k)]


class KnowledgeFolderLoader(BaseLoader):
    """Operator-provided sources: .txt, .md and .pdf files described by ``sources.json``."""

    def __init__(self, folder: Path, collection: str, jurisdiction: str | None):
        self.folder, self.collection, self.jurisdiction = folder, collection, jurisdiction

    def lazy_load(self):
        meta_file = self.folder / "sources.json"
        meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {}
        for f in sorted(self.folder.glob("*")):
            if f.suffix.lower() not in {".txt", ".md", ".pdf"} or f.name == "README.md":
                continue
            info = meta.get(f.name, {})
            try:
                text = _read_file(f)
            except Exception as exc:
                log.warning("could not read knowledge file %s: %s", f.name, type(exc).__name__)
                continue
            yield Document(page_content=text, metadata={"collection": self.collection, "file": f.name, "stem": f.stem, "title": info.get("title", f.name),
                                                        "jurisdiction": info.get("jurisdiction", self.jurisdiction), "verified": bool(info.get("verified", False)), "url": info.get("url")})


def build_context(hits: list[tuple[Chunk, float]], max_chars: int = 3000) -> tuple[str, dict[str, Chunk]]:
    """Number the retrieved passages [S1].. and return (context_text, id -> chunk)."""
    parts, used, mapping = [], 0, {}
    for i, (c, _) in enumerate(hits, start=1):
        snippet = c.text.strip()
        if used + len(snippet) > max_chars:
            break
        parts.append(f"[S{i}] ({c.source_name}) {snippet}")
        mapping[c.chunk_id] = c
        used += len(snippet)
    return "\n\n".join(parts), mapping


def _read_file(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
    return path.read_text(encoding="utf-8", errors="ignore")


class KnowledgeBase:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self._collections: dict[str, Collection] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ builders
    def _cuad_library(self) -> Collection:
        """Shipped passages from CUAD's training contracts (CC BY 4.0)."""
        path, chunks = self.settings.knowledge_dir / "cuad" / "examples.jsonl", []
        if not path.exists():
            path = BASE_DIR / "knowledge" / "cuad" / "examples.jsonl"
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                r = json.loads(line)
                chunks.append(Chunk(r["id"], f"cuad:{r['contract']}", f"CUAD annotated example ({r['contract'][:48]})", r["text"],
                                    {"clause_type": r["category"], "collection": "cuad_library", "split": "train"}))
        log.info("built cuad_library collection with %d examples", len(chunks))
        return Collection("cuad_library", chunks, self.settings.embeddings_provider, verified=True)

    def _folder(self, name: str, folder: Path, default_jurisdiction: str | None) -> Collection:
        chunks: list[Chunk] = []
        for doc in KnowledgeFolderLoader(folder, name, default_jurisdiction).load():
            m = doc.metadata
            for i, piece in enumerate(_SPLITTER.split_documents([doc])):
                chunks.append(Chunk(f"{name}:{m['stem']}:{i}", f"{name}:{m['file']}", m["title"], piece.page_content,
                                    {k: m[k] for k in ("collection", "jurisdiction", "verified", "url")}))
        verified = bool(chunks) and all(c.metadata.get("verified") for c in chunks)
        return Collection(name, chunks, self.settings.embeddings_provider, verified=verified)

    # --------------------------------------------------------------------- access
    def get(self, name: str) -> Collection | None:
        with self._lock:
            if name in self._collections:
                return self._collections[name]
            col: Collection | None
            if name == "cuad_library":
                col = self._cuad_library()
            elif name == "general":
                folder = self.settings.knowledge_dir / "general"
                col = self._folder("general", folder, None) if folder.exists() else None
            elif name.startswith("jurisdiction:"):
                code = name.split(":", 1)[1]
                folder = self.settings.knowledge_dir / "jurisdictions" / code
                col = self._folder(name, folder, code) if folder.exists() else None
            else:
                col = None
            if col is not None:
                self._collections[name] = col
            return col

    def available_jurisdictions(self) -> list[str]:
        root = self.settings.knowledge_dir / "jurisdictions"
        return sorted(p.name for p in root.iterdir() if p.is_dir()) if root.exists() else []

    def status(self) -> dict:
        out = {}
        for name in ["cuad_library", "general", *[f"jurisdiction:{j}" for j in self.available_jurisdictions()]]:
            col = self.get(name)
            out[name] = col.describe() if col else {"passages": 0, "verified": False}
        return out

    def reset(self) -> None:
        with self._lock:
            self._collections.clear()


_kb: KnowledgeBase | None = None


def get_kb() -> KnowledgeBase:
    global _kb
    if _kb is None:
        _kb = KnowledgeBase()
    return _kb


def reset_kb() -> None:
    global _kb
    _kb = None
