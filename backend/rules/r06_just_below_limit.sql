-- name: R6
-- title: Just below the approval limit
-- description: An invoice priced just under the approval limit (within just_below_pct of it), a common way to dodge sign-off.
-- severity: medium
-- requires: [gl_lines.amount]
-- exposure_expr: amount
SELECT txn_id, amount, vendor_id, vendor_name, posting_date, invoice_number,
    $approval_limit - amount AS below_limit_by
FROM charges
WHERE amount >= $approval_limit * (1 - $just_below_pct)
  AND amount < $approval_limit
