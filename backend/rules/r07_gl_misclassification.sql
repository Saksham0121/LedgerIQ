-- name: R7
-- title: Expense booked to the wrong account
-- description: The merchant's category is not one the chart of accounts expects for the account the claim was booked to.
-- severity: medium
-- requires: [expenses.merchant_category, expenses.gl_account, expenses.expected_categories]
-- exposure_expr: amount
SELECT claim_id AS txn_id, amount, employee_id, expense_date, merchant_clean, merchant_category,
    gl_account, expected_categories
FROM expenses
WHERE merchant_category IS NOT NULL
  AND merchant_category <> 'unknown'
  AND len(expected_categories) > 0
  AND NOT list_contains(expected_categories, merchant_category)
