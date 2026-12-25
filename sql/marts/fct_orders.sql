-- One row per sale invoice, with its totals. Sorted by date so DuckDB can skip blocks on date filters.
SELECT CAST(invoice AS INTEGER)                             AS invoice,
       MIN(invoice_at)                                      AS order_at,
       CAST(MIN(invoice_at) AS DATE)                        AS order_date,
       strftime(MIN(invoice_at), '%Y-%m')                   AS order_month,
       CASE WHEN MIN(invoice_at) >= DATE '{{data_end}}'      THEN NULL
            WHEN MIN(invoice_at) >= DATE '{{fy_start}}'      THEN 'FY2011'
            WHEN MIN(invoice_at) >= DATE '{{fy_prev_start}}' THEN 'FY2010' END AS fiscal_year,
       MIN(customer_id)                                     AS customer_id,
       SUM(line_value)                                      AS order_value,
       SUM(quantity)                                        AS units,
       COUNT(DISTINCT stock_code)                           AS products
FROM {{ref.int_lines_classified}}
WHERE status = 'sale'
GROUP BY invoice
ORDER BY order_at, invoice
