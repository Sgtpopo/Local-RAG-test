# ingest.py
"""Reading documents, chunking them, and keeping the vector index in sync with docs/."""
import bisect
import logging
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from pypdf import PdfReader

import common
from common import DOCS_DIR, EMBED_MODEL, INDEX_VERSION
from tabular import read_tabular
from textutil import chunk_spans, decode_bytes, normalize

log = logging.getLogger("local_rag.ingest")

BATCH = 32
TABULAR = {".csv", ".xlsx", ".xls"}
TEXT = {".pdf", ".md", ".txt", ".docx", ".sql", ".example"}
SUPPORTED_EXTS = TEXT | TABULAR


class EmptyDocumentWarning(Exception):
    """The file parsed fine but has no extractable text (for example a scanned PDF)."""


@dataclass
class Prepared:
    """A parsed and embedded file, ready to be written to the index in one step."""

    rel: str
    ids: list[str] = field(default_factory=list)
    documents: list[str] = field(default_factory=list)
    metadatas: list[dict] = field(default_factory=list)
    embeddings: list[list[float]] = field(default_factory=list)


# ---------------------------------------------------------------- reading files


def read_docx(path: Path) -> str:
    doc = Document(path)
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text.strip() for cell in row.cells))
    return "\n".join(parts)


def read_pdf_pages(path: Path) -> list[str]:
    return [normalize(p.extract_text() or "") for p in PdfReader(path).pages]


def read_file(path: Path, ext: str | None = None) -> str:
    """Plain text of a non-tabular document (pages are joined for PDFs)."""
    ext = (ext or path.suffix).lower()
    if ext == ".docx":
        return read_docx(path)
    if ext == ".pdf":
        return "\n\n".join(read_pdf_pages(path))
    return decode_bytes(path.read_bytes())


# ---------------------------------------------------------------- chunk records


def _text_records(path: Path, ext: str, rel: str) -> list[tuple[str, str, dict]]:
    """[(id, text, metadata)] for PDF, Word, Markdown and text files."""
    page_starts: list[int] = []
    if ext == ".pdf":
        pages = read_pdf_pages(path)
        parts, offset = [], 0
        for page in pages:
            page_starts.append(offset)
            parts.append(page)
            offset += len(page) + 2  # "\n\n" separator
        text = "\n\n".join(parts)
    else:
        text = normalize(read_file(path, ext))

    records = []
    for n, (start, end) in enumerate(chunk_spans(text)):
        meta = {"source": rel, "file": rel, "chunk": n}
        if page_starts:
            meta["page_start"] = bisect.bisect_right(page_starts, start)
            meta["page_end"] = bisect.bisect_right(page_starts, max(start, end - 1))
        records.append((f"{rel}:{n}", text[start:end].strip(), meta))
    return records


def _table_records(path: Path, ext: str, rel: str) -> list[tuple[str, str, dict]]:
    records = []
    for sheet, label, chunks in read_tabular(path, ext, name=rel):
        for n, text in enumerate(chunks):
            meta = {"source": label, "file": rel, "chunk": n}
            if sheet is not None:
                meta["sheet"] = sheet
            records.append((f"{label}:{n}", text, meta))
    return records


def parse_file(path: Path, rel: str, ext: str | None = None) -> Prepared:
    """Read and chunk a file without embedding it or touching the index.

    Raises on parse errors and EmptyDocumentWarning when there is no text.
    """
    ext = (ext or path.suffix).lower()
    if ext not in SUPPORTED_EXTS:
        raise ValueError(f"Unsupported file type '{ext}'")
    records = _table_records(path, ext, rel) if ext in TABULAR else _text_records(path, ext, rel)
    if not records:
        hint = " Scanned PDFs need OCR first." if ext == ".pdf" else ""
        raise EmptyDocumentWarning(f"No extractable text in '{rel}'.{hint}")

    prepared = Prepared(rel=rel)
    for doc_id, text, meta in records:
        meta["embed_model"] = EMBED_MODEL
        meta["index_version"] = INDEX_VERSION
        prepared.ids.append(doc_id)
        prepared.documents.append(text)
        prepared.metadatas.append(meta)
    return prepared


