# agent.py
import ollama
from common import CHAT_MODEL, NUM_CTX, retrieve

MAX_STEPS = 5

SYSTEM = (
    "You are a research assistant with access to a private document index via the "
    "search_docs tool. For any question about the documents, call search_docs first. "
    "If results are weak or incomplete, search again with different wording. "
    "Answer only from retrieved text and cite sources as [file:chunk]. "
    "If nothing relevant is found, say you don't know. "
    "For greetings or general chat, answer directly without searching."
)


def search_docs(query: str, k: int = 4) -> str:
    """Search the private document index for passages relevant to a query.

    Args:
        query: A focused search phrase, not a full conversation.
        k: Number of passages to return.

    Returns:
        Matching passages, each labelled with its source file and chunk number.
    """
    hits = retrieve(query, k=int(k))
    if not hits:
        return "No results."
    return "\n\n".join(
        f"[{h['source']}:{h['chunk']}] (distance {h['distance']:.2f})\n{h['text']}" for h in hits
    )


TOOLS = {"search_docs": search_docs}


def run_agent_with_trace(
    messages: list[dict], sources: list[str] | None = None
) -> dict:
    """Run the tool-calling loop and return answer, retrieved chunks, and search queries."""
    searches: list[str] = []
    seen_chunks: dict[tuple[str, int], dict] = {}

    def scoped_search_docs(query: str, k: int = 4) -> str:
        """Search the private document index for passages relevant to a query.

        Args:
            query: A focused search phrase, not a full conversation.
            k: Number of passages to return.

        Returns:
            Matching passages, each labelled with its source file and chunk number.
        """
        searches.append(query)
        hits = retrieve(query, k=int(k), sources=sources)
        if not hits:
            return "No results."
        for h in hits:
            key = (h["source"], int(h["chunk"]))
            if key not in seen_chunks:
                seen_chunks[key] = {
                    "source": h["source"],
                    "chunk": int(h["chunk"]),
                    "distance": round(float(h["distance"]), 4),
                    "text": h["text"],
                }
        return "\n\n".join(
            f"[{h['source']}:{h['chunk']}] (distance {h['distance']:.2f})\n{h['text']}"
            for h in hits
        )

    scoped_search_docs.__name__ = "search_docs"
    active_tools = {"search_docs": scoped_search_docs}

    for _ in range(MAX_STEPS):
        resp = ollama.chat(
            model=CHAT_MODEL,
            messages=messages,
            tools=list(active_tools.values()),
            options={"num_ctx": NUM_CTX, "temperature": 0.2},
        )
        msg = resp.message
        messages.append(msg)
        if not msg.tool_calls:
            return {
                "answer": msg.content,
                "sources": list(seen_chunks.values()),
                "searches": searches,
            }
        for call in msg.tool_calls:
            fn = active_tools.get(call.function.name)
            args = call.function.arguments or {}
            print(f" -> {call.function.name}({args})")
            result = fn(**args) if fn else f"Unknown tool {call.function.name}"
            messages.append(
                {"role": "tool", "tool_name": call.function.name, "content": result}
            )
    return {
        "answer": "Stopped: too many search steps without a final answer.",
        "sources": list(seen_chunks.values()),
        "searches": searches,
    }


def run_agent(messages: list[dict]) -> str:
    return run_agent_with_trace(messages)["answer"]


if __name__ == "__main__":
    history = [{"role": "system", "content": SYSTEM}]
    while True:
        q = input("\nYou (blank to quit): ").strip()
        if not q:
            break
        history.append({"role": "user", "content": q})
        print("\nAgent:", run_agent(history))
