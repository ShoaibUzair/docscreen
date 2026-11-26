"""The data model in BigQuery.

    suppliers           one row per supplier
    invoices            one row per invoice, points to its supplier and its file in GCS
    invoice_line_items  one row per product line
    payment_status      one row per click on "Mark paid" / "Mark unpaid"
    invoice_status      a view: every invoice with its current PAID / UNPAID / OVERDUE status

Two rules keep the data clean:

1. Saving an invoice is safe to repeat. Its rows are deleted and loaded
   again, and a supplier is only inserted if it is new.
2. payment_status is append-only. Rows are added, never changed, and the
   latest row for an invoice is its current status. Saving an invoice
   again never touches this table, so a paid invoice stays paid.
"""

from datetime import datetime, timezone
from pathlib import Path

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"

# --- Table layouts ---------------------------------------------------------
# One entry per table: (column name, BigQuery type).
# If you add or rename a column here, the tables must be rebuilt:
#   bq rm -r -f -d YOUR_PROJECT:YOUR_DATASET   (deletes the dataset)
#   python setup_bigquery.py                   (creates it again)
#   python reprocess.py                        (reloads it from Cloud Storage)
# Note that deleting the dataset also deletes the payment_status history.
TABLES = {
    "suppliers": [
        ("supplier_id", "STRING"),
        ("supplier_name", "STRING"),
        ("supplier_address", "STRING"),
        ("supplier_tax_id", "STRING"),
        ("first_seen_at", "TIMESTAMP"),
    ],
    "invoices": [
        ("invoice_key", "STRING"),
        ("supplier_id", "STRING"),
        ("invoice_id", "STRING"),
        ("invoice_date", "DATE"),
        ("due_date", "DATE"),
        ("customer_name", "STRING"),
        ("currency", "STRING"),
        ("subtotal", "NUMERIC"),
        ("tax", "NUMERIC"),
        ("total", "NUMERIC"),
        ("line_items_sum", "NUMERIC"),
        ("totals_check", "STRING"),
        ("file_name", "STRING"),
        ("gcs_uri", "STRING"),
        ("processed_at", "TIMESTAMP"),
    ],
    "invoice_line_items": [
        ("invoice_key", "STRING"),
        ("line_number", "INTEGER"),
        ("description", "STRING"),
        ("product_code", "STRING"),
        ("quantity", "NUMERIC"),
        ("unit_price", "NUMERIC"),
        ("amount", "NUMERIC"),
        ("confidence", "FLOAT"),
    ],
    "payment_status": [
        ("invoice_key", "STRING"),
        ("status", "STRING"),
        ("changed_at", "TIMESTAMP"),
    ],
}

PAYMENT_STATUSES = ("PAID", "UNPAID")


def dataset_id(settings: dict) -> str:
    return f"{settings['project']}.{settings['bq_dataset']}"


def get_client(settings: dict):
    # Imported here so the tests run without this library installed.
    from google.cloud import bigquery

    return bigquery, bigquery.Client(project=settings["project"])


def build_rows(invoice: dict, invoice_key: str, file_name: str, gcs_uri: str):
    """Shape the parsed invoice into rows for the tables."""
    header, check = invoice["header"], invoice["check"]
    supplier_row = {
        "supplier_id": header["supplier_id"],
        "supplier_name": header["supplier_name"],
        "supplier_address": header["supplier_address"],
        "supplier_tax_id": header["supplier_tax_id"],
    }
    invoice_row = {
        "invoice_key": invoice_key,
        "supplier_id": header["supplier_id"],
        "invoice_id": header["invoice_id"],
        "invoice_date": header["invoice_date"],
        "due_date": header["due_date"],
        "customer_name": header["customer_name"],
        "currency": header["currency"],
        "subtotal": header["subtotal"],
        "tax": header["tax"],
        "total": header["total"],
        "line_items_sum": check["line_items_sum"],
        "totals_check": check["status"],
        "file_name": file_name,
        "gcs_uri": gcs_uri,
        "processed_at": datetime.now(timezone.utc).isoformat(),
    }
    line_rows = [{"invoice_key": invoice_key, **item} for item in invoice["line_items"]]
    return supplier_row, invoice_row, line_rows


