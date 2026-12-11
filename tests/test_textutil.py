import codecs

from textutil import CHUNK_CHARS, chunk, chunk_spans, decode_bytes, normalize


def test_decode_common_encodings():
    assert decode_bytes("café".encode("utf-8")) == "café"
    assert decode_bytes(codecs.BOM_UTF8 + "café".encode("utf-8")) == "café"
    assert decode_bytes("café".encode("utf-16")) == "café"
    # Excel / Notepad on Windows: curly quotes are invalid UTF-8
    assert decode_bytes("it’s “late”".encode("cp1252")) == "it’s “late”"
    # bytes undefined in cp1252 still decode (latin-1 fallback)
    assert decode_bytes(b"\x81abc") == "\x81abc"


def test_normalize_keeps_paragraphs():
    text = "Title\r\n\r\n\r\n\r\nFirst   line\t here  \nsecond line"
    assert normalize(text) == "Title\n\nFirst line here\nsecond line"


def test_no_tail_chunk_made_only_of_overlap():
    for n in (1, 500, 1000, 1100, 1849, 1851, 5000):
        text = ("word " * n)[:n]
        spans = chunk_spans(text)
        assert spans[-1][1] == len(text)
        for (s1, e1), (s2, e2) in zip(spans, spans[1:]):
            assert e2 > e1, f"span {s2}:{e2} adds nothing beyond {e1} (n={n})"
            assert s2 <= e1, "chunks must overlap or touch, never leave a gap"
    assert len(chunk("x" * 1000)) == 1


def test_chunks_break_on_word_boundaries():
    text = " ".join(f"token{i}" for i in range(1500))
    for start, end in chunk_spans(text):
        assert start == 0 or text[start - 1].isspace(), "chunk starts mid-word"
        assert end == len(text) or text[end - 1].isspace(), "chunk ends mid-word"
        assert end - start <= CHUNK_CHARS


def test_text_without_spaces_still_terminates():
    spans = chunk_spans("x" * 5000)
    assert spans[0] == (0, CHUNK_CHARS)
    assert spans[-1][1] == 5000


def test_empty_text():
    assert chunk("") == []
    assert chunk("   \n\n ") == []
