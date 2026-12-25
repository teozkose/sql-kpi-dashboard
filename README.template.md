# SQL KPI Dashboard: Online Retail

[![CI](https://github.com/teozkose/sql-kpi-dashboard/actions/workflows/ci.yml/badge.svg)](https://github.com/teozkose/sql-kpi-dashboard/actions/workflows/ci.yml)
[![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**TL;DR**

- **Question:** how did an online gift shop do in its latest full year, and which customers deserve its attention next?
- **Headline:** the 10% of customers who spent the most last year bring **{{RUN}}** of next quarter's spend (95% CI {{RUN_CI}}). A perfect ranking would reach {{PERFECT}}. Neither a probability model nor gradient boosting beats that simple list, and picking by RFM segment reaches only {{SEG_CAP}}.
- **Decision:** rank customers by net spend over the last 12 months and look after that list first. Do not celebrate the {{GROWTH}} revenue growth: its interval ({{GROWTH_CI}}) includes zero, and new customers are down.

![Dashboard](results/dashboard.png)

## Problem and decision

A sales manager opens a KPI dashboard to decide two things: is the business growing, and who should get the account calls, early catalogues and win-back offers. Time only stretches to some customers, so the list has to be short and right.

The deciding metric is **capture**: of all the money customers spend in the next three months, how much comes from the 10% a method puts on top? Dashboards usually answer this with RFM segments. This project checks whether they should.

## Data

- **Source:** [UCI Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii), CC BY 4.0. Invoice lines of a UK online gift retailer, many of whose customers are wholesalers. Amounts in GBP.
- **Size:** {{RAW}} lines from {{FIRST}} to {{LAST}}. {{GUEST_LINES}} have no customer id (guest checkouts). They count toward revenue and orders, not toward customer metrics.
- **Years:** FY2010 is December 2009 to November 2010 and FY2011 is December 2010 to November 2011. December 2011 stops on the 9th and is left out.

Every raw line gets exactly one status, so this table adds up to the raw file:

{{CLEANING_TABLE}}

**The trap in this file:** its two yearly sheets both contain December 1 to 9, 2010. Stacking them without a check counts {{OVERLAP_GBP}} of FY2011 sales twice and turns {{GROWTH}} growth into {{GROWTH_BAD}}. Exact repeats inside a sheet are a judgement call, because a customer may really have bought twice; keeping them gives {{GROWTH_REPEATS}}, so that choice hardly matters.

**Checks.** `validate.py` stops the run if the raw file has the wrong columns, types, dates, nulls or too many duplicates. After the build, {{TESTS}} SQL data tests must each return zero rows: unique keys, no nulls, accepted values, foreign keys, and totals that reconcile between layers to the penny.

## Approach

```mermaid
flowchart LR
  A[Excel workbook] --> B[staging: typed lines]
  B --> C[intermediate: one status per line]
  C --> D[marts: orders, lines, returns, customers]
  M[metrics.yaml] --> E
  D --> E[KPI, cohort, weekly and RFM marts]
  D --> F[customer snapshots: past features, future spend]
  F --> E
  E --> T[data tests]
  T --> G[intervals, customer value, benchmark]
  G --> H[README, report page, dashboard]
```

- **Layered SQL.** {{MODELS}} models, one `SELECT` per file. Models name each other with placeholders and a small runner works out the build order. The whole warehouse builds in {{BUILD_S}} seconds.

{{LAYER_TABLE}}

- **One definition per KPI.** `metrics.yaml` holds {{METRICS}} formulas. The SQL models, the dashboard and this page all read them from there, so "average order value" cannot mean two things.
- **Snapshots without look-ahead.** For five dates, one model records what was known about each customer before the date and what they spent after it, returns deducted.
- **RFM scores.** Recency, frequency and net spend, scored 1 to 5 with `PERCENT_RANK`. The more common `NTILE(5)` splits tied customers arbitrarily: reversing the tie order moves {{TIES}} of {{TIES_ALL}} customers ({{TIES_SHARE}}) to another segment.
- **Customer value.** Two baselines (last year's spend, and the same months last year) against three estimators: the segment's average, BG/NBD with Gamma-Gamma, and gradient boosting with a Tweedie loss for the many zeros. Tuning chose depth {{DEPTH}} by cross-validation inside the first snapshot.
- **Validation.** Three quarterly test dates in 2011. Each prediction trains only on snapshots whose outcome was already complete on that date.
- **Uncertainty.** Capture intervals resample whole customers 1,000 times. Revenue growth resamples blocks of four weeks from {{WEEKS}} pairs of matching weeks.

## Results

### How the year went

{{KPI_TABLE}}

- **Growth is not proven.** Orders moved {{ORDERS_CHG}} and average order value {{AOV_CHG}} (CI {{AOV_CI}}). Baskets really did get bigger; growth in total revenue could be chance.
- **Fewer new customers.** {{NEW_2011}} people placed their first order in September to November 2011, against {{NEW_2010}} a year earlier ({{NEW_CHG}}). Returning customers bring {{RETURNING}} of known-customer revenue. Part of the fall is an artefact: early in the data, an old customer can look new.
- **Late peak.** September to November brings {{AUTUMN}} of the year. The UK is {{UK}} of known-customer revenue across {{COUNTRIES}} countries.

![Monthly revenue by type of customer](results/monthly_revenue.png)

The data starts in December 2009, so everyone who ordered that month counts as first-time.

### Which customers to put first

{{MODEL_TABLE}}

![Spend held by the top 10 percent of customers under each method](results/value_models.png)

- **Last year's spend is enough for ranking.** Gradient boosting captures {{GBM_CAP}} and BG/NBD {{BG_CAP}}, against {{RUN_1}} for the run rate. The interval of the boosting gain ({{GBM_DIFF}} points) includes zero.
- **Boosting is better at amounts, with a catch.** Its average error is {{GBM_MAE}} per customer against {{RUN_MAE}}, partly because it predicts low: its total is {{GBM_BIAS}} under what customers spent.
- **Segments are too coarse for a short list.** Champions are more than 10% of customers, and a segment cannot say who comes first inside it. With room for 20% of customers the gap narrows ({{SEG_20}} against {{RUN_20}}) but stays.

### What each segment is worth

{{SEGMENT_TABLE}}

The table below is a simple lifetime value: what customers in each segment on December 1, 2010 really spent in the following 12 months.

{{CLV_TABLE}}

![RFM segments: size, revenue and spend over the next 12 months](results/rfm_segments.png)

- **At risk does not mean lost.** {{RISK_N}} customers hold {{RISK_REV}} of last year's net revenue. In the earlier year {{RISK_BACK}} of that segment ordered again, with whatever marketing the shop did then. An offer to all of them would mostly pay for orders that were coming anyway.
- **The bar is still low.** Break-even lift is the rise in the share ordering again that pays for contacting everyone once at {{COST}} each and a 40% margin: {{RISK_LIFT}} points for At risk, {{LAPSED_LIFT}} for Lapsed. It assumes that a customer won back this way spends like others in the segment who ordered again. Whether a campaign delivers it needs a holdout test. Margin and contact cost are assumptions, because the data has no costs.

### What a new customer becomes

![Cumulative net revenue per customer by months since first order](results/cohort_ltv.png)

{{COHORT_N}} customers first ordered in January to November 2010. Each brought **{{LTV}}** net on average by month 12 (CI {{LTV_CI}}), but the median is {{LTV_MEDIAN}}: a few wholesalers carry the mean. {{FIRST_SHARE}} of the value arrives in the first month. {{RET_1}} order again in the next month and {{RET_12}} in month 12.

![Share of each cohort ordering again](results/cohort_retention.png)

The first row holds everyone who was already a customer when the data starts. They are worth {{LTV_OLD}} over the same period and are left out of the averages.

## What drives it

**Few customers carry the revenue.** The top 10% bring {{TOP10}} of FY2011 net revenue and the top 20% bring {{TOP20}}. Champions are {{CHAMP_N}} of customers and {{CHAMP_REV}} of revenue. The catalogue is the opposite: the top 15 of {{PRODUCTS}} products make only {{TOP15}}.

**Where the value model misses.** Error by segment for the top-ranked method, {{BEST}}:

{{ERROR_TABLE}}

Season drives the level. The run rate overshoots the spring quarter ({{BIAS_MAR}}) and undershoots the autumn one ({{BIAS_SEP}}), because it spreads a year evenly. That hurts forecasts of the total, not the ranking. {{ZERO}} of customers spend nothing in a given quarter.

**Unusual weeks.** The dashboard flags a week that is {{Z}} standard deviations from the mean of the {{WINDOW}} weeks before it: {{FLAGS}} of {{FLAG_WEEKS}}.

{{ANOMALY_TABLE}}

![Weekly revenue with flagged weeks](results/weekly_anomalies.png)

Low flags fall in short trading weeks (bank holidays and the Christmas closure); most high ones are the start of the autumn season. The rule depends on its settings ({{FLAGS_MIN}} to {{FLAGS_MAX}} flags across nine combinations) and has a blind spot: in the week of {{DOM_WEEK}} a single {{DOM_ORDER}} order made up {{DOM_SHARE}} of revenue and was cancelled, but the score was only {{DOM_Z}} because the weeks before were volatile. The weekly mart therefore also stores the share of the largest order.

**Returns change the product list.** The fifth best seller was almost entirely returned:

{{PRODUCT_TABLE}}

## Query speed and indexes

The first version of this project ran on SQLite. The same queries on {{LINES}} order lines, in memory:

{{TIMING_TABLE}}

![Query times in DuckDB and SQLite](results/query_timing.png)

- **Totals:** DuckDB stores columns, so it reads only the ones a query needs and is at least {{SCAN_X}} times faster. An index would not help, because every row is needed.
- **Lookups:** SQLite must read the whole table to find one invoice until it has an index, which makes it {{INDEX_LITE}} times faster and quicker than DuckDB. A busy order screen would still want a row store.
- **In DuckDB, sorting does the job of an index.** It keeps the smallest and largest value of every block and skips blocks that cannot match. On a table sorted by invoice, a lookup takes about as long as on a shuffled table with an index ({{INDEX_DUCK}} times faster than shuffled without one). The fact tables are therefore stored in order and the warehouse has no indexes.

## Limitations and next steps

- **Two years, one shop.** There is one full year-over-year comparison and one full 12-month follow-up, so segment values may not repeat.
- **History is cut off at the start.** Customers who joined before December 2009 look new, which inflates early cohorts.
- **Observed value is not campaign value.** Nothing here shows what a call or an offer would change.
- **Returns are booked when they happen,** so a refund in FY2011 may belong to an FY2010 sale.
- **Guest checkouts** have no id, so their repeat purchases are invisible.
- **Timings** come from one laptop and vary by run; read them as orders of magnitude.
- **Next:** test a win-back offer with a holdout group, add product categories, and give the value model a seasonal level.

## Reproduce

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
make all        # data -> build -> run -> report -> notebook (a few minutes, most of it reading Excel once)
make test       # a synthetic shop, no download
make app        # the Streamlit dashboard
```

`run_all.sh` runs the same steps as `make all`. Every number above comes from `results/metrics.json`; the marts are saved in `results/tables/`. The data and the database live in `~/.cache/sql-kpi-dashboard`, set in `config.yaml`.

## Project structure

```text
├── config.yaml                 paths, fiscal years, snapshots, model settings, assumptions
├── metrics.yaml                every KPI formula, label and definition
├── data/download.py            fetches the workbook and caches it as parquet
├── sql/
│   ├── staging/                typed raw lines
│   ├── intermediate/           cleaning status per line, customer snapshots
│   ├── marts/                  facts, dimensions and KPI tables
│   └── tests/                  schema.yaml column tests and reconciliation queries
├── src/retailkpi/
│   ├── validate.py             checks on the raw file
│   ├── warehouse.py            placeholders, build order, data tests
│   ├── value.py                BG/NBD, Gamma-Gamma, gradient boosting and baselines
│   ├── evaluate.py             capture, bootstrap intervals, segment errors
│   ├── analysis.py             KPIs, cohorts, segments, anomalies -> metrics.json
│   ├── benchmark.py            DuckDB and SQLite timings
│   ├── figures.py              the charts
│   ├── report.py, page.py      README.md and docs/index.html
│   └── pipeline.py             build | run | report | app-check
├── app/streamlit_app.py        the dashboard
├── tests/                      pytest suite on a synthetic shop
├── notebooks/01_analysis.ipynb the story, importing from src/retailkpi
├── results/                    metrics, tables and figures
└── docs/index.html             the report page
```
