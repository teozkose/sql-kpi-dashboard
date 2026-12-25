"""Render README.md (from README.template.md) and docs/index.html from results/metrics.json.

Both outputs come from the same template, so every number in the write-up comes from the last run.
"""

from __future__ import annotations

import html
import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from retailkpi.config import ROOT, resolve
from retailkpi.page import PAGE, markdown_to_html
from retailkpi.value import LABELS

__all__ = ["fill", "html_table", "markdown_to_html", "md_table", "render"]
Rows = list[list[str]]


def pct(x: float, digits: int = 1, sign: bool = False) -> str:
    """0.1234 -> '12.3%'."""
    return f"{100 * x:{'+' if sign else ''}.{digits}f}%"


def pct_ci(pair: list[float], digits: int = 1, sign: bool = False) -> str:
    """[0.01, 0.05] -> '1.0% to 5.0%'."""
    return f"{pct(pair[0], digits, sign)} to {pct(pair[1], digits, sign)}"


def gbp(x: float) -> str:
    """Pounds, shortened to thousands or millions."""
    if abs(x) >= 1e6:
        return f"£{x / 1e6:.2f}M"
    return f"£{x / 1e3:,.0f}K" if abs(x) >= 1e4 else f"£{x:,.0f}"


def md_table(header: list[str], rows: Rows) -> str:
    """Rows of strings -> a GitHub markdown table."""
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return "\n".join(lines + ["| " + " | ".join(c.replace("|", "\\|") for c in r) + " |" for r in rows])


def html_table(header: list[str], rows: Rows) -> str:
    """Rows of strings -> an HTML table (cells escaped)."""
    head = "".join(f"<th>{html.escape(h)}</th>" for h in header)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def kpi_rows(m: dict[str, Any]) -> Rows:
    k, label = m["kpis"], {n: d["label"] for n, d in m["definitions"].items()}
    formats: dict[str, Callable[[float], str]] = {
        "revenue": gbp,
        "net_revenue": gbp,
        "orders": "{:,.0f}".format,
        "customers": "{:,.0f}".format,
        "avg_order_value": "£{:,.2f}".format,
        "orders_per_customer": "{:.2f}".format,
        "revenue_per_customer": "£{:,.0f}".format,
        "guest_revenue_share": pct,
        "return_rate": pct,
    }
    intervals = {"revenue": k["revenue_growth_ci"], "avg_order_value": k["aov_growth_ci"]}
    rows = []
    for name, fmt in formats.items():
        before, now = k["fy2010"][name], k["fy2011"][name]
        rate = name in ("guest_revenue_share", "return_rate")
        change = f"{100 * (now - before):+.1f} points" if rate else pct(k["growth"][name], sign=True)
        rows.append(
            [
                label[name],
                fmt(before),
                fmt(now),
                change,
                pct_ci(intervals[name], sign=True) if name in intervals else "–",
            ]
        )
    return rows


def cleaning_rows(m: dict[str, Any]) -> Rows:
    names = {
        "sale": "Kept as sales",
        "return": "Kept as returns (cancelled lines)",
        "duplicate: sheet overlap": "Removed: same line in both yearly sheets",
        "duplicate: repeated line": "Removed: exact repeat within a sheet",
        "not a product": "Removed: code does not start with five digits (postage, fees, adjustments, a few gift codes)",
        "bad quantity or price": "Removed: zero price or impossible quantity",
    }
    return [
        [names[s["status"]], f"{s['n']:,}", f"{'-' if s['value'] < 0 else ''}£{abs(s['value']):,.0f}"]
        for s in m["cleaning"]["statuses"]
    ]


def model_rows(m: dict[str, Any]) -> Rows:
    rows = []
    for key, label in LABELS.items():
        s = m["value"]["scores"][key]
        low, high = (100 * x for x in s["vs_baseline_ci"])
        diff = "–" if key == "run_rate" else f"{100 * s['vs_baseline']:+.1f} ({low:+.1f} to {high:+.1f})"
        rows.append(
            [
                label,
                f"{pct(s['capture'])} ({pct_ci(s['capture_ci'])})",
                diff,
                f"£{s['mae']:,.0f}",
                pct(s["bias"], 0, True),
                f"{s['spearman']:.2f}",
            ]
        )
    return rows


def segment_rows(m: dict[str, Any]) -> Rows:
    return [
        [
            s["segment"],
            f"{s['customers_now']:,} ({pct(s['customer_share'], 0)})",
            f"{s['recency_days']:.0f}",
            f"{s['orders']:.1f}",
            f"{gbp(s['net_revenue_12m'])} ({pct(s['net_revenue_share'], 0)})",
        ]
        for s in m["segments"]
    ]


