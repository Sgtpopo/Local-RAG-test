# tabular.py
"""CSV / Excel loading shared by indexing and the table_query tool."""
import io
from pathlib import Path

import pandas as pd

from textutil import decode_bytes

# Table chunks are sized by characters, not rows, so wide sheets stay inside the
# embedding model's context instead of being silently truncated.
TABLE_CHUNK_CHARS = 1500


def load_tables(path: Path, ext: str | None = None) -> list[tuple[str | None, pd.DataFrame]]:
    """Return [(sheet name or None, DataFrame)] with every cell as a string."""
    ext = (ext or path.suffix).lower()
    if ext == ".csv":
        text = decode_bytes(path.read_bytes())
        df = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)
        return [(None, df)]
    engine = "xlrd" if ext == ".xls" else None
    sheets = pd.read_excel(path, sheet_name=None, dtype=str, engine=engine)
    return [(str(name), df) for name, df in sheets.items()]


def row_lines(df: pd.DataFrame) -> list[str]:
    df = df.fillna("")
    lines = []
    for n, (_, row) in enumerate(df.iterrows(), start=1):
        cells = " | ".join(f"{col}: {val}" for col, val in row.items() if str(val).strip())
        if cells:
            lines.append(f"row {n} | {cells}")
    return lines


def df_to_chunks(df: pd.DataFrame, label: str, max_chars: int = TABLE_CHUNK_CHARS) -> list[str]:
    header = f"[{label}]\n"
    budget = max(200, max_chars - len(header))
    chunks: list[str] = []
    current: list[str] = []
    size = 0

    def flush():
        nonlocal current, size
        if current:
            chunks.append(header + "\n".join(current))
        current, size = [], 0

    for line in row_lines(df):
        if len(line) > budget:
            # One very wide row: give it its own chunks.
            flush()
            for i in range(0, len(line), budget):
                chunks.append(header + line[i : i + budget])
            continue
        if size + len(line) + 1 > budget:
            flush()
        current.append(line)
        size += len(line) + 1
    flush()
    return chunks


def read_tabular(path: Path, ext: str | None = None, name: str | None = None) -> list[tuple[str | None, str, list[str]]]:
    """Return [(sheet or None, source label, chunks)] for a CSV file or each Excel sheet."""
    name = name or path.name
    out = []
    for sheet, df in load_tables(path, ext):
        label = name if sheet is None else f"{name}#{sheet}"
        out.append((sheet, label, df_to_chunks(df, label)))
    return out


# ---------------------------------------------------------------- table_query tool

TABLE_OPERATIONS = ("columns", "count", "sum", "mean", "min", "max", "unique")
MAX_UNIQUE = 50
_cache: dict[tuple[str, float], list[tuple[str | None, pd.DataFrame]]] = {}


def _load_cached(path: Path) -> list[tuple[str | None, pd.DataFrame]]:
    key = (str(path), path.stat().st_mtime)
    if key not in _cache:
        if len(_cache) > 16:
            _cache.clear()
        _cache[key] = load_tables(path)
    return _cache[key]


def _find_column(df: pd.DataFrame, name: str) -> str | None:
    wanted = name.strip().lower()
    for col in df.columns:
        if str(col).strip().lower() == wanted:
            return col
    return None


def _fmt(value: float) -> str:
    return f"{value:,.4f}".rstrip("0").rstrip(".")


