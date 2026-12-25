-- Headline KPIs for the two full trading years.
WITH sales AS (
    SELECT fiscal_year,
           {{metric.revenue}}              AS revenue,
           {{metric.orders}}               AS orders,
           {{metric.customers}}            AS customers,
           {{metric.avg_order_value}}      AS avg_order_value,
           {{metric.revenue_per_customer}} AS revenue_per_customer,
           {{metric.orders_per_customer}}  AS orders_per_customer,
           {{metric.guest_revenue_share}}  AS guest_revenue_share
    FROM {{ref.fct_orders}}
    WHERE fiscal_year IS NOT NULL
    GROUP BY fiscal_year
),
returned AS (
    SELECT fiscal_year, SUM(returned_value) AS returned_value FROM {{ref.fct_returns}} GROUP BY fiscal_year
),
joined AS (SELECT s.*, COALESCE(r.returned_value, 0) AS returned_value FROM sales s LEFT JOIN returned r USING (fiscal_year))
SELECT *, {{metric.return_rate}} AS return_rate, {{metric.net_revenue}} AS net_revenue
FROM joined
ORDER BY fiscal_year
