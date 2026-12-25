"""Command line entry point: python -m retailkpi.pipeline build | run | report | app-check."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd

from retailkpi import analysis, benchmark, figures, report
from retailkpi.config import ROOT, load_config, resolve
from retailkpi.validate import validate_raw
from retailkpi.warehouse import Warehouse


def build(cfg: dict[str, Any], root: Path = ROOT, min_rows: int = 1_000_000) -> dict[str, Any]:
    """Validate the raw file, build the warehouse and run the data tests."""
    raw = validate_raw(pd.read_parquet(resolve(cfg["data"]["raw"], root)), min_rows=min_rows)
    wh = Warehouse(cfg, root)
    con = wh.connect()
    try:
        start = time.perf_counter()
        log = wh.build(con)
        seconds = time.perf_counter() - start
        tests = wh.run_tests(con)
    finally:
        con.close()
    print(f"built {len(log)} models in {seconds:.1f}s; {len(tests)} data tests passed")
    info = {"raw": raw, "models": log, "seconds": seconds, "tests": tests}
    results = resolve(cfg["paths"]["results"], root)
    results.mkdir(parents=True, exist_ok=True)
    (results / "build.json").write_text(json.dumps(info, indent=1))
    return info


def run(cfg: dict[str, Any], root: Path = ROOT) -> dict[str, Any]:
    """Analyse the warehouse and write metrics.json, the tables and the figures."""
    results = resolve(cfg["paths"]["results"], root)
    wh = Warehouse(cfg, root)
    con = wh.connect(read_only=True)
    try:
        metrics, frames = analysis.run(wh, con, cfg)
    finally:
        con.close()
    metrics["build"] = json.loads((results / "build.json").read_text())
    b = cfg["benchmark"]
    metrics["benchmark"] = benchmark.run(wh.database, b["repeats"], b["lookups"], cfg["evaluation"]["seed"])
    (results / "metrics.json").write_text(json.dumps(metrics, indent=1))
    tables = results / "tables"
    tables.mkdir(exist_ok=True)
    for name, df in frames["marts"].items():
        rows = df.head(50) if name == "top_products" else df
        rows.to_csv(tables / f"{name}.csv", index=False, float_format="%.4f")
    pd.DataFrame(metrics["segments"]).to_csv(tables / "segment_value.csv", index=False, float_format="%.4f")
    figures.draw_all(metrics, frames["marts"], results)
    print(f"wrote metrics.json, {len(frames['marts']) + 1} tables and the figures")
    return metrics


def app_check(root: Path = ROOT) -> None:
    """Run the dashboard without a browser and fail if any panel raises."""
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(root / "app" / "streamlit_app.py"), default_timeout=120).run()
    if app.exception:
        raise RuntimeError("; ".join(e.message for e in app.exception))
    if len(app.metric) < 5:
        raise RuntimeError(f"expected at least 5 KPI tiles, found {len(app.metric)}")
    print(f"dashboard OK: {len(app.metric)} KPI tiles, {len(app.tabs)} tabs")


def main(argv: list[str]) -> None:
    stage = argv[0] if argv else ""
    cfg = load_config()
    if stage == "build":
        build(cfg)
    elif stage == "run":
        run(cfg)
    elif stage == "report":
        for path in report.render(cfg):
            print(f"wrote {path.relative_to(ROOT)}")
    elif stage == "app-check":
        app_check()
    else:
        raise SystemExit("usage: python -m retailkpi.pipeline build | run | report | app-check")


if __name__ == "__main__":
    main(sys.argv[1:])
