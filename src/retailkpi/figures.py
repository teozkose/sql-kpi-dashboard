"""The report figures. Each function takes finished numbers and writes one PNG."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.ticker import PercentFormatter  # noqa: E402

from retailkpi.value import LABELS  # noqa: E402

BLUE, ORANGE, LIGHT, GREY = "#257de0", "#f47230", "#9dc8f7", "#9c9c9c"
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
RAMP = LinearSegmentedColormap.from_list("blues", ["#f4f9ff", "#b6d5f8", "#6aabf1", "#257de0", "#0e3d7e"])

plt.rcParams.update(
    {
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.edgecolor": GRID,
        "text.color": INK,
        "axes.labelcolor": MUTED,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.titlelocation": "left",
        "axes.titlesize": 12,
        "axes.axisbelow": True,
        "grid.color": GRID,
        "legend.frameon": False,
    }
)


def _save(fig: plt.Figure, path: Path) -> None:
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def monthly_revenue(monthly: pd.DataFrame, out: Path) -> None:
    """Stacked monthly revenue: returning customers, first-time customers, guests."""
    m = monthly
    guest = m["revenue"].astype(float) - m["new_revenue"].astype(float) - m["returning_revenue"].astype(float)
    fig, ax = plt.subplots(figsize=(10, 4.2))
    x, bottom = np.arange(len(m)), np.zeros(len(m))
    for vals, color, label in [
        (m["returning_revenue"], BLUE, "Returning customers"),
        (m["new_revenue"], ORANGE, "First-time customers"),
        (guest, GREY, "Guest checkouts"),
    ]:
        heights = vals.to_numpy(float) / 1e3
        ax.bar(x, heights, bottom=bottom, color=color, label=label, width=0.72, edgecolor="white", linewidth=1)
        bottom += heights
    ax.set_xticks(x[::2], m["order_month"][::2], rotation=45, ha="right")
    ax.set_ylabel("revenue, GBP thousands")
    ax.set_title("Monthly revenue by type of customer")
    ax.grid(axis="y")
    ax.legend(ncol=3, loc="upper left")
    ax.set_ylim(0, bottom.max() * 1.15)
    _save(fig, out / "monthly_revenue.png")


def weekly_anomalies(weekly: pd.DataFrame, threshold: float, out: Path) -> None:
    """Weekly revenue, the normal band from the weeks before, and the flagged weeks."""
    w = weekly
    x = pd.to_datetime(w["week_start"])
    rev, mean, sd = (w[c].astype(float) / 1e3 for c in ("revenue", "prior_mean", "prior_sd"))
    ready = w["z_score"].notna()
    fig, ax = plt.subplots(figsize=(10, 4.2))
    ax.fill_between(
        x[ready],
        (mean - threshold * sd)[ready].clip(lower=0),
        (mean + threshold * sd)[ready],
        color=LIGHT,
        alpha=0.45,
        lw=0,
        label=f"Normal range ({threshold:g} standard deviations)",
    )
    ax.plot(x, rev, color=BLUE, lw=2, label="Weekly revenue")
    flag = w["is_anomaly"].astype(bool)
    ax.scatter(x[flag], rev[flag], color=ORANGE, s=60, zorder=3, edgecolor="white", linewidth=1.5, label="Flagged week")
    share = w["largest_order_share"].astype(float)
    i = share.idxmax()
    ax.annotate(
        f"one order was {share[i]:.0%} of\nthis week, and no flag",
        (x[i], rev[i]),
        xytext=(25, 75),
        textcoords="offset points",
        fontsize=9,
        arrowprops={"arrowstyle": "-", "color": MUTED},
    )
    ax.set_ylim(0)
    ax.set_ylabel("revenue, GBP thousands")
    ax.set_title("Weekly revenue against the eight weeks before it")
    ax.grid(axis="y")
    ax.legend(loc="upper left")
    _save(fig, out / "weekly_anomalies.png")


def cohort_retention(retention: pd.DataFrame, out: Path) -> None:
    """Heatmap of the first twelve cohorts over their first twelve months."""
    grid = (
        retention.pivot(index="cohort_month", columns="months_since", values="retention").iloc[:12, 1:13].astype(float)
    )
    sizes = retention.drop_duplicates("cohort_month").set_index("cohort_month")["cohort_size"]
    fig, ax = plt.subplots(figsize=(10, 5.2))
    im = ax.imshow(grid, cmap=RAMP, vmin=0, vmax=0.5, aspect="auto")
    for (i, j), v in np.ndenumerate(grid.to_numpy()):
        if not np.isnan(v):
            ax.text(j, i, f"{v:.0%}", ha="center", va="center", fontsize=8, color="white" if v > 0.3 else INK)
    ax.set_yticks(range(len(grid)), [f"{c}  (n={sizes[c]:,})" for c in grid.index])
    ax.set_xticks(range(grid.shape[1]), grid.columns)
    ax.set_xlabel("months since first order")
    ax.set_title("Share of each first-order cohort that orders again")
    fig.colorbar(im, ax=ax, fraction=0.03, format=PercentFormatter(1.0)).outline.set_visible(False)
    _save(fig, out / "cohort_retention.png")


def cohort_ltv(ltv: pd.DataFrame, pooled: list[float], out: Path) -> None:
    """Cumulative net revenue per customer: each 2010 cohort and the pooled curve."""
    fig, ax = plt.subplots(figsize=(8, 4.2))
    part = ltv[ltv["cohort_month"].between("2010-01", "2010-11") & (ltv["months_since"] <= 12)]
    for i, (_, g) in enumerate(part.groupby("cohort_month")):
        ax.plot(
            g["months_since"],
            g["cumulative_ltv"].astype(float),
            color=LIGHT,
            lw=1.2,
            label="One monthly cohort" if i == 0 else None,
        )
    ax.plot(range(len(pooled)), pooled, color=BLUE, lw=2.5, label="All eleven cohorts together")
    ax.annotate(f"£{pooled[0]:,.0f}", (0, pooled[0]), xytext=(6, -18), textcoords="offset points", fontsize=10)
    ax.annotate(f"£{pooled[-1]:,.0f}", (12, pooled[-1]), xytext=(6, -3), textcoords="offset points", fontsize=10)
    ax.set_xlim(0, 13.2)
    ax.set_ylim(0)
    ax.set_xlabel("months since first order")
    ax.set_ylabel("net revenue per customer, GBP")
    ax.set_title("What a new customer is worth over time")
    ax.grid(axis="y")
    ax.legend(loc="upper left")
    _save(fig, out / "cohort_ltv.png")


def rfm_segments(segments: list[dict[str, Any]], out: Path) -> None:
    """Segment share of customers and revenue, and the following year's spend with intervals."""
    names = [s["segment"] for s in segments]
    y = np.arange(len(names))
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    for off, key, color, label in [
        (-0.2, "customer_share", LIGHT, "Customers"),
        (0.2, "net_revenue_share", BLUE, "Net revenue"),
    ]:
        vals = [s[key] for s in segments]
        a.barh(y + off, vals, 0.36, color=color, label=label)
        for yi, v in zip(y + off, vals, strict=True):
            a.text(v + 0.01, yi, f"{v:.0%}", va="center", fontsize=8)
    a.set_yticks(y, names)
    a.invert_yaxis()
    a.xaxis.set_major_formatter(PercentFormatter(1.0))
    a.set_xlim(0, 0.78)
    a.set_title("Share of the total, FY2011")
    a.legend(loc="lower right")
    clv = [s["clv_revenue"] for s in segments]
    err = [
        [s["clv_revenue"] - s["clv_revenue_ci"][0] for s in segments],
        [s["clv_revenue_ci"][1] - s["clv_revenue"] for s in segments],
    ]
    b.barh(y, clv, 0.5, color=BLUE, xerr=err, error_kw={"ecolor": INK, "capsize": 3, "lw": 1})
    for yi, v, hi in zip(y, clv, err[1], strict=True):
        b.text(v + hi + 90, yi, f"£{v:,.0f}", va="center", fontsize=9)
    b.set_xlim(0, max(s["clv_revenue_ci"][1] for s in segments) * 1.2)
    b.set_xlabel("GBP per customer, with 95% interval")
    b.set_title("Net spend in the next 12 months")
    b.grid(axis="x")
    _save(fig, out / "rfm_segments.png")


