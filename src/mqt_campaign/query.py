"""DuckDB query helpers."""

from __future__ import annotations

from pathlib import Path


def query_campaign(output_dir: str | Path, sql: str):
    try:
        import duckdb
    except Exception as exc:  # pragma: no cover
        raise RuntimeError("duckdb is required for querying") from exc

    output_dir = Path(output_dir)
    con = duckdb.connect()
    con.execute("CREATE OR REPLACE VIEW runs AS SELECT * FROM read_parquet(?);", [str(output_dir / "tables" / "runs" / "*.parquet")])
    con.execute("CREATE OR REPLACE VIEW counts_long AS SELECT * FROM read_parquet(?);", [str(output_dir / "tables" / "counts_long" / "*.parquet")])
    return con.execute(sql).fetchdf()
