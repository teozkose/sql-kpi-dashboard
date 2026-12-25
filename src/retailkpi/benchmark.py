"""Time the same queries in DuckDB and SQLite, with and without an index.

The point is to show where each choice pays off: a column store for totals over a million rows, an index
(or a sorted table) for fetching a handful of them.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import duckdb
import numpy as np

from retailkpi.evaluate import median_ms

SCANS = {
    "Monthly revenue from order lines": (
        "SELECT o.order_month, SUM(l.quantity * l.unit_price) FROM lines l JOIN orders o ON o.invoice = l.invoice "
        "GROUP BY o.order_month"
    ),
    "Top 15 products": (
        "SELECT stock_code, SUM(quantity * unit_price) AS revenue FROM lines GROUP BY stock_code "
        "ORDER BY revenue DESC LIMIT 15"
    ),
}
LOOKUP = "SELECT stock_code, quantity FROM lines WHERE invoice = ?"


def run(database: Path, repeats: int, lookups: int, seed: int) -> dict[str, Any]:
    """Copy the order tables into in-memory databases and time each query. Milliseconds, median."""
    duck = duckdb.connect()
    duck.execute(f"ATTACH '{database.as_posix()}' AS wh (READ_ONLY)")
    duck.execute("CREATE TABLE orders AS SELECT invoice, order_month, customer_id FROM wh.fct_orders")
    cols = "invoice, stock_code, quantity, CAST(unit_price AS DOUBLE) AS unit_price"
    duck.execute(f"CREATE TABLE lines AS SELECT {cols} FROM wh.fct_order_lines ORDER BY invoice")
    duck.execute(f"CREATE TABLE shuffled AS SELECT {cols} FROM wh.fct_order_lines ORDER BY hash(rowid)")
    invoices = duck.execute("SELECT invoice FROM orders ORDER BY invoice").fetchall()
    rng = np.random.default_rng(seed)
    keys = [int(invoices[i][0]) for i in rng.choice(len(invoices), min(lookups, len(invoices)), replace=False)]

    lite = sqlite3.connect(":memory:")
    lite.execute("CREATE TABLE orders (invoice INTEGER PRIMARY KEY, order_month TEXT, customer_id INTEGER)")
    lite.execute("CREATE TABLE lines (invoice INTEGER, stock_code TEXT, quantity INTEGER, unit_price REAL)")
    lite.executemany("INSERT INTO orders VALUES (?, ?, ?)", duck.execute("SELECT * FROM orders").fetchall())
    lite.executemany("INSERT INTO lines VALUES (?, ?, ?, ?)", duck.execute("SELECT * FROM shuffled").fetchall())

    def each(con: Any, sql: str, n: int) -> float:
        """Milliseconds for one lookup, averaged over n keys."""
        return median_ms(lambda: [con.execute(sql, [k]).fetchall() for k in keys[:n]], repeats) / n

    scans = [
        {
            "query": name,
            "duckdb_ms": median_ms(lambda q=sql: duck.execute(q).fetchall(), repeats),
            "sqlite_ms": median_ms(lambda q=sql: lite.execute(q).fetchall(), 3),
        }
        for name, sql in SCANS.items()
    ]
    shuffled = LOOKUP.replace("lines", "shuffled")
    few = min(5, len(keys))  # SQLite reads the whole table each time, so time fewer keys
    lookup = {
        "duckdb_sorted": each(duck, LOOKUP, len(keys)),
        "duckdb_shuffled": each(duck, shuffled, len(keys)),
        "sqlite_no_index": each(lite, LOOKUP, few),
    }
    duck.execute("CREATE INDEX ix_shuffled ON shuffled (invoice)")
    lite.execute("CREATE INDEX ix_lines ON lines (invoice)")
    lookup["duckdb_index"] = each(duck, shuffled, len(keys))
    lookup["sqlite_index"] = each(lite, LOOKUP, len(keys))
    rows = len(duck.execute("SELECT invoice FROM lines").fetchall())
    duck.close()
    lite.close()
    return {"scans": scans, "lookup": lookup, "rows": rows}
