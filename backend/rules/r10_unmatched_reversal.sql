-- name: R10
-- title: Reversal with no original
-- description: A negative entry on an expense account with no matching original posting (same account, vendor and amount) in the window before it.
-- severity: medium
-- requires: [gl_lines.account_type]
-- exposure_expr: -amount
SELECT r.txn_id, r.amount, r.gl_account, r.vendor_id, r.vendor_name, r.posting_date, r.description
FROM gl_lines r
WHERE r.amount < 0
  AND r.account_type = 'expense'
  AND NOT EXISTS (
    SELECT 1 FROM gl_lines o
    WHERE o.gl_account = r.gl_account
      AND o.vendor_id IS NOT DISTINCT FROM r.vendor_id
      AND o.amount = -r.amount
      AND o.posting_date BETWEEN r.posting_date - to_days($reversal_window_days) AND r.posting_date
  )