def clv_rows(m: dict[str, Any]) -> Rows:
    return [
        [
            s["segment"],
            pct(s["returned"], 0),
            f"£{s['clv_revenue']:,.0f} (£{s['clv_revenue_ci'][0]:,.0f} to £{s['clv_revenue_ci'][1]:,.0f})",
            f"£{s['clv_median']:,.0f}",
            f"£{s['clv_margin']:,.0f} (£{s['clv_margin_range'][0]:,.0f} to £{s['clv_margin_range'][1]:,.0f})",
            f"{100 * s['break_even_lift']:.1f} points",
        ]
        for s in m["segments"]
    ]


def error_rows(m: dict[str, Any]) -> Rows:
    return [
        [
            r["segment"],
            f"{r['rows']:,}",
            f"£{r['actual']:,.0f}",
            f"£{r['predicted']:,.0f}",
            f"£{r['mae']:,.0f}",
            pct(r["bias"], 0, True),
        ]
        for r in m["value"]["segments"]
    ]


def anomaly_rows(m: dict[str, Any]) -> Rows:
    return [
        [a["week_start"], gbp(a["revenue"]), gbp(a["prior_mean"]), f"{a['z_score']:+.1f}", f"{a['trading_days']:.0f}"]
        for a in m["anomalies"]["flagged"]
    ]


def product_rows(m: dict[str, Any]) -> Rows:
    return [
        [p["description"].title(), gbp(p["revenue"]), gbp(p["returned_value"]), gbp(p["revenue"] - p["returned_value"])]
        for p in m["products"]["top5"]
    ]


def timing_rows(m: dict[str, Any]) -> Rows:
    b, look = m["benchmark"], m["benchmark"]["lookup"]
    rows = [[s["query"], f"{s['duckdb_ms']:.1f} ms", f"{s['sqlite_ms']:,.0f} ms"] for s in b["scans"]]
    return rows + [
        [
            "Lines of one invoice, shuffled table, no index",
            f"{look['duckdb_shuffled']:.2f} ms",
            f"{look['sqlite_no_index']:.0f} ms",
        ],
        [
            "Lines of one invoice, shuffled table, index",
            f"{look['duckdb_index']:.2f} ms",
            f"{look['sqlite_index']:.2f} ms",
        ],
        ["Lines of one invoice, table sorted by invoice, no index", f"{look['duckdb_sorted']:.2f} ms", "–"],
    ]


def layer_rows(m: dict[str, Any]) -> Rows:
    rows = []
    for layer in ("staging", "intermediate", "marts"):
        part = [x for x in m["build"]["models"] if x["layer"] == layer]
        rows.append(
            [layer, str(len(part)), f"{sum(x['rows'] for x in part):,}", f"{sum(x['seconds'] for x in part):.2f}"]
        )
    return rows


TABLES: dict[str, tuple[list[str], Callable[[dict[str, Any]], Rows]]] = {
    "KPI_TABLE": (["KPI", "FY2010", "FY2011", "Change", "95% CI of the change"], kpi_rows),
    "CLEANING_TABLE": (["Row status", "Lines", "Value"], cleaning_rows),
    "MODEL_TABLE": (
        [
            "Method",
            "Spend held by its top 10% (95% CI)",
            "Points vs run rate (95% CI)",
            "MAE",
            "Total bias",
            "Rank correlation",
        ],
        model_rows,
    ),
    "SEGMENT_TABLE": (["Segment", "Customers", "Days since last order", "Orders", "Net revenue"], segment_rows),
    "CLV_TABLE": (
        [
            "Segment",
            "Ordered again",
            "Net spend per customer (95% CI)",
            "Median",
            "Margin at 40% (30% to 50%)",
            "Break-even lift",
        ],
        clv_rows,
    ),
    "ERROR_TABLE": (["Segment", "Customer-quarters", "Actual", "Predicted", "MAE", "Bias"], error_rows),
    "ANOMALY_TABLE": (["Week starting", "Revenue", "Mean of prior 8 weeks", "z-score", "Trading days"], anomaly_rows),
    "PRODUCT_TABLE": (["Product", "Revenue", "Returned", "Net"], product_rows),
    "TIMING_TABLE": (["Query", "DuckDB", "SQLite"], timing_rows),
    "LAYER_TABLE": (["Layer", "Models", "Rows", "Seconds"], layer_rows),
}


