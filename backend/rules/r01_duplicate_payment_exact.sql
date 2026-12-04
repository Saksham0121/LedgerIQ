-- name: R1
-- title: Duplicate payment, exact
-- description: The same vendor billed the same amount under the same invoice number more than once. The later posting is flagged.
-- severity: high
-- requires: [gl_lines.vendor_id, gl_lines.invoice_number]
-- exposure_expr: amount
SELECT
    b.txn_id, b.amount, b.vendor_id, b.vendor_name, b.invoice_number, b.posting_date,
    a.txn_id AS matched_txn_id, a.posting_date AS matched_posting_date
FROM charges a
JOIN charges b
  ON a.vendor_id = b.vendor_id
 AND a.invoice_number = b.invoice_number
 AND a.amount = b.amount
 AND (a.posting_date < b.posting_date OR (a.posting_date = b.posting_date AND a.txn_id < b.txn_id))
QUALIFY row_number() OVER (PARTITION BY b.txn_id ORDER BY a.posting_date, a.txn_id) = 1
