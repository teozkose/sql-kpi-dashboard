-- Every product's FY2011 revenue, returns, rank, share and running share.
WITH sold AS (
    SELECT l.stock_code, SUM(l.line_value) AS revenue, SUM(l.quantity) AS units, COUNT(DISTINCT l.invoice) AS orders
    FROM {{ref.fct_order_lines}} l JOIN {{ref.fct_orders}} o USING (invoice)
    WHERE o.fiscal_year = 'FY2011'
    GROUP BY l.stock_code
),
returned AS (
    SELECT stock_code, SUM(returned_value) AS returned_value
    FROM {{ref.fct_returns}} WHERE fiscal_year = 'FY2011' GROUP BY stock_code
)
SELECT ROW_NUMBER() OVER by_revenue             AS revenue_rank,
       s.stock_code, p.description, s.revenue, s.units, s.orders,
       COALESCE(r.returned_value, 0)            AS returned_value,
       s.revenue / SUM(s.revenue) OVER ()       AS share,
       SUM(s.revenue) OVER (by_revenue ROWS UNBOUNDED PRECEDING) / SUM(s.revenue) OVER () AS cumulative_share
FROM sold s
JOIN {{ref.dim_product}} p USING (stock_code)
LEFT JOIN returned r USING (stock_code)
WINDOW by_revenue AS (ORDER BY s.revenue DESC, s.stock_code)
ORDER BY revenue_rank
