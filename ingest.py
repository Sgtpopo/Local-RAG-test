# ingest.py
from pathlib import Path

from docx import Document
from pypdf import PdfReader

from common import collection, embed
from tabular import read_tabular

CHUNK_CHARS = 1000
OVERLAP = 150
BATCH = 32
TABULAR = {".csv", ".xlsx", ".xls"}
TEXT = {".pdf", ".md", ".txt", ".docx"}


def read_docx(path: Path) -> str:
    doc = Document(path)
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text.strip() for cell in row.cells))
    return "\n".join(parts)


def read_file(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".docx":
        return read_docx(path)
    if ext == ".pdf":
        return "\n".join((p.extract_text() or "") for p in PdfReader(path).pages)
    return path.read_text(encoding="utf-8", errors="ignore")


def chunk(text: str) -> list[str]:
    text = " ".join(text.split())  # collapse whitespace
    step = CHUNK_CHARS - OVERLAP
    pieces = (text[i : i + CHUNK_CHARS] for i in range(0, len(text), step))
    return [p for p in pieces if p.strip()]


def index_chunks(source: str, chunks: list[str]):
    for start in range(0, len(chunks), BATCH):
        batch = chunks[start : start + BATCH]
        collection.upsert(
            ids=[f"{source}:{start + i}" for i in range(len(batch))],
            documents=batch,
            embeddings=embed(batch),
            metadatas=[{"source": source, "chunk": start + i} for i in range(len(batch))],
        )
    print(f"{source}: {len(chunks)} chunks")


def main():
    for path in Path("docs").rglob("*"):
        ext = path.suffix.lower()
        if ext in TABULAR:
            for label, chunks in read_tabular(path):
                index_chunks(label, chunks)
        elif ext in TEXT:
            index_chunks(path.name, chunk(read_file(path)))
    print(f"Index holds {collection.count()} chunks")


if __name__ == "__main__":
    main()