def value_models(v: dict[str, Any], out: Path) -> None:
    """Spend held by each method's top 10% of customers, against a perfect ranking."""
    names = list(LABELS)
    vals = [v["scores"][m]["capture"] for m in names]
    err = [
        [c - v["scores"][m]["capture_ci"][0] for m, c in zip(names, vals, strict=True)],
        [v["scores"][m]["capture_ci"][1] - c for m, c in zip(names, vals, strict=True)],
    ]
    fig, ax = plt.subplots(figsize=(9, 3.6))
    y = np.arange(len(names))
    ax.barh(
        y, vals, 0.55, color=[GREY, GREY, BLUE, BLUE, BLUE], xerr=err, error_kw={"ecolor": INK, "capsize": 3, "lw": 1}
    )
    perfect = v["scores"]["perfect"]["capture"]
    for yi, c in zip(y, vals, strict=True):
        ax.text(0.01, yi, f"{c:.1%}", va="center", fontsize=9, color="white", fontweight="bold")
    ax.axvline(perfect, color=INK, lw=1, ls="--")
    ax.text(perfect + 0.008, -0.65, f"perfect ranking {perfect:.0%}", fontsize=9, color=MUTED, va="center")
    ax.set_yticks(y, [LABELS[m] for m in names])
    ax.set_ylim(len(names) - 0.5, -0.95)
    ax.set_xlim(0, 0.95)
    ax.xaxis.set_major_formatter(PercentFormatter(1.0))
    ax.set_title("Next-quarter spend held by each method's top 10% of customers")
    _save(fig, out / "value_models.png")


