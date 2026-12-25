-- One row per stock code, with its most common description (ties go to the alphabetically first).
WITH counted AS (
    SELECT stock_code, description, COUNT(*) AS n
    FROM {{ref.int_lines_classified}}
    WHERE status = 'sale'
    GROUP BY stock_code, description
)
SELECT stock_code, description
FROM counted
QUALIFY ROW_NUMBER() OVER (PARTITION BY stock_code ORDER BY n DESC, description) = 1
