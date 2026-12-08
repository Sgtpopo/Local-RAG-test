# api.py
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

load_dotenv()

from agent import SYSTEM, run_agent_with_trace
from common import CHAT_MODEL, EMBED_MODEL, collection
from ingest import TABULAR, TEXT, chunk, index_chunks, main as ingest_all, read_file
from tabular import read_tabular

DOCS_DIR = Path("docs")
DOCS_DIR.mkdir(exist_ok=True)
SUPPORTED_EXTS = TEXT | TABULAR
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
_raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
CORS_ORIGINS = [o.strip() for o in _raw_origins.split(",") if o.strip()]

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

sessions: dict[str, list[dict]] = {}  # in memory; lost on restart


class ChatIn(BaseModel):
    session_id: str
    message: str
    sources: list[str] | None = None


def _check_ollama() -> bool:
    try:
        res = httpx.get(f"{OLLAMA_HOST}/api/version", timeout=1.5)
        return res.status_code == 200
    except Exception:
        return False


def _delete_chunks_for_file(filename: str) -> None:
    data = collection.get(include=["metadatas"])
    ids = data.get("ids") or []
    metas = data.get("metadatas") or []
    to_delete = [
        doc_id
        for doc_id, meta in zip(ids, metas)
        if meta
        and meta.get("source")
        and (meta["source"] == filename or meta["source"].startswith(f"{filename}#"))
    ]
    if to_delete:
        collection.delete(ids=to_delete)


def _build_status() -> dict:
    metas = collection.get(include=["metadatas"]).get("metadatas") or []
    counts: dict[str, int] = {}
    for m in metas:
        src = (m or {}).get("source", "")
        if src:
            root = src.split("#", 1)[0]
            counts[root] = counts.get(root, 0) + 1

    documents = []
    if DOCS_DIR.exists():
        for p in sorted(DOCS_DIR.rglob("*"), key=lambda item: item.name.lower()):
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS:
                documents.append(
                    {
                        "name": p.name,
                        "ext": p.suffix.lower(),
                        "size_bytes": p.stat().st_size,
                        "chunks": counts.get(p.name, 0),
                    }
                )

    return {
        "ollama_ok": _check_ollama(),
        "chat_model": CHAT_MODEL,
        "embed_model": EMBED_MODEL,
        "chunk_count": collection.count(),
        "documents": documents,
    }


@app.get("/status")
def status():
    return _build_status()


@app.post("/upload")
async def upload(files: list[UploadFile] = File(...)):
    uploaded: list[str] = []
    for f in files:
        safe_name = Path(f.filename or "").name
        if not safe_name:
            raise HTTPException(status_code=400, detail="Empty filename.")
        ext = Path(safe_name).suffix.lower()
        if ext not in SUPPORTED_EXTS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(SUPPORTED_EXTS))}",
            )

        target = DOCS_DIR / safe_name
        content = await f.read()
        target.write_bytes(content)

        _delete_chunks_for_file(safe_name)
        if ext in TABULAR:
            for label, chunks in read_tabular(target):
                if chunks:
                    index_chunks(label, chunks)
        else:
            chunks = chunk(read_file(target))
            if chunks:
                index_chunks(safe_name, chunks)
        uploaded.append(safe_name)

    return {"uploaded": uploaded, **_build_status()}


@app.post("/reindex")
def reindex():
    existing = collection.get(include=[]).get("ids") or []
    if existing:
        collection.delete(ids=existing)
    ingest_all()
    return _build_status()


@app.delete("/docs/{filename}")
def delete_doc(filename: str):
    safe_name = Path(filename).name
    if safe_name != filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    matches = [p for p in DOCS_DIR.rglob("*") if p.is_file() and p.name == safe_name]
    if not matches:
        raise HTTPException(status_code=404, detail=f"Document '{safe_name}' not found.")
    for path in matches:
        path.unlink()
    _delete_chunks_for_file(safe_name)
    return _build_status()


@app.post("/chat")
def chat(body: ChatIn):
    history = sessions.setdefault(
        body.session_id, [{"role": "system", "content": SYSTEM}]
    )
    history.append({"role": "user", "content": body.message})
    return run_agent_with_trace(history, sources=body.sources)
