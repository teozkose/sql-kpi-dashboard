-- materialized: table
-- One row per workbook row: typed, renamed, and given a row number so later layers can count exactly.
SELECT ROW_NUMBER() OVER ()                            AS row_id,
       CAST(sheet AS INTEGER)                          AS sheet,
       CAST("Invoice" AS VARCHAR)                      AS invoice,
       CAST("StockCode" AS VARCHAR)                    AS stock_code,
       NULLIF(TRIM(CAST("Description" AS VARCHAR)), 'nan') AS description,
       CAST("Quantity" AS INTEGER)                     AS quantity,
       CAST("InvoiceDate" AS TIMESTAMP)                AS invoice_at,
       CAST("Price" AS DECIMAL(12, 3))                 AS unit_price,
       CAST("Customer ID" AS INTEGER)                  AS customer_id,
       CAST("Country" AS VARCHAR)                      AS country
FROM read_parquet('{{raw}}')
