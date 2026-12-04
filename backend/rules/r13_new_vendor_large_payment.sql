-- name: R13
-- title: Large payment to a new vendor
-- description: A vendor set up less than new_vendor_days ago is paid more than 95% of all vendor payments.
-- severity: high
-- requires: [gl_lines.vendor_id, gl_lines.vendor_age_days]
-- exposure_expr: amount
WITH p95 AS (
    SELECT quantile_cont(amount, 0.95) AS amount FROM charges WHERE vendor_id IS NOT NULL
)
SELECT c.txn_id, c.amount, c.vendor_id, c.vendor_name, c.posting_date, c.vendor_age_days,
    p95.amount AS p95_payment
FROM charges c, p95
WHERE c.vendor_age_days BETWEEN 0 AND $new_vendor_days - 1
  AND c.amount > p95.amount
