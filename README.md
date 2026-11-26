# DocScreen

**Turn invoices into a queryable data model on Google Cloud.**

Upload an invoice as a PDF, scan or photo. DocScreen keeps the original in Cloud Storage, reads it with Document AI, checks that the line items add up, and loads it into a small BigQuery data model. Then you can ask, in SQL, what you owe, to whom, and what is overdue.

Built with Python, Cloud Storage, Document AI, BigQuery and Streamlit.

![Architecture](docs/architecture.png)

## What it does

1. **Store.** The file is saved to Cloud Storage under a fingerprint of its content, the `invoice_key`.
2. **Extract.** Google's pretrained Invoice Parser reads it. No model training is involved.
3. **Keep the raw answer.** Document AI's answer is saved to Cloud Storage as JSON. A file that was read before is never sent to Document AI again.
4. **Parse, check and load.** The answer becomes a clean header and line items. If the line amounts differ from the subtotal by more than one cent, the invoice is flagged. The supplier, the invoice and its lines are loaded into BigQuery.
5. **Track payment.** On the web page you mark an invoice paid or unpaid. Reporting is done in SQL.

## Data model

![Data model](docs/data_model.png)

| Table | One row per | Filled by |
|---|---|---|
| `suppliers` | Supplier | Extraction. A supplier is inserted only the first time it is seen. |
| `invoices` | Invoice | Extraction. Links to its supplier and to its file in Cloud Storage. |
| `invoice_line_items` | Product line | Extraction. |
| `payment_status` | Click on "Mark paid" or "Mark unpaid" | You, on the web page. |
| `invoice_status` (view) | Invoice | Joins the tables and labels each invoice PAID, UNPAID or OVERDUE. |

### Design decisions

- **A file fingerprint as the key.** `invoice_key` is a hash of the file content. The printed invoice number is not used as the key because two suppliers can issue the same number, and because it is read by AI and could be misread.
- **Safe to rerun.** Saving the same invoice again replaces its rows, and a supplier is added with a `MERGE` only if it is new. Running anything twice never creates duplicates.
- **Payment status is an append-only log.** Each click adds a row and the latest row wins. This keeps what the document says separate from what the user did, keeps a history, and means reprocessing an invoice can never wipe its paid status.
- **Rebuildable from the raw layer.** The original files and Document AI's answers stay in Cloud Storage, so `python reprocess.py` rebuilds every table after a code or schema change, at no Document AI cost.
- **Normalized.** The supplier is stored once on the invoice, not on every line. A line reaches its supplier through its invoice.

## Example questions

Seven ready-made queries are in [`sql/reports.sql`](sql/reports.sql). For example, what do I owe and to whom:

```sql
SELECT supplier_name, currency, COUNT(*) AS open_invoices, SUM(amount_owed) AS amount_owed
FROM invoice_ai.invoice_status
WHERE payment_status != 'PAID'
GROUP BY supplier_name, currency
ORDER BY amount_owed DESC;
```

And every product line next to its invoice and supplier:

```sql
SELECT s.supplier_name, i.invoice_id, l.line_number, l.description, l.quantity, l.amount
FROM invoice_ai.invoice_line_items AS l
JOIN invoice_ai.invoices AS i USING (invoice_key)
JOIN invoice_ai.suppliers AS s USING (supplier_id)
ORDER BY i.invoice_id, l.line_number;
```

## Try it with the samples

The `samples` folder has five invented invoices that show each feature:

| File | What it shows |
|---|---|
| `invoice_001.pdf` | A normal invoice. Its due date has passed, so it shows as OVERDUE. |
| `invoice_002.pdf` | Five lines, no tax. |
| `invoice_003.pdf` | A different currency (PKR). |
| `invoice_004_wrong_subtotal.pdf` | The printed subtotal is wrong on purpose, so the totals check fails. |
| `invoice_005.pdf` | Same supplier as `invoice_001`, so one supplier has two invoices. |

`samples/expected.json` lists the correct values for each file. Run any sample twice to see the saved answer reused instead of a second Document AI call.

## Project layout

| File | Job |
|---|---|
| `invoice_ai/pipeline.py` | The whole flow for one invoice, in order. **Start reading here.** |
| `invoice_ai/storage.py` | Cloud Storage: save originals and Document AI answers, read them back. |
| `invoice_ai/extract.py` | Calls Document AI. The only file that talks to it. |
| `invoice_ai/parse.py` | Turns the answer into header, line items, supplier id and the totals check. |
| `invoice_ai/store.py` | BigQuery: table layouts, saving an invoice, marking paid or unpaid. |
| `invoice_ai/config.py` | Reads settings from `.env`. |
| `sql/invoice_status_view.sql` | The status view. |
| `sql/reports.sql` | Ready-made report queries. |
| `setup_bigquery.py` | Creates the dataset, tables and view. Run once. |
| `cli.py` | Processes one invoice from the command line. |
| `app.py` | The web page: upload, and mark paid or unpaid. |
| `reprocess.py` | Rebuilds the tables from Cloud Storage. |
| `tests/` | 29 tests. They run offline, need no Google account and cost nothing. |
| `make_samples.py` | Creates the sample invoices. |

