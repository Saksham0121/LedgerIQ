-- name: R5
-- title: Split purchase
-- description: Several invoices from one vendor on the same day, each under the approval limit but together over it.
-- severity: high
-- requires: [gl_lines.vendor_id]
-- exposure_expr: amount
WITH parts AS (
    SELECT txn_id, vendor_id, vendor_name, posting_date, amount,
        count(*) OVER day AS parts,
        sum(amount) OVER day AS day_total
    FROM charges
    WHERE vendor_id IS NOT NULL AND amount < $approval_limit
    WINDOW day AS (PARTITION BY vendor_id, posting_date)
)
SELECT txn_id, amount, vendor_id, vendor_name, posting_date, parts, day_total
FROM parts
WHERE parts >= 2 AND day_total > $approval_limit
