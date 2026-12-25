"""Everything the report needs, computed from the finished warehouse and collected in one dict."""

from __future__ import annotations

from typing import Any

import duckdb
import numpy as np
import pandas as pd

from retailkpi import evaluate, value
from retailkpi.warehouse import Warehouse

SEGMENTS = ["Champions", "Loyal", "New or promising", "Needs attention", "At risk", "Lapsed"]
MODELS = list(value.LABELS)
MARTS = [
    "mart_kpi_summary",
    "mart_monthly_revenue",
    "mart_weekly_revenue",
    "mart_cohort_retention",
    "mart_cohort_ltv",
    "mart_top_products",
    "mart_country_revenue",
    "mart_rfm_segments",
    "mart_customer_concentration",
]


def load_marts(con: duckdb.DuckDBPyConnection) -> dict[str, pd.DataFrame]:
    """Read the reporting marts; decimals become floats."""
    out = {}
    for name in MARTS:
        df = con.execute(f"SELECT * FROM {name}").df()
        out[name.removeprefix("mart_")] = df
    return out


def cleaning(con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    """Rows and value per cleaning status, and what two cleaning choices do to the headline growth."""
    df = con.execute("""
        SELECT status, COUNT(*) AS n, SUM(line_value) AS value,
               COALESCE(SUM(line_value) FILTER (WHERE valid AND year = 'FY2010'), 0) AS fy2010,
               COALESCE(SUM(line_value) FILTER (WHERE valid AND year = 'FY2011'), 0) AS fy2011
        FROM (SELECT status, line_value,
                     quantity > 0 AND unit_price > 0 AND regexp_matches(stock_code, '^\\d{5}') AS valid,
                     CASE WHEN order_month BETWEEN '2009-12' AND '2010-11' THEN 'FY2010'
                          WHEN order_month BETWEEN '2010-12' AND '2011-11' THEN 'FY2011' END AS year
              FROM int_lines_classified)
        GROUP BY status ORDER BY n DESC""").df()
    df[["value", "fy2010", "fy2011"]] = df[["value", "fy2010", "fy2011"]].astype(float)
    by = df.set_index("status")

    def growth(extra: list[str]) -> float:
        rows = by.loc[["sale", *[e for e in extra if e in by.index]]]
        return float(rows["fy2011"].sum() / rows["fy2010"].sum() - 1)

    overlap, repeats = "duplicate: sheet overlap", "duplicate: repeated line"
    return {
        "statuses": df[["status", "n", "value"]].to_dict("records"),
        "growth_as_cleaned": growth([]),
        "growth_with_sheet_overlap": growth([overlap]),
        "growth_with_repeated_lines": growth([repeats]),
        "sheet_overlap_value": float(by["fy2011"].get(overlap, 0.0)),
    }


def kpis(marts: dict[str, pd.DataFrame], con: duckdb.DuckDBPyConnection, n_boot: int, seed: int) -> dict[str, Any]:
    """Yearly KPIs, their growth and an interval for revenue growth from matched weeks."""
    k = marts["kpi_summary"].set_index("fiscal_year").astype(float)
    prev, cur = k.loc["FY2010"], k.loc["FY2011"]
    w = marts["weekly_revenue"]
    revenue = w["revenue"].to_numpy(float)
    m = marts["monthly_revenue"]
    fy = m[m["order_month"] >= "2010-12"]
    peak = m.loc[m["revenue"].idxmax()]
    aov = {
        y: con.execute(f"SELECT order_value FROM fct_orders WHERE fiscal_year = '{y}'")
        .df()["order_value"]
        .to_numpy(float)
        for y in ("FY2010", "FY2011")
    }
    rng = np.random.default_rng(seed)
    aov_boot = [
        rng.choice(aov["FY2011"], len(aov["FY2011"])).mean() / rng.choice(aov["FY2010"], len(aov["FY2010"])).mean() - 1
        for _ in range(n_boot)
    ]
    cohorts = marts["cohort_retention"].drop_duplicates("cohort_month").set_index("cohort_month")["cohort_size"]
    autumn = ["09", "10", "11"]
    return {
        "fy2010": prev.to_dict(),
        "fy2011": cur.to_dict(),
        "growth": (cur / prev - 1).to_dict(),
        "revenue_growth_ci": evaluate.growth_ci(revenue[:-52], revenue[52:], n_boot, seed),
        "matched_weeks": len(revenue) - 52,
        "aov_growth_ci": evaluate.ci(np.array(aov_boot)),
        "peak_month": {"month": peak["order_month"], "revenue": float(peak["revenue"])},
        "autumn_share": float(fy[fy["order_month"].str[5:].isin(autumn)]["revenue"].sum() / fy["revenue"].sum()),
        "returning_share": float(fy["returning_revenue"].sum() / (fy["returning_revenue"] + fy["new_revenue"]).sum()),
        "new_customers_autumn": {y: int(cohorts.reindex([f"{y}-{a}" for a in autumn]).sum()) for y in ("2010", "2011")},
    }


def anomalies(weekly: pd.DataFrame, cfg: dict[str, Any]) -> dict[str, Any]:
    """Flagged weeks, the week with the most dominant single order, and how the flags move with the settings."""
    cols = ["week_start", "revenue", "prior_mean", "z_score", "trading_days", "largest_order", "largest_order_share"]

    def record(row: pd.Series) -> dict[str, Any]:
        return {
            c: (str(row[c])[:10] if c == "week_start" else None if pd.isna(row[c]) else float(row[c])) for c in cols
        }

    grid = []
    rev = weekly["revenue"].astype(float)
    for window in (6, 8, 12):
        prior = rev.shift(1).rolling(window)
        z = (rev - prior.mean()) / prior.std()
        grid += [{"window": window, "threshold": t, "flags": int((z.abs() >= t).sum())} for t in (2.0, 2.5, 3.0)]
    dominant = weekly.loc[weekly["largest_order_share"].astype(float).idxmax()]
    return {
        "weeks": len(weekly),
        "flagged": [record(r) for _, r in weekly[weekly["is_anomaly"]].iterrows()],
        "most_dominated_week": record(dominant),
        "sensitivity": grid,
        "window": cfg["sql_params"]["anomaly_window"],
        "threshold": cfg["sql_params"]["anomaly_z"],
    }


def cohorts(marts: dict[str, pd.DataFrame], con: duckdb.DuckDBPyConnection, n_boot: int, seed: int) -> dict[str, Any]:
    """Pooled retention and lifetime value of the customers who first ordered in January to November 2010."""
    pooled = "cohort_month BETWEEN '2010-01' AND '2010-11'"
    ret = marts["cohort_retention"]
    first = ret[ret["cohort_month"].between("2010-01", "2010-11")]
    size = first.drop_duplicates("cohort_month")["cohort_size"].sum()
    active = first[first["months_since"] <= 12].groupby("months_since")["active_customers"].sum() / size
    curve = (
        con.execute(f"""SELECT months_since, SUM(cumulative_net_revenue) / SUM(cohort_size) AS ltv FROM mart_cohort_ltv
        WHERE {pooled} AND months_since <= 12 GROUP BY 1 ORDER BY 1""")
        .df()["ltv"]
        .astype(float)
        .tolist()
    )
    per_customer = con.execute(f"""
        WITH flows AS (SELECT customer_id, order_at AS at, order_value AS amount FROM fct_orders
                       UNION ALL SELECT customer_id, return_date, -returned_value FROM fct_returns)
        SELECT c.customer_id, SUM(f.amount) AS value FROM dim_customer c JOIN flows f USING (customer_id)
        WHERE {pooled} AND date_diff('month', c.first_order_at, f.at) <= 12 GROUP BY 1 ORDER BY 1""").df()["value"]
    spend = per_customer.to_numpy(float)
    existing = marts["cohort_ltv"].query("cohort_month == '2009-12' and months_since == 12")["cumulative_ltv"]
    return {
        "size": int(size),
        "retention": active.astype(float).tolist(),
        "ltv_curve": curve,
        "ltv_12m": curve[-1],
        "ltv_12m_ci": evaluate.bootstrap_mean(spend, n_boot, seed),
        "ltv_12m_median": float(np.median(spend)),
        "first_month_share": curve[0] / curve[-1],
        "existing_customers_ltv_12m": float(existing.iloc[0]),
    }


def segment_value(rfm: pd.DataFrame, cfg: dict[str, Any], n_boot: int, seed: int) -> list[dict[str, Any]]:
    """Simple CLV per segment: what each segment's members really spent over the following 12 months.

    The follow-up comes from the first snapshot, the only one with a full year after it; the sizes come
    from the latest one. `break_even_lift` is the rise in the 12-month return rate, in percentage points,
    that pays for contacting every member once.
    """
    first, last = rfm["snapshot_date"].min(), rfm["snapshot_date"].max()
    eco, rows = cfg["economics"], []
    for seg in SEGMENTS:
        then, now = (
            rfm[(rfm["snapshot_date"] == first) & (rfm["segment"] == seg)],
            rfm[(rfm["snapshot_date"] == last) & (rfm["segment"] == seg)],
        )
        spend = then["net_next_12m"].to_numpy(float)
        back = then["orders_next_12m"].to_numpy(float) > 0
        if_back = float(spend[back].mean())
        rows.append(
            {
                "segment": seg,
                "customers_then": len(then),
                "customers_now": len(now),
                "customer_share": len(now) / (rfm["snapshot_date"] == last).sum(),
                "net_revenue_12m": float(now["net_12m"].sum()),
                "net_revenue_share": float(
                    now["net_12m"].sum() / rfm.loc[rfm["snapshot_date"] == last, "net_12m"].sum()
                ),
                "recency_days": float(now["recency_days"].mean()),
                "orders": float(now["orders_12m"].mean()),
                "returned": float(back.mean()),
                "clv_revenue": float(spend.mean()),
                "clv_revenue_ci": evaluate.bootstrap_mean(spend, n_boot, seed),
                "clv_median": float(np.median(spend)),
                "clv_margin": float(spend.mean()) * eco["margin"],
                "clv_margin_range": [float(spend.mean()) * m for m in eco["margin_range"]],
                "value_if_back": if_back,
                "break_even_lift": eco["contact_cost"] / (eco["margin"] * if_back),
                "break_even_range": [eco["contact_cost"] / (m * if_back) for m in reversed(eco["margin_range"])],
            }
        )
    return rows


def tie_sensitivity(con: duckdb.DuckDBPyConnection, snapshot: str) -> dict[str, Any]:
    """How many customers change RFM segment when NTILE is used and ties are broken the other way round."""

    def segments(order: str) -> str:
        return f"""SELECT customer_id, 
                   CASE WHEN r >= 4 AND f >= 4 THEN 1 WHEN r >= 3 AND f >= 3 THEN 2 WHEN r >= 4 THEN 3
                   WHEN r <= 2 AND f >= 3 THEN 4 WHEN r = 3 THEN 5 ELSE 6 END AS s FROM (
                   SELECT customer_id, NTILE(5) OVER (ORDER BY recency_days DESC, customer_id {order}) AS r,
                          NTILE(5) OVER (ORDER BY orders_12m, customer_id {order}) AS f
                   FROM mart_rfm_customers WHERE snapshot_date = DATE '{snapshot}')"""

    row = con.execute(f"""SELECT COUNT(*), COUNT(*) FILTER (WHERE a.s <> b.s)
        FROM ({segments("ASC")}) a JOIN ({segments("DESC")}) b USING (customer_id)""").fetchall()[0]
    return {"customers": int(row[0]), "changed": int(row[1]), "share": row[1] / row[0]}


def load_snapshots(con: duckdb.DuckDBPyConnection) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Every known customer per snapshot, and the ones with an RFM segment. Amounts and counts as floats."""
    frames = []
    for name in ("int_customer_snapshots", "mart_rfm_customers"):
        df = con.execute(f"SELECT * FROM {name} ORDER BY snapshot_date, customer_id").df()
        df["snapshot_date"] = pd.to_datetime(df["snapshot_date"])
        keep = {"snapshot_date", "segment", "customer_id"}
        frames.append(df.astype({c: float for c in df.columns if c not in keep}))
    return frames[0], frames[1]


def value_models(
    con: duckdb.DuckDBPyConnection, cfg: dict[str, Any], n_boot: int, seed: int
) -> tuple[dict[str, Any], pd.DataFrame, pd.DataFrame]:
    """Rolling evaluation of the value models. Returns the scores, the predictions and the RFM table."""
    rows, rfm = load_snapshots(con)
    val, horizon = cfg["value"], cfg["sql_params"]["horizon_months"]
    first = rfm[rfm["snapshot_date"] == rfm["snapshot_date"].min()]
    params, grid = value.tune_gbm(value.add_features(first), val, seed)
    pred = pd.concat(
        [value.predict_snapshot(rows, rfm, s, params, horizon, seed) for s in val["test_snapshots"]], ignore_index=True
    )
    scores = evaluate.score_models(pred, MODELS, val["capture_share"], n_boot, seed)
    best = max(MODELS, key=lambda m: scores[m]["capture"])
    sensitivity = [
        {
            "share": s,
            **{
                m: float(
                    np.mean(
                        [
                            evaluate.capture(g["net_next"].to_numpy(float), g[m].to_numpy(float), s)
                            for _, g in pred.groupby("snapshot_date")
                        ]
                    )
                )
                for m in MODELS
            },
        }
        for s in (0.05, 0.10, 0.20)
    ]
    return (
        {
            "scores": scores,
            "best": best,
            "tuning": grid,
            "params": params,
            "sensitivity": sensitivity,
            "segments": evaluate.by_segment(pred, best),
            "rows": len(pred),
            "snapshots": val["test_snapshots"],
            "horizon_months": horizon,
            "zero_share": float((pred["net_next"] <= 0).mean()),
        },
        pred,
        rfm,
    )


def run(wh: Warehouse, con: duckdb.DuckDBPyConnection, cfg: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compute the metrics dict and the frames the figures need."""
    n_boot, seed = cfg["evaluation"]["n_boot"], cfg["evaluation"]["seed"]
    marts = load_marts(con)
    models, pred, rfm = value_models(con, cfg, n_boot, seed)
    products, countries, conc = marts["top_products"], marts["country_revenue"], marts["customer_concentration"]
    top = products.head(5)[["description", "revenue", "units", "share", "returned_value"]]
    uk = countries.set_index("country")["share"]
    metrics = {
        "cleaning": cleaning(con),
        "kpis": kpis(marts, con, n_boot, seed),
        "anomalies": anomalies(marts["weekly_revenue"], cfg),
        "cohorts": cohorts(marts, con, n_boot, seed),
        "segments": segment_value(rfm, cfg, n_boot, seed),
        "ties": tie_sensitivity(con, cfg["sql_params"]["data_end"]),
        "value": models,
        "concentration": {"top10": float(conc["share"].iloc[0]), "top20": float(conc["cumulative_share"].iloc[1])},
        "products": {
            "count": len(products),
            "top5": [
                {k: (v if isinstance(v, str) else float(v)) for k, v in r.items()} for r in top.to_dict("records")
            ],
            "top15_share": float(products["cumulative_share"].iloc[min(14, len(products) - 1)]),
        },
        "countries": {"count": len(countries), "uk_share": float(uk.get("United Kingdom", 0.0))},
        "economics": cfg["economics"],
        "definitions": {k: {f: v[f] for f in ("label", "definition", "sql")} for k, v in wh.metrics.items()},
    }
    return metrics, {"marts": marts, "pred": pred, "rfm": rfm}
