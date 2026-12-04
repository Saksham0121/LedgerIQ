-- name: R14
-- title: Self-approved entry
-- description: The same person created and approved the ledger entry.
-- severity: high
-- requires: [gl_lines.created_by, gl_lines.approved_by]
-- exposure_expr: amount
SELECT txn_id, amount, vendor_id, vendor_name, posting_date, created_by, approved_by
FROM charges
WHERE lower(trim(created_by)) = lower(trim(approved_by))
