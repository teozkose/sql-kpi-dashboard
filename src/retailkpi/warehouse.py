"""Build the DuckDB warehouse from the SQL files in sql/ and run the data tests.

Each model is one SELECT in one file. Three kinds of placeholder are filled in before it runs:

    {{ref.fct_orders}}     another model; these references also decide the build order
    {{metric.revenue}}     a KPI formula from metrics.yaml
    {{data_end}}           a parameter from `sql_params` in config.yaml
"""

from __future__ import annotations

import re
import time
from graphlib import TopologicalSorter
from pathlib import Path
from typing import Any

import duckdb
import yaml

from retailkpi.config import ROOT, resolve

LAYERS = ["staging", "intermediate", "marts"]
_PLACEHOLDER = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")


class DataTestError(RuntimeError):
    """Raised when a SQL data test returns rows."""


def load_metrics(path: Path) -> dict[str, dict[str, str]]:
    """Read metrics.yaml and check that every metric is fully described."""
    metrics = yaml.safe_load(path.read_text(encoding="utf-8"))
    for name, spec in metrics.items():
        missing = {"label", "sql", "source", "format", "definition"} - set(spec)
        if missing:
            raise ValueError(f"metric {name} is missing {sorted(missing)}")
    return metrics


def references(sql: str) -> set[str]:
    """Names of the models a SQL text reads through {{ref.name}}."""
    return {key.split(".", 1)[1] for key in _PLACEHOLDER.findall(sql) if key.startswith("ref.")}


def render(sql: str, params: dict[str, Any], metrics: dict[str, dict[str, str]], models: set[str]) -> str:
    """Fill every placeholder; an unknown model, metric or parameter is an error."""

    def fill(match: re.Match[str]) -> str:
        kind, _, name = match.group(1).rpartition(".")
        if kind == "ref" and name in models:
            return name
        if kind == "metric" and name in metrics:
            return f"({metrics[name]['sql']})"
        if not kind and name in params:
            return str(params[name])
        raise KeyError(f"unknown placeholder {match.group(0)}")

    return _PLACEHOLDER.sub(fill, sql)


def read_models(sql_dir: Path) -> dict[str, tuple[str, str]]:
    """{model name: (layer, SQL text)} for every file in the three layers."""
    return {
        f.stem: (layer, f.read_text(encoding="utf-8"))
        for layer in LAYERS
        for f in sorted((sql_dir / layer).glob("*.sql"))
    }


def build_order(models: dict[str, tuple[str, str]]) -> list[str]:
    """Models sorted so each one runs after everything it references."""
    graph = {name: references(sql) for name, (_, sql) in models.items()}
    unknown = set().union(*graph.values()) - set(models) if graph else set()
    if unknown:
        raise KeyError(f"references to models that do not exist: {sorted(unknown)}")
    return list(TopologicalSorter({k: sorted(v) for k, v in sorted(graph.items())}).static_order())


def column_tests(spec: dict[str, Any]) -> dict[str, str]:
    """Turn sql/tests/schema.yaml into {test name: query that must return no rows}."""
    out: dict[str, str] = {}
    for table, rules in spec.items():
        for cols in rules.get("unique", []):
            out[f"{table}: {cols} is unique"] = f"SELECT {cols} FROM {table} GROUP BY {cols} HAVING COUNT(*) > 1"
        for col in rules.get("not_null", []):
            out[f"{table}: {col} is never null"] = f"SELECT * FROM {table} WHERE {col} IS NULL"
        for col in rules.get("positive", []):
            out[f"{table}: {col} is positive"] = f"SELECT * FROM {table} WHERE {col} <= 0"
        for col, allowed in rules.get("accepted_values", {}).items():
            values = ", ".join(f"'{v}'" if isinstance(v, str) else str(v) for v in allowed)
            out[f"{table}: {col} has only known values"] = f"SELECT * FROM {table} WHERE {col} NOT IN ({values})"
        for col, target in rules.get("relationships", {}).items():
            parent, key = target.split(".")
            out[f"{table}: {col} exists in {parent}"] = (
                f"SELECT t.{col} FROM {table} t ANTI JOIN {parent} p ON t.{col} = p.{key} WHERE t.{col} IS NOT NULL"
            )
    return out


def scalar(con: duckdb.DuckDBPyConnection, sql: str) -> Any:
    """First column of the first row, with the result fully read so the connection is free again."""
    return con.execute(sql).fetchall()[0][0]


class Warehouse:
    """Owns the database file, the rendered SQL and the build log."""

    def __init__(self, cfg: dict[str, Any], root: Path = ROOT) -> None:
        self.sql_dir = resolve(cfg["paths"]["sql"], root)
        self.metrics = load_metrics(resolve(cfg["paths"]["metrics"], root))
        self.database = resolve(cfg["data"]["database"], root)
        raw = resolve(cfg["data"]["raw"], root)
        params = dict(cfg["sql_params"])
        dates = ", ".join(f"TIMESTAMP '{d}'" for d in params.pop("snapshots"))
        self.params = {**params, "raw": raw.as_posix(), "snapshot_dates": dates}
        self.models = read_models(self.sql_dir)

    def render(self, sql: str) -> str:
        """Fill the placeholders of any SQL text with this warehouse's models, metrics and parameters."""
        return render(sql, self.params, self.metrics, set(self.models))

    def connect(self, read_only: bool = False) -> duckdb.DuckDBPyConnection:
        """Open the database file."""
        self.database.parent.mkdir(parents=True, exist_ok=True)
        return duckdb.connect(str(self.database), read_only=read_only)

    def build(self, con: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
        """Create every model as a table, in dependency order. Returns rows and seconds per model."""
        log = []
        for name in build_order(self.models):
            layer, sql = self.models[name]
            start = time.perf_counter()
            con.execute(f"CREATE OR REPLACE TABLE {name} AS\n{self.render(sql)}")
            seconds = time.perf_counter() - start
            rows = scalar(con, f"SELECT COUNT(*) FROM {name}")
            log.append({"model": name, "layer": layer, "rows": rows, "seconds": seconds})
        return log

    def tests(self) -> dict[str, str]:
        """All data tests: the column tests in schema.yaml plus one query per file in sql/tests/."""
        spec = yaml.safe_load((self.sql_dir / "tests" / "schema.yaml").read_text(encoding="utf-8"))
        queries = column_tests(spec)
        for f in sorted((self.sql_dir / "tests").glob("*.sql")):
            queries[f.stem.replace("_", " ")] = self.render(f.read_text(encoding="utf-8"))
        return queries

    def run_tests(self, con: duckdb.DuckDBPyConnection) -> list[str]:
        """Run every data test; raise with all failures if any query returns rows."""
        queries, failures = self.tests(), []
        for name, sql in queries.items():
            bad = scalar(con, f"SELECT COUNT(*) FROM ({sql.rstrip().rstrip(';')})")
            if bad:
                failures.append(f"{name} ({bad} rows)")
        if failures:
            raise DataTestError("data tests failed: " + "; ".join(failures))
        return list(queries)
