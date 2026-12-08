import { useEffect, useRef } from "react";
import { ArrowUp } from "lucide-react";

export default function Composer({
  input,
  onChange,
  onSend,
  loading,
  scopeLabel,
  disabled,
}) {
  const textareaRef = useRef(null);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [input]);

  function handleKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (!loading && !disabled && input.trim()) {
        onSend();
      }
    }
  }

  return (
    <div className="border-t border-[#EAE5DC] bg-[#FAF9F6] px-4 py-3 sm:px-8">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!loading && !disabled && input.trim()) {
            onSend();
          }
        }}
        className="mx-auto w-full max-w-[68ch] rounded-xl border border-[#DDD7CB] bg-white px-3.5 py-2.5 shadow-[0_1px_3px_rgba(28,25,23,0.04)] transition-colors focus-within:border-[#1F5E4B]"
      >
        <textarea
          ref={textareaRef}
          rows={1}
          value={input}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={disabled}
          placeholder="Ask a question about your documents…"
          className="w-full resize-none bg-transparent text-[15px] leading-relaxed text-[#1C1917] placeholder:text-[#78716C] focus:outline-none disabled:opacity-60"
        />
        <div className="mt-2 flex items-center justify-between gap-2 pt-1">
          <div className="flex items-center gap-2 text-[11.5px] text-[#78716C]">
            <span className="rounded bg-[#F2EFE9] px-2 py-0.5 font-medium text-[#57534E] tabular-nums">
              {scopeLabel}
            </span>
            <span className="hidden sm:inline">
              Enter to send · Shift+Enter for new line
            </span>
          </div>

          <button
            type="submit"
            disabled={loading || disabled || !input.trim()}
            aria-label="Send question"
            className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[#1F5E4B] px-3 text-xs font-medium text-white transition-colors hover:bg-[#184B3C] disabled:cursor-not-allowed disabled:opacity-45"
          >
            <span>{loading ? "Thinking" : "Send"}</span>
            <ArrowUp className="h-3.5 w-3.5" />
          </button>
        </div>
      </form>
    </div>
  );
}
