# rag.py
import ollama

from common import CHAT_MODEL, NUM_CTX, page_label, retrieve

SYSTEM = (
    "You answer questions using only the provided context. "
    "If the context does not contain the answer, say you don't know. "
    "Cite sources as [file:chunk]."
)


def ask(question: str) -> str:
    hits = retrieve(question, k=4)
    context = "\n\n".join(
        f"[{h['source']}:{h['chunk']}]{' (' + page_label(h) + ')' if page_label(h) else ''}\n{h['text']}"
        for h in hits
    )
    resp = ollama.chat(
        model=CHAT_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"},
        ],
        options={"num_ctx": NUM_CTX, "temperature": 0.2},
    )
    return resp.message.content


if __name__ == "__main__":
    while True:
        q = input("\nQuestion (blank to quit): ").strip()
        if not q:
            break
        print(ask(q))
