-- One row per cancelled line. returned_value is positive.
SELECT invoice, CAST(invoice_at AS DATE) AS return_date, order_month,
       CASE WHEN invoice_at >= DATE '{{data_end}}'      THEN NULL
            WHEN invoice_at >= DATE '{{fy_start}}'      THEN 'FY2011'
            WHEN invoice_at >= DATE '{{fy_prev_start}}' THEN 'FY2010' END AS fiscal_year,
       customer_id, stock_code, quantity, -line_value AS returned_value
FROM {{ref.int_lines_classified}}
WHERE status = 'return'