def create_tables(settings: dict) -> str:
    """Create the dataset, the four tables and the view. Safe to run again."""
    bigquery, client = get_client(settings)
    dataset = bigquery.Dataset(dataset_id(settings))
    dataset.location = settings["bq_location"]
    client.create_dataset(dataset, exists_ok=True)

    for table_name, columns in TABLES.items():
        table_id = f"{dataset_id(settings)}.{table_name}"
        schema = [bigquery.SchemaField(name, kind) for name, kind in columns]
        table = client.create_table(bigquery.Table(table_id, schema=schema), exists_ok=True)

        existing = {field.name for field in table.schema}
        missing = [name for name, _ in columns if name not in existing]
        if missing:
            raise RuntimeError(
                f"Table {table_id} already exists with an older layout (missing: "
                f"{', '.join(missing)}). Delete the dataset and run this again:\n"
                f"  bq rm -r -f -d {settings['project']}:{settings['bq_dataset']}"
            )

    view_sql = (SQL_DIR / "invoice_status_view.sql").read_text(encoding="utf-8")
    client.query(view_sql.replace("{dataset}", dataset_id(settings))).result()
    return dataset_id(settings)


def save_invoice(invoice: dict, invoice_key: str, file_name: str, gcs_uri: str, settings: dict) -> None:
    """Write one invoice. Running it twice for the same file changes nothing."""
    bigquery, client = get_client(settings)
    dataset = dataset_id(settings)
    supplier_row, invoice_row, line_rows = build_rows(invoice, invoice_key, file_name, gcs_uri)

    # 1. Supplier: insert only if we have not seen this supplier before.
    if supplier_row["supplier_id"]:
        client.query(
            f"""
            MERGE `{dataset}.suppliers` AS target
            USING (
              SELECT @supplier_id AS supplier_id, @supplier_name AS supplier_name,
                     @supplier_address AS supplier_address, @supplier_tax_id AS supplier_tax_id
            ) AS incoming
            ON target.supplier_id = incoming.supplier_id
            WHEN NOT MATCHED THEN
              INSERT (supplier_id, supplier_name, supplier_address, supplier_tax_id, first_seen_at)
              VALUES (incoming.supplier_id, incoming.supplier_name, incoming.supplier_address,
                      incoming.supplier_tax_id, CURRENT_TIMESTAMP())
            """,
            job_config=bigquery.QueryJobConfig(
                query_parameters=[
                    bigquery.ScalarQueryParameter(name, "STRING", value)
                    for name, value in supplier_row.items()
                ]
            ),
        ).result()

    # 2. Invoice and its lines: remove any earlier copy, then load the new rows.
    key_parameter = bigquery.QueryJobConfig(
        query_parameters=[bigquery.ScalarQueryParameter("invoice_key", "STRING", invoice_key)]
    )
    for table_name, rows in (("invoices", [invoice_row]), ("invoice_line_items", line_rows)):
        table_id = f"{dataset}.{table_name}"
        client.query(
            f"DELETE FROM `{table_id}` WHERE invoice_key = @invoice_key", job_config=key_parameter
        ).result()
        if rows:
            schema = [bigquery.SchemaField(name, kind) for name, kind in TABLES[table_name]]
            client.load_table_from_json(
                rows, table_id, job_config=bigquery.LoadJobConfig(schema=schema)
            ).result()


def mark_payment(invoice_key: str, status: str, settings: dict) -> None:
    """Add one row saying this invoice is now PAID or UNPAID."""
    if status not in PAYMENT_STATUSES:
        raise ValueError(f"Status must be one of {PAYMENT_STATUSES}, not '{status}'.")
    bigquery, client = get_client(settings)
    client.query(
        f"""
        INSERT INTO `{dataset_id(settings)}.payment_status` (invoice_key, status, changed_at)
        VALUES (@invoice_key, @status, CURRENT_TIMESTAMP())
        """,
        job_config=bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("invoice_key", "STRING", invoice_key),
                bigquery.ScalarQueryParameter("status", "STRING", status),
            ]
        ),
    ).result()


def list_invoices(settings: dict) -> list:
    """Every saved invoice with its current payment status, newest first."""
    _, client = get_client(settings)
    rows = client.query(
        f"""
        SELECT invoice_key, invoice_id, supplier_name, invoice_date, due_date,
               currency, total, payment_status
        FROM `{dataset_id(settings)}.invoice_status`
        ORDER BY invoice_date DESC, invoice_id
        """
    ).result()
    return [dict(row) for row in rows]
