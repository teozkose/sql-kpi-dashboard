-- Share of each first-order cohort that orders again N months later.
WITH activity AS (
    SELECT DISTINCT o.customer_id, c.cohort_month,
           date_diff('month', date_trunc('month', c.first_order_at), date_trunc('month', o.order_at)) AS months_since
    FROM {{ref.fct_orders}} o
    JOIN {{ref.dim_customer}} c USING (customer_id)
    WHERE o.fiscal_year IS NOT NULL
),
counted AS (
    SELECT cohort_month, months_since, COUNT(*) AS active_customers FROM activity GROUP BY ALL
),
sized AS (
    SELECT *, FIRST_VALUE(active_customers) OVER (PARTITION BY cohort_month ORDER BY months_since) AS cohort_size
    FROM counted
)
SELECT cohort_month, cohort_size, months_since, active_customers, {{metric.retention_rate}} AS retention
FROM sized
ORDER BY cohort_month, months_since
