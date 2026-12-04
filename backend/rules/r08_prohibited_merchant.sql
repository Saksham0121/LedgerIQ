-- name: R8
-- title: Personal or prohibited merchant
-- description: A claim at a merchant whose category the expense policy does not allow, such as streaming, gambling or a gym.
-- severity: high
-- requires: [expenses.merchant_category]
-- exposure_expr: amount
SELECT claim_id AS txn_id, amount, employee_id, expense_date, merchant_raw, merchant_clean,
    merchant_category
FROM expenses
WHERE list_contains($prohibited_categories, merchant_category)
