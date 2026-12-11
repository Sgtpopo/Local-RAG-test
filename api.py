# api.py
import logging
import os
import uuid
from collections import OrderedDict
from pathlib import Path

import httpx
import ollama
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

import common
from agent import SYSTEM, run_agent_with_trace
from common import CHAT_MODEL, DOCS_DIR, EMBED_MODEL
from ingest import (
    SUPPORTED_EXTS,
    EmptyDocumentWarning,
    delete_file_chunks,
    embed_prepared,
    iter_docs,
    parse_file,
    rebuild_index,
    rel_path,
    write_prepared,
)

log = logging.getLogger("local_rag.api")

DOCS_DIR.mkdir(parents=True, exist_ok=True)
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
if "://" not in OLLAMA_HOST:
    OLLAMA_HOST = f"http://{OLLAMA_HOST}"


def _env_list(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


CORS_ORIGINS = _env_list("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
# Host names the API answers to. Blocks DNS-rebinding attacks, where a malicious
# site points its own domain at 127.0.0.1 to get around CORS.
ALLOWED_HOSTS = _env_list("ALLOWED_HOSTS", "localhost,127.0.0.1")
MAX_UPLOAD_BYTES = int(float(os.getenv("MAX_UPLOAD_MB", "50")) * 1024 * 1024)
MAX_SESSIONS = int(os.getenv("MAX_SESSIONS", "50"))

# Every state-changing request must carry this header. Browsers only let a page
# send a custom header cross-origin after a CORS preflight, which fails for any
# origin not in CORS_ORIGINS, so other websites cannot upload, delete, re-index
# or chat through your local API.
CSRF_HEADER = "x-local-desk"
CSRF_VALUE = "1"
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class RequireLocalHeader:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] not in _SAFE_METHODS:
            headers = dict(scope.get("headers") or [])
            if headers.get(CSRF_HEADER.encode()) != CSRF_VALUE.encode():
                response = JSONResponse(
                    {"detail": f"Missing '{CSRF_HEADER}: {CSRF_VALUE}' header."}, status_code=403
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


class JSONErrors:
    """Turn unexpected errors into JSON responses that still pass through CORS,
    so the UI can show the real message instead of a network error."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception as exc:
            log.exception("Unhandled error on %s %s", scope.get("method"), scope.get("path"))
            if started:
                raise
            response = JSONResponse({"detail": f"Internal error: {exc}"}, status_code=500)
            await response(scope, receive, send)


app = FastAPI()
# Starlette runs the last-added middleware first: CORS, then host check, then the
# header check, then JSON error handling around the routes.
app.add_middleware(JSONErrors)
app.add_middleware(RequireLocalHeader)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["content-type", CSRF_HEADER],
)


@app.exception_handler(ConnectionError)
async def _ollama_unreachable(_: Request, exc: ConnectionError):
    return JSONResponse(
        {"detail": f"Can't reach Ollama at {OLLAMA_HOST}. Start Ollama and try again."},
        status_code=503,
    )


@app.exception_handler(ollama.ResponseError)
async def _ollama_error(_: Request, exc: ollama.ResponseError):
    message = exc.error or str(exc)
    if exc.status_code == 404:
        message = f"{message}. Pull it first, for example: ollama pull {CHAT_MODEL} / ollama pull {EMBED_MODEL}"
    return JSONResponse({"detail": f"Ollama error: {message}"}, status_code=502)


# In memory; lost on restart. Oldest sessions are dropped past MAX_SESSIONS.
sessions: "OrderedDict[str, list]" = OrderedDict()


class ChatIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=20_000)
    sources: list[str] | None = None
    model: str | None = Field(default=None, min_length=1, max_length=128)


def _session(session_id: str) -> list:
    if session_id in sessions:
        sessions.move_to_end(session_id)
    else:
        sessions[session_id] = [{"role": "system", "content": SYSTEM}]
        while len(sessions) > MAX_SESSIONS:
            sessions.popitem(last=False)
    return sessions[session_id]


def _check_ollama() -> bool:
    try:
        res = httpx.get(f"{OLLAMA_HOST}/api/version", timeout=1.5)
        return res.status_code == 200
    except Exception:
        return False


def _is_embed_model(name: str) -> bool:
    base = name.split(":", 1)[0].rsplit("/", 1)[-1].lower()
    embed_base = EMBED_MODEL.split(":", 1)[0].rsplit("/", 1)[-1].lower()
    if base == embed_base:
        return True
    return any(tok in base for tok in ("embed", "bge-", "nomic-embed", "mxbai-embed"))


def _list_ollama_models() -> list[dict]:
    try:
        res = httpx.get(f"{OLLAMA_HOST}/api/tags", timeout=1.5)
        if res.status_code != 200:
            return []
        models = res.json().get("models") or []
    except Exception:
        return []
    out = []
    for m in models:
        name = (m or {}).get("name")
        if not name or _is_embed_model(name):
            continue
        out.append({"name": name, "size_bytes": int(m.get("size") or 0)})
    return sorted(out, key=lambda item: item["name"].lower())


def _legacy_chunks() -> int:
    total = 0
    for name in common.LEGACY_COLLECTION_NAMES:
        try:
            total += common.client().get_collection(name).count()
        except Exception:
            pass
    return total


def _build_status() -> dict:
    collection = common.get_collection()
    metas = collection.get(include=["metadatas"]).get("metadatas") or []
    counts: dict[str, int] = {}
    other_model = 0
    for m in metas:
        m = m or {}
        rel = m.get("file") or m.get("source", "")
        if rel:
            counts[rel] = counts.get(rel, 0) + 1
        if m.get("embed_model") != EMBED_MODEL:
            other_model += 1

    documents = []
    for path in iter_docs():
        rel = rel_path(path)
        documents.append(
            {
                "name": rel,
                "ext": path.suffix.lower(),
                "size_bytes": path.stat().st_size,
                "chunks": counts.get(rel, 0),
            }
        )

    on_disk = {d["name"] for d in documents}
    reasons = []
    if other_model:
        reasons.append(f"{other_model} chunks were embedded with a different model than {EMBED_MODEL}")
    missing = sorted(set(counts) - on_disk)
    if missing:
        reasons.append(f"{len(missing)} indexed files are no longer in docs/")
    if not metas and documents and _legacy_chunks():
        reasons.append("the index was built by an older version of this app")

    return {
        "ollama_ok": _check_ollama(),
        "chat_model": CHAT_MODEL,
        "embed_model": EMBED_MODEL,
        "available_models": _list_ollama_models(),
        "chunk_count": len(metas),
        "documents": documents,
        "needs_reindex": bool(reasons),
        "reindex_reasons": reasons,
        "max_upload_mb": MAX_UPLOAD_BYTES // (1024 * 1024),
    }


@app.get("/status")
def status():
    return _build_status()


class UploadProblem(Exception):
    pass


def _save_and_index(upload: UploadFile, name: str) -> str | None:
    """Stream an upload to a hidden temp file, parse and embed it, then swap it in.

    The existing file and its chunks are only replaced once the new version has been
    read and embedded successfully. Returns a warning message, if any.
    """
    ext = Path(name).suffix.lower()
    tmp = DOCS_DIR / f".upload-{uuid.uuid4().hex}{ext}"
    try:
        written = 0
        with tmp.open("wb") as out:
            while block := upload.file.read(1024 * 1024):
                written += len(block)
                if written > MAX_UPLOAD_BYTES:
                    raise UploadProblem(f"File is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
                out.write(block)

        warning = None
        try:
            prepared = parse_file(tmp, name, ext)
        except EmptyDocumentWarning as exc:
            prepared, warning = None, str(exc)
        except Exception as exc:
            raise UploadProblem(f"Could not read file: {exc}") from exc
        if prepared is not None:
            embed_prepared(prepared)  # Ollama errors propagate as 503/502

        with common.write_lock:
            os.replace(tmp, DOCS_DIR / name)
            collection = common.get_collection()
            delete_file_chunks(collection, name)
            if prepared is not None:
                write_prepared(collection, prepared)
        return warning
    finally:
        tmp.unlink(missing_ok=True)


@app.post("/upload")
def upload(files: list[UploadFile] = File(...)):
    # A plain (sync) endpoint: FastAPI runs it in a worker thread, so parsing and
    # embedding do not block other requests.
    uploaded: list[str] = []
    errors: list[dict] = []
    for f in files:
        name = Path((f.filename or "").replace("\\", "/")).name
        ext = Path(name).suffix.lower()
        if not name or name.startswith("."):
            errors.append({"name": f.filename or "", "error": "Invalid file name.", "level": "error"})
            continue
        if ext not in SUPPORTED_EXTS:
            allowed = ", ".join(sorted(SUPPORTED_EXTS))
            errors.append(
                {"name": name, "error": f"Unsupported file type '{ext}'. Allowed: {allowed}", "level": "error"}
            )
            continue
        try:
            warning = _save_and_index(f, name)
        except UploadProblem as exc:
            errors.append({"name": name, "error": str(exc), "level": "error"})
            continue
        uploaded.append(name)
        if warning:
            errors.append({"name": name, "error": warning, "level": "warning"})

    return {"uploaded": uploaded, "errors": errors, **_build_status()}


@app.post("/reindex")
def reindex():
    result = rebuild_index()
    return {**result, **_build_status()}


def _resolve_doc(rel: str) -> tuple[Path, str]:
    parts = rel.replace("\\", "/").split("/")
    if not rel or rel.startswith("/") or any(p in ("", ".", "..") for p in parts):
        raise HTTPException(status_code=400, detail="Invalid document path.")
    target = (DOCS_DIR / "/".join(parts)).resolve()
    if not target.is_relative_to(DOCS_DIR) or any(p.startswith(".") for p in parts):
        raise HTTPException(status_code=400, detail="Invalid document path.")
    if not target.is_file() or target.suffix.lower() not in SUPPORTED_EXTS:
        raise HTTPException(status_code=404, detail=f"Document '{rel}' not found.")
    return target, target.relative_to(DOCS_DIR).as_posix()


@app.delete("/docs/{rel:path}")
def delete_doc(rel: str):
    target, rel = _resolve_doc(rel)
    with common.write_lock:
        target.unlink()
        delete_file_chunks(common.get_collection(), rel)
    return _build_status()


@app.post("/chat")
def chat(body: ChatIn):
    history = _session(body.session_id)
    mark = len(history)
    history.append({"role": "user", "content": body.message})
    try:
        return run_agent_with_trace(history, sources=body.sources, model=body.model)
    except BaseException:
        # Leave the session as it was so a failed turn cannot corrupt later ones.
        del history[mark:]
        raise
