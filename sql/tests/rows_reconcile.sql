-- Every raw row must come out of the classification exactly once.
SELECT * FROM (SELECT (SELECT COUNT(*) FROM {{ref.stg_invoice_lines}}) AS staged,
                      (SELECT COUNT(*) FROM {{ref.int_lines_classified}}) AS classified)
WHERE staged <> classified
