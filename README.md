# SQL KPI Dashboard: Online Retail

[![CI](https://github.com/teozkose/sql-kpi-dashboard/actions/workflows/ci.yml/badge.svg)](https://github.com/teozkose/sql-kpi-dashboard/actions/workflows/ci.yml)
[![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**TL;DR**

- **Question:** how did an online gift shop do in its latest full year, and which customers deserve its attention next?
- **Headline:** the 10% of customers who spent the most last year bring **60%** of next quarter's spend (95% CI 55% to 65%). A perfect ranking would reach 72%. Neither a probability model nor gradient boosting beats that simple list, and picking by RFM segment reaches only 32%.
- **Decision:** rank customers by net spend over the last 12 months and look after that list first. Do not celebrate the +2.5% revenue growth: its interval (-3.5% to +8.9%) includes zero, and new customers are down.

![Dashboard](results/dashboard.png)

## Problem and decision

A sales manager opens a KPI dashboard to decide two things: is the business growing, and who should get the account calls, early catalogues and win-back offers. Time only stretches to some customers, so the list has to be short and right.

The deciding metric is **capture**: of all the money customers spend in the next three months, how much comes from the 10% a method puts on top? Dashboards usually answer this with RFM segments. This project checks whether they should.

## Data

- **Source:** [UCI Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii), CC BY 4.0. Invoice lines of a UK online gift retailer, many of whose customers are wholesalers. Amounts in GBP.
- **Size:** 1,067,371 lines from 2009-12-01 to 2011-12-09. 23% have no customer id (guest checkouts). They count toward revenue and orders, not toward customer metrics.
- **Years:** FY2010 is December 2009 to November 2010 and FY2011 is December 2010 to November 2011. December 2011 stops on the 9th and is left out.

Every raw line gets exactly one status, so this table adds up to the raw file:

| Row status | Lines | Value |
|---|---|---|
| Kept as sales | 1,003,214 | £19,642,692 |
| Removed: same line in both yearly sheets | 22,523 | £377,488 |
| Kept as returns (cancelled lines) | 17,914 | -£716,426 |
| Removed: exact repeat within a sheet | 11,812 | £54,228 |
| Removed: code does not start with five digits (postage, fees, adjustments, a few gift codes) | 5,980 | -£70,732 |
| Removed: zero price or impossible quantity | 5,928 | £0 |

**The trap in this file:** its two yearly sheets both contain December 1 to 9, 2010. Stacking them without a check counts £409K of FY2011 sales twice and turns +2.5% growth into +6.9%. Exact repeats inside a sheet are a judgement call, because a customer may really have bought twice; keeping them gives +2.4%, so that choice hardly matters.

**Checks.** `validate.py` stops the run if the raw file has the wrong columns, types, dates, nulls or too many duplicates. After the build, 50 SQL data tests must each return zero rows: unique keys, no nulls, accepted values, foreign keys, and totals that reconcile between layers to the penny.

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

- **Layered SQL.** 18 models, one `SELECT` per file. Models name each other with placeholders and a small runner works out the build order. The whole warehouse builds in 1.1 seconds.

| Layer | Models | Rows | Seconds |
|---|---|---|---|
| staging | 1 | 1,067,371 | 0.49 |
| intermediate | 2 | 1,092,078 | 0.35 |
| marts | 15 | 1,097,517 | 0.21 |

- **One definition per KPI.** `metrics.yaml` holds 11 formulas. The SQL models, the dashboard and this page all read them from there, so "average order value" cannot mean two things.
- **Snapshots without look-ahead.** For five dates, one model records what was known about each customer before the date and what they spent after it, returns deducted.
- **RFM scores.** Recency, frequency and net spend, scored 1 to 5 with `PERCENT_RANK`. The more common `NTILE(5)` splits tied customers arbitrarily: reversing the tie order moves 551 of 4,293 customers (13%) to another segment.
- **Customer value.** Two baselines (last year's spend, and the same months last year) against three estimators: the segment's average, BG/NBD with Gamma-Gamma, and gradient boosting with a Tweedie loss for the many zeros. Tuning chose depth 2 by cross-validation inside the first snapshot.
- **Validation.** Three quarterly test dates in 2011. Each prediction trains only on snapshots whose outcome was already complete on that date.
- **Uncertainty.** Capture intervals resample whole customers 1,000 times. Revenue growth resamples blocks of four weeks from 51 pairs of matching weeks.

## Results

### How the year went

| KPI | FY2010 | FY2011 | Change | 95% CI of the change |
|---|---|---|---|---|
| Revenue | £9.40M | £9.63M | +2.5% | -3.5% to +8.9% |
| Net revenue | £9.16M | £9.33M | +1.9% | – |
| Orders | 19,743 | 18,957 | -4.0% | – |
| Customers | 4,239 | 4,293 | +1.3% | – |
| Average order value | £475.91 | £508.11 | +6.8% | +1.6% to +12.0% |
| Orders per customer | 4.29 | 4.11 | -4.3% | – |
| Revenue per customer | £1,965 | £1,916 | -2.5% | – |
| Guest revenue share | 11.3% | 14.6% | +3.3 points | – |
| Return rate | 2.6% | 3.1% | +0.6 points | – |

- **Growth is not proven.** Orders moved -4.0% and average order value +6.8% (CI +1.6% to +12.0%). Baskets really did get bigger; growth in total revenue could be chance.
- **Fewer new customers.** 600 people placed their first order in September to November 2011, against 940 a year earlier (-36%). Returning customers bring 91% of known-customer revenue. Part of the fall is an artefact: early in the data, an old customer can look new.
- **Late peak.** September to November brings 37% of the year. The UK is 82% of known-customer revenue across 37 countries.

![Monthly revenue by type of customer](results/monthly_revenue.png)

The data starts in December 2009, so everyone who ordered that month counts as first-time.

### Which customers to put first

| Method | Spend held by its top 10% (95% CI) | Points vs run rate (95% CI) | MAE | Total bias | Rank correlation |
|---|---|---|---|---|---|
| Run rate (baseline) | 60.5% (54.8% to 65.5%) | – | £349 | +3% | 0.50 |
| Same months last year | 52.7% (46.7% to 58.0%) | -7.8 (-11.1 to -5.3) | £436 | +17% | 0.34 |
| RFM segment average | 31.7% (25.1% to 39.8%) | -28.8 (-36.8 to -21.0) | £463 | -25% | 0.47 |
| BG/NBD + Gamma-Gamma | 60.7% (55.1% to 65.9%) | +0.3 (-0.5 to +1.1) | £347 | -5% | 0.52 |
| Gradient boosting | 60.7% (55.1% to 65.9%) | +0.3 (-0.7 to +1.3) | £313 | -27% | 0.52 |

![Spend held by the top 10 percent of customers under each method](results/value_models.png)

- **Last year's spend is enough for ranking.** Gradient boosting captures 60.7% and BG/NBD 60.7%, against 60.5% for the run rate. The interval of the boosting gain (-0.7 to +1.3 points) includes zero.
- **Boosting is better at amounts, with a catch.** Its average error is £313 per customer against £349, partly because it predicts low: its total is 27% under what customers spent.
- **Segments are too coarse for a short list.** Champions are more than 10% of customers, and a segment cannot say who comes first inside it. With room for 20% of customers the gap narrows (58% against 74%) but stays.

### What each segment is worth

| Segment | Customers | Days since last order | Orders | Net revenue |
|---|---|---|---|---|
| Champions | 951 (22%) | 12 | 10.7 | £5.26M (66%) |
| Loyal | 603 (14%) | 36 | 4.4 | £995K (13%) |
| New or promising | 535 (12%) | 16 | 1.5 | £255K (3%) |
| Needs attention | 471 (11%) | 50 | 1.4 | £234K (3%) |
| At risk | 387 (9%) | 134 | 4.3 | £603K (8%) |
| Lapsed | 1,346 (31%) | 205 | 1.3 | £585K (7%) |

The table below is a simple lifetime value: what customers in each segment on December 1, 2010 really spent in the following 12 months.

| Segment | Ordered again | Net spend per customer (95% CI) | Median | Margin at 40% (30% to 50%) | Break-even lift |
|---|---|---|---|---|---|
| Champions | 93% | £4,565 (£3,697 to £5,590) | £1,735 | £1,826 (£1,370 to £2,283) | 0.3 points |
| Loyal | 81% | £1,649 (£1,190 to £2,435) | £605 | £660 (£495 to £825) | 0.6 points |
| New or promising | 58% | £543 (£459 to £630) | £170 | £217 (£163 to £272) | 1.3 points |
| Needs attention | 55% | £434 (£360 to £515) | £111 | £174 (£130 to £217) | 1.6 points |
| At risk | 68% | £977 (£820 to £1,139) | £371 | £391 (£293 to £489) | 0.9 points |
| Lapsed | 38% | £261 (£220 to £314) | £0 | £104 (£78 to £131) | 1.8 points |

![RFM segments: size, revenue and spend over the next 12 months](results/rfm_segments.png)

- **At risk does not mean lost.** 387 customers hold £603K of last year's net revenue. In the earlier year 68% of that segment ordered again, with whatever marketing the shop did then. An offer to all of them would mostly pay for orders that were coming anyway.
- **The bar is still low.** Break-even lift is the rise in the share ordering again that pays for contacting everyone once at £5 each and a 40% margin: 0.9 points for At risk, 1.8 for Lapsed. It assumes that a customer won back this way spends like others in the segment who ordered again. Whether a campaign delivers it needs a holdout test. Margin and contact cost are assumptions, because the data has no costs.

### What a new customer becomes

![Cumulative net revenue per customer by months since first order](results/cohort_ltv.png)

3,288 customers first ordered in January to November 2010. Each brought **£1,506** net on average by month 12 (CI £1,377 to £1,681), but the median is £723: a few wholesalers carry the mean. 30% of the value arrives in the first month. 20% order again in the next month and 18% in month 12.

![Share of each cohort ordering again](results/cohort_retention.png)

The first row holds everyone who was already a customer when the data starts. They are worth £5,111 over the same period and are left out of the averages.

## What drives it

**Few customers carry the revenue.** The top 10% bring 60% of FY2011 net revenue and the top 20% bring 74%. Champions are 22% of customers and 66% of revenue. The catalogue is the opposite: the top 15 of 3,897 products make only 11%.

**Where the value model misses.** Error by segment for the top-ranked method, BG/NBD + Gamma-Gamma:

| Segment | Customer-quarters | Actual | Predicted | MAE | Bias |
|---|---|---|---|---|---|
| Champions | 3,027 | £1,307 | £1,178 | £742 | -10% |
| Loyal | 1,850 | £343 | £352 | £356 | +3% |
| At risk | 976 | £239 | £223 | £289 | -7% |
| New or promising | 1,452 | £210 | £234 | £284 | +12% |
| Needs attention | 1,396 | £118 | £155 | £190 | +31% |
| Lapsed | 4,207 | £89 | £99 | £146 | +12% |

Season drives the level. The run rate overshoots the spring quarter (+37%) and undershoots the autumn one (-25%), because it spreads a year evenly. That hurts forecasts of the total, not the ranking. 59% of customers spend nothing in a given quarter.

**Unusual weeks.** The dashboard flags a week that is 2.5 standard deviations from the mean of the 8 weeks before it: 9 of 103.

| Week starting | Revenue | Mean of prior 8 weeks | z-score | Trading days |
|---|---|---|---|---|
| 2010-05-31 | £107K | £157K | -3.3 | 5 |
| 2010-09-20 | £239K | £150K | +5.1 | 6 |
| 2010-09-27 | £306K | £160K | +4.0 | 6 |
| 2010-12-20 | £85K | £292K | -3.6 | 4 |
| 2010-12-27 | £0 | £276K | -3.0 | 0 |
| 2011-03-28 | £187K | £133K | +3.3 | 6 |
| 2011-04-25 | £83K | £144K | -3.0 | 4 |
| 2011-09-12 | £224K | £171K | +3.8 | 6 |
| 2011-09-19 | £329K | £176K | +6.7 | 6 |

![Weekly revenue with flagged weeks](results/weekly_anomalies.png)

Low flags fall in short trading weeks (bank holidays and the Christmas closure); most high ones are the start of the autumn season. The rule depends on its settings (6 to 16 flags across nine combinations) and has a blind spot: in the week of 2011-01-17 a single £77K order made up 37% of revenue and was cancelled, but the score was only +0.2 because the weeks before were volatile. The weekly mart therefore also stores the share of the largest order.

**Returns change the product list.** The fifth best seller was almost entirely returned:

| Product | Revenue | Returned | Net |
|---|---|---|---|
| Regency Cakestand 3 Tier | £168K | £9,593 | £159K |
| White Hanging Heart T-Light Holder | £102K | £6,621 | £96K |
| Party Bunting | £99K | £1,201 | £97K |
| Jumbo Bag Red Retrospot | £92K | £1,953 | £90K |
| Medium Ceramic Top Storage Jar | £81K | £77K | £3,969 |

## Query speed and indexes

The first version of this project ran on SQLite. The same queries on 1.0 million order lines, in memory:

| Query | DuckDB | SQLite |
|---|---|---|
| Monthly revenue from order lines | 5.5 ms | 724 ms |
| Top 15 products | 4.8 ms | 482 ms |
| Lines of one invoice, shuffled table, no index | 0.51 ms | 25 ms |
| Lines of one invoice, shuffled table, index | 0.23 ms | 0.02 ms |
| Lines of one invoice, table sorted by invoice, no index | 0.30 ms | – |

![Query times in DuckDB and SQLite](results/query_timing.png)

- **Totals:** DuckDB stores columns, so it reads only the ones a query needs and is at least 100 times faster. An index would not help, because every row is needed.
- **Lookups:** SQLite must read the whole table to find one invoice until it has an index, which makes it 1,180 times faster and quicker than DuckDB. A busy order screen would still want a row store.
- **In DuckDB, sorting does the job of an index.** It keeps the smallest and largest value of every block and skips blocks that cannot match. On a table sorted by invoice, a lookup takes about as long as on a shuffled table with an index (2.2 times faster than shuffled without one). The fact tables are therefore stored in order and the warehouse has no indexes.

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
