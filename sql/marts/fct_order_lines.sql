-- One row per product line on a sale invoice.
SELECT CAST(invoice AS INTEGER) AS invoice, stock_code, quantity, unit_price, line_value
FROM {{ref.int_lines_classified}}
WHERE status = 'sale'
ORDER BY invoice
