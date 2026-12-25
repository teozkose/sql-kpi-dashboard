-- What was known about each customer on each snapshot date, and what they did next.
-- Every feature uses rows strictly before the snapshot; every outcome uses rows on or after it. Outcomes
-- are NULL when the data ends before the window does. "Net" means sales minus returns.
WITH snapshots AS (
    SELECT UNNEST([{{snapshot_dates}}]) AS snapshot_date
),
windows AS (
    SELECT snapshot_date,
           snapshot_date - INTERVAL {{lookback_months}} MONTH                               AS lookback_start,
           snapshot_date - INTERVAL {{horizon_months}} MONTH                                AS recent_start,
           snapshot_date - INTERVAL 12 MONTH + INTERVAL {{horizon_months}} MONTH            AS same_season_end,
           snapshot_date + INTERVAL {{horizon_months}} MONTH                                AS horizon_end,
           snapshot_date + INTERVAL 12 MONTH                                                AS year_end
    FROM snapshots
),
sales AS (
    SELECT w.snapshot_date, o.customer_id,
           MIN(order_date) FILTER (WHERE order_at < w.snapshot_date)                         AS first_order_date,
           MAX(order_date) FILTER (WHERE order_at < w.snapshot_date)                         AS last_order_date,
           COUNT(DISTINCT order_date) FILTER (WHERE order_at < w.snapshot_date)              AS order_days,
           COUNT(*) FILTER (WHERE order_at < w.snapshot_date AND order_at >= lookback_start) AS orders_12m,
           COUNT(*) FILTER (WHERE order_at < w.snapshot_date AND order_at >= recent_start)   AS orders_recent,
           SUM(order_value) FILTER (WHERE order_at < w.snapshot_date)                        AS sales_all,
           SUM(order_value) FILTER (WHERE order_at < w.snapshot_date AND order_at >= lookback_start) AS sales_12m,
           SUM(order_value) FILTER (WHERE order_at < w.snapshot_date AND order_at >= recent_start)   AS sales_recent,
           SUM(order_value) FILTER (WHERE order_at >= w.snapshot_date - INTERVAL 12 MONTH
                                      AND order_at < same_season_end)                        AS sales_same_season,
           MAX(products) FILTER (WHERE order_at < w.snapshot_date AND order_at >= lookback_start) AS widest_order,
           COUNT(*) FILTER (WHERE order_at >= w.snapshot_date AND order_at < horizon_end)    AS orders_next,
           SUM(order_value) FILTER (WHERE order_at >= w.snapshot_date AND order_at < horizon_end) AS sales_next,
           COUNT(*) FILTER (WHERE order_at >= w.snapshot_date AND order_at < year_end)       AS orders_next_12m,
           SUM(order_value) FILTER (WHERE order_at >= w.snapshot_date AND order_at < year_end) AS sales_next_12m
    FROM {{ref.fct_orders}} o CROSS JOIN windows w
    WHERE o.customer_id IS NOT NULL
    GROUP BY ALL
),
returned AS (
    SELECT w.snapshot_date, r.customer_id,
           SUM(returned_value) FILTER (WHERE return_date < w.snapshot_date)                  AS returns_all,
           SUM(returned_value) FILTER (WHERE return_date < w.snapshot_date AND return_date >= lookback_start) AS returns_12m,
           SUM(returned_value) FILTER (WHERE return_date >= w.snapshot_date AND return_date < horizon_end) AS returns_next,
           SUM(returned_value) FILTER (WHERE return_date >= w.snapshot_date AND return_date < year_end) AS returns_next_12m
    FROM {{ref.fct_returns}} r CROSS JOIN windows w
    WHERE r.customer_id IS NOT NULL
    GROUP BY ALL
)
SELECT CAST(s.snapshot_date AS DATE)                                       AS snapshot_date,
       s.customer_id,
       date_diff('day', s.first_order_date, CAST(s.snapshot_date AS DATE)) AS tenure_days,
       date_diff('day', s.last_order_date, CAST(s.snapshot_date AS DATE))  AS recency_days,
       s.order_days, s.orders_12m, s.orders_recent, s.widest_order,
       s.sales_all - COALESCE(r.returns_all, 0)                            AS net_all,
       COALESCE(s.sales_12m, 0) - COALESCE(r.returns_12m, 0)               AS net_12m,
       COALESCE(s.sales_12m, 0)                                            AS sales_12m,
       COALESCE(s.sales_recent, 0)                                         AS sales_recent,
       COALESCE(s.sales_same_season, 0)                                    AS sales_same_season,
       COALESCE(r.returns_12m, 0)                                          AS returns_12m,
       CASE WHEN w.horizon_end <= DATE '{{data_end}}' THEN s.orders_next END AS orders_next,
       CASE WHEN w.horizon_end <= DATE '{{data_end}}'
            THEN COALESCE(s.sales_next, 0) - COALESCE(r.returns_next, 0) END AS net_next,
       CASE WHEN w.year_end <= DATE '{{data_end}}' THEN s.orders_next_12m END AS orders_next_12m,
       CASE WHEN w.year_end <= DATE '{{data_end}}'
            THEN COALESCE(s.sales_next_12m, 0) - COALESCE(r.returns_next_12m, 0) END AS net_next_12m
FROM sales s
JOIN windows w USING (snapshot_date)
LEFT JOIN returned r USING (snapshot_date, customer_id)
WHERE s.first_order_date IS NOT NULL
