import pandas as pd

from tabular import TABLE_CHUNK_CHARS, df_to_chunks, read_tabular, table_query


def test_wide_sheet_chunks_stay_small():
    df = pd.DataFrame({f"column_{i}": [f"value text {i} row {r}" for r in range(30)] for i in range(40)})
    chunks = df_to_chunks(df.astype(str), "wide.xlsx#S")
    assert len(chunks) > 1
    assert all(len(c) <= TABLE_CHUNK_CHARS for c in chunks)
    assert all(c.startswith("[wide.xlsx#S]\n") for c in chunks)
    joined = "\n".join(chunks)
    assert "row 30 |" in joined  # no rows lost


def test_cp1252_csv(docs):
    (docs / "win.csv").write_bytes("name,note\nAna,café ’late’\n".encode("cp1252"))
    [(sheet, label, chunks)] = read_tabular(docs / "win.csv")
    assert sheet is None and label == "win.csv"
    assert "café ’late’" in chunks[0]


def _loans(docs):
    (docs / "loans.csv").write_text(
        "name,amount,status\nAna,\"5,000\",late\nBen,3200,paid\nCara,₱1200,Late\nDan,n/a,late\n"
    )


def test_table_query_aggregates(docs):
    _loans(docs)
    q = lambda **kw: table_query(docs, "loans.csv", **kw)  # noqa: E731
    assert "4 rows" in q(operation="count")
    assert "3 rows where status = 'LATE'" in q(operation="count", where_column="Status", where_value="LATE")
    assert "= 9,400 over 3 rows (1 non-numeric values ignored)" in q(operation="sum", column="amount")
    assert "= 6,200 over 2 rows" in q(operation="sum", column="amount", where_column="status", where_value="late")
    unique = q(operation="unique", column="status")
    assert "3 distinct values in 'status'" in unique and "late (2)" in unique
    assert "Columns: name, amount, status" in q(operation="columns")


def test_table_query_errors_and_scope(docs):
    _loans(docs)
    assert "no table named" in table_query(docs, "nope.csv", "count", available=["loans.csv"])
    assert "Available tables: loans.csv" in table_query(docs, "nope.csv", "count", available=["loans.csv"])
    assert "no table named" in table_query(docs, "../../etc/passwd", "count")
    assert "outside the documents selected" in table_query(docs, "loans.csv", "count", allowed_files={"x.csv"})
    assert "operation must be one of" in table_query(docs, "loans.csv", "drop")
    assert "no column 'zzz'" in table_query(docs, "loans.csv", "count", column="zzz")


def test_table_query_excel_sheets(docs):
    with pd.ExcelWriter(docs / "book.xlsx") as xl:
        pd.DataFrame({"a": [1, 2]}).to_excel(xl, sheet_name="One", index=False)
        pd.DataFrame({"a": [5, 6, 7]}).to_excel(xl, sheet_name="Two", index=False)
    assert "pick one of: book.xlsx#One, book.xlsx#Two" in table_query(docs, "book.xlsx", "count")
    assert "= 18 over 3 rows" in table_query(docs, "book.xlsx#Two", "sum", column="a")