## Setup

You need Python 3.11 or newer, the [gcloud CLI](https://cloud.google.com/sdk/docs/install), and a Google Cloud project with billing enabled. The commands below are for Windows PowerShell. On macOS or Linux, activate the environment with `source .venv/bin/activate` and use `/` in paths.

**1. Install**

```powershell
git clone https://github.com/ShoaibUzair/docscreen.git
cd docscreen
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m pytest
```

The last command should report 29 passed. Nothing so far has touched Google Cloud.

**2. Log in and enable the services**

Replace `YOUR_PROJECT_ID` with your own project ID.

```powershell
gcloud auth login
gcloud auth application-default login
gcloud auth application-default set-quota-project YOUR_PROJECT_ID
gcloud config set project YOUR_PROJECT_ID
gcloud services enable documentai.googleapis.com bigquery.googleapis.com storage.googleapis.com
```

There are two logins because the `gcloud` commands you type and the Python code each keep their own. When the browser asks for permissions, tick every box.

**3. Create the bucket**

Bucket names are unique across all of Google Cloud, so choose your own.

```powershell
gcloud storage buckets create gs://YOUR_BUCKET_NAME --location=US --uniform-bucket-level-access
```

**4. Create the Document AI processor**

In the Google Cloud console: **Document AI > Processor gallery > Invoice Parser > Create processor**. Choose region **US**. Copy the processor **ID** from its details page.

**5. Fill in your settings**

```powershell
copy .env.example .env
```

Open `.env` and set your project ID, processor ID and bucket name. Each setting is explained in the file.

**6. Create the tables**

```powershell
python setup_bigquery.py
```

## Run

```powershell
python cli.py samples\invoice_001.pdf     # one invoice, end to end
python -m streamlit run app.py            # the web page, at http://localhost:8501
python reprocess.py                       # rebuild the tables from Cloud Storage
```

Stop the web page with Ctrl + C in the terminal.

## Adapt it to your needs

| You want to | Change |
|---|---|
| Use the EU region | Create the processor and bucket in the EU, then set `DOCAI_LOCATION=eu` and `BQ_LOCATION=EU` in `.env`. |
| Keep another field from the invoice, such as the purchase order number | Follow the four steps in the comment at the top of `invoice_ai/parse.py`. |
| Use a different dataset name | Set `BQ_DATASET` in `.env` and replace `invoice_ai.` in `sql/reports.sql`. |
| Allow a larger rounding difference in the totals check | Change `TOLERANCE` in `invoice_ai/parse.py`. |
| Change what counts as overdue, such as a grace period | Edit the `CASE` in `sql/invoice_status_view.sql` and run `python setup_bigquery.py`. |
| Read receipts or other documents | Create a different processor type and adjust the field names in `invoice_ai/parse.py`. The storage and loading code stays the same. |
| Add a report | Add a query to `sql/reports.sql`. The `invoice_status` view is the easiest starting point. |

After changing table columns, rebuild the tables as described in the comment above `TABLES` in `invoice_ai/store.py`.

## Security

- **No keys or passwords are in this repository, and none are needed.** The code uses Application Default Credentials, which `gcloud auth application-default login` stores in your user profile, outside the project folder.
- **Your settings stay local.** `.env` holds your project ID, processor ID and bucket name. It is listed in `.gitignore`, along with common credential file names.
- **Your data is private.** The bucket and dataset are created in your own project and are not public.
- **The samples are invented.** Do not commit real invoices to a public repository.

## Cost

Document AI charges per document processed, and each unique file is processed once. Cloud Storage and BigQuery usage at this size is negligible. Running all five samples costs well under a dollar. Check the current [Document AI pricing](https://cloud.google.com/document-ai/pricing) and set a budget alert on your project before you start.

## Limits

- Suppliers are matched on their cleaned-up name, so "Acme" and "Acme Ltd" count as two suppliers.
- There are no partial payments. An invoice is paid or it is not.
- The totals check trusts what Document AI read. A misread digit shows up as a failed check, but a person still has to look.
- Invoices with discounts or shipping lines may fail the check, because those amounts sit outside the line items.
- Invoices are processed one at a time. Large volumes would call for Document AI batch processing and loading rows in bulk.
