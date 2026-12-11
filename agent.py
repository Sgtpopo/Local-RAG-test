# agent.py
import logging
import os

import ollama

from common import CHAT_MODEL, DOCS_DIR, NUM_CTX, page_label, retrieve
from tabular import table_query as run_table_query

log = logging.getLogger("local_rag.agent")

MAX_STEPS = 5
DEFAULT_K = 4
MAX_K = 8
# Earlier turns keep only the question and final answer; retrieved passages from
# old turns are dropped so the conversation stays inside NUM_CTX.
MAX_TURNS = int(os.getenv("MAX_TURNS", "8"))

SYSTEM = (
    "You are a research assistant with access to a private document index. "
    "For any question about the documents, call search_docs first. "
    "If results are weak or incomplete, search again with different wording. "
    "For totals, counts, averages, minimums, maximums or distinct values across a "
    "CSV or Excel table, use table_query instead of adding numbers up yourself. "
    "Answer only from tool results and cite sources as [file:chunk] using the exact "
    "labels shown in the results. "
    "If nothing relevant is found, say you don't know. "
    "For greetings or general chat, answer directly without searching."
)

PLAIN_RAG_SYSTEM = (
    "You answer questions using only the provided context. "
    "If the context does not contain the answer, say you don't know. "
    "Cite sources as [file:chunk] using the exact labels shown in the context."
)


def _get(message, key, default=None):
    if isinstance(message, dict):
        return message.get(key, default)
    return getattr(message, key, default)


def compact_history(messages: list, max_turns: int = MAX_TURNS) -> None:
    """Keep the system prompt plus the last max_turns question/answer pairs, in place."""
    system = [m for m in messages[:1] if _get(m, "role") == "system"]
    kept: list[dict] = []
    for m in messages[len(system):]:
        role = _get(m, "role")
        if role == "user":
            kept.append({"role": "user", "content": _get(m, "content") or ""})
        elif role == "assistant" and not _get(m, "tool_calls"):
            kept.append({"role": "assistant", "content": _get(m, "content") or ""})
    user_positions = [i for i, m in enumerate(kept) if m["role"] == "user"]
    if len(user_positions) > max_turns:
        kept = kept[user_positions[-max_turns]:]
    messages[:] = system + kept


def _clamp_k(k) -> int:
    try:
        k = int(k)
    except (TypeError, ValueError):
        k = DEFAULT_K
    return max(1, min(MAX_K, k))


def _format_hits(hits: list[dict]) -> str:
    out = []
    for h in hits:
        page = page_label(h)
        page = f", {page}" if page else ""
        out.append(f"[{h['source']}:{h['chunk']}] (distance {h['distance']:.2f}{page})\n{h['text']}")
    return "\n\n".join(out)


def build_tools(sources: list[str] | None, on_hits=None, on_search=None, on_table=None) -> dict:
    """Tool functions for one request, limited to the selected documents."""

    def search_docs(query: str, k: int = DEFAULT_K) -> str:
        """Search the private document index for passages relevant to a query.

        Args:
            query: A focused search phrase, not a full conversation.
            k: Number of passages to return (1-8).

        Returns:
            Matching passages, each labelled with its source file and chunk number.
        """
        query = str(query or "").strip()
        if not query:
            return "Error: query is empty."
        if on_search:
            on_search(query)
        hits = retrieve(query, k=_clamp_k(k), sources=sources)
        if not hits:
            return "No results."
        if on_hits:
            on_hits(hits)
        return _format_hits(hits)

    def table_query(
        table: str,
        operation: str,
        column: str = "",
        where_column: str = "",
        where_value: str = "",
    ) -> str:
        """Compute exact answers over a CSV or Excel table: row counts, sums, averages, min/max, distinct values.

        Use this for questions about totals, counts or averages across many rows.

        Args:
            table: Table label as shown in search results, e.g. "loans.csv" or "book.xlsx#Sheet1".
            operation: One of "columns", "count", "sum", "mean", "min", "max", "unique".
            column: Column to aggregate. Not needed for "columns" or a plain row "count".
            where_column: Optional column to filter rows on.
            where_value: Keep only rows where where_column equals this value (case-insensitive).

        Returns:
            The computed result as text.
        """
        if on_table:
            parts = [str(table), str(operation)] + [str(v) for v in (column, where_column, where_value) if v]
            on_table(", ".join(parts))
        from ingest import TABULAR, iter_docs, rel_path

        tables = [rel_path(p) for p in iter_docs() if p.suffix.lower() in TABULAR]
        allowed = set(sources) if sources is not None else None
        available = [t for t in tables if allowed is None or t in allowed]
        return run_table_query(
            DOCS_DIR,
            str(table or ""),
            str(operation or ""),
            column=str(column or ""),
            where_column=str(where_column or ""),
            where_value=str(where_value or ""),
            allowed_files=allowed,
            available=available,
        )

    return {"search_docs": search_docs, "table_query": table_query}


