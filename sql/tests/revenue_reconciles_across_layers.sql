-- Order headers, order lines and the classified lines must hold the same revenue to the penny.
SELECT * FROM (SELECT (SELECT SUM(order_value) FROM {{ref.fct_orders}}) AS orders,
                      (SELECT SUM(line_value) FROM {{ref.fct_order_lines}}) AS lines,
                      (SELECT SUM(line_value) FROM {{ref.int_lines_classified}} WHERE status = 'sale') AS classified)
WHERE orders <> lines OR lines <> classified
