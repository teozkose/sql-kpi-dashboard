"""Retail KPI dashboard. Reads the marts built from sql/ and the KPI definitions in metrics.yaml.

make app
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from retailkpi.config import load_config, resolve  # noqa: E402
from retailkpi.warehouse import Warehouse  # noqa: E402

FORMATS = {"gbp": "£{:,.0f}", "gbp2": "£{:,.2f}", "count": "{:,.0f}", "ratio": "{:.2f}", "pct": "{:.1%}"}
TILES = ["revenue", "orders", "customers", "avg_order_value", "return_rate"]
BLUE, ORANGE = "#257de0", "#f47230"

st.set_page_config(page_title="Retail KPIs", layout="wide")
cfg = load_config()
wh = Warehouse(cfg)
METRICS = wh.metrics


@st.cache_data
def mart(name: str) -> pd.DataFrame:
    """One mart as a DataFrame."""
    con = wh.connect(read_only=True)
    try:
        return con.execute(f"SELECT * FROM mart_{name}").df()
    finally:
        con.close()


def show(name: str, value: float) -> str:
    """Format a KPI the way metrics.yaml says; revenue is shortened to millions."""
    if name == "revenue":
        return f"£{value / 1e6:.2f}M"
    return FORMATS[METRICS[name]["format"]].format(value)


st.title("Retail KPI dashboard")
st.caption(
    "UK online gift retailer, December 2009 to November 2011. Tiles compare FY2011 (December 2010 to November "
    "2011) with FY2010. Amounts in GBP."
)
metrics_file = resolve(cfg["paths"]["results"]) / "metrics.json"
if not wh.database.exists() or not metrics_file.exists():
    st.error("No warehouse found. Run `make all` first.")
    st.stop()
m = json.loads(metrics_file.read_text())

kpi = mart("kpi_summary").set_index("fiscal_year").astype(float)
for col, name in zip(st.columns(len(TILES)), TILES, strict=True):
    now, before = kpi.loc["FY2011", name], kpi.loc["FY2010", name]
    is_rate = METRICS[name]["format"] == "pct"
    delta = f"{100 * (now - before):+.1f} pts" if is_rate else f"{now / before - 1:+.1%}"
    col.metric(
        METRICS[name]["label"],
        show(name, now),
        delta,
        help=METRICS[name]["definition"],
        delta_color="inverse" if name == "return_rate" else "normal",
    )

revenue_tab, retention_tab, value_tab, product_tab, definition_tab = st.tabs(
    ["Revenue", "Retention", "Customer value", "Products and markets", "Definitions"]
)

with revenue_tab:
    weekly = mart("weekly_revenue")
    weekly["Weekly revenue"] = weekly["revenue"].astype(float)
    weekly["Flagged week"] = weekly["Weekly revenue"].where(weekly["is_anomaly"])
    st.subheader("Weekly revenue and unusual weeks")
    st.scatter_chart(
        weekly,
        x="week_start",
        y=["Weekly revenue", "Flagged week"],
        color=[BLUE, ORANGE],
        x_label="week starting",
        y_label="GBP",
    )
    st.caption(
        f"A week is flagged when it is at least {cfg['sql_params']['anomaly_z']} standard deviations away from "
        f"the mean of the {cfg['sql_params']['anomaly_window']} weeks before it."
    )
    flagged = weekly[weekly["is_anomaly"]]
    flagged = pd.DataFrame(
        {
            "Week starting": pd.to_datetime(flagged["week_start"]).dt.strftime("%Y-%m-%d"),
            "Revenue": flagged["revenue"].astype(float),
            "Mean of the weeks before": flagged["prior_mean"].astype(float),
            "z-score": flagged["z_score"].astype(float),
            "Trading days": flagged["trading_days"],
        }
    )
    pounds = "£{:,.0f}"
    st.dataframe(
        flagged.style.format({"Revenue": pounds, "Mean of the weeks before": pounds, "z-score": "{:+.1f}"}),
        width="stretch",
        hide_index=True,
    )
    monthly = mart("monthly_revenue").set_index("order_month")
    left, right = st.columns(2)
    left.subheader("Average order value by month")
    left.line_chart(monthly["avg_order_value"].astype(float), color=BLUE)
    right.subheader("Return rate by month")
    right.line_chart(monthly["return_rate"].astype(float), color=BLUE)

with retention_tab:
    months = st.slider("Months since first order", 3, 23, 12)
    ret = mart("cohort_retention")
    ret = ret[ret["months_since"].between(1, months)]
    grid = ret.pivot(index="cohort_month", columns="months_since", values="retention").astype(float)
    st.subheader("Share of each cohort that orders again")
    st.dataframe(
        grid.style.format("{:.0%}", na_rep="").background_gradient(cmap="Blues", axis=None, vmin=0, vmax=0.5),
        width="stretch",
    )
    st.subheader("Cumulative net revenue per customer")
    ltv = mart("cohort_ltv")
    ltv = ltv[ltv["cohort_month"].between("2010-01", "2010-11") & (ltv["months_since"] <= 12)]
    pooled = (
        ltv.astype({"cumulative_net_revenue": float})
        .groupby("months_since")[["cumulative_net_revenue", "cohort_size"]]
        .sum()
    )
    st.line_chart(
        pooled["cumulative_net_revenue"] / pooled["cohort_size"],
        color=BLUE,
        x_label="months since first order",
        y_label="GBP per customer",
    )
    st.caption("Customers who first ordered between January and November 2010.")

with value_tab:
    left, right = st.columns(2)
    margin = left.slider("Gross margin (assumption)", 0.10, 0.70, float(cfg["economics"]["margin"]), 0.05)
    cost = right.number_input(
        "Cost of contacting one customer, GBP", 0.5, 100.0, float(cfg["economics"]["contact_cost"])
    )
    seg = pd.DataFrame(m["segments"])
    table = pd.DataFrame(
        {
            "Segment": seg["segment"],
            "Customers": seg["customers_now"],
            "Net revenue, FY2011": seg["net_revenue_12m"],
            "Ordered again within 12 months": seg["returned"],
            "Next 12 months, net revenue": seg["clv_revenue"],
            "Next 12 months, margin": seg["clv_revenue"] * margin,
            "Extra return rate to break even": cost / (margin * seg["value_if_back"]),
        }
    )
    money, share = "£{:,.0f}", "{:.1%}"
    st.subheader("Value of each RFM segment")
    st.dataframe(
        table.style.format(
            {
                "Net revenue, FY2011": money,
                "Ordered again within 12 months": share,
                "Next 12 months, net revenue": money,
                "Next 12 months, margin": money,
                "Extra return rate to break even": "{:.2%}",
            }
        ),
        width="stretch",
        hide_index=True,
    )
    st.caption(
        "Per customer. The 12-month values are what customers in the same segment really spent in the year "
        "after December 1, 2010."
    )
    st.subheader("Share of net revenue by customer decile")
    st.bar_chart(mart("customer_concentration").set_index("decile")["share"].astype(float), color=BLUE)

with product_tab:
    st.subheader("Top 15 products, FY2011")
    st.dataframe(mart("top_products").head(15), width="stretch", hide_index=True)
    countries = mart("country_revenue")
    n = st.slider("Countries to show", 5, len(countries), 10)
    st.subheader("Revenue by customer country, FY2011")
    st.bar_chart(countries.head(n).set_index("country")["revenue"].astype(float), color=BLUE)

with definition_tab:
    st.dataframe(
        pd.DataFrame(
            [{"KPI": v["label"], "Definition": v["definition"], "Formula": v["sql"]} for v in METRICS.values()]
        ),
        width="stretch",
        hide_index=True,
    )