def values(m: dict[str, Any]) -> dict[str, str]:
    """Scalar placeholders used by README.template.md."""
    k, c, v, co, a = m["kpis"], m["cleaning"], m["value"], m["cohorts"], m["anomalies"]
    score, seg = v["scores"], {s["segment"]: s for s in m["segments"]}
    status = {s["status"]: s for s in c["statuses"]}
    dom, flags = a["most_dominated_week"], [g["flags"] for g in a["sensitivity"]]
    look, scans = m["benchmark"]["lookup"], m["benchmark"]["scans"]
    rate, best = score["run_rate"], score[v["best"]]
    risk, champ = seg["At risk"], seg["Champions"]
    wide = next(s for s in v["sensitivity"] if s["share"] == 0.20)
    new = k["new_customers_autumn"]
    return {
        "RAW": f"{m['build']['raw']['rows']:,}",
        "FIRST": m["build"]["raw"]["first"],
        "LAST": m["build"]["raw"]["last"],
        "GUEST_LINES": pct(m["build"]["raw"]["no_customer_share"], 0),
        "MODELS": str(len(m["build"]["models"])),
        "TESTS": str(len(m["build"]["tests"])),
        "BUILD_S": f"{m['build']['seconds']:.1f}",
        "METRICS": str(len(m["definitions"])),
        "OVERLAP_N": f"{status['duplicate: sheet overlap']['n']:,}",
        "OVERLAP_GBP": gbp(c["sheet_overlap_value"]),
        "GROWTH": pct(k["growth"]["revenue"], sign=True),
        "GROWTH_CI": pct_ci(k["revenue_growth_ci"], sign=True),
        "GROWTH_BAD": pct(c["growth_with_sheet_overlap"], sign=True),
        "GROWTH_REPEATS": pct(c["growth_with_repeated_lines"], sign=True),
        "WEEKS": str(k["matched_weeks"]),
        "REVENUE": gbp(k["fy2011"]["revenue"]),
        "ORDERS_CHG": pct(k["growth"]["orders"], sign=True),
        "AOV_CHG": pct(k["growth"]["avg_order_value"], sign=True),
        "AOV_CI": pct_ci(k["aov_growth_ci"], sign=True),
        "RETURNING": pct(k["returning_share"], 0),
        "NEW_2010": f"{new['2010']:,}",
        "NEW_2011": f"{new['2011']:,}",
        "NEW_CHG": pct(new["2011"] / new["2010"] - 1, 0),
        "AUTUMN": pct(k["autumn_share"], 0),
        "PEAK": k["peak_month"]["month"],
        "TOP10": pct(m["concentration"]["top10"], 0),
        "TOP20": pct(m["concentration"]["top20"], 0),
        "RUN": pct(rate["capture"], 0),
        "RUN_1": pct(rate["capture"]),
        "RUN_CI": pct_ci(rate["capture_ci"], 0),
        "BEST": LABELS[v["best"]],
        "BEST_CAP": pct(best["capture"]),
        "SEG_CAP": pct(score["segment_mean"]["capture"], 0),
        "GBM_CAP": pct(score["gbm"]["capture"]),
        "BG_CAP": pct(score["bgnbd"]["capture"]),
        "PERFECT": pct(score["perfect"]["capture"], 0),
        "GBM_DIFF": f"{100 * score['gbm']['vs_baseline_ci'][0]:+.1f} to {100 * score['gbm']['vs_baseline_ci'][1]:+.1f}",
        "RUN_MAE": f"£{rate['mae']:,.0f}",
        "GBM_MAE": f"£{score['gbm']['mae']:,.0f}",
        "GBM_BIAS": pct(-score["gbm"]["bias"], 0),
        "BIAS_MAR": pct(rate["bias_by_snapshot"][0], 0, True),
        "BIAS_SEP": pct(rate["bias_by_snapshot"][-1], 0, True),
        "ZERO": pct(v["zero_share"], 0),
        "SCORED": f"{v['rows']:,}",
        "RUN_20": pct(wide["run_rate"], 0),
        "GBM_20": pct(wide["gbm"], 0),
        "SEG_20": pct(wide["segment_mean"], 0),
        "DEPTH": str(v["params"]["max_depth"]),
        "LTV": f"£{co['ltv_12m']:,.0f}",
        "LTV_CI": f"£{co['ltv_12m_ci'][0]:,.0f} to £{co['ltv_12m_ci'][1]:,.0f}",
        "LTV_MEDIAN": f"£{co['ltv_12m_median']:,.0f}",
        "FIRST_SHARE": pct(co["first_month_share"], 0),
        "LTV_OLD": f"£{co['existing_customers_ltv_12m']:,.0f}",
        "COHORT_N": f"{co['size']:,}",
        "RET_1": pct(co["retention"][1], 0),
        "RET_12": pct(co["retention"][12], 0),
        "RISK_N": f"{risk['customers_now']:,}",
        "RISK_REV": gbp(risk["net_revenue_12m"]),
        "RISK_BACK": pct(risk["returned"], 0),
        "RISK_CLV": f"£{risk['clv_revenue']:,.0f}",
        "RISK_LIFT": f"{100 * risk['break_even_lift']:.1f}",
        "LAPSED_LIFT": f"{100 * seg['Lapsed']['break_even_lift']:.1f}",
        "COST": f"£{m['economics']['contact_cost']:.0f}",
        "CHAMP_N": pct(champ["customer_share"], 0),
        "CHAMP_REV": pct(champ["net_revenue_share"], 0),
        "CHAMP_CLV": f"£{champ['clv_revenue']:,.0f}",
        "TIES": f"{m['ties']['changed']:,}",
        "TIES_SHARE": pct(m["ties"]["share"], 0),
        "TIES_ALL": f"{m['ties']['customers']:,}",
        "FLAGS": str(len(a["flagged"])),
        "FLAG_WEEKS": str(a["weeks"]),
        "WINDOW": str(a["window"]),
        "Z": f"{a['threshold']:g}",
        "FLAGS_MIN": str(min(flags)),
        "FLAGS_MAX": str(max(flags)),
        "DOM_WEEK": dom["week_start"],
        "DOM_SHARE": pct(dom["largest_order_share"], 0),
        "DOM_ORDER": gbp(dom["largest_order"]),
        "DOM_Z": "n/a" if dom["z_score"] is None else f"{dom['z_score']:+.1f}",
        "PRODUCTS": f"{m['products']['count']:,}",
        "TOP15": pct(m["products"]["top15_share"], 0),
        "UK": pct(m["countries"]["uk_share"], 0),
        "COUNTRIES": str(m["countries"]["count"]),
        "SCAN_X": f"{min(s['sqlite_ms'] / s['duckdb_ms'] for s in scans):.0f}",
        "INDEX_LITE": f"{look['sqlite_no_index'] / look['sqlite_index']:,.0f}",
        "INDEX_DUCK": f"{look['duckdb_shuffled'] / look['duckdb_index']:.1f}",
        "LINES": f"{m['benchmark']['rows'] / 1e6:.1f} million",
    }


