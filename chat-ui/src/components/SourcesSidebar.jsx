import { useEffect, useRef, useState } from "react";
import {
  Check,
  ChevronsUpDown,
  File,
  FileSpreadsheet,
  FileText,
  RefreshCw,
  Trash2,
  Upload,
  X,
} from "lucide-react";

function formatBytes(bytes) {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function getFileIcon(ext) {
  if (ext === ".csv" || ext === ".xlsx" || ext === ".xls") {
    return FileSpreadsheet;
  }
  if (ext === ".pdf" || ext === ".docx" || ext === ".md" || ext === ".txt" || ext === ".sql" || ext === ".example") {
    return FileText;
  }
  return File;
}

export default function SourcesSidebar({
  documents,
  chunkCount,
  selectedSources,
  onToggleSource,
  onSelectAll,
  onClearAll,
  onUpload,
  onDelete,
  onReindex,
  uploading,
  reindexing,
  deletingName,
  ollamaOk,
  backendOk,
  maxUploadMb,
  chatModel,
  availableModels = [],
  onSelectModel,
  embedModel,
  isOpen,
  onClose,
}) {
  const fileInputRef = useRef(null);
  const modelMenuRef = useRef(null);
  const [dragging, setDragging] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(null);
  const [modelMenuOpen, setModelMenuOpen] = useState(false);

  useEffect(() => {
    if (!modelMenuOpen) return;
    function onPointerDown(e) {
      if (modelMenuRef.current && !modelMenuRef.current.contains(e.target)) {
        setModelMenuOpen(false);
      }
    }
    function onKeyDown(e) {
      if (e.key === "Escape") setModelMenuOpen(false);
    }
    document.addEventListener("mousedown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [modelMenuOpen]);

  const allSelected = selectedSources === null;

  let health = { tone: "pending", label: "Checking…" };
  if (backendOk === false) health = { tone: "bad", label: "Backend offline (port 8000)" };
  else if (ollamaOk === false) health = { tone: "bad", label: "Ollama offline" };
  else if (backendOk && ollamaOk) health = { tone: "ok", label: "Local Ollama ready" };
  const activeCount = allSelected ? documents.length : selectedSources.length;

  function handleDrop(e) {
    e.preventDefault();
    setDragging(false);
    if (e.dataTransfer.files?.length) {
      onUpload(Array.from(e.dataTransfer.files));
    }
  }

  function handleFileChange(e) {
    if (e.target.files?.length) {
      onUpload(Array.from(e.target.files));
      e.target.value = "";
    }
  }

  const content = (
    <aside className="flex h-full w-72 shrink-0 flex-col border-r border-[#E4DFD5] bg-[#F2EFE9] text-[#1C1917]">
      {/* Header */}
      <div className="flex h-12 items-center justify-between border-b border-[#E4DFD5] px-4">
        <div className="flex items-baseline gap-2">
          <h2 className="text-[14px] font-semibold tracking-tight">Documents</h2>
          <span className="font-mono text-[11px] text-[#78716C] tabular-nums">
            {documents.length}
          </span>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={onReindex}
            disabled={reindexing || uploading}
            title="Rebuild index from docs folder"
            className="inline-flex h-7 items-center gap-1 rounded-md px-2 text-xs font-medium text-[#57534E] transition-colors hover:bg-[#E7E2D8] hover:text-[#1C1917] disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${reindexing ? "animate-spin" : ""}`} />
            <span>{reindexing ? "Indexing" : "Re-index"}</span>
          </button>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close documents sidebar"
            className="inline-flex h-7 w-7 items-center justify-center rounded-md text-[#57534E] hover:bg-[#E7E2D8] hover:text-[#1C1917] md:hidden"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* Upload Dropzone */}
      <div className="p-3 pb-2">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          className={`rounded-lg border border-dashed p-3 text-center transition-colors ${
            dragging
              ? "border-[#1F5E4B] bg-[#EAF3EF]"
              : "border-[#CFC8BA] bg-[#FAF9F6]/70 hover:border-[#A8A092]"
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept=".pdf,.docx,.csv,.xlsx,.xls,.md,.txt,.sql,.example"
            onChange={handleFileChange}
            className="hidden"
          />
          <button
            type="button"
            disabled={uploading}
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex w-full items-center justify-center gap-1.5 rounded-md bg-[#1F5E4B] px-3 py-1.5 text-xs font-medium text-white shadow-xs transition-colors hover:bg-[#184B3C] disabled:opacity-60"
          >
            <Upload className="h-3.5 w-3.5" />
            <span>{uploading ? "Indexing files…" : "Add files"}</span>
          </button>
          <p className="mt-1.5 text-[11px] text-[#78716C]">
            Drop PDF, DOCX, CSV, XLS(X), MD, TXT, SQL
            {maxUploadMb ? ` · up to ${maxUploadMb} MB each` : ""}
          </p>
        </div>
      </div>

      {/* Scope Bar */}
      {documents.length > 0 && (
        <div className="flex items-center justify-between px-4 py-1.5 text-[11px] text-[#57534E]">
          <span className="tabular-nums">
            {activeCount} of {documents.length} in scope
          </span>
          <div className="flex items-center gap-2">
            {!allSelected && (
              <button
                type="button"
                onClick={onSelectAll}
                className="font-medium text-[#1F5E4B] hover:underline"
              >
                All
              </button>
            )}
            {activeCount > 0 && (
              <button
                type="button"
                onClick={onClearAll}
                className="text-[#78716C] hover:text-[#1C1917] hover:underline"
              >
                Clear
              </button>
            )}
          </div>
        </div>
      )}

      {/* Document List */}
      <div className="flex-1 overflow-y-auto px-2 pb-3">
        {documents.length === 0 ? (
          <div className="px-3 py-8 text-center text-xs leading-relaxed text-[#78716C]">
            No supported files found in <span className="font-mono">docs/</span> yet.
            Add a file above to build your local index.
          </div>
        ) : (
          <ul className="space-y-1">
            {documents.map((doc) => {
              const Icon = getFileIcon(doc.ext);
              const isChecked =
                allSelected || selectedSources.includes(doc.name);
              const isConfirming = confirmDelete === doc.name;
              const isDeleting = deletingName === doc.name;

              return (
                <li
                  key={doc.name}
                  className={`group rounded-lg px-2 py-2 transition-colors ${
                    isChecked
                      ? "bg-[#FAF9F6] shadow-[0_1px_2px_rgba(28,25,23,0.03)]"
                      : "opacity-65 hover:bg-[#EAE5DC]/70"
                  }`}
                >
                  <div className="flex items-start gap-2">
                    <input
                      type="checkbox"
                      checked={isChecked}
                      onChange={() => onToggleSource(doc.name)}
                      aria-label={`Include ${doc.name} in search scope`}
                      className="mt-0.5 h-3.5 w-3.5 shrink-0 cursor-pointer rounded border-[#CFC8BA] accent-[#1F5E4B]"
                    />
                    <Icon className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#57534E]" />
                    <div className="min-w-0 flex-1">
                      <p
                        title={doc.name}
                        className="truncate text-[13px] font-medium leading-tight text-[#1C1917]"
                      >
                        {doc.name}
                      </p>
                      <p className="mt-1 font-mono text-[11px] text-[#78716C] tabular-nums">
                        {doc.ext.replace(".", "").toUpperCase()} · {doc.chunks}{" "}
                        {doc.chunks === 1 ? "chunk" : "chunks"} ·{" "}
                        {formatBytes(doc.size_bytes)}
                      </p>
                    </div>

                    {!isConfirming ? (
                      <button
                        type="button"
                        disabled={isDeleting}
                        onClick={() => setConfirmDelete(doc.name)}
                        title={`Remove ${doc.name}`}
                        aria-label={`Remove ${doc.name}`}
                        className="mt-0.5 shrink-0 rounded p-1 text-[#78716C] transition-opacity hover:bg-[#EAE5DC] hover:text-[#B42318] focus-visible:opacity-100 group-focus-within:opacity-100 group-hover:opacity-100 [@media(hover:hover)]:opacity-0"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    ) : null}
                  </div>

                  {isConfirming && (
                    <div className="mt-2 flex items-center justify-end gap-1.5 border-t border-[#E4DFD5] pt-2">
                      <span className="mr-auto text-[11px] text-[#57534E]">
                        Remove file?
                      </span>
                      <button
                        type="button"
                        onClick={() => setConfirmDelete(null)}
                        className="rounded px-2 py-0.5 text-[11px] font-medium text-[#57534E] hover:bg-[#E7E2D8]"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        disabled={isDeleting}
                        onClick={() => {
                          setConfirmDelete(null);
                          onDelete(doc.name);
                        }}
                        className="rounded bg-[#B42318] px-2 py-0.5 text-[11px] font-medium text-white hover:bg-[#912018] disabled:opacity-50"
                      >
                        {isDeleting ? "Removing…" : "Delete"}
                      </button>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {/* Footer Local Status & Model Switcher */}
      <div className="border-t border-[#E4DFD5] px-4 py-2.5 text-[11px] text-[#57534E]">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5">
            <span
              className={`inline-block h-2 w-2 rounded-full ${
                health.tone === "ok"
                  ? "bg-[#1F5E4B]"
                  : health.tone === "bad"
                  ? "bg-[#B42318]"
                  : "bg-[#A8A092]"
              }`}
            />
            <span className="font-medium text-[#1C1917]">{health.label}</span>
          </div>
          <span className="font-mono text-[#78716C] tabular-nums">
            {chunkCount} chunks
          </span>
        </div>

        {(chatModel || availableModels.length > 0) && (
          <div ref={modelMenuRef} className="relative mt-2">
            {modelMenuOpen && (
              <div
                role="listbox"
                aria-label="Select Ollama chat model"
                className="absolute bottom-full left-0 right-0 z-50 mb-1.5 max-h-56 overflow-y-auto rounded-lg border border-[#DDD7CB] bg-white p-1 shadow-[0_6px_18px_rgba(28,25,23,0.10)]"
              >
                <p className="px-2 py-1 text-[10.5px] font-medium text-[#78716C]">
                  Switch chat model
                </p>
                {(availableModels.length > 0
                  ? availableModels
                  : [{ name: chatModel, size_bytes: 0 }]
                ).map((m) => {
                  const isActive = m.name === chatModel;
                  return (
                    <button
                      key={m.name}
                      type="button"
                      role="option"
                      aria-selected={isActive}
                      onClick={() => {
                        onSelectModel?.(m.name);
                        setModelMenuOpen(false);
                      }}
                      className={`flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left transition-colors ${
                        isActive
                          ? "bg-[#EAF3EF] text-[#174A3B]"
                          : "text-[#1C1917] hover:bg-[#F2EFE9]"
                      }`}
                    >
                      <span className="truncate font-mono text-[11.5px] font-medium">
                        {m.name}
                      </span>
                      <span className="flex shrink-0 items-center gap-1.5">
                        {m.size_bytes > 0 && (
                          <span className="font-mono text-[10.5px] text-[#78716C] tabular-nums">
                            {formatBytes(m.size_bytes)}
                          </span>
                        )}
                        {isActive && (
                          <Check className="h-3.5 w-3.5 text-[#1F5E4B]" />
                        )}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}

            <button
              type="button"
              onClick={() => setModelMenuOpen((v) => !v)}
              aria-haspopup="listbox"
              aria-expanded={modelMenuOpen}
              title="Switch Ollama chat model"
              className="flex w-full items-center justify-between gap-2 rounded-md border border-[#DDD7CB] bg-[#FAF9F6] px-2.5 py-1.5 text-left transition-colors hover:border-[#1F5E4B]/50 hover:bg-white"
            >
              <span className="truncate font-mono text-[11.5px] font-medium text-[#1C1917]">
                {chatModel || "Select model"}
              </span>
              <ChevronsUpDown className="h-3.5 w-3.5 shrink-0 text-[#78716C]" />
            </button>
          </div>
        )}

        {embedModel && (
          <p className="mt-1.5 truncate font-mono text-[10px] text-[#78716C]">
            Embed: {embedModel}
          </p>
        )}
      </div>
    </aside>
  );

  if (!isOpen) return null;

  return (
    <>
      {/* Mobile / narrow backdrop */}
      <div
        onClick={onClose}
        className="fixed inset-0 z-30 bg-[#1C1917]/25 md:hidden"
        aria-hidden="true"
      />
      <div className="fixed inset-y-0 left-0 z-40 md:static md:z-auto">
        {content}
      </div>
    </>
  );
}
