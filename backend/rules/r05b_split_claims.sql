-- name: R5_claims
-- title: Split purchase, expense claims
-- description: One employee's claims at the same merchant on the same day, each under the approval limit but together over it.
-- severity: high
-- requires: [expenses.employee_id, expenses.expense_date, expenses.merchant_raw]
-- exposure_expr: amount
WITH parts AS (
    SELECT claim_id, employee_id, expense_date, amount,
        coalesce(merchant_clean, merchant_raw) AS merchant,
        count(*) OVER day AS parts,
        sum(amount) OVER day AS day_total
    FROM expenses
    WHERE amount < $approval_limit
    WINDOW day AS (PARTITION BY employee_id, coalesce(merchant_clean, merchant_raw), expense_date)
)
SELECT claim_id AS txn_id, amount, employee_id, merchant, expense_date, parts, day_total
FROM parts
WHERE parts >= 2 AND day_total > $approval_limit
