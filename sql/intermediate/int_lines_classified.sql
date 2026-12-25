-- Every staged row gets exactly one status: the first cleaning rule it breaks, or 'sale' / 'return'.
-- The statuses therefore add up to the raw row count (checked in sql/tests).
WITH numbered AS (
    SELECT *,
           ROW_NUMBER() OVER (
               PARTITION BY invoice, stock_code, description, quantity, invoice_at, unit_price, customer_id, country
               ORDER BY sheet, row_id)                                   AS copy_no,
           MIN(sheet) OVER (
               PARTITION BY invoice, stock_code, description, quantity, invoice_at, unit_price, customer_id, country
           )                                                             AS first_sheet
    FROM {{ref.stg_invoice_lines}}
)
SELECT row_id, invoice, stock_code, description, quantity, invoice_at, unit_price, customer_id, country,
       strftime(invoice_at, '%Y-%m')                                     AS order_month,
       CAST(quantity * unit_price AS DECIMAL(14, 2))                     AS line_value,
       CASE
           WHEN copy_no > 1 AND sheet > first_sheet                      THEN 'duplicate: sheet overlap'
           WHEN copy_no > 1                                              THEN 'duplicate: repeated line'
           WHEN NOT regexp_matches(stock_code, '^\d{5}')                 THEN 'not a product'
           WHEN starts_with(invoice, 'C') AND quantity < 0               THEN 'return'
           WHEN starts_with(invoice, 'C')                                THEN 'bad quantity or price'
           WHEN quantity > 0 AND unit_price > 0                          THEN 'sale'
           ELSE 'bad quantity or price'
       END                                                               AS status
FROM numbered
