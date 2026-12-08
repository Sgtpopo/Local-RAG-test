import { FileText, X } from "lucide-react";

function findMatchingPassage(activeCitation, sources) {
  if (!activeCitation || !sources?.length) return null;
  const exact = sources.find(
    (s) =>
      s.source === activeCitation.source &&
      Number(s.chunk) === Number(activeCitation.chunk)
  );
  if (exact) return exact;

  // Fallback if model omitted sheet suffix or chunk offset slightly
  return (
    sources.find(
      (s) =>
        s.source.split("#")[0] === activeCitation.source.split("#")[0] &&
        Number(s.chunk) === Number(activeCitation.chunk)
    ) ||
    sources.find(
      (s) => s.source.split("#")[0] === activeCitation.source.split("#")[0]
    ) ||
    sources[0]
  );
}

function similarityPercent(distance) {
  if (typeof distance !== "number" || Number.isNaN(distance)) return null;
  return Math.max(0, Math.min(100, Math.round((1 - distance) * 100)));
}

export default function CitationInspector({
  isOpen,
  onClose,
  activeCitation,
  sources,
  onSelectPassage,
}) {
  if (!isOpen) return null;

  const activePassage = findMatchingPassage(activeCitation, sources);
  const matchPct = activePassage ? similarityPercent(activePassage.distance) : null;

  const content = (
    <aside className="flex h-full w-80 shrink-0 flex-col border-l border-[#E4DFD5] bg-[#F2EFE9] text-[#1C1917] lg:w-96">
      <div className="flex h-12 items-center justify-between border-b border-[#E4DFD5] px-4">
        <div className="flex items-baseline gap-2">
          <h2 className="text-[14px] font-semibold tracking-tight">Evidence</h2>
          {sources?.length > 0 && (
            <span className="font-mono text-[11px] text-[#78716C] tabular-nums">
              {sources.length}
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close evidence panel"
          className="inline-flex h-7 w-7 items-center justify-center rounded-md text-[#57534E] transition-colors hover:bg-[#E7E2D8] hover:text-[#1C1917]"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-4">
        {!activePassage ? (
          <div className="py-10 text-center">
            <div className="mx-auto mb-3 flex h-9 w-9 items-center justify-center rounded-lg border border-[#E4DFD5] bg-[#FAF9F6] text-[#57534E]">
              <FileText className="h-4 w-4" />
            </div>
            <p className="text-[13px] font-medium text-[#1C1917]">
              No passage selected
            </p>
            <p className="mt-1 text-xs leading-relaxed text-[#78716C]">
              Click any citation tag such as{" "}
              <span className="font-mono text-[#174A3B]">[file:0]</span> in an
              answer to inspect the exact chunk sent to the model.
            </p>
          </div>
        ) : (
          <div className="space-y-5">
            {/* Active Passage Box */}
            <div>
              <div className="mb-2 flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p
                    title={activePassage.source}
                    className="truncate text-[13px] font-semibold text-[#1C1917]"
                  >
                    {activePassage.source}
                  </p>
                  <p className="mt-0.5 font-mono text-[11px] text-[#57534E] tabular-nums">
                    Chunk #{activePassage.chunk}
                  </p>
                </div>
                {matchPct !== null && (
                  <span className="shrink-0 rounded border border-[#C5DDD4] bg-[#EAF3EF] px-2 py-0.5 font-mono text-[11px] font-medium text-[#174A3B] tabular-nums">
                    {matchPct}% match
                  </span>
                )}
              </div>

              <div className="rounded-lg border border-[#EADBA8] bg-[#FEF3C7]/60 p-3.5 text-[13.5px] leading-[1.65] whitespace-pre-wrap text-[#1C1917]">
                {activePassage.text}
              </div>
            </div>

            {/* Other Retrieved Passages in This Turn */}
            {sources.length > 1 && (
              <div>
                <h3 className="mb-2 text-xs font-semibold text-[#57534E]">
                  Retrieved in this answer
                </h3>
                <ul className="space-y-1.5">
                  {sources.map((item) => {
                    const isCurrent =
                      item.source === activePassage.source &&
                      Number(item.chunk) === Number(activePassage.chunk);
                    const pct = similarityPercent(item.distance);

                    return (
                      <li key={`${item.source}:${item.chunk}`}>
                        <button
                          type="button"
                          onClick={() =>
                            onSelectPassage({
                              source: item.source,
                              chunk: item.chunk,
                            })
                          }
                          className={`w-full rounded-lg border px-3 py-2 text-left transition-colors ${
                            isCurrent
                              ? "border-[#1F5E4B] bg-[#FAF9F6]"
                              : "border-[#E4DFD5] bg-[#FAF9F6]/70 hover:border-[#CFC8BA] hover:bg-[#FAF9F6]"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="truncate font-mono text-[11.5px] font-medium text-[#1C1917]">
                              {item.source}:{item.chunk}
                            </span>
                            {pct !== null && (
                              <span className="shrink-0 font-mono text-[11px] text-[#78716C] tabular-nums">
                                {pct}%
                              </span>
                            )}
                          </div>
                          <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-[#57534E]">
                            {item.text}
                          </p>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>
    </aside>
  );

  return (
    <>
      <div
        onClick={onClose}
        className="fixed inset-0 z-30 bg-[#1C1917]/25 lg:hidden"
        aria-hidden="true"
      />
      <div className="fixed inset-y-0 right-0 z-40 lg:static lg:z-auto">
        {content}
      </div>
    </>
  );
}
