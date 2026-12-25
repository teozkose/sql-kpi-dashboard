-- RFM scores and segments on every snapshot date, for customers who ordered in the 12 months before it.
-- Scores come from PERCENT_RANK, so tied customers always share a score. NTILE would split the many
-- one-order customers across several scores in arbitrary order.
WITH scored AS (
    SELECT *,
           LEAST(5, 1 + CAST(FLOOR(5 * PERCENT_RANK() OVER (PARTITION BY snapshot_date ORDER BY recency_days DESC)) AS INTEGER)) AS r_score,
           LEAST(5, 1 + CAST(FLOOR(5 * PERCENT_RANK() OVER (PARTITION BY snapshot_date ORDER BY orders_12m)) AS INTEGER))        AS f_score,
           LEAST(5, 1 + CAST(FLOOR(5 * PERCENT_RANK() OVER (PARTITION BY snapshot_date ORDER BY net_12m)) AS INTEGER))           AS m_score
    FROM {{ref.int_customer_snapshots}}
    WHERE orders_12m > 0
)
SELECT *,
       CASE WHEN r_score >= 4 AND f_score >= 4 THEN 'Champions'
            WHEN r_score >= 3 AND f_score >= 3 THEN 'Loyal'
            WHEN r_score >= 4                  THEN 'New or promising'
            WHEN r_score <= 2 AND f_score >= 3 THEN 'At risk'
            WHEN r_score = 3                   THEN 'Needs attention'
            ELSE                                    'Lapsed' END AS segment
FROM scored
