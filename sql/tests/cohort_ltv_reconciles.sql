-- The last cumulative value of every cohort must add up to all known-customer net revenue.
SELECT * FROM (
    SELECT (SELECT SUM(net_revenue) FROM {{ref.mart_cohort_ltv}}) AS ltv,
           (SELECT SUM(order_value) FROM {{ref.fct_orders}} WHERE customer_id IS NOT NULL AND fiscal_year IS NOT NULL)
         - (SELECT SUM(returned_value) FROM {{ref.fct_returns}} r JOIN {{ref.dim_customer}} c USING (customer_id)
            WHERE fiscal_year IS NOT NULL AND c.first_order_at < DATE '{{data_end}}') AS facts)
WHERE ABS(ltv - facts) > 0.01
