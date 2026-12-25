"""The SQL runner, the models and the data tests, checked against pandas on the synthetic shop."""

from __future__ import annotations

import duckdb
import pandas as pd
import pytest

from retailkpi.warehouse import DataTestError, build_order, column_tests, references, render, scalar


def sale_lines(raw: pd.DataFrame) -> pd.DataFrame:
    """The cleaning rules again, in pandas."""
    d = raw.drop(columns="sheet").drop_duplicates()
    return d[d["StockCode"].str.match(r"^\d{5}") & (d["Quantity"] > 0) & (d["Price"] > 0)]


def test_render_fills_all_three_placeholder_kinds():
    sql = render(
        "SELECT {{metric.revenue}} FROM {{ref.t}} WHERE d < '{{ end }}'",
        {"end": "2011"},
        {"revenue": {"sql": "SUM(x)"}},
        {"t"},
    )
    assert sql == "SELECT (SUM(x)) FROM t WHERE d < '2011'"


@pytest.mark.parametrize("text", ["{{ref.nope}}", "{{metric.nope}}", "{{nope}}"])
def test_render_rejects_unknown_names(text):
    with pytest.raises(KeyError):
        render(text, {}, {}, set())


def test_build_order_follows_references_not_file_names():
    models = {"a": ("marts", "SELECT * FROM {{ref.z}}"), "z": ("staging", "SELECT 1")}
    assert build_order(models) == ["z", "a"]
    assert references(models["a"][1]) == {"z"}
    with pytest.raises(KeyError, match="missing"):
        build_order({"a": ("marts", "SELECT * FROM {{ref.missing}}")})


def test_every_row_gets_one_status(con, raw):
    counts = dict(con.execute("SELECT status, COUNT(*) FROM int_lines_classified GROUP BY 1").fetchall())
    assert sum(counts.values()) == len(raw)
    assert counts["duplicate: repeated line"] == counts["duplicate: sheet overlap"] == 1
    assert counts["not a product"] == counts["bad quantity or price"] == 1


def test_revenue_matches_pandas(con, raw):
    d = sale_lines(raw)
    expected = (d["Quantity"] * d["Price"]).sum()
    assert float(scalar(con, "SELECT SUM(order_value) FROM fct_orders")) == pytest.approx(expected, abs=0.01)
    assert scalar(con, "SELECT COUNT(*) FROM fct_orders WHERE customer_id IS NULL") == 1


def test_tied_customers_share_an_rfm_score(con):
    split = """SELECT COUNT(*) FROM (SELECT snapshot_date, orders_12m FROM mart_rfm_customers
               GROUP BY ALL HAVING COUNT(DISTINCT f_score) > 1)"""
    assert scalar(con, split) == 0


def test_snapshot_features_ignore_the_future(con, raw):
    """Recompute a feature from rows before the snapshot only; it must match the model."""
    d = sale_lines(raw).dropna(subset=["Customer ID"])
    past = d[d["InvoiceDate"] < "2011-03-01"]
    expected = past.groupby("Customer ID")["InvoiceDate"].agg(lambda s: s.dt.normalize().nunique())
    got = con.execute(
        "SELECT customer_id, order_days FROM int_customer_snapshots WHERE snapshot_date = DATE '2011-03-01'"
    ).fetchall()
    assert dict(got) == {int(k): v for k, v in expected.items()}


def test_outcomes_are_null_when_the_window_is_not_finished(con):
    known = dict(
        con.execute(
            "SELECT CAST(snapshot_date AS VARCHAR), COUNT(net_next_12m) FROM int_customer_snapshots GROUP BY 1"
        ).fetchall()
    )
    assert known["2010-12-01"] > 0
    assert known["2011-03-01"] == known["2011-12-01"] == 0


def test_z_score_uses_only_earlier_weeks(con):
    w = con.execute("SELECT * FROM mart_weekly_revenue ORDER BY week_start").df()
    rev = w["revenue"].astype(float)
    prior = rev.shift(1).rolling(8)
    expected = (rev - prior.mean()) / prior.std()
    pd.testing.assert_series_equal(w["z_score"].astype(float), expected, check_names=False)


def test_column_tests_catch_a_broken_table():
    db = duckdb.connect()
    db.execute("CREATE TABLE t AS SELECT * FROM (VALUES (1, 'a'), (1, NULL), (2, 'x')) v(id, kind)")
    db.execute("CREATE TABLE p AS SELECT 1 AS id")
    spec = {
        "t": {
            "unique": ["id"],
            "not_null": ["kind"],
            "positive": ["id"],
            "accepted_values": {"kind": ["a"]},
            "relationships": {"id": "p.id"},
        }
    }
    failing = {name for name, sql in column_tests(spec).items() if db.execute(sql).fetchall()}
    assert failing == {"t: id is unique", "t: kind is never null", "t: kind has only known values", "t: id exists in p"}


def test_failing_data_test_stops_the_build(built, con, monkeypatch):
    monkeypatch.setattr(built, "tests", lambda: {"always fails": "SELECT 1"})
    with pytest.raises(DataTestError, match="always fails"):
        built.run_tests(con)
