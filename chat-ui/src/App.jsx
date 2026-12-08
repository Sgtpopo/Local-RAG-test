import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  PanelLeft,
  PanelRight,
  Plus,
  X,
} from "lucide-react";
import CitationInspector from "./components/CitationInspector";
import Composer from "./components/Composer";
import MessageStream from "./components/MessageStream";
import SourcesSidebar from "./components/SourcesSidebar";

const API = import.meta.env.VITE_API_URL || "http://localhost:8000";

export default function App() {
  const [sessionId, setSessionId] = useState(() => crypto.randomUUID());
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);

  const [status, setStatus] = useState({
    ollama_ok: true,
    chat_model: "llama3.1:8b",
    embed_model: "nomic-embed-text",
    chunk_count: 0,
    documents: [],
  });

  // null = all documents active; string[] = explicit subset
  const [selectedSources, setSelectedSources] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [reindexing, setReindexing] = useState(false);
  const [deletingName, setDeletingName] = useState(null);
  const [bannerError, setBannerError] = useState(null);

  const [leftOpen, setLeftOpen] = useState(() => window.innerWidth >= 768);
  const [rightOpen, setRightOpen] = useState(false);
  const [activeCitation, setActiveCitation] = useState(null);
  const [inspectorSources, setInspectorSources] = useState([]);

  const bottomRef = useRef(null);

  const refreshStatus = useCallback(async () => {
    try {
      const res = await fetch(`${API}/status`);
      if (!res.ok) throw new Error(`Status check failed (HTTP ${res.status})`);
      const data = await res.json();
      setStatus(data);
    } catch {
      setStatus((prev) => ({ ...prev, ollama_ok: false }));
    }
  }, []);

  useEffect(() => {
    refreshStatus();
  }, [refreshStatus]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  useEffect(() => {
    function onKeyDown(e) {
      if (e.key === "Escape") {
        setRightOpen(false);
        if (window.innerWidth < 768) {
          setLeftOpen(false);
        }
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  function handleToggleSource(name) {
    const allNames = status.documents.map((d) => d.name);
    if (selectedSources === null) {
      setSelectedSources(allNames.filter((n) => n !== name));
      return;
    }
    if (selectedSources.includes(name)) {
      setSelectedSources(selectedSources.filter((n) => n !== name));
    } else {
      const next = [...selectedSources, name];
      setSelectedSources(next.length === allNames.length ? null : next);
    }
  }

  async function handleUpload(files) {
    if (!files.length || uploading) return;
    setBannerError(null);
    setUploading(true);
    try {
      const form = new FormData();
      files.forEach((f) => form.append("files", f));
      const res = await fetch(`${API}/upload`, {
        method: "POST",
        body: form,
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || `Upload failed (HTTP ${res.status})`);
      }
      setStatus(data);
      if (selectedSources !== null && data.uploaded?.length) {
        setSelectedSources((prev) =>
          Array.from(new Set([...(prev || []), ...data.uploaded]))
        );
      }
    } catch (err) {
      setBannerError(err.message);
    } finally {
      setUploading(false);
    }
  }

  async function handleDelete(name) {
    setBannerError(null);
    setDeletingName(name);
    try {
      const res = await fetch(`${API}/docs/${encodeURIComponent(name)}`, {
        method: "DELETE",
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || `Delete failed (HTTP ${res.status})`);
      }
      setStatus(data);
      if (selectedSources !== null) {
        setSelectedSources((prev) => (prev || []).filter((n) => n !== name));
      }
    } catch (err) {
      setBannerError(err.message);
    } finally {
      setDeletingName(null);
    }
  }

  async function handleReindex() {
    setBannerError(null);
    setReindexing(true);
    try {
      const res = await fetch(`${API}/reindex`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || `Re-index failed (HTTP ${res.status})`);
      }
      setStatus(data);
    } catch (err) {
      setBannerError(err.message);
    } finally {
      setReindexing(false);
    }
  }

  async function sendMessage(overrideText) {
    const text = (overrideText ?? input).trim();
    if (!text || loading) return;

    setBannerError(null);
    if (overrideText === undefined) {
      setInput("");
    }
    setMessages((m) => [...m, { role: "user", content: text }]);
    setLoading(true);

    try {
      const res = await fetch(`${API}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          message: text,
          sources: selectedSources,
        }),
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || `HTTP ${res.status}`);
      }
      const data = await res.json();
      const sources = data.sources || [];
      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          content: data.answer,
          sources,
          searches: data.searches || [],
        },
      ]);
      if (sources.length > 0) {
        setInspectorSources(sources);
        setActiveCitation({ source: sources[0].source, chunk: sources[0].chunk });
      }
    } catch (err) {
      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          content: `${err.message}. Verify FastAPI (port 8000) and Ollama (port 11434) are running.`,
          error: true,
        },
      ]);
    } finally {
      setLoading(false);
    }
  }

  function handleNewThread() {
    setSessionId(crypto.randomUUID());
    setMessages([]);
    setActiveCitation(null);
    setInspectorSources([]);
    setRightOpen(false);
    setBannerError(null);
  }

  function handleSelectCitation(citation, turnSources) {
    setInspectorSources(turnSources);
    setActiveCitation(citation);
    setRightOpen(true);
  }

  const totalDocs = status.documents.length;
  const scopedCount =
    selectedSources === null ? totalDocs : selectedSources.length;
  const scopeLabel =
    totalDocs === 0
      ? "No documents"
      : selectedSources === null
      ? `All ${totalDocs} ${totalDocs === 1 ? "doc" : "docs"}`
      : `${scopedCount} of ${totalDocs} ${totalDocs === 1 ? "doc" : "docs"}`;

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-[#FAF9F6] text-[#1C1917]">
      <SourcesSidebar
        documents={status.documents}
        chunkCount={status.chunk_count}
        selectedSources={selectedSources}
        onToggleSource={handleToggleSource}
        onSelectAll={() => setSelectedSources(null)}
        onClearAll={() => setSelectedSources([])}
        onUpload={handleUpload}
        onDelete={handleDelete}
        onReindex={handleReindex}
        uploading={uploading}
        reindexing={reindexing}
        deletingName={deletingName}
        ollamaOk={status.ollama_ok}
        chatModel={status.chat_model}
        embedModel={status.embed_model}
        isOpen={leftOpen}
        onClose={() => setLeftOpen(false)}
      />

      {/* Main Editorial Center Pane */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 shrink-0 items-center justify-between border-b border-[#EAE5DC] bg-[#FAF9F6] px-4">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setLeftOpen((v) => !v)}
              aria-label="Toggle documents panel"
              title="Toggle documents panel"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md text-[#57534E] transition-colors hover:bg-[#F2EFE9] hover:text-[#1C1917]"
            >
              <PanelLeft className="h-4 w-4" />
            </button>
            <span className="text-[14px] font-semibold tracking-tight">
              Local Desk
            </span>
          </div>

          <div className="flex items-center gap-1.5">
            {messages.length > 0 && (
              <button
                type="button"
                onClick={handleNewThread}
                className="inline-flex h-8 items-center gap-1.5 rounded-md border border-[#E4DFD5] bg-white px-2.5 text-xs font-medium text-[#1C1917] transition-colors hover:bg-[#F2EFE9]"
              >
                <Plus className="h-3.5 w-3.5" />
                <span>New thread</span>
              </button>
            )}
            <button
              type="button"
              onClick={() => setRightOpen((v) => !v)}
              aria-label="Toggle evidence panel"
              title="Toggle evidence panel"
              className={`inline-flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs font-medium transition-colors ${
                rightOpen
                  ? "bg-[#EAF3EF] text-[#174A3B]"
                  : "text-[#57534E] hover:bg-[#F2EFE9] hover:text-[#1C1917]"
              }`}
            >
              <PanelRight className="h-4 w-4" />
              <span className="hidden sm:inline">Evidence</span>
              {inspectorSources.length > 0 && (
                <span className="rounded bg-[#E4DFD5]/80 px-1.5 py-0.5 font-mono text-[10.5px] text-[#1C1917] tabular-nums">
                  {inspectorSources.length}
                </span>
              )}
            </button>
          </div>
        </header>

        {bannerError && (
          <div className="flex items-center justify-between gap-2 border-b border-[#FECDCA] bg-[#FEF3F2] px-4 py-2 text-xs text-[#B42318]">
            <div className="flex items-center gap-2">
              <AlertCircle className="h-3.5 w-3.5 shrink-0" />
              <span>{bannerError}</span>
            </div>
            <button
              type="button"
              onClick={() => setBannerError(null)}
              aria-label="Dismiss error"
              className="rounded p-0.5 hover:bg-[#FEE4E2]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        <MessageStream
          messages={messages}
          loading={loading}
          documents={status.documents}
          selectedSources={selectedSources}
          onPromptClick={(text) => sendMessage(text)}
          onSelectCitation={handleSelectCitation}
          activeCitation={activeCitation}
          bottomRef={bottomRef}
        />

        <Composer
          input={input}
          onChange={setInput}
          onSend={() => sendMessage()}
          loading={loading}
          scopeLabel={scopeLabel}
          disabled={false}
        />
      </div>

      <CitationInspector
        isOpen={rightOpen}
        onClose={() => setRightOpen(false)}
        activeCitation={activeCitation}
        sources={inspectorSources}
        onSelectPassage={(citation) => setActiveCitation(citation)}
      />
    </div>
  );
}