TOOL_PARAMS = {
    "search_docs": {"query", "k"},
    "table_query": {"table", "operation", "column", "where_column", "where_value"},
}


def call_tool(tools: dict, name: str, args) -> str:
    """Run a model-requested tool call; bad names or arguments become an error message for the model."""
    fn = tools.get(name)
    if fn is None:
        return f"Error: unknown tool '{name}'. Available tools: {', '.join(tools)}."
    if not isinstance(args, dict):
        return f"Error: arguments for {name} must be an object."
    clean = {k: v for k, v in args.items() if k in TOOL_PARAMS.get(name, set())}
    try:
        return fn(**clean)
    except TypeError as exc:
        return f"Error: bad arguments for {name}: {exc}"


def _is_tools_unsupported(exc: ollama.ResponseError) -> bool:
    return "does not support tools" in (exc.error or str(exc)).lower()


def _plain_rag_fallback(
    messages: list,
    sources: list[str] | None,
    on_hits,
    on_search,
    model: str | None = None,
) -> str:
    """Single-search fallback for models without native tool calling (such as llama2)."""
    active_model = (model or CHAT_MODEL).strip() or CHAT_MODEL
    question = ""
    last_user_idx = -1
    for idx in range(len(messages) - 1, -1, -1):
        if _get(messages[idx], "role") == "user":
            question = str(_get(messages[idx], "content") or "").strip()
            last_user_idx = idx
            break

    prior = [
        {"role": _get(m, "role"), "content": _get(m, "content") or ""}
        for m in messages[:max(0, last_user_idx)]
        if _get(m, "role") in ("user", "assistant") and not _get(m, "tool_calls")
    ]

    hits = []
    if question:
        if on_search:
            on_search(question)
        hits = retrieve(question, k=DEFAULT_K, sources=sources)
        if hits and on_hits:
            on_hits(hits)

    context = _format_hits(hits) if hits else "No relevant passages found."
    fallback_messages = [
        {"role": "system", "content": PLAIN_RAG_SYSTEM},
        *prior,
        {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"},
    ]
    resp = ollama.chat(
        model=active_model,
        messages=fallback_messages,
        options={"num_ctx": NUM_CTX, "temperature": 0.2},
    )
    answer = _get(resp.message, "content") or ""
    messages.append({"role": "assistant", "content": answer})
    return answer


def run_agent_with_trace(
    messages: list,
    sources: list[str] | None = None,
    model: str | None = None,
) -> dict:
    """Run the tool-calling loop and return answer, retrieved chunks, and search queries.

    messages is updated in place: the answer is appended and older turns are compacted.
    """
    active_model = (model or CHAT_MODEL).strip() or CHAT_MODEL
    searches: list[str] = []
    table_queries: list[str] = []
    seen_chunks: dict[tuple[str, int], dict] = {}

    def on_hits(hits):
        for h in hits:
            key = (h["source"], int(h["chunk"]))
            if key not in seen_chunks:
                item = {
                    "source": h["source"],
                    "file": h.get("file", h["source"]),
                    "chunk": int(h["chunk"]),
                    "distance": round(float(h["distance"]), 4),
                    "text": h["text"],
                }
                if "page_start" in h:
                    item["page_start"] = h["page_start"]
                    item["page_end"] = h["page_end"]
                seen_chunks[key] = item

    tools = build_tools(
        sources, on_hits=on_hits, on_search=searches.append, on_table=table_queries.append
    )

    answer = "Stopped: too many search steps without a final answer."
    for step in range(MAX_STEPS):
        try:
            resp = ollama.chat(
                model=active_model,
                messages=messages,
                tools=list(tools.values()),
                options={"num_ctx": NUM_CTX, "temperature": 0.2},
            )
        except ollama.ResponseError as exc:
            if step == 0 and _is_tools_unsupported(exc):
                log.info("Model %s does not support tools; falling back to plain RAG.", active_model)
                answer = _plain_rag_fallback(
                    messages,
                    sources,
                    on_hits=on_hits,
                    on_search=searches.append,
                    model=active_model,
                )
                break
            raise
        msg = resp.message
        messages.append(msg)
        if not msg.tool_calls:
            answer = msg.content or ""
            break
        for call in msg.tool_calls:
            name = call.function.name
            args = call.function.arguments or {}
            log.info("-> %s(%s)", name, args)
            result = call_tool(tools, name, args)
            messages.append({"role": "tool", "tool_name": name, "content": result})
    else:
        messages.append({"role": "assistant", "content": answer})

    compact_history(messages)
    return {
        "answer": answer,
        "sources": list(seen_chunks.values()),
        "searches": searches,
        "table_queries": table_queries,
    }


def run_agent(messages: list) -> str:
    return run_agent_with_trace(messages)["answer"]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    history = [{"role": "system", "content": SYSTEM}]
    while True:
        q = input("\nYou (blank to quit): ").strip()
        if not q:
            break
        history.append({"role": "user", "content": q})
        print("\nAgent:", run_agent(history))
