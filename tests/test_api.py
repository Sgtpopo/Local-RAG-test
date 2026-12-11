import ollama

import api
import common
import ingest
from conftest import chat_reply, tool_call


# ---------------------------------------------------------------- security


def test_state_changing_requests_need_header(api_client):
    api_client.headers.pop("x-local-desk")
    assert api_client.get("/status").status_code == 200
    for method, path in (("post", "/reindex"), ("post", "/chat"), ("delete", "/docs/a.txt")):
        r = getattr(api_client, method)(path)
        assert r.status_code == 403, path
    r = api_client.post("/upload", files=[("files", ("a.txt", b"x", "text/plain"))])
    assert r.status_code == 403
    assert not (common.DOCS_DIR / "a.txt").exists()


def test_unknown_host_rejected(api_client):
    r = api_client.get("/status", headers={"host": "evil.example"})
    assert r.status_code == 400


def test_cors_preflight_only_for_ui_origin(api_client):
    pre = {"access-control-request-method": "POST", "access-control-request-headers": "x-local-desk"}
    bad = api_client.options("/upload", headers={"origin": "https://evil.example", **pre})
    assert "access-control-allow-origin" not in bad.headers
    good = api_client.options("/upload", headers={"origin": "http://localhost:5173", **pre})
    assert good.headers.get("access-control-allow-origin") == "http://localhost:5173"


# ---------------------------------------------------------------- upload / delete


def test_upload_failure_keeps_previous_version(api_client, docs):
    r = api_client.post("/upload", files=[("files", ("report.pdf", b"", "application/pdf"))])
    (docs / "notes.txt").write_text("original notes")
    ingest.rebuild_index()

    r = api_client.post(
        "/upload",
        files=[
            ("files", ("notes.txt", b"", "text/plain")),  # empty -> warning, file replaced
            ("files", ("broken.pdf", b"not a pdf", "application/pdf")),
            ("files", ("later.txt", b"hello later", "text/plain")),
            ("files", ("evil.exe", b"MZ", "application/octet-stream")),
        ],
    )
    assert r.status_code == 200
    body = r.json()
    assert body["uploaded"] == ["notes.txt", "later.txt"]
    errors = {e["name"]: e for e in body["errors"]}
    assert errors["broken.pdf"]["level"] == "error"
    assert errors["notes.txt"]["level"] == "warning"
    assert "Unsupported file type" in errors["evil.exe"]["error"]
    assert not (docs / "broken.pdf").exists()
    assert (docs / "later.txt").exists()
    assert not list(docs.glob(".upload-*"))


def test_upload_keeps_old_chunks_when_ollama_down(api_client, docs, monkeypatch):
    api_client.post("/upload", files=[("files", ("a.txt", b"version one", "text/plain"))])
    monkeypatch.setattr(ollama, "embed", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("down")))
    r = api_client.post("/upload", files=[("files", ("a.txt", b"version two", "text/plain"))])
    assert r.status_code == 503
    assert "Can't reach Ollama" in r.json()["detail"]
    assert (docs / "a.txt").read_text() == "version one"
    assert common.get_collection().get(ids=["a.txt:0"])["documents"] == ["version one"]
    assert not list(docs.glob(".upload-*"))


def test_upload_too_large(api_client, docs):
    r = api_client.post("/upload", files=[("files", ("big.txt", b"a " * 600_000, "text/plain"))])
    assert "larger than 1 MB" in r.json()["errors"][0]["error"]
    assert not (docs / "big.txt").exists()


def test_upload_windows_csv_and_xls_listed(api_client):
    r = api_client.post("/upload", files=[("files", ("win.csv", "name,note\nAna,café\n".encode("cp1252"), "text/csv"))])
    assert r.status_code == 200 and r.json()["uploaded"] == ["win.csv"]
    assert ".xls" in ingest.SUPPORTED_EXTS


