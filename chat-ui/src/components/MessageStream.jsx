import { useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  AlertCircle,
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  FileSearch,
  ImageOff,
  Table2,
} from "lucide-react";
import {
  knownLabelsFor,
  linkifyCitations,
  parseCitationHref,
  resolveCitation,
} from "../citations";

function CopyAnswerButton({ text }) {
  const [copied, setCopied] = useState(false);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // Ignore clipboard failures
    }
  }

  return (
    <button
      type="button"
      onClick={handleCopy}
      className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs text-[#78716C] transition-colors hover:bg-[#F2EFE9] hover:text-[#1C1917]"
    >
      {copied ? (
        <>
          <Check className="h-3.5 w-3.5 text-[#1F5E4B]" />
          <span className="text-[#1F5E4B]">Copied</span>
        </>
      ) : (
        <>
          <Copy className="h-3.5 w-3.5" />
          <span>Copy</span>
        </>
      )}
    </button>
  );
}

function SearchTrace({ searches, tableQueries, passageCount }) {
  const [expanded, setExpanded] = useState(false);
  const total = (searches?.length || 0) + (tableQueries?.length || 0);
  if (total === 0) return null;

  const parts = [];
  if (searches?.length) {
    parts.push(`Searched ${searches.length} ${searches.length === 1 ? "query" : "queries"}`);
  }
  if (tableQueries?.length) {
    parts.push(`${tableQueries.length} table ${tableQueries.length === 1 ? "lookup" : "lookups"}`);
  }
  parts.push(`${passageCount} ${passageCount === 1 ? "passage" : "passages"}`);

  return (
    <div className="mb-2.5">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        aria-expanded={expanded}
        className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs text-[#57534E] transition-colors hover:bg-[#F2EFE9] hover:text-[#1C1917]"
      >
        {expanded ? (
          <ChevronDown className="h-3.5 w-3.5" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5" />
        )}
        <FileSearch className="h-3.5 w-3.5 text-[#1F5E4B]" />
        <span className="tabular-nums">{parts.join(" · ")}</span>
      </button>

      {expanded && (
        <div className="mt-1.5 rounded-lg border border-[#E4DFD5] bg-[#F2EFE9]/70 px-3 py-2">
          <ul className="space-y-1 font-mono text-[11.5px] text-[#57534E]">
            {(searches || []).map((q, idx) => (
              <li key={`s${idx}`} className="truncate">
                search_docs(&quot;{q}&quot;)
              </li>
            ))}
            {(tableQueries || []).map((q, idx) => (
              <li key={`t${idx}`} className="flex items-center gap-1.5 truncate">
                <Table2 className="h-3 w-3 shrink-0" />
                table_query({q})
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function AssistantEntry({
  message,
  activeCitation,
  onSelectCitation,
}) {
  const processed = useMemo(
    () => linkifyCitations(message.content, knownLabelsFor(message.sources)),
    [message.content, message.sources]
  );

  if (message.error) {
    return (
      <div className="flex items-start gap-2.5 rounded-lg border border-[#FECDCA] bg-[#FEF3F2] px-4 py-3 text-sm text-[#B42318]">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
        <div>
          <p className="font-medium">Request failed</p>
          <p className="mt-0.5 text-[13px] opacity-90">{message.content}</p>
        </div>
      </div>
    );
  }

  return (
    <article className="group">
      <SearchTrace
        searches={message.searches}
        tableQueries={message.tableQueries}
        passageCount={message.sources?.length || 0}
      />

      <div className="prose-rag">
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{
            a({ href, children, ...props }) {
              const cited = parseCitationHref(href);
              if (cited) {
                const { source, chunk } = cited;
                const verified = Boolean(resolveCitation(cited, message.sources || []));
                const isSelected =
                  activeCitation &&
                  activeCitation.source === source &&
                  Number(activeCitation.chunk) === chunk;

                let tone = "border-[#C5DDD4] bg-[#EAF3EF] text-[#174A3B] hover:bg-[#DCECE5]";
                if (isSelected) tone = "border-[#1F5E4B] bg-[#1F5E4B] text-white";
                else if (!verified) tone = "border-[#EADBA8] bg-[#FEF7E0] text-[#854D0E] hover:bg-[#FDF0C4]";

                return (
                  <button
                    type="button"
                    title={
                      verified
                        ? "Show the cited passage"
                        : "Not one of the passages retrieved for this answer"
                    }
                    onClick={() =>
                      onSelectCitation({ source, chunk }, message.sources || [])
                    }
                    className={`mx-0.5 inline-flex items-center rounded border px-1.5 py-0.5 font-mono text-[11.5px] font-medium leading-none transition-colors ${tone}`}
                  >
                    [{children}]
                    {!verified && <span className="ml-1">?</span>}
                  </button>
                );
              }
              return (
                <a href={href} target="_blank" rel="noreferrer noopener" {...props}>
                  {children}
                </a>
              );
            },
            // Never load images from answers: a planted document could ask the model
            // to put private text into an image URL, which the browser would fetch.
            img({ alt }) {
              return (
                <span className="inline-flex items-center gap-1 rounded border border-[#E4DFD5] bg-[#F2EFE9] px-1.5 py-0.5 text-xs text-[#78716C]">
                  <ImageOff className="h-3 w-3" />
                  {alt ? `Image not loaded: ${alt}` : "Image not loaded"}
                </span>
              );
            },
          }}
        >
          {processed}
        </ReactMarkdown>
      </div>

      {/* Provenance & Copy Footer */}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[#EAE5DC] pt-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          {message.sources && message.sources.length > 0 ? (
            message.sources.map((src) => {
              const isSelected =
                activeCitation &&
                activeCitation.source === src.source &&
                Number(activeCitation.chunk) === Number(src.chunk);
              return (
                <button
                  key={`${src.source}:${src.chunk}`}
                  type="button"
                  onClick={() =>
                    onSelectCitation(
                      { source: src.source, chunk: src.chunk },
                      message.sources
                    )
                  }
                  className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-[11px] transition-colors ${
                    isSelected
                      ? "border-[#1F5E4B] bg-[#1F5E4B] text-white"
                      : "border-[#E4DFD5] bg-[#F2EFE9] text-[#57534E] hover:border-[#CFC8BA] hover:text-[#1C1917]"
                  }`}
                >
                  <span>
                    {src.source}:{src.chunk}
                  </span>
                </button>
              );
            })
          ) : (
            <span className="text-[11.5px] text-[#78716C]">Direct reply</span>
          )}
        </div>

        <CopyAnswerButton text={message.content} />
      </div>
    </article>
  );
}

export default function MessageStream({
  messages,
  loading,
  documents,
  selectedSources,
  onPromptClick,
  onSelectCitation,
  activeCitation,
  bottomRef,
}) {
  const scopedCount =
    selectedSources === null ? documents.length : selectedSources.length;

  const starterPrompts = useMemo(() => {
    if (documents.length === 0) {
      return [
        "What file formats can I add to this desk?",
        "How does local retrieval work?",
      ];
    }
    const first = documents[0]?.name;
    return [
      `Summarize the key facts in ${first}`,
      "What numbers, dates, or policies are in these documents?",
      "Compare the main points across all indexed files",
    ];
  }, [documents]);

  return (
    <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-8">
      <div className="mx-auto flex w-full max-w-[68ch] flex-col">
        {messages.length === 0 ? (
          <div className="py-12 sm:py-20">
            <div className="mb-6 flex h-10 w-10 items-center justify-center rounded-lg border border-[#E4DFD5] bg-[#F2EFE9] text-[#1F5E4B]">
              <BookOpen className="h-5 w-5" />
            </div>
            <h1 className="text-2xl font-semibold tracking-tight text-[#1C1917]">
              Ask your local documents
            </h1>
            <p className="mt-2 max-w-[54ch] text-[15px] leading-relaxed text-[#57534E]">
              {documents.length > 0 ? (
                <>
                  Searching across{" "}
                  <span className="font-medium text-[#1C1917] tabular-nums">
                    {scopedCount} of {documents.length}
                  </span>{" "}
                  indexed {documents.length === 1 ? "file" : "files"} on this machine.
                  Click any citation tag in an answer to inspect the exact source passage.
                </>
              ) : (
                <>
                  Drop PDF, Word, CSV, Excel, or text files into the left panel to
                  build your local index. Everything stays on your computer.
                </>
              )}
            </p>

            <div className="mt-7 flex flex-col gap-2">
              {starterPrompts.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => onPromptClick(prompt)}
                  className="flex items-center justify-between rounded-lg border border-[#E4DFD5] bg-white px-4 py-2.5 text-left text-[13.5px] font-medium text-[#1C1917] shadow-[0_1px_2px_rgba(28,25,23,0.03)] transition-colors hover:border-[#1F5E4B]/50 hover:bg-[#FAF9F6]"
                >
                  <span>{prompt}</span>
                  <ChevronRight className="h-4 w-4 shrink-0 text-[#78716C]" />
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="space-y-8 pb-4">
            {messages.map((msg, idx) =>
              msg.role === "user" ? (
                <div key={idx} className="flex justify-end">
                  <div className="max-w-[85%] rounded-xl border border-[#E4DFD5] bg-[#F2EFE9] px-4 py-2.5 text-[15px] font-medium leading-relaxed text-[#1C1917]">
                    {msg.content}
                  </div>
                </div>
              ) : (
                <AssistantEntry
                  key={idx}
                  message={msg}
                  activeCitation={activeCitation}
                  onSelectCitation={onSelectCitation}
                />
              )
            )}

            {loading && (
              <div className="space-y-2.5 py-2" aria-live="polite">
                <p className="text-xs font-medium text-[#57534E]">
                  Searching local index and drafting answer…
                </p>
                <div className="h-3.5 w-4/5 animate-pulse rounded bg-[#EAE5DC]" />
                <div className="h-3.5 w-full animate-pulse rounded bg-[#EAE5DC]" />
                <div className="h-3.5 w-2/3 animate-pulse rounded bg-[#EAE5DC]" />
              </div>
            )}
          </div>
        )}
        <div ref={bottomRef} />
      </div>
    </div>
  );
}
