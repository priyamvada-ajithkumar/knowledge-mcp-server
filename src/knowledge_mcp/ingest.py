"""Build the ChromaDB vector index from data/docs.

Usage:  python -m knowledge_mcp.ingest
Safe to re-run: the collection is rebuilt from scratch each time so the
index always matches the source documents (no stale-chunk drift).
"""
from __future__ import annotations

import sys

from .config import get_settings
from .tools.doc_search import chunk_text


def main() -> None:
    settings = get_settings()
    try:
        import chromadb
    except ImportError:
        sys.exit("chromadb not installed — run: pip install chromadb")

    client = chromadb.PersistentClient(path=str(settings.chroma_dir))
    try:
        client.delete_collection("knowledge")
    except Exception:
        pass
    collection = client.create_collection("knowledge", metadata={"hnsw:space": "cosine"})

    ids, docs, metas = [], [], []
    for path in sorted(settings.docs_dir.glob("**/*")):
        if path.suffix.lower() not in {".md", ".txt"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for i, chunk in enumerate(chunk_text(text, settings.chunk_size, settings.chunk_overlap)):
            ids.append(f"{path.stem}-{i}")
            docs.append(chunk)
            metas.append({"source": path.name, "chunk_id": f"{path.stem}#{i}"})

    if not docs:
        sys.exit(f"No .md/.txt documents found in {settings.docs_dir}")
    collection.add(ids=ids, documents=docs, metadatas=metas)
    print(f"Indexed {len(docs)} chunks from {settings.docs_dir} into {settings.chroma_dir}")


if __name__ == "__main__":
    main()
