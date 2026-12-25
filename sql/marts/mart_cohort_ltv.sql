-- Cumulative net revenue (sales minus returns) per acquired customer, by months since the first order.
-- The month grid is complete, so a month without orders carries the previous total forward.
WITH flows AS (
    SELECT customer_id, date_trunc('month', order_at) AS month, order_value AS amount
    FROM {{ref.fct_orders}} WHERE customer_id IS NOT NULL AND fiscal_year IS NOT NULL
    UNION ALL
    SELECT customer_id, date_trunc('month', return_date), -returned_value
    FROM {{ref.fct_returns}} WHERE customer_id IS NOT NULL AND fiscal_year IS NOT NULL
),
cohorts AS (
    SELECT cohort_month, date_trunc('month', MIN(first_order_at)) AS start_month, COUNT(*) AS cohort_size
    FROM {{ref.dim_customer}}
    WHERE first_order_at < DATE '{{data_end}}'
    GROUP BY cohort_month
),
grid AS (
    SELECT cohort_month, cohort_size, start_month, CAST(UNNEST(range(0, date_diff('month', start_month, DATE '{{data_end}}'))) AS INTEGER) AS months_since
    FROM cohorts
),
monthly AS (
    SELECT c.cohort_month,
           GREATEST(date_diff('month', date_trunc('month', c.first_order_at), f.month), 0) AS months_since,
           SUM(f.amount) AS net_revenue
    FROM flows f JOIN {{ref.dim_customer}} c USING (customer_id)
    GROUP BY ALL
),
running AS (
    SELECT g.cohort_month, g.cohort_size, g.months_since, COALESCE(m.net_revenue, 0) AS net_revenue,
           SUM(COALESCE(m.net_revenue, 0)) OVER (PARTITION BY g.cohort_month ORDER BY g.months_since) AS cumulative_net_revenue
    FROM grid g LEFT JOIN monthly m USING (cohort_month, months_since)
)
SELECT *, {{metric.cumulative_ltv}} AS cumulative_ltv
FROM running
ORDER BY cohort_month, months_since
