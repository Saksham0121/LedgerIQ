-- name: R9
-- title: Posted on a weekend, holiday or out of hours
-- description: A ledger entry posted on a Saturday, Sunday or company holiday, or outside business hours.
-- severity: low
-- requires: [gl_lines.posting_date]
-- exposure_expr: amount
SELECT txn_id, amount, vendor_id, vendor_name, posting_date, posting_time, created_by,
    CASE
        WHEN posting_date IN (SELECT day FROM holidays) THEN 'holiday'
        WHEN dayofweek(posting_date) IN (0, 6) THEN 'weekend'
        ELSE 'out of hours'
    END AS reason
FROM charges
WHERE posting_date IN (SELECT day FROM holidays)
   OR dayofweek(posting_date) IN (0, 6)
   OR hour(posting_time) < ($business_hours)[1]
   OR hour(posting_time) >= ($business_hours)[2]
