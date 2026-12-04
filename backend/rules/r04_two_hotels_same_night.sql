-- name: R4
-- title: Two hotels, same night
-- description: One employee claimed stays at two different lodging merchants for the same night.
-- severity: medium
-- requires: [expenses.employee_id, expenses.expense_date, expenses.merchant_category]
-- exposure_expr: amount
WITH stays AS (
    SELECT *, coalesce(merchant_clean, merchant_raw) AS merchant
    FROM expenses
    WHERE merchant_category = 'lodging'
)
SELECT
    b.claim_id AS txn_id, b.amount, b.employee_id, b.expense_date, b.merchant, b.city,
    a.claim_id AS matched_txn_id, a.merchant AS matched_merchant, a.city AS matched_city
FROM stays a
JOIN stays b
  ON a.employee_id = b.employee_id
 AND a.expense_date = b.expense_date
 AND a.merchant <> b.merchant
 AND a.claim_id < b.claim_id
QUALIFY row_number() OVER (PARTITION BY b.claim_id ORDER BY a.claim_id) = 1
