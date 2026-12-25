-- FY2011 KPIs by customer country (known customers only), largest first.
SELECT c.country,
       {{metric.customers}}                               AS customers,
       {{metric.orders}}                                  AS orders,
       {{metric.revenue}}                                 AS revenue,
       {{metric.avg_order_value}}                         AS avg_order_value,
       SUM(order_value) / SUM(SUM(order_value)) OVER ()   AS share
FROM {{ref.fct_orders}} o
JOIN {{ref.dim_customer}} c USING (customer_id)
WHERE o.fiscal_year = 'FY2011'
GROUP BY c.country
ORDER BY revenue DESC, c.country
