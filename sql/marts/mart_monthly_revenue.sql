-- Monthly KPIs with month-over-month and year-over-year growth, and the first-time / returning split.
WITH sales AS (
    SELECT o.order_month,
           {{metric.revenue}}          AS revenue,
           {{metric.orders}}           AS orders,
           COUNT(DISTINCT o.customer_id) AS customers,
           {{metric.avg_order_value}}  AS avg_order_value,
           COALESCE(SUM(order_value) FILTER (WHERE c.cohort_month = o.order_month), 0)  AS new_revenue,
           COALESCE(SUM(order_value) FILTER (WHERE c.cohort_month <> o.order_month), 0) AS returning_revenue
    FROM {{ref.fct_orders}} o
    LEFT JOIN {{ref.dim_customer}} c USING (customer_id)
    WHERE fiscal_year IS NOT NULL
    GROUP BY o.order_month
),
returned AS (
    SELECT order_month, SUM(returned_value) AS returned_value FROM {{ref.fct_returns}} GROUP BY order_month
),
joined AS (SELECT s.*, COALESCE(r.returned_value, 0) AS returned_value FROM sales s LEFT JOIN returned r USING (order_month))
SELECT *,
       {{metric.return_rate}}                                    AS return_rate,
       {{metric.net_revenue}}                                    AS net_revenue,
       revenue / LAG(revenue, 1)  OVER (ORDER BY order_month) - 1 AS growth_mom,
       revenue / LAG(revenue, 12) OVER (ORDER BY order_month) - 1 AS growth_yoy
FROM joined
ORDER BY order_month
