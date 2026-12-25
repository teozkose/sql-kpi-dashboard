"""A small made-up shop, written as the raw workbook would be, so the whole pipeline runs without a download."""

from __future__ import annotations

import copy

import numpy as np
import pandas as pd
import pytest

from retailkpi import pipeline
from retailkpi.config import ROOT, load_config
from retailkpi.warehouse import Warehouse

COLUMNS = ["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price", "Customer ID", "Country"]


def make_raw(n_customers: int = 260, seed: int = 7) -> pd.DataFrame:
    """Two years of orders from customers who buy at different rates and drop out at different times."""
    rng = np.random.default_rng(seed)
    start, days = pd.Timestamp("2009-12-01"), 729
    codes = [f"{10000 + i}{'A' if i % 5 == 0 else ''}" for i in range(40)]
    prices = np.round(rng.uniform(0.5, 9, len(codes)), 2)
    rows, invoice = [], 100000
    for cid in range(12000, 12000 + n_customers):
        gap, day, size = rng.uniform(15, 120), int(rng.integers(0, 700)), int(rng.integers(2, 30))
        country = "France" if cid % 9 == 0 else "United Kingdom"
        while day < days:
            invoice += 1
            at = start + pd.Timedelta(days=day, hours=int(rng.integers(8, 18)))
            for k in rng.choice(len(codes), int(rng.integers(1, 5)), replace=False):
                rows.append(
                    (
                        str(invoice),
                        codes[k],
                        f"ITEM {k}",
                        int(rng.integers(1, size + 1)),
                        at,
                        prices[k],
                        float(cid),
                        country,
                    )
                )
            if rng.random() < 0.08:  # the last line of the order is cancelled
                _, code, name, qty, _, price, _, _ = rows[-1]
                rows.append(
                    (f"C{invoice + 400000}", code, name, -qty, at + pd.Timedelta(hours=2), price, float(cid), country)
                )
            if rng.random() < 0.06:  # the customer never comes back
                break
            day += 1 + int(rng.exponential(gap))
    df = pd.DataFrame(rows, columns=COLUMNS)
    df["sheet"] = np.where(df["InvoiceDate"] < "2010-12-10", 1, 2)
    first = df.iloc[0].to_dict()
    overlap = df[df["InvoiceDate"].between("2010-12-01", "2010-12-09")].iloc[0].to_dict()
    extra = [
        first,  # a repeated line
        {**overlap, "sheet": 2},  # the same line in both sheets
        {**first, "Invoice": "900001", "StockCode": "POST"},
        {**first, "Invoice": "900002", "Price": 0.0},
        {**first, "Invoice": "900003", "Customer ID": np.nan, "Quantity": 10, "Price": 5.0},
    ]
    out = pd.concat([df, pd.DataFrame(extra)], ignore_index=True)
    return out.sort_values("InvoiceDate", kind="stable", ignore_index=True)


@pytest.fixture(scope="session")
def raw() -> pd.DataFrame:
    return make_raw()


@pytest.fixture(scope="session")
def cfg(tmp_path_factory: pytest.TempPathFactory, raw: pd.DataFrame) -> dict:
    """The real config, pointed at the synthetic file and a temporary folder, with fewer resamples."""
    tmp = tmp_path_factory.mktemp("shop")
    raw.to_parquet(tmp / "raw.parquet", index=False)
    c = copy.deepcopy(load_config())
    c["data"] = {"raw": str(tmp / "raw.parquet"), "database": str(tmp / "shop.duckdb")}
    c["paths"] = {
        "sql": str(ROOT / "sql"),
        "metrics": str(ROOT / "metrics.yaml"),
        "results": str(tmp / "results"),
        "docs": str(tmp / "docs"),
    }
    c["evaluation"]["n_boot"] = 30
    c["value"]["gbm"].update(n_estimators=20, n_jobs=1, min_child_weight=1)
    c["benchmark"] = {"repeats": 1, "lookups": 3}
    return c


@pytest.fixture(scope="session")
def built(cfg: dict) -> Warehouse:
    """The warehouse after a full build (raw checks, models, data tests) on the synthetic shop."""
    pipeline.build(cfg, min_rows=100)
    return Warehouse(cfg)


@pytest.fixture
def con(built: Warehouse):
    connection = built.connect(read_only=True)
    yield connection
    connection.close()
