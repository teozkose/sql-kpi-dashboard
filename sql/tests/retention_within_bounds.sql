-- Retention is a share, and month 0 is always everyone.
SELECT * FROM {{ref.mart_cohort_retention}}
WHERE retention NOT BETWEEN 0 AND 1 OR (months_since = 0 AND retention <> 1)
