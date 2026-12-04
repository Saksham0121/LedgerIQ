-- name: R3
-- title: Duplicate expense claim
-- description: The same employee claimed the same amount at the same merchant on the same day twice. The later claim is flagged.
-- severity: high
-- requires: [expenses.employee_id, expenses.expense_date, expenses.merchant_raw]
-- exposure_expr: amount
WITH claims AS (
    SELECT *, coalesce(merchant_clean, merchant_raw) AS merchant FROM expenses
)
SELECT
    b.claim_id AS txn_id, b.amount, b.employee_id, b.merchant, b.expense_date, b.submit_date,
    a.claim_id AS matched_txn_id, a.submit_date AS matched_submit_date
FROM claims a
JOIN claims b
  ON a.employee_id = b.employee_id
 AND a.expense_date = b.expense_date
 AND a.amount = b.amount
 AND a.merchant = b.merchant
 AND a.claim_id < b.claim_id
QUALIFY row_number() OVER (PARTITION BY b.claim_id ORDER BY a.claim_id) = 1
