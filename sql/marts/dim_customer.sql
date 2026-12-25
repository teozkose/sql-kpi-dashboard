-- One row per known customer. The country is the one on their first order.
SELECT customer_id,
       MIN(invoice_at)                              AS first_order_at,
       strftime(MIN(invoice_at), '%Y-%m')           AS cohort_month,
       ARG_MIN(country, (invoice_at, row_id))       AS country
FROM {{ref.int_lines_classified}}
WHERE status = 'sale' AND customer_id IS NOT NULL
GROUP BY customer_id