def test_reupload_replaces_chunks(api_client):
    api_client.post("/upload", files=[("files", ("a.txt", ("word " * 600).encode(), "text/plain"))])
    assert common.get_collection().count() > 1
    api_client.post("/upload", files=[("files", ("a.txt", b"tiny", "text/plain"))])
    assert common.get_collection().get()["ids"] == ["a.txt:0"]


def test_delete_nested_and_traversal(api_client, docs):
    (docs / "sub").mkdir()
    (docs / "sub" / "n#1.txt").write_text("nested")
    (docs / "top.txt").write_text("top")
    ingest.rebuild_index()
    status = api_client.get("/status").json()
    assert {d["name"]: d["chunks"] for d in status["documents"]} == {"sub/n#1.txt": 1, "top.txt": 1}

    assert api_client.delete("/docs/..%2Fapi.py").status_code in (400, 404)
    assert api_client.delete("/docs/sub/../../api.py").status_code in (400, 404)
    assert api_client.delete("/docs/missing.txt").status_code == 404

    r = api_client.delete("/docs/sub%2Fn%231.txt")
    assert r.status_code == 200, r.text
    assert not (docs / "sub" / "n#1.txt").exists()
    assert common.get_collection().get()["ids"] == ["top.txt:0"]


# ---------------------------------------------------------------- status


def test_status_flags_reindex_needs(api_client, docs):
    (docs / "a.txt").write_text("hi")
    common.client().get_or_create_collection("docs").add(ids=["x"], embeddings=[[1.0] * 64], documents=["x"])
    status = api_client.get("/status").json()
    assert status["needs_reindex"] and "older version" in status["reindex_reasons"][0]
    assert status["ollama_ok"] is False

    api_client.post("/reindex")
    assert api_client.get("/status").json()["needs_reindex"] is False
    (docs / "a.txt").unlink()
    assert "no longer in docs/" in api_client.get("/status").json()["reindex_reasons"][0]


def test_status_flags_embed_model_change(api_client, docs, monkeypatch):
    (docs / "a.txt").write_text("hi")
    ingest.rebuild_index()
    monkeypatch.setattr(api, "EMBED_MODEL", "other-embedder")
    assert "different model" in api_client.get("/status").json()["reindex_reasons"][0]


# ---------------------------------------------------------------- chat


def _script(monkeypatch, replies):
    calls = []

    def fake_chat(**kwargs):
        calls.append([dict(m) if isinstance(m, dict) else m for m in kwargs["messages"]])
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(ollama, "chat", fake_chat)
    return calls


