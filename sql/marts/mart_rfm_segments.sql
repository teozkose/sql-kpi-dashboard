-- Segment sizes and value on each snapshot, with what the segment went on to spend where that is known.
SELECT snapshot_date, segment,
       COUNT(*)                                                                  AS customers,
       COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY snapshot_date)                AS customer_share,
       AVG(recency_days)                                                         AS avg_recency_days,
       AVG(orders_12m)                                                           AS avg_orders,
       AVG(net_12m)                                                              AS avg_net_revenue,
       SUM(net_12m)                                                              AS net_revenue,
       SUM(net_12m) / SUM(SUM(net_12m)) OVER (PARTITION BY snapshot_date)        AS net_revenue_share,
       AVG(CAST(orders_next_12m > 0 AS INTEGER))                                 AS active_next_12m,
       AVG(net_next_12m)                                                         AS avg_net_next_12m
FROM {{ref.mart_rfm_customers}}
GROUP BY snapshot_date, segment
ORDER BY snapshot_date, segment
