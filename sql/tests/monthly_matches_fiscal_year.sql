-- The monthly mart must add up to the yearly KPI mart.
SELECT * FROM (SELECT (SELECT SUM(revenue) FROM {{ref.mart_monthly_revenue}}) AS monthly,
                      (SELECT SUM(revenue) FROM {{ref.mart_kpi_summary}}) AS yearly)
WHERE monthly <> yearly