def query_timing(bench: dict[str, Any], out: Path) -> None:
    """Scan and lookup times on a log scale: DuckDB against SQLite."""
    look = bench["lookup"]
    rows = [(s["query"], s["duckdb_ms"], s["sqlite_ms"]) for s in bench["scans"]]
    rows += [
        ("One invoice, no index", look["duckdb_shuffled"], look["sqlite_no_index"]),
        ("One invoice, with index", look["duckdb_index"], look["sqlite_index"]),
    ]
    fig, ax = plt.subplots(figsize=(9, 3.8))
    y = np.arange(len(rows))
    for off, i, color, label in [(-0.17, 1, BLUE, "DuckDB"), (0.17, 2, ORANGE, "SQLite")]:
        vals = [r[i] for r in rows]
        ax.scatter(vals, y + off, s=70, color=color, label=label, zorder=3)
        for yi, v in zip(y + off, vals, strict=True):
            ax.text(v * 1.25, yi, f"{v:,.2f} ms" if v < 10 else f"{v:,.0f} ms", va="center", fontsize=9)
    ax.set_xscale("log")
    ax.set_xlim(0.01, 5000)
    ax.set_yticks(y, [r[0] for r in rows])
    ax.set_ylim(len(rows) - 0.5, -0.5)
    ax.set_xlabel("milliseconds, log scale")
    ax.set_title("Same query, same million rows")
    ax.grid(axis="x")
    ax.legend(loc="lower right")
    _save(fig, out / "query_timing.png")


def draw_all(m: dict[str, Any], marts: dict[str, pd.DataFrame], out: Path) -> None:
    """Write every figure to `out`."""
    monthly_revenue(marts["monthly_revenue"], out)
    weekly_anomalies(marts["weekly_revenue"], m["anomalies"]["threshold"], out)
    cohort_retention(marts["cohort_retention"], out)
    cohort_ltv(marts["cohort_ltv"], m["cohorts"]["ltv_curve"], out)
    rfm_segments(m["segments"], out)
    value_models(m["value"], out)
    query_timing(m["benchmark"], out)
