-- How concentrated is FY2011 net revenue? Customers in deciles by what they spent after returns.
WITH deciles AS (
    SELECT customer_id, net_12m, NTILE(10) OVER (ORDER BY net_12m DESC, customer_id) AS decile
    FROM {{ref.mart_rfm_customers}}
    WHERE snapshot_date = DATE '{{data_end}}'
)
SELECT decile, COUNT(*) AS customers, MIN(net_12m) AS min_net_revenue, SUM(net_12m) AS net_revenue,
       SUM(net_12m) / SUM(SUM(net_12m)) OVER ()                               AS share,
       SUM(SUM(net_12m)) OVER (ORDER BY decile) / SUM(SUM(net_12m)) OVER ()   AS cumulative_share
FROM deciles
GROUP BY decile
ORDER BY decile
