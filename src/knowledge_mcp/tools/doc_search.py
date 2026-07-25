"""Document search: RAG-style retrieval over the company knowledge base.

Two retrieval backends, selected automatically:

1. **ChromaDB vector search** (preferred) — semantic similarity via the
   default embedding function. Enabled when `chromadb` is installed and
   the index has been built with `python -m knowledge_mcp.ingest`.
2. **Keyword fallback (BM25-lite)** — a dependency-free scorer so the
   server still works in constrained environments. Production systems
   should treat this as degraded mode, and the tool says so in its
   result metadata (never silently degrade quality).

Chunks are wrapped as UNTRUSTED content before being returned: retrieved
documents are the classic prompt-injection vector, and the client model
must be able to distinguish data from instructions.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from ..config import get_settings
from ..security import redact, wrap_untrusted

try:  # optional dependency
    import chromadb

    _HAS_CHROMA = True
except ImportError:  # pragma: no cover
    _HAS_CHROMA = False

_TOKEN = re.compile(r"[a-zA-ZäöüÄÖÜß0-9]{2,}")


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN.findall(text)]


def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    """Fixed-size character chunking with overlap, split on paragraph
    boundaries where possible so chunks stay semantically coherent."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        if len(current) + len(para) + 2 <= size:
            current = f"{current}\n\n{para}".strip()
        else:
            if current:
                chunks.append(current)
            # carry overlap from the tail of the previous chunk
            tail = current[-overlap:] if current else ""
            current = f"{tail}\n\n{para}".strip() if tail else para
            # hard-split paragraphs longer than the chunk size
            while len(current) > size:
                chunks.append(current[:size])
                current = current[size - overlap :]
    if current:
        chunks.append(current)
    return chunks


@dataclass
class Hit:
    source: str
    chunk_id: str
    score: float
    text: str


class DocumentIndex:
    """Loads .md/.txt files from docs_dir; chunks them once at startup."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.chunks: list[Hit] = []
        self._doc_freq: Counter = Counter()
        self._load()

    # ------------------------------------------------------------------ load
    def _load(self) -> None:
        docs_dir: Path = self.settings.docs_dir
        if not docs_dir.exists():
            return
        for path in sorted(docs_dir.glob("**/*")):
            if path.suffix.lower() not in {".md", ".txt"}:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for i, chunk in enumerate(
                chunk_text(text, self.settings.chunk_size, self.settings.chunk_overlap)
            ):
                self.chunks.append(
                    Hit(source=path.name, chunk_id=f"{path.stem}#{i}", score=0.0, text=chunk)
                )
        # document frequencies for the keyword scorer
        for hit in self.chunks:
            self._doc_freq.update(set(_tokenize(hit.text)))

    # ----------------------------------------------------------- vector path
    def _vector_search(self, query: str, top_k: int) -> list[Hit] | None:
        if not _HAS_CHROMA or not self.settings.chroma_dir.exists():
            return None
        try:
            client = chromadb.PersistentClient(path=str(self.settings.chroma_dir))
            collection = client.get_collection("knowledge")
            res = collection.query(query_texts=[query], n_results=top_k)
            hits = []
            for doc, meta, dist in zip(
                res["documents"][0], res["metadatas"][0], res["distances"][0]
            ):
                hits.append(
                    Hit(
                        source=meta.get("source", "unknown"),
                        chunk_id=meta.get("chunk_id", "?"),
                        score=round(1.0 - dist, 4),  # cosine distance -> similarity
                        text=doc,
                    )
                )
            return hits
        except Exception:  # index missing/corrupt -> degrade gracefully
            return None

    # ---------------------------------------------------------- keyword path
    def _keyword_search(self, query: str, top_k: int) -> list[Hit]:
        """TF-IDF-style scoring — a transparent BM25-lite."""
        q_tokens = _tokenize(query)
        n_docs = max(len(self.chunks), 1)
        scored: list[Hit] = []
        for hit in self.chunks:
            tokens = _tokenize(hit.text)
            tf = Counter(tokens)
            score = 0.0
            for qt in q_tokens:
                if tf[qt]:
                    idf = math.log(1 + n_docs / (1 + self._doc_freq[qt]))
                    score += (tf[qt] / len(tokens)) * idf
            if score > 0:
                scored.append(Hit(hit.source, hit.chunk_id, round(score * 100, 4), hit.text))
        scored.sort(key=lambda h: h.score, reverse=True)
        return scored[:top_k]

    # ---------------------------------------------------------------- public
    def search(self, query: str, top_k: int | None = None) -> str:
        top_k = top_k or self.settings.search_top_k
        backend = "vector"
        hits = self._vector_search(query, top_k)
        if hits is None:
            backend = "keyword-fallback"
            hits = self._keyword_search(query, top_k)

        results = []
        for h in hits:
            text = redact(h.text) if self.settings.redact_pii else h.text
            results.append(
                {
                    "source": h.source,
                    "chunk_id": h.chunk_id,
                    "score": h.score,
                    "content": wrap_untrusted(text, h.source),
                }
            )
        return json.dumps(
            {"backend": backend, "query": query, "results": results},
            ensure_ascii=False,
            indent=2,
        )
