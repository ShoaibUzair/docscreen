-- One row per invoice with its supplier and its current payment status.
-- {dataset} is filled in by setup_bigquery.py (for example my-project.invoice_ai).
--
-- To change what counts as overdue (for example a 7-day grace period),
-- edit the CASE below and run setup_bigquery.py again.
--
-- payment_status is a log: every click adds a row. The latest row for an
-- invoice is its current status, and an invoice with no rows is unpaid.

CREATE OR REPLACE VIEW `{dataset}.invoice_status` AS
WITH latest_status AS (
  SELECT invoice_key, status, changed_at
  FROM `{dataset}.payment_status`
  WHERE TRUE
  QUALIFY ROW_NUMBER() OVER (PARTITION BY invoice_key ORDER BY changed_at DESC) = 1
)
SELECT
  i.invoice_key,
  i.invoice_id,
  s.supplier_id,
  s.supplier_name,
  i.invoice_date,
  i.due_date,
  i.currency,
  i.total,
  CASE
    WHEN l.status = 'PAID' THEN 'PAID'
    WHEN i.due_date < CURRENT_DATE() THEN 'OVERDUE'
    ELSE 'UNPAID'
  END AS payment_status,
  IF(l.status = 'PAID', l.changed_at, NULL) AS paid_at,
  IF(l.status = 'PAID', 0, i.total) AS amount_owed,
  IF(l.status = 'PAID' OR i.due_date >= CURRENT_DATE(), NULL,
     DATE_DIFF(CURRENT_DATE(), i.due_date, DAY)) AS days_overdue,
  i.totals_check,
  i.gcs_uri
FROM `{dataset}.invoices` AS i
LEFT JOIN `{dataset}.suppliers` AS s USING (supplier_id)
LEFT JOIN latest_status AS l USING (invoice_key);
