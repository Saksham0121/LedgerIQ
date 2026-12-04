-- name: R12
-- title: Vendor matches an employee
-- description: Payment to a vendor that shares a bank account or address with an employee, a sign of a ghost vendor.
-- severity: high
-- requires: [gl_lines.vendor_id, vendors.vendor_id, employees.employee_id]
-- exposure_expr: amount
WITH matches AS (
    SELECT v.vendor_id, e.employee_id, e.name AS employee_name,
        CASE WHEN v.bank_account_hash = e.bank_account_hash THEN 'bank account' ELSE 'address' END
            AS matched_on
    FROM vendors v
    JOIN employees e
      ON v.bank_account_hash = e.bank_account_hash
      OR lower(trim(v.address)) = lower(trim(e.address))
    QUALIFY row_number() OVER (PARTITION BY v.vendor_id ORDER BY e.employee_id) = 1
)
SELECT c.txn_id, c.amount, c.vendor_id, c.vendor_name, c.posting_date, c.invoice_number,
    m.employee_id, m.employee_name, m.matched_on
FROM charges c
JOIN matches m USING (vendor_id)
