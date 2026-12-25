-- An invoice with two customer ids would make the order header pick one of them silently.
SELECT invoice FROM {{ref.int_lines_classified}} WHERE status = 'sale'
GROUP BY invoice HAVING COUNT(DISTINCT customer_id) > 1
