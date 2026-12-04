-- name: R11
-- title: Mileage over the daily cap
-- description: An employee claimed more kilometres in one day than the policy cap. The exposure is the share of the claim above the cap.
-- severity: medium
-- requires: [expenses.mileage_km]
-- exposure_expr: amount * (day_km - $mileage_daily_cap_km) / day_km
SELECT claim_id AS txn_id, amount, employee_id, expense_date, mileage_km,
    sum(mileage_km) OVER (PARTITION BY employee_id, expense_date) AS day_km
FROM expenses
WHERE mileage_km > 0
QUALIFY day_km > $mileage_daily_cap_km
