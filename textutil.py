# textutil.py
"""Text decoding, normalisation, and chunking helpers (no model or DB dependencies)."""
import codecs
import re

CHUNK_CHARS = 1000
OVERLAP = 150


def decode_bytes(data: bytes) -> str:
    """Decode text files the way Windows and macOS tools actually save them.

    UTF-8 (with or without BOM) and UTF-16 with BOM are handled first, then
    Windows-1252 (what Excel and Notepad often write), then Latin-1, which
    never fails.
    """
    if data.startswith(codecs.BOM_UTF8):
        return data[len(codecs.BOM_UTF8):].decode("utf-8", errors="replace")
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", errors="replace")
    for encoding in ("utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    return data.decode("latin-1")


_SPACES = re.compile(r"[ \t\f\v ]+")
_TRAILING = re.compile(r" +\n")
_BLANK_LINES = re.compile(r"\n{3,}")


def normalize(text: str) -> str:
    """Collapse runs of spaces and blank lines but keep line and paragraph breaks."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _SPACES.sub(" ", text)
    text = _TRAILING.sub("\n", text)
    text = _BLANK_LINES.sub("\n\n", text)
    return text.strip()


def _break_before(text: str, lo: int, hi: int) -> int | None:
    """Best place to end a chunk inside text[lo:hi]: paragraph, line, sentence, then word."""
    window = text[lo:hi]
    for sep in ("\n\n", "\n", ". ", " "):
        idx = window.rfind(sep)
        if idx != -1:
            return lo + idx + len(sep)
    return None


def _break_after(text: str, lo: int, hi: int) -> int | None:
    """First word boundary at or after lo (and before hi)."""
    match = re.compile(r"\s").search(text, lo, hi)
    return match.end() if match else None


def chunk_spans(text: str, size: int = CHUNK_CHARS, overlap: int = OVERLAP) -> list[tuple[int, int]]:
    """Split text into overlapping (start, end) spans that end on natural boundaries.

    The last span always reaches the end of the text, and no span is made up only
    of overlap from the previous one.
    """
    n = len(text)
    spans: list[tuple[int, int]] = []
    start = 0
    while start < n:
        end = min(start + size, n)
        if end < n:
            cut = _break_before(text, start + size // 2, end)
            if cut:
                end = cut
        if text[start:end].strip():
            spans.append((start, end))
        if end >= n:
            break
        nxt = end - overlap
        if nxt > start:
            snapped = _break_after(text, nxt, end)
            nxt = snapped if snapped and snapped < end else nxt
        start = max(nxt, start + 1)
    return spans


def chunk(text: str) -> list[str]:
    text = normalize(text)
    return [text[s:e].strip() for s, e in chunk_spans(text)]