def table_query(
    docs_dir: Path,
    table: str,
    operation: str,
    column: str = "",
    where_column: str = "",
    where_value: str = "",
    allowed_files: set[str] | None = None,
    available: list[str] | None = None,
) -> str:
    """Exact aggregate over one CSV/Excel table. Returns plain text for the model."""
    operation = (operation or "").strip().lower()
    if operation not in TABLE_OPERATIONS:
        return f"Error: operation must be one of {', '.join(TABLE_OPERATIONS)}."

    hint = f" Available tables: {', '.join(available)}." if available else ""
    table = (table or "").strip()
    docs_dir = docs_dir.resolve()
    candidates = [(table, None)]
    if "#" in table:
        file_part, sheet_part = table.rsplit("#", 1)
        candidates.append((file_part, sheet_part))
    path = rel = sheet = None
    for file_part, sheet_part in candidates:
        p = (docs_dir / file_part).resolve()
        if p.is_file() and p.is_relative_to(docs_dir) and p.suffix.lower() in {".csv", ".xlsx", ".xls"}:
            path, rel, sheet = p, p.relative_to(docs_dir).as_posix(), sheet_part
            break
    if path is None:
        return f"Error: no table named '{table}'.{hint}"
    if allowed_files is not None and rel not in allowed_files:
        return f"Error: '{rel}' is outside the documents selected for this search.{hint}"

    tables = _load_cached(path)
    if sheet is None:
        if len(tables) > 1:
            names = ", ".join(f"{rel}#{name}" for name, _ in tables)
            return f"Error: '{rel}' has several sheets; pick one of: {names}."
        name, df = tables[0]
    else:
        match = [(n, d) for n, d in tables if (n or "").lower() == sheet.lower()]
        if not match:
            return f"Error: '{rel}' has no sheet '{sheet}'. Sheets: {', '.join(str(n) for n, _ in tables)}."
        name, df = match[0]
    label = rel if name is None else f"{rel}#{name}"
    columns = [str(c) for c in df.columns]

    if operation == "columns":
        return f"{label}: {len(df)} rows. Columns: {', '.join(columns)}."

    scope = ""
    if where_column:
        wcol = _find_column(df, where_column)
        if wcol is None:
            return f"Error: '{label}' has no column '{where_column}'. Columns: {', '.join(columns)}."
        df = df[df[wcol].astype(str).str.strip().str.lower() == str(where_value).strip().lower()]
        scope = f" where {wcol} = {where_value!r}"

    if operation == "count":
        if column:
            col = _find_column(df, column)
            if col is None:
                return f"Error: '{label}' has no column '{column}'. Columns: {', '.join(columns)}."
            n = int((df[col].astype(str).str.strip() != "").sum())
            return f"{label}: {n} rows with a value in '{col}'{scope} (of {len(df)} rows)."
        return f"{label}: {len(df)} rows{scope}."

    col = _find_column(df, column) if column else None
    if col is None:
        return f"Error: '{label}' needs a valid column for '{operation}'. Columns: {', '.join(columns)}."
    values = df[col].astype(str).str.strip()
    values = values[values != ""]

    if operation == "unique":
        counts = values.value_counts()
        shown = ", ".join(f"{v} ({c})" for v, c in counts.head(MAX_UNIQUE).items())
        more = f" and {len(counts) - MAX_UNIQUE} more" if len(counts) > MAX_UNIQUE else ""
        return f"{label}: {len(counts)} distinct values in '{col}'{scope}: {shown}{more}."

    cleaned = values.str.replace(r"[,\s]", "", regex=True).str.replace(r"^[$€£₱¥]", "", regex=True)
    numbers = pd.to_numeric(cleaned, errors="coerce")
    numeric = numbers.dropna()
    skipped = len(values) - len(numeric)
    note = f" ({skipped} non-numeric values ignored)" if skipped else ""

    if operation in ("min", "max") and numeric.empty and len(values):
        result = values.min() if operation == "min" else values.max()
        return f"{label}: {operation} of '{col}'{scope} = {result} (compared as text)."
    if numeric.empty:
        return f"{label}: no numeric values in '{col}'{scope}."
    result = {"sum": numeric.sum(), "mean": numeric.mean(), "min": numeric.min(), "max": numeric.max()}[operation]
    return f"{label}: {operation} of '{col}'{scope} = {_fmt(float(result))} over {len(numeric)} rows{note}."