def embed_prepared(prepared: Prepared) -> Prepared:
    """Embed every chunk. Errors here (Ollama down, model missing) are not per-file problems."""
    prepared.embeddings = []
    for start in range(0, len(prepared.documents), BATCH):
        prepared.embeddings.extend(common.embed(prepared.documents[start : start + BATCH]))
    return prepared


def prepare_file(path: Path, rel: str, ext: str | None = None) -> Prepared:
    return embed_prepared(parse_file(path, rel, ext))


def write_prepared(collection, prepared: Prepared) -> None:
    for start in range(0, len(prepared.ids), BATCH):
        end = start + BATCH
        collection.upsert(
            ids=prepared.ids[start:end],
            documents=prepared.documents[start:end],
            embeddings=prepared.embeddings[start:end],
            metadatas=prepared.metadatas[start:end],
        )


def delete_file_chunks(collection, rel: str) -> None:
    collection.delete(where={"file": rel})


# ---------------------------------------------------------------- docs/ folder


def rel_path(path: Path) -> str:
    return path.resolve().relative_to(DOCS_DIR).as_posix()


def iter_docs() -> list[Path]:
    """Supported files under docs/, skipping hidden files and folders (uploads in progress)."""
    if not DOCS_DIR.exists():
        return []
    out = []
    for path in DOCS_DIR.rglob("*"):
        rel_parts = path.relative_to(DOCS_DIR).parts
        if any(part.startswith(".") for part in rel_parts):
            continue
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTS:
            out.append(path)
    return sorted(out, key=lambda p: rel_path(p).lower())


def rebuild_index() -> dict:
    """Rebuild the whole index from docs/ into a side collection, then swap it in.

    If embedding fails (for example Ollama is down) the exception propagates and the
    current index is left as it was. Files that fail to parse are skipped and reported.
    """
    client = common.client()
    indexed: list[str] = []
    errors: list[dict] = []
    with common.write_lock:
        try:
            client.delete_collection(common.REBUILD_COLLECTION_NAME)
        except Exception:
            pass
        staging = client.create_collection(
            common.REBUILD_COLLECTION_NAME, metadata=common.COLLECTION_METADATA
        )
        try:
            for path in iter_docs():
                rel = rel_path(path)
                try:
                    prepared = parse_file(path, rel)
                except EmptyDocumentWarning as exc:
                    errors.append({"name": rel, "error": str(exc), "level": "warning"})
                    continue
                except Exception as exc:  # one unreadable file should not stop the rebuild
                    log.warning("Skipping %s: %s", rel, exc)
                    errors.append({"name": rel, "error": f"Could not read file: {exc}", "level": "error"})
                    continue
                # Embedding errors (Ollama down, model not pulled) abort the whole
                # rebuild so the current index is kept instead of being emptied.
                write_prepared(staging, embed_prepared(prepared))
                indexed.append(rel)
                log.info("%s: %d chunks", rel, len(prepared.ids))
        except BaseException:
            client.delete_collection(common.REBUILD_COLLECTION_NAME)
            raise

        with common.swap_lock:
            try:
                client.delete_collection(common.COLLECTION_NAME)
            except Exception:
                pass
            staging.modify(name=common.COLLECTION_NAME)
        for legacy in common.LEGACY_COLLECTION_NAMES:
            try:
                client.delete_collection(legacy)
            except Exception:
                pass
    return {"indexed": indexed, "errors": errors}


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    result = rebuild_index()
    for err in result["errors"]:
        print(f"{err['level'].upper()}: {err['name']}: {err['error']}")
    print(f"Indexed {len(result['indexed'])} files; index holds {common.get_collection().count()} chunks")


if __name__ == "__main__":
    main()
