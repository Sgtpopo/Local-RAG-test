# Local RAG Agent (Ollama + ChromaDB + FastAPI + React)

A 100% local, private Retrieval-Augmented Generation (RAG) workspace for asking questions across your own **PDF, Word (`.docx`), CSV, Excel (`.xlsx`), Markdown, and Text** files. Nothing leaves your laptop—all embeddings, vector storage, and LLM inference run locally through **Ollama**.

## Features

- **Tri-Pane Research UI (`chat-ui`):**
  - **Documents sidebar:** Drag-and-drop uploads, per-file search scoping checkboxes, inline delete, and one-click re-indexing.
  - **Editorial chat stream:** Markdown answers with clickable `[file:chunk]` citation badges and collapsible agent search traces.
  - **Evidence inspector:** Click any citation badge or source pill to view the exact retrieved passage highlighted with its similarity score.
- **Tool-Calling Agent (`agent.py`) & Plain Baseline (`rag.py`):** Use either the browser UI or chat directly in your terminal.
- **Multi-Sheet Spreadsheets (`tabular.py`):** Converts CSV and Excel rows into `"column: value"` text chunks so tabular records stay intact.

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
ollama pull llama3.1:8b
```

**Choosing a chat model for your laptop:**

| Laptop RAM | Recommended `CHAT_MODEL` | Download Size | Notes |
| :--- | :--- | :---: | :--- |
| **8 GB** | `llama3.2:3b` | ~2 GB | Lighter model; best with `rag.py` or short queries |
| **16 GB (default)** | `llama3.1:8b` | ~4.9 GB | Default; reliable tool calling for `agent.py` |
| **24 GB+ / Large GPU** | `gpt-oss:20b` | ~14 GB | Strongest reasoning & tool use |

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
- **Via Folder:** Drop `.pdf`, `.docx`, `.csv`, `.xlsx`, `.md`, or `.txt` files into `docs/` and click **Re-index** in the UI (or run `python ingest.py`).
- **Scoping:** Uncheck files in the sidebar to restrict searches to a specific subset of documents.

*(Note: Scanned image-only PDFs without a text layer require OCR first. Legacy `.xls` files require `pip install xlrd`.)*

---

## Project Structure

```text
.
├── docs/                  # Source documents (sample files included)
├── common.py              # Model config, embeddings, scoped ChromaDB retrieval
├── tabular.py             # CSV & multi-sheet Excel row-to-text chunker
├── ingest.py              # CLI document loader & vector indexer
├── rag.py                 # Single-search plain RAG CLI
├── agent.py               # Multi-step tool-calling RAG agent CLI
├── api.py                 # FastAPI server (/status, /upload, /reindex, /docs, /chat)
├── start-rag.bat          # Windows one-click launcher
├── requirements.txt       # Python dependencies
├── .env.example           # Optional backend configuration
└── chat-ui/               # Vite + React + Tailwind CSS v4 frontend
```

## API Endpoints

| Method & Path | Purpose |
| :--- | :--- |
| `GET /status` | Ollama health, active models, chunk count, and indexed document list |
| `POST /upload` | Upload and immediately index one or more files into `docs/` |
| `POST /reindex` | Rebuild ChromaDB from all files currently in `docs/` |
| `DELETE /docs/{filename}` | Remove a document from `docs/` and delete its chunks |
| `POST /chat` | Run the RAG agent (`session_id`, `message`, optional `sources` filter) |

---

## Troubleshooting

- **"Ollama offline" in the UI:** Make sure Ollama is running (`ollama serve` or open the Ollama desktop app) and reachable at `http://127.0.0.1:11434`.
- **PowerShell blocks `.venv\Scripts\Activate.ps1`:** Run commands directly with `.\.venv\Scripts\python.exe ...` (as shown above) so you don't need script activation.
- **Slow responses or tight RAM:** Lower `NUM_CTX=4096` in `.env` or switch `CHAT_MODEL=llama3.2:3b`.
- **Switched `EMBED_MODEL` and search became inaccurate:** Delete the `chroma_db/` folder (or click **Re-index** in the UI) so all vectors are rebuilt with the new embedding model.
- **Low disk space on `C:` (Windows):** Set the User environment variable `OLLAMA_MODELS` to another drive (e.g., `D:\Ollama\models`), restart Ollama, then pull models.
