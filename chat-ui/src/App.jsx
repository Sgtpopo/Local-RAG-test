import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  PanelLeft,
  PanelRight,
  Plus,
  RefreshCw,
  X,
} from "lucide-react";
import { apiRequest } from "./api";
import CitationInspector from "./components/CitationInspector";
import Composer from "./components/Composer";
import MessageStream from "./components/MessageStream";
import SourcesSidebar from "./components/SourcesSidebar";

const STATUS_POLL_MS = 20000;
const MODEL_STORAGE_KEY = "local_desk_model";

function loadSavedModel() {
  try {
    return localStorage.getItem(MODEL_STORAGE_KEY) || "";
  } catch {
    return "";
  }
}

function describeFileProblems(problems) {
  if (!problems?.length) return null;
  return problems.map((p) => `${p.name}: ${p.error}`).join(" · ");
}

export default function App() {
  // The current chat session lives in a ref so replies to an old thread can be
  // recognised and dropped after "New thread".
  const sessionRef = useRef(crypto.randomUUID());
  const abortRef = useRef(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);

  const [status, setStatus] = useState({
    ollama_ok: null, // null = not checked yet
    chat_model: "",
    embed_model: "",
    available_models: [],
    chunk_count: 0,
    documents: [],
    needs_reindex: false,
    reindex_reasons: [],
    max_upload_mb: null,
  });
  const [selectedModel, setSelectedModel] = useState(loadSavedModel);
  const [backendOk, setBackendOk] = useState(null);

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

  const applyStatus = useCallback((data) => {
    setBackendOk(true);
    setStatus((prev) => ({ ...prev, ...data }));
  }, []);

  const refreshStatus = useCallback(async () => {
    try {
      applyStatus(await apiRequest("/status"));
    } catch {
      setBackendOk(false);
    }
  }, [applyStatus]);

  useEffect(() => {
    refreshStatus();
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") refreshStatus();
    }, STATUS_POLL_MS);
    function onVisible() {
      if (document.visibilityState === "visible") refreshStatus();
    }
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [refreshStatus]);

  // Drop selections for documents that no longer exist (deleted, renamed, re-indexed).
  useEffect(() => {
    setSelectedSources((prev) => {
      if (prev === null) return prev;
      const names = new Set(status.documents.map((d) => d.name));
      const next = prev.filter((n) => names.has(n));
      if (next.length === prev.length) return prev;
      return next.length === names.size && names.size > 0 ? null : next;
    });
  }, [status.documents]);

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
      const data = await apiRequest("/upload", { method: "POST", body: form });
      applyStatus(data);
      const problems = describeFileProblems(data.errors);
      if (problems) {
        setBannerError(
          data.uploaded?.length ? `Some files need attention: ${problems}` : `No files were added: ${problems}`
        );
      }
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
      const path = name.split("/").map(encodeURIComponent).join("/");
      const data = await apiRequest(`/docs/${path}`, { method: "DELETE" });
      applyStatus(data);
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
      const data = await apiRequest("/reindex", { method: "POST" });
      applyStatus(data);
      const problems = describeFileProblems(data.errors);
      if (problems) setBannerError(`Re-indexed, but some files were skipped: ${problems}`);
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

    const mySession = sessionRef.current;
    const controller = new AbortController();
    abortRef.current = controller;
    const isStale = () => sessionRef.current !== mySession;

    try {
      const data = await apiRequest("/chat", {
        method: "POST",
        json: {
          session_id: mySession,
          message: text,
          sources: selectedSources,
          model: activeModel || undefined,
        },
        signal: controller.signal,
      });
      if (isStale()) return;
      const sources = data.sources || [];
      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          content: data.answer,
          sources,
          searches: data.searches || [],
          tableQueries: data.table_queries || [],
        },
      ]);
      if (sources.length > 0) {
        setInspectorSources(sources);
        setActiveCitation({ source: sources[0].source, chunk: sources[0].chunk });
      }
    } catch (err) {
      if (err?.name === "AbortError" || isStale()) return;
      if (err?.unreachable) setBackendOk(false);
      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          content: err.message,
          error: true,
        },
      ]);
    } finally {
      if (!isStale()) {
        setLoading(false);
        abortRef.current = null;
      }
    }
  }

  function handleNewThread() {
    abortRef.current?.abort();
    abortRef.current = null;
    sessionRef.current = crypto.randomUUID();
    setLoading(false);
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

  function handleSelectModel(modelName) {
    setSelectedModel(modelName);
    try {
      localStorage.setItem(MODEL_STORAGE_KEY, modelName);
    } catch {
      // Ignore storage failures
    }
  }

  const installedNames = (status.available_models || []).map((m) => m.name);
  const activeModel =
    installedNames.length > 0
      ? installedNames.includes(selectedModel)
        ? selectedModel
        : installedNames.includes(status.chat_model)
        ? status.chat_model
        : status.chat_model || installedNames[0]
      : selectedModel || status.chat_model;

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
        backendOk={backendOk}
        maxUploadMb={status.max_upload_mb}
        chatModel={activeModel}
        availableModels={status.available_models || []}
        onSelectModel={handleSelectModel}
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

        {status.needs_reindex && (
          <div className="flex items-center justify-between gap-3 border-b border-[#EADBA8] bg-[#FEF7E0] px-4 py-2 text-xs text-[#854D0E]">
            <div className="flex min-w-0 items-center gap-2">
              <AlertCircle className="h-3.5 w-3.5 shrink-0" />
              <span className="truncate" title={status.reindex_reasons.join("; ")}>
                The index is out of date ({status.reindex_reasons.join("; ")}). Answers may miss or
                mis-cite documents until you re-index.
              </span>
            </div>
            <button
              type="button"
              onClick={handleReindex}
              disabled={reindexing || uploading}
              className="inline-flex shrink-0 items-center gap-1 rounded-md bg-[#854D0E] px-2.5 py-1 font-medium text-white hover:bg-[#713F12] disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${reindexing ? "animate-spin" : ""}`} />
              {reindexing ? "Re-indexing" : "Re-index now"}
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
