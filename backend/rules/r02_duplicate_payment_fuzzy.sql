-- name: R2
-- title: Duplicate payment, fuzzy
-- description: Same amount to the same (or a near-identically named) vendor within the duplicate window, with invoice numbers that differ only in punctuation or case, e.g. INV-001 and INV001.
-- severity: high
-- requires: [gl_lines.vendor_id, gl_lines.invoice_number]
-- exposure_expr: amount
WITH invoices AS (
    SELECT *,
        regexp_replace(upper(invoice_number), '[^A-Z0-9]', '', 'g') AS invoice_key,
        lower(trim(coalesce(vendor_name, ''))) AS vendor_key
    FROM charges
    WHERE invoice_number IS NOT NULL
)
SELECT
    b.txn_id, b.amount, b.vendor_id, b.vendor_name, b.invoice_number, b.posting_date,
    a.txn_id AS matched_txn_id, a.invoice_number AS matched_invoice_number,
    a.vendor_name AS matched_vendor_name, a.posting_date AS matched_posting_date
FROM invoices a
JOIN invoices b
  ON a.invoice_key = b.invoice_key
 AND a.amount = b.amount
 AND a.invoice_number <> b.invoice_number
 AND abs(date_diff('day', a.posting_date, b.posting_date)) <= $duplicate_window_days
 AND (a.posting_date < b.posting_date OR (a.posting_date = b.posting_date AND a.txn_id < b.txn_id))
 AND (
        a.vendor_id = b.vendor_id
     OR (a.vendor_key <> '' AND jaro_winkler_similarity(a.vendor_key, b.vendor_key) >= 0.9)
 )
QUALIFY row_number() OVER (PARTITION BY b.txn_id ORDER BY a.posting_date, a.txn_id) = 1
