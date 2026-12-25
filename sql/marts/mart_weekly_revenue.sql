-- Weekly revenue with a rolling z-score. The mean and standard deviation come from the weeks BEFORE the
-- one being tested, so a spike cannot hide itself. Weeks cut short by the data window are dropped.
WITH weekly AS (
    SELECT CAST(date_trunc('week', order_at) AS DATE) AS week_start,
           {{metric.revenue}}                         AS revenue,
           {{metric.orders}}                          AS orders,
           COUNT(DISTINCT order_date)                 AS trading_days,
           MAX(order_value)                           AS largest_order,
           ARG_MAX(invoice, order_value)              AS largest_invoice
    FROM {{ref.fct_orders}}
    GROUP BY 1
    HAVING week_start >= DATE '{{fy_prev_start}}' AND week_start + 7 <= DATE '{{data_end}}'
),
calendar AS (   -- every week, including the ones when the shop was closed
    SELECT CAST(UNNEST(generate_series(MIN(week_start), MAX(week_start), INTERVAL 7 DAY)) AS DATE) AS week_start
    FROM weekly
),
filled AS (
    SELECT c.week_start, COALESCE(w.revenue, 0) AS revenue, COALESCE(w.orders, 0) AS orders,
           COALESCE(w.trading_days, 0) AS trading_days, w.largest_order, w.largest_invoice
    FROM calendar c LEFT JOIN weekly w USING (week_start)
),
rolling AS (
    SELECT *,
           COUNT(*)            OVER prior AS prior_weeks,
           AVG(revenue)        OVER prior AS prior_mean,
           STDDEV_SAMP(revenue) OVER prior AS prior_sd
    FROM filled
    WINDOW prior AS (ORDER BY week_start ROWS BETWEEN {{anomaly_window}} PRECEDING AND 1 PRECEDING)
)
SELECT *,
       largest_order / NULLIF(revenue, 0) AS largest_order_share,
       CASE WHEN prior_weeks = {{anomaly_window}} THEN (revenue - prior_mean) / NULLIF(prior_sd, 0) END AS z_score,
       COALESCE(prior_weeks = {{anomaly_window}}
                AND ABS((revenue - prior_mean) / NULLIF(prior_sd, 0)) >= {{anomaly_z}}, FALSE)         AS is_anomaly
FROM rolling
ORDER BY week_start