def test_bad_tool_arguments_do_not_crash(api_client, docs, monkeypatch):
    (docs / "policy.txt").write_text("late penalty is three percent")
    ingest.rebuild_index()
    _script(
        monkeypatch,
        [
            chat_reply(tool_calls=[tool_call("search_docs", query="penalty", k="four", bogus=1)]),
            chat_reply(tool_calls=[tool_call("search_docs", k=999)]),
            chat_reply(tool_calls=[tool_call("delete_everything")]),
            chat_reply("Three percent [policy.txt:0]"),
        ],
    )
    r = api_client.post("/chat", json={"session_id": "s", "message": "penalty?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["answer"] == "Three percent [policy.txt:0]"
    assert body["searches"] == ["penalty"]
    assert body["sources"][0]["source"] == "policy.txt"
    # history keeps only the question and answer for the finished turn
    roles = [m["role"] for m in api.sessions["s"]]
    assert roles == ["system", "user", "assistant"]


def test_failed_turn_rolls_back_session(api_client, monkeypatch):
    _script(monkeypatch, [chat_reply("hi"), ConnectionError("down")])
    api_client.post("/chat", json={"session_id": "s", "message": "hello"})
    r = api_client.post("/chat", json={"session_id": "s", "message": "again"})
    assert r.status_code == 503
    assert [m["role"] for m in api.sessions["s"]] == ["system", "user", "assistant"]


def test_history_is_bounded(api_client, monkeypatch):
    import agent

    _script(monkeypatch, [chat_reply(f"answer {i}") for i in range(agent.MAX_TURNS + 5)])
    for i in range(agent.MAX_TURNS + 5):
        api_client.post("/chat", json={"session_id": "s", "message": f"q{i}"})
    history = api.sessions["s"]
    assert history[0]["role"] == "system"
    assert len(history) == 1 + 2 * agent.MAX_TURNS
    assert history[1]["content"] == "q5"


def test_sessions_are_capped(api_client, monkeypatch):
    _script(monkeypatch, [chat_reply("ok") for _ in range(api.MAX_SESSIONS + 3)])
    for i in range(api.MAX_SESSIONS + 3):
        api_client.post("/chat", json={"session_id": f"s{i}", "message": "hi"})
    assert len(api.sessions) == api.MAX_SESSIONS
    assert "s0" not in api.sessions


def test_table_query_tool_through_chat(api_client, docs, monkeypatch):
    (docs / "loans.csv").write_text("name,amount,status\nAna,5000,late\nBen,3200,paid\nCy,100,late\n")
    ingest.rebuild_index()
    calls = _script(
        monkeypatch,
        [
            chat_reply(tool_calls=[tool_call("table_query", table="loans.csv", operation="sum", column="amount", where_column="status", where_value="late")]),
            chat_reply("5,100 is overdue."),
        ],
    )
    r = api_client.post("/chat", json={"session_id": "t", "message": "total late?", "sources": ["loans.csv"]})
    assert r.json()["table_queries"] == ["loans.csv, sum, amount, status, late"]
    tool_msg = calls[1][-1]
    assert tool_msg["role"] == "tool" and "= 5,100 over 2 rows" in tool_msg["content"]


def test_unexpected_errors_are_json(api_client, monkeypatch):
    _script(monkeypatch, [RuntimeError("boom")])
    r = api_client.post("/chat", json={"session_id": "x", "message": "hi"}, headers={"origin": "http://localhost:5173"})
    assert r.status_code == 500
    assert r.json()["detail"] == "Internal error: boom"
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_plain_rag_fallback_when_tools_unsupported(api_client, docs, monkeypatch):
    (docs / "policy.txt").write_text("late penalty is three percent")
    ingest.rebuild_index()
    calls = _script(
        monkeypatch,
        [
            ollama.ResponseError("registry.ollama.ai/library/llama2:latest does not support tools", status_code=400),
            chat_reply("Three percent [policy.txt:0]"),
        ],
    )
    r = api_client.post("/chat", json={"session_id": "l2", "message": "What is the penalty?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["answer"] == "Three percent [policy.txt:0]"
    assert body["searches"] == ["What is the penalty?"]
    assert body["sources"][0]["source"] == "policy.txt"
    assert len(calls) == 2
    assert "Context:" in calls[1][-1]["content"]
    assert [m["role"] for m in api.sessions["l2"]] == ["system", "user", "assistant"]


def test_non_tool_ollama_response_error_returns_502(api_client, monkeypatch):
    _script(monkeypatch, [ollama.ResponseError("model 'missing' not found", status_code=404)])
    r = api_client.post("/chat", json={"session_id": "m", "message": "hi"})
    assert r.status_code == 502
    assert "Ollama error:" in r.json()["detail"]


def test_chat_model_override(api_client, monkeypatch):
    seen_models = []

    def fake_chat(**kwargs):
        seen_models.append(kwargs["model"])
        return chat_reply("Hello from custom model")

    monkeypatch.setattr(ollama, "chat", fake_chat)
    r = api_client.post("/chat", json={"session_id": "sw", "message": "hi", "model": "llama3.1:8b"})
    assert r.status_code == 200
    assert r.json()["answer"] == "Hello from custom model"
    assert seen_models == ["llama3.1:8b"]
