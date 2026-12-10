# common.py
"""Shared configuration, embeddings, and ChromaDB access."""
import os
import threading
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

import chromadb
import ollama
from chromadb.errors import NotFoundError

CHAT_MODEL = os.getenv("CHAT_MODEL", "llama3.1:8b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
NUM_CTX = int(os.getenv("NUM_CTX", "8192"))  # Raise Ollama's default context so retrieved chunks fit

# Paths are anchored to the project folder so the app works no matter which
# directory it is started from. Both can be overridden in .env.
DOCS_DIR = Path(os.getenv("DOCS_DIR", ROOT / "docs")).resolve()
CHROMA_DIR = Path(os.getenv("CHROMA_DIR", ROOT / "chroma_db")).resolve()

# Bump INDEX_VERSION whenever stored chunks are no longer compatible with the code
# (new metadata fields, new embedding prefixes, ...). A new version uses a new
# collection, and the UI asks the user to re-index.
INDEX_VERSION = 2
COLLECTION_NAME = f"docs_v{INDEX_VERSION}"
REBUILD_COLLECTION_NAME = f"{COLLECTION_NAME}_rebuild"
LEGACY_COLLECTION_NAMES = ("docs",)
COLLECTION_METADATA = {"hnsw:space": "cosine"}

# Some embedding models are trained with task prefixes and retrieve noticeably
# worse without them. Ollama does not add them for you.
_KNOWN_PREFIXES = {
    # model name prefix: (query prefix, document prefix)
    "nomic-embed-text": ("search_query: ", "search_document: "),
    "mxbai-embed-large": ("Represent this sentence for searching relevant passages: ", ""),
}


def _default_prefixes(model: str) -> tuple[str, str]:
    base = model.split(":", 1)[0].rsplit("/", 1)[-1]
    for name, prefixes in _KNOWN_PREFIXES.items():
        if base.startswith(name):
            return prefixes
    return ("", "")


_default_query_prefix, _default_doc_prefix = _default_prefixes(EMBED_MODEL)
EMBED_QUERY_PREFIX = os.getenv("EMBED_QUERY_PREFIX", _default_query_prefix)
EMBED_DOC_PREFIX = os.getenv("EMBED_DOC_PREFIX", _default_doc_prefix)

_client = chromadb.PersistentClient(path=str(CHROMA_DIR))

# write_lock serialises everything that changes the index (upload, delete, rebuild).
# swap_lock only guards fetching a collection handle and the rebuild swap, so
# searches never wait for a long rebuild.
write_lock = threading.RLock()
swap_lock = threading.Lock()


def get_collection():
    """Return the live collection handle (fetched fresh, so a rebuild swap is picked up)."""
    with swap_lock:
        return _client.get_or_create_collection(COLLECTION_NAME, metadata=COLLECTION_METADATA)


def client():
    return _client


def embed(texts: list[str], kind: str = "document") -> list[list[float]]:
    """Embed texts. kind is "document" for indexed chunks or "query" for searches."""
    if not texts:
        return []
    prefix = EMBED_QUERY_PREFIX if kind == "query" else EMBED_DOC_PREFIX
    payload = [f"{prefix}{t}" for t in texts] if prefix else texts
    return ollama.embed(model=EMBED_MODEL, input=payload)["embeddings"]


def _query(collection, query_embeddings, k, where):
    kwargs: dict = {"query_embeddings": query_embeddings, "n_results": k}
    if where is not None:
        kwargs["where"] = where
    return collection.query(**kwargs)


def retrieve(query: str, k: int = 4, sources: list[str] | None = None) -> list[dict]:
    """Semantic search. sources limits the search to these document paths (relative to docs/)."""
    if sources is not None and not sources:
        return []

    collection = get_collection()
    if collection.count() == 0:
        return []

    where = {"file": {"$in": list(sources)}} if sources is not None else None
    query_embeddings = embed([query], kind="query")
    try:
        res = _query(collection, query_embeddings, k, where)
    except NotFoundError:
        # The collection was swapped by a rebuild between fetching and querying.
        res = _query(get_collection(), query_embeddings, k, where)

    hits = []
    for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        hit = {
            "text": doc,
            "source": meta["source"],
            "file": meta.get("file", meta["source"]),
            "chunk": meta["chunk"],
            "distance": dist,
        }
        if "page_start" in meta:
            hit["page_start"] = meta["page_start"]
            hit["page_end"] = meta.get("page_end", meta["page_start"])
        hits.append(hit)
    return hits


def page_label(hit: dict) -> str:
    if "page_start" not in hit:
        return ""
    start, end = hit["page_start"], hit.get("page_end", hit["page_start"])
    return f"p. {start}" if start == end else f"pp. {start}-{end}"