def fill(template: str, m: dict[str, Any], table_fn: Callable[[list[str], Rows], str]) -> str:
    """Replace {{KEY}} placeholders; tables are rendered with `table_fn(header, rows)`."""
    vals = values(m) | {key: table_fn(header, rows(m)) for key, (header, rows) in TABLES.items()}
    missing = sorted(set(re.findall(r"\{\{(\w+)\}\}", template)) - set(vals))
    if missing:
        raise KeyError(f"template placeholders without a value: {missing}")
    return re.sub(r"\{\{(\w+)\}\}", lambda match: vals[match.group(1)], template)


def render(cfg: dict[str, Any], root: Path = ROOT) -> tuple[Path, Path]:
    """Write README.md and docs/index.html (with its figures copied into docs/figures)."""
    results, docs = resolve(cfg["paths"]["results"], root), resolve(cfg["paths"]["docs"], root)
    m = json.loads((results / "metrics.json").read_text())
    template = (root / "README.template.md").read_text()
    readme = root / "README.md"
    readme.write_text(fill(template, m, md_table))

    body = fill(template, m, html_table).split("\n## Reproduce")[0]  # the page stops before the dev sections
    body = markdown_to_html("\n".join(line for line in body.splitlines() if not line.startswith("[![")))
    v = values(m)
    cards = [
        (v["RUN"], "of next-quarter spend comes from the top 10% of customers, picked by last year's net spend"),
        (v["GROWTH"], f"revenue growth in FY2011 (95% CI {v['GROWTH_CI']})"),
        (v["LTV"], f"net revenue per new customer after 12 months (median {v['LTV_MEDIAN']})"),
        (v["TESTS"], f"data tests on {v['MODELS']} SQL models, built in {v['BUILD_S']} s"),
    ]
    kpis = (
        '<div class="kpis">'
        + "".join(f'<div class="kpi"><b>{html.escape(a)}</b><span>{html.escape(b)}</span></div>' for a, b in cards)
        + "</div>"
    )
    head = body.find("</h1>") + len("</h1>")
    figures = docs / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    for png in sorted(results.glob("*.png")):
        shutil.copyfile(png, figures / png.name)
    title = html.escape(template.splitlines()[0].lstrip("# ").strip())
    page = docs / "index.html"
    page.write_text(PAGE.format(title=title, body=body[:head] + kpis + body[head:]))
    return readme, page
