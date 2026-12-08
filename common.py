# common.py
import os

from dotenv import load_dotenv

load_dotenv()

import chromadb
import ollama

CHAT_MODEL = os.getenv("CHAT_MODEL", "llama3.1:8b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
NUM_CTX = int(os.getenv("NUM_CTX", "8192"))  # Raise Ollama's default context so retrieved chunks fit

_client = chromadb.PersistentClient(path="./chroma_db")
collection = _client.get_or_create_collection(
    "docs", metadata={"hnsw:space": "cosine"}
)


def embed(texts: list[str]) -> list[list[float]]:
    return ollama.embed(model=EMBED_MODEL, input=texts)["embeddings"]


def _resolve_matching_sources(sources: list[str]) -> tuple[list[str], int]:
    """Return (matching Chroma source labels, matching chunk count) for selected filenames."""
    all_meta = collection.get(include=["metadatas"]).get("metadatas") or []
    matched = [
        m["source"]
        for m in all_meta
        if m and m.get("source") and (
            m["source"] in sources
            or any(m["source"].startswith(f"{name}#") for name in sources)
        )
    ]
    return list(dict.fromkeys(matched)), len(matched)


def retrieve(query: str, k: int = 4, sources: list[str] | None = None) -> list[dict]:
    total = collection.count()
    if total == 0:
        return []

    query_kwargs: dict = {
        "query_embeddings": embed([query]),
        "n_results": min(k, total),
    }

    if sources is not None:
        if not sources:
            return []
        matched_sources, matching_count = _resolve_matching_sources(sources)
        if matching_count == 0:
            return []
        query_kwargs["n_results"] = min(k, matching_count)
        query_kwargs["where"] = {"source": {"$in": matched_sources}}

    res = collection.query(**query_kwargs)
    return [
        {"text": doc, "source": meta["source"], "chunk": meta["chunk"], "distance": dist}
        for doc, meta, dist in zip(
            res["documents"][0], res["metadatas"][0], res["distances"][0]
        )
    ]
