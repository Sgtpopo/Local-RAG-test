# Local RAG Agent (Ollama + ChromaDB + FastAPI + React)

A 100% local, private Retrieval-Augmented Generation (RAG) workspace for asking questions across your own **PDF, Word (`.docx`), CSV, Excel (`.xlsx`/`.xls`), Markdown, and Text** files. Nothing leaves your laptop: embeddings, vector storage, and LLM inference all run locally through **Ollama**, and the UI bundles its own fonts so it makes no third-party requests.

## Features

- **Tri-Pane Research UI (`chat-ui`):**
  - **Documents sidebar:** Drag-and-drop uploads, per-file search scoping checkboxes, inline delete, and one-click re-indexing.
  - **Editorial chat stream:** Markdown answers with clickable `[file:chunk]` citation badges and collapsible agent search traces.
  - **Evidence inspector:** Click any citation badge or source pill to view the exact retrieved passage, its similarity score, and its PDF page numbers. Citations that don't match a retrieved passage are flagged as unverified instead of silently showing a different passage.
- **Tool-Calling Agent (`agent.py`) & Plain Baseline (`rag.py`):** Use either the browser UI or chat directly in your terminal.
- **Multi-Sheet Spreadsheets (`tabular.py`):** Converts CSV and Excel rows into `"column: value"` text chunks so tabular records stay intact, and gives the agent a `table_query` tool for exact counts, sums, averages, min/max and distinct values (similarity search alone can't total a table).

---

## Prerequisites

Make sure these are installed on your laptop:
1. **[Ollama](https://ollama.com/)** (running locally on port `11434`)
2. **Python 3.10 – 3.12** *(Python 3.12 recommended for smooth prebuilt wheels)*
3. **Node.js 18+** (includes `npm`)

---

## Quick Start (Any Laptop)

### 1. Clone the repository
```bash
git clone https://github.com/Sgtpopo/Local-RAG-test.git
cd Local-RAG-test
```

### 2. Pull the Ollama models
Pull the embedding model and a chat model that fits your laptop's RAM:

```bash
ollama pull nomic-embed-text
ollama pull llama2
```

**Choosing a chat model for your laptop:**

| Laptop RAM | Recommended `CHAT_MODEL` | Download Size | Notes |
| :--- | :--- | :---: | :--- |
| **8 GB (default)** | `llama2` | ~3.8 GB | Default; runs automatically via plain-RAG fallback in UI & CLI |
| **8 GB (tool calling)** | `llama3.2:3b` | ~2 GB | Lighter model with native tool calling (`search_docs` + `table_query`) |
| **16 GB** | `llama3.1:8b` | ~4.9 GB | Strong tool calling and `table_query` support (`NUM_CTX=8192`) |
| **24 GB+ / Large GPU** | `gpt-oss:20b` | ~14 GB | Strongest reasoning & tool use (`NUM_CTX=8192`) |

To use a different model or custom Ollama port, copy `.env.example` to `.env` and edit it:
```bash
cp .env.example .env   # Windows PowerShell: copy .env.example .env
```

### 3. Set up the Python virtual environment
**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```
*(Note: If you have multiple Python versions installed on Windows, use `py -3.12 -m venv .venv`.)*

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Install frontend dependencies
```bash
cd chat-ui
npm install
cd ..
```

### 5. Index the sample documents
Two tiny sample files (`docs/sample-loan-policy.txt` and `docs/sample-collections.csv`) are included so you can test right away:

**Windows:**
```powershell
.\.venv\Scripts\python.exe ingest.py
```
*(`ingest.py` rebuilds the whole index from `docs/`, so files you edited or removed are reflected too.)*

**macOS / Linux:**
```bash
python ingest.py
```

### 6. Start the app

**Windows (One-Click):**
Double-click **`start-rag.bat`** in the project root. It starts Ollama (if needed), launches the FastAPI backend on port `8000`, starts the Vite UI on port `5173`, and opens `http://localhost:5173`.

**Manual Start (Windows / macOS / Linux — 2 terminals):**
- **Terminal 1 (Backend API):**
  ```bash
  # Windows: .venv\Scripts\python.exe -m uvicorn api:app --port 8000
  # macOS/Linux (with .venv activated):
  uvicorn api:app --port 8000
  ```
- **Terminal 2 (React UI):**
  ```bash
  cd chat-ui
  npm run dev
  ```
Then open **`http://localhost:5173`** in your browser.

*(Prefer terminal-only chat? Run `.venv\Scripts\python.exe agent.py` or `python agent.py`.)*

---

## Adding Your Own Documents

- **Via Web UI:** Drag and drop files into the **Documents** sidebar (or click **Add files**). Uploaded files are saved to `docs/` and indexed immediately.
- **Via Folder:** Drop `.pdf`, `.docx`, `.csv`, `.xlsx`, `.xls`, `.md`, `.txt`, `.sql`, or `.example` files into `docs/` (subfolders are fine) and click **Re-index** in the UI (or run `python ingest.py`). Files and folders whose names start with `.` are ignored.
- **Scoping:** Uncheck files in the sidebar to restrict searches to a specific subset of documents.
- **Uploads are safe to retry:** a file is only replaced once the new version has been read and embedded. If it can't be read (or Ollama is down), the previous version and its chunks stay as they were.

*(Note: Scanned image-only PDFs without a text layer require OCR first; the UI warns when a file has no extractable text. Text and CSV files saved as UTF-8, UTF-16, or Windows-1252 are all read correctly.)*

### Upgrading from an earlier version

The index format changed (unique IDs per file path, page numbers, embedding prefixes). After pulling this version, click **Re-index** in the UI (a banner prompts you) or run `python ingest.py` once. The old `chroma_db` data is removed after the rebuild.

---

## Project Structure

```text
.
├── docs/                  # Source documents (sample files included)
├── common.py              # Config, embeddings (with task prefixes), scoped ChromaDB retrieval
├── textutil.py            # Encoding detection, whitespace normalisation, boundary-aware chunker
├── tabular.py             # CSV & multi-sheet Excel chunker and the table_query tool
├── ingest.py              # Document parsing, atomic index rebuild, CLI re-indexer
├── rag.py                 # Single-search plain RAG CLI
├── agent.py               # Multi-step tool-calling RAG agent CLI
├── api.py                 # FastAPI server (/status, /upload, /reindex, /docs, /chat)
├── start-rag.bat          # Windows one-click launcher
├── requirements.txt       # Python dependencies (tested version ranges)
├── requirements-dev.txt   # + pytest
├── tests/                 # Backend tests (run without Ollama)
├── .env.example           # Optional backend configuration
└── chat-ui/               # Vite + React + Tailwind CSS v4 frontend
```

## API Endpoints

| Method & Path | Purpose |
| :--- | :--- |
| `GET /status` | Ollama health, active models, chunk count, document list, and whether a re-index is needed |
| `POST /upload` | Upload and index one or more files into `docs/`; per-file problems are returned in `errors` |
| `POST /reindex` | Rebuild the index from everything in `docs/` (the old index is kept if the rebuild fails) |
| `DELETE /docs/{path}` | Remove a document (path relative to `docs/`, e.g. `reports/q3.pdf`) and its chunks |
| `POST /chat` | Run the RAG agent (`session_id`, `message`, optional `sources` list of document paths) |

`POST` and `DELETE` requests must send the header `X-Local-Desk: 1` (the bundled UI does this).

### Security model

The API has no login because it is meant to run on your own machine, bound to `127.0.0.1`. It still defends against attacks from other websites open in your browser:

- **Cross-site requests:** state-changing requests need the `X-Local-Desk` header. Browsers only allow a custom header cross-origin after a CORS preflight, which fails for any origin not in `CORS_ORIGINS`, so a random site can't upload, delete, re-index, or chat.
- **DNS rebinding:** requests whose `Host` isn't in `ALLOWED_HOSTS` are rejected.
- **Data leaks through answers:** images in model answers are never loaded, so a planted document can't make the browser send your data to another server.

Don't expose port 8000 on a network you don't trust; anything that can reach it directly can read your documents.

## Running the tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests use a fake embedder and chat model, so Ollama doesn't need to be running.

---

## Troubleshooting

- **"Ollama offline" in the UI:** Make sure Ollama is running (`ollama serve` or open the Ollama desktop app) and reachable at `http://127.0.0.1:11434`.
- **PowerShell blocks `.venv\Scripts\Activate.ps1`:** Run commands directly with `.\.venv\Scripts\python.exe ...` (as shown above) so you don't need script activation.
- **Slow responses or tight RAM:** Lower `NUM_CTX=4096` in `.env` or switch `CHAT_MODEL=llama3.2:3b`.
- **Switched `EMBED_MODEL`:** the UI shows a re-index banner because stored vectors came from a different model. Click **Re-index** so everything is embedded with the new one.
- **Error says a model isn't found:** run `ollama pull <model>` for the chat or embedding model named in the message.
- **Low disk space on `C:` (Windows):** Set the User environment variable `OLLAMA_MODELS` to another drive (e.g., `D:\Ollama\models`), restart Ollama, then pull models.
