"""Test setup: temp docs/ and chroma_db/, and a fake Ollama so no models are needed."""
import hashlib
import math
import os
import re
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="local-rag-tests-"))
os.environ["DOCS_DIR"] = str(_TMP / "docs")
os.environ["CHROMA_DIR"] = str(_TMP / "chroma")
os.environ["ALLOWED_HOSTS"] = "testserver,localhost,127.0.0.1"
os.environ["EMBED_MODEL"] = "nomic-embed-text"
os.environ["MAX_UPLOAD_MB"] = "1"
os.environ["OLLAMA_HOST"] = "http://127.0.0.1:9"  # nothing listens here

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import ollama  # noqa: E402

DIM = 64
embed_calls: list[list[str]] = []


def fake_embed(model, input, **kwargs):
    """Bag-of-words hashing embedder: texts sharing words get similar vectors."""
    embed_calls.append(list(input))
    vectors = []
    for text in input:
        vec = [0.0] * DIM
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            if word in ("search", "query", "document"):
                continue
            vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % DIM] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        vectors.append([v / norm for v in vec] if any(vec) else [1.0 / math.sqrt(DIM)] * DIM)
    return {"embeddings": vectors}


ollama.embed = fake_embed

import common  # noqa: E402
import ingest  # noqa: E402


def tool_call(name, **arguments):
    return SimpleNamespace(function=SimpleNamespace(name=name, arguments=arguments))


def chat_reply(content="", tool_calls=None):
    return SimpleNamespace(message=SimpleNamespace(role="assistant", content=content, tool_calls=tool_calls))


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    """Fresh docs/ folder and empty index for every test."""
    docs = common.DOCS_DIR
    if docs.exists():
        for p in sorted(docs.rglob("*"), reverse=True):
            p.unlink() if p.is_file() else p.rmdir()
    docs.mkdir(parents=True, exist_ok=True)
    client = common.client()
    for col in client.list_collections():
        client.delete_collection(col.name)
    monkeypatch.setattr(ollama, "embed", fake_embed)
    embed_calls.clear()
    yield


@pytest.fixture
def docs():
    return common.DOCS_DIR


@pytest.fixture
def api_client():
    from fastapi.testclient import TestClient

    import api

    api.sessions.clear()
    client = TestClient(api.app, raise_server_exceptions=False)
    client.headers.update({"x-local-desk": "1"})
    return client


def write_pdf(path: Path, pages: list[str]) -> None:
    """Write a minimal text PDF (one string per page) without extra dependencies."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream.decode()}\nendstream")
        content_id = len(objects)
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>"
        )
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{obj}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))
