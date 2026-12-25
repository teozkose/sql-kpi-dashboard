"""Download the UCI Online Retail II dataset (CC BY 4.0) and cache it as parquet.

The source is a 45 MB Excel workbook with two yearly sheets (December 2009 to December 2011, about 1.07
million invoice lines from a UK online gift retailer). Reading it takes about a minute, so the parquet
copy is kept in the folder set by `data.dir` in config.yaml, outside the repo. Nothing is committed.

    python data/download.py
"""

from __future__ import annotations

import io
import sys
import time
import zipfile
from pathlib import Path

import pandas as pd
import requests
import yaml

URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
CONFIG = Path(__file__).resolve().parents[1] / "config.yaml"
TEXT_COLUMNS = ["Invoice", "StockCode", "Description", "Country"]


def fetch(url: str, retries: int = 3) -> bytes:
    """Download `url` into memory, retrying on network errors."""
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, timeout=180, headers={"User-Agent": "retail-kpi/1.0"})
            resp.raise_for_status()
            return resp.content
        except requests.RequestException as exc:
            if attempt == retries:
                raise
            print(f"retry {attempt}: {exc}", file=sys.stderr)
            time.sleep(3 * attempt)
    raise RuntimeError("unreachable")


def read_workbook(blob: bytes) -> pd.DataFrame:
    """Unzip the workbook and stack its sheets, keeping the sheet number (the two sheets overlap)."""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        name = next(n for n in z.namelist() if n.endswith(".xlsx"))
        book = pd.ExcelFile(io.BytesIO(z.read(name)))
    parts = [pd.read_excel(book, sheet).assign(sheet=i) for i, sheet in enumerate(book.sheet_names, start=1)]
    df = pd.concat(parts, ignore_index=True)
    for col in TEXT_COLUMNS:
        df[col] = df[col].astype("string")
    return df


def main() -> None:
    with open(CONFIG, encoding="utf-8") as fh:
        dest = Path(yaml.safe_load(fh)["data"]["raw"]).expanduser()
    if dest.exists() and dest.stat().st_size > 1_000_000:
        print(f"already cached: {dest.name}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"downloading {URL}")
    blob = fetch(URL)
    print("reading the workbook (about a minute)")
    df = read_workbook(blob)
    df.to_parquet(dest, index=False)
    print(f"saved {dest.name}: {len(df):,} rows")


if __name__ == "__main__":
    main()
