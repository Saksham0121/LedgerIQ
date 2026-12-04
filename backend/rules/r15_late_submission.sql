-- name: R15
-- title: Expense submitted late
-- description: A claim submitted more than late_submit_days after the expense date.
-- severity: low
-- requires: [expenses.submit_date]
-- exposure_expr: amount
SELECT claim_id AS txn_id, amount, employee_id, expense_date, submit_date, merchant_clean,
    date_diff('day', expense_date, submit_date) AS days_late
FROM expenses
WHERE date_diff('day', expense_date, submit_date) > $late_submit_days
