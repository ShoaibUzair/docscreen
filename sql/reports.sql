-- Ready-made questions to ask the data. Run them one at a time in the
-- BigQuery console, or with:  bq query --use_legacy_sql=false "<query>"
--
-- These use the default dataset name "invoice_ai". If you changed
-- BQ_DATASET in .env, replace "invoice_ai." below with your dataset name.

-- 1. Every invoice and where it stands.
SELECT invoice_id, supplier_name, invoice_date, due_date, total, currency, payment_status
FROM invoice_ai.invoice_status
ORDER BY due_date;

-- 2. What do I owe, and to whom?
SELECT supplier_name, currency, COUNT(*) AS open_invoices, SUM(amount_owed) AS amount_owed
FROM invoice_ai.invoice_status
WHERE payment_status != 'PAID'
GROUP BY supplier_name, currency
ORDER BY amount_owed DESC;

-- 3. What is overdue, and by how many days?
SELECT invoice_id, supplier_name, due_date, days_overdue, amount_owed, currency
FROM invoice_ai.invoice_status
WHERE payment_status = 'OVERDUE'
ORDER BY days_overdue DESC;

-- 4. Spend per supplier per month.
SELECT supplier_name, FORMAT_DATE('%Y-%m', invoice_date) AS month, currency, SUM(total) AS invoiced
FROM invoice_ai.invoice_status
GROUP BY supplier_name, month, currency
ORDER BY month, invoiced DESC;

-- 5. What do I buy most? (line items joined to their invoice and supplier)
SELECT s.supplier_name, l.description, SUM(l.quantity) AS quantity, SUM(l.amount) AS amount
FROM invoice_ai.invoice_line_items AS l
JOIN invoice_ai.invoices AS i USING (invoice_key)
JOIN invoice_ai.suppliers AS s USING (supplier_id)
GROUP BY s.supplier_name, l.description
ORDER BY amount DESC;

-- 6. Invoices whose line items do not add up. Check these by hand.
SELECT invoice_id, supplier_name, total, totals_check, gcs_uri
FROM invoice_ai.invoice_status
WHERE totals_check = 'MISMATCH';

-- 7. Payment history: every time an invoice was marked paid or unpaid.
SELECT i.invoice_id, p.status, p.changed_at
FROM invoice_ai.payment_status AS p
JOIN invoice_ai.invoices AS i USING (invoice_key)
ORDER BY p.changed_at;
