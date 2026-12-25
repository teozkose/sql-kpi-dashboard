"""Checks on the raw file before anything is built. The SQL data tests take over from there."""

from __future__ import annotations

import pandas as pd
import pandas.api.types as pt

NUMERIC = ["Quantity", "Price", "Customer ID"]
TEXT = ["Invoice", "StockCode", "Description", "Country"]
REQUIRED = TEXT + NUMERIC + ["InvoiceDate", "sheet"]
NEVER_NULL = ["Invoice", "StockCode", "Quantity", "Price", "InvoiceDate", "Country", "sheet"]


class DataValidationError(ValueError):
    """Raised when the raw data does not look like the dataset this project was written for."""


def validate_raw(
    df: pd.DataFrame, min_rows: int = 1_000_000, start: str = "2009-12-01", end: str = "2011-12-10"
) -> dict[str, float | int | str]:
    """Check schema, types, nulls, ranges and duplicates; raise with every problem found.

    Returns a short profile of the file for the report.
    """
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise DataValidationError(f"missing columns: {missing}")
    problems = []
    if len(df) < min_rows:
        problems.append(f"only {len(df):,} rows, expected at least {min_rows:,}")
    problems += [f"{c} is not numeric" for c in NUMERIC if not pt.is_numeric_dtype(df[c])]
    if not pt.is_datetime64_any_dtype(df["InvoiceDate"]):
        raise DataValidationError("; ".join([*problems, "InvoiceDate is not a datetime"]))
    problems += [f"{c} has {n:,} nulls" for c, n in df[NEVER_NULL].isna().sum().items() if n]
    if df["InvoiceDate"].min() < pd.Timestamp(start) or df["InvoiceDate"].max() >= pd.Timestamp(end):
        problems.append(f"dates run {df['InvoiceDate'].min()} to {df['InvoiceDate'].max()}, expected {start} to {end}")
    bad_invoice = ~df["Invoice"].astype(str).str.match(r"^[A-Z]?\d{6}$")
    if bad_invoice.any():
        problems.append(f"{int(bad_invoice.sum()):,} invoice numbers in an unknown format")
    no_customer = float(df["Customer ID"].isna().mean())
    if no_customer > 0.35:
        problems.append(f"{no_customer:.0%} of rows have no customer id")
    duplicates = float(df.drop(columns="sheet").duplicated().mean())
    if duplicates > 0.10:
        problems.append(f"{duplicates:.0%} of rows are duplicates")
    if problems:
        raise DataValidationError("; ".join(problems))
    return {
        "rows": len(df),
        "first": str(df["InvoiceDate"].min().date()),
        "last": str(df["InvoiceDate"].max().date()),
        "no_customer_share": no_customer,
        "duplicate_share": duplicates,
    }
