import ollama
import pytest

import common
import ingest
from conftest import embed_calls, write_pdf


def _ids(prefix=""):
    return sorted(i for i in common.get_collection().get()["ids"] if i.startswith(prefix))


def test_rebuild_drops_stale_chunks(docs):
    (docs / "a.txt").write_text("word " * 600)
    ingest.rebuild_index()
    assert len(_ids("a.txt:")) > 1
    (docs / "a.txt").write_text("short")
    ingest.rebuild_index()
    assert _ids("a.txt:") == ["a.txt:0"]
    (docs / "a.txt").unlink()
    ingest.rebuild_index()
    assert _ids("a.txt:") == []


def test_same_name_in_subfolders_kept_apart(docs):
    (docs / "x").mkdir()
    (docs / "y").mkdir()
    (docs / "x" / "notes.txt").write_text("alpha content")
    (docs / "y" / "notes.txt").write_text("beta content")
    ingest.rebuild_index()
    got = common.get_collection().get(ids=["x/notes.txt:0", "y/notes.txt:0"])
    assert sorted(got["documents"]) == ["alpha content", "beta content"]


def test_hidden_files_are_ignored(docs):
    (docs / ".upload-abc.txt").write_text("half written")
    (docs / ".git").mkdir()
    (docs / ".git" / "x.md").write_text("nope")
    (docs / "ok.md").write_text("fine")
    assert [ingest.rel_path(p) for p in ingest.iter_docs()] == ["ok.md"]


def test_documents_use_prefix_and_queries_use_query_prefix(docs):
    (docs / "a.txt").write_text("hello world")
    ingest.rebuild_index()
    assert embed_calls[-1] == ["search_document: hello world"]
    common.retrieve("hello")
    assert embed_calls[-1] == ["search_query: hello"]


def test_scoped_retrieve_filters_by_file(docs):
    (docs / "a.txt").write_text("penalty grace period")
    (docs / "b#1.txt").write_text("penalty grace period")
    ingest.rebuild_index()
    hits = common.retrieve("penalty", k=8, sources=["b#1.txt"])
    assert [h["source"] for h in hits] == ["b#1.txt"]
    assert common.retrieve("penalty", sources=[]) == []


def test_pdf_chunks_record_pages(docs):
    write_pdf(docs / "p.pdf", ["first page text " * 3, "second page words " * 3, "third"])
    ingest.rebuild_index()
    meta = common.get_collection().get(ids=["p.pdf:0"])["metadatas"][0]
    assert (meta["page_start"], meta["page_end"]) == (1, 3)
    hit = common.retrieve("second page", k=1)[0]
    assert common.page_label(hit) == "pp. 1-3"


def test_pdf_pages_across_chunks(docs):
    write_pdf(docs / "long.pdf", [f"page{i} " + "filler words here " * 60 for i in range(1, 5)])
    ingest.rebuild_index()
    metas = common.get_collection().get(where={"file": "long.pdf"})["metadatas"]
    metas.sort(key=lambda m: m["chunk"])
    assert metas[0]["page_start"] == 1
    assert metas[-1]["page_end"] == 4
    assert all(m["page_start"] <= m["page_end"] for m in metas)


def test_rebuild_keeps_old_index_when_ollama_is_down(docs, monkeypatch):
    (docs / "a.txt").write_text("keep me")
    ingest.rebuild_index()
    (docs / "b.txt").write_text("new file")

    def down(*a, **k):
        raise ConnectionError("Failed to connect to Ollama")

    monkeypatch.setattr(ollama, "embed", down)
    with pytest.raises(ConnectionError):
        ingest.rebuild_index()
    assert _ids() == ["a.txt:0"]
    names = [c.name for c in common.client().list_collections()]
    assert common.REBUILD_COLLECTION_NAME not in names


def test_rebuild_skips_unreadable_files(docs):
    (docs / "bad.pdf").write_bytes(b"not a pdf")
    (docs / "good.txt").write_text("fine")
    result = ingest.rebuild_index()
    assert result["indexed"] == ["good.txt"]
    assert result["errors"][0]["name"] == "bad.pdf"
    assert _ids() == ["good.txt:0"]


def test_rebuild_removes_legacy_collection(docs):
    common.client().get_or_create_collection("docs").add(ids=["x"], embeddings=[[1.0] * 64], documents=["x"])
    (docs / "a.txt").write_text("hi")
    ingest.rebuild_index()
    assert "docs" not in [c.name for c in common.client().list_collections()]


def test_sql_and_example_files_are_indexed_and_retrieved(docs):
    (docs / "A4_G05_roles.sql").write_text("CREATE ROLE rag_reader LOGIN;\nGRANT SELECT ON loans TO rag_reader;")
    (docs / "A3_app.env.example").write_text("DB_HOST=localhost\nDB_PORT=5432")
    result = ingest.rebuild_index()
    assert set(result["indexed"]) == {"A3_app.env.example", "A4_G05_roles.sql"}
    hits = common.retrieve("CREATE ROLE rag_reader", k=2)
    assert hits[0]["source"] == "A4_G05_roles.sql"
