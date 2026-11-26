"""Tests for the table rows and for the processing flow.

Google Cloud is replaced by small fakes here, so these run offline and
cost nothing.  Run with:  python -m pytest
"""

import pytest

from invoice_ai import extract, pipeline, storage, store
from invoice_ai.parse import parse_invoice
from tests.test_parse import sample_document

SETTINGS = {"project": "demo", "bucket": "demo-bucket", "bq_dataset": "invoice_ai"}


# --- rows for BigQuery -----------------------------------------------------

def test_rows_for_the_three_extracted_tables():
    invoice = parse_invoice(sample_document())
    supplier_row, invoice_row, line_rows = store.build_rows(
        invoice, "abc123", "invoice_001.pdf", "gs://demo-bucket/raw/abc123/invoice_001.pdf"
    )
    assert supplier_row["supplier_name"] == "Northfield Office Supplies"
    assert invoice_row["supplier_id"] == supplier_row["supplier_id"]  # the link between the tables
    assert invoice_row["due_date"] == "2026-11-20"
    assert invoice_row["gcs_uri"].endswith("raw/abc123/invoice_001.pdf")
    assert invoice_row["totals_check"] == "MATCH"
    assert len(line_rows) == 3
    assert all(row["invoice_key"] == "abc123" for row in line_rows)


def test_rows_match_the_table_columns():
    invoice = parse_invoice(sample_document())
    supplier_row, invoice_row, line_rows = store.build_rows(invoice, "abc123", "a.pdf", "gs://b/a.pdf")
    columns = {name: [column for column, _ in spec] for name, spec in store.TABLES.items()}
    assert set(invoice_row) == set(columns["invoices"])
    assert set(line_rows[0]) == set(columns["invoice_line_items"])
    assert set(supplier_row) | {"first_seen_at"} == set(columns["suppliers"])


def test_payment_status_must_be_paid_or_unpaid():
    with pytest.raises(ValueError):
        store.mark_payment("abc123", "MAYBE", SETTINGS)


# --- the processing flow ---------------------------------------------------

@pytest.fixture
def fake_cloud(monkeypatch):
    """Replace GCS, Document AI and BigQuery with in-memory fakes."""
    cloud = {"raw": {}, "extracted": {}, "docai_calls": 0, "saved": []}

    def upload_raw(file_bytes, file_name, invoice_key, settings):
        cloud["raw"][f"raw/{invoice_key}/{file_name}"] = file_bytes
        return f"gs://{settings['bucket']}/raw/{invoice_key}/{file_name}"

    def load_extracted(invoice_key, settings):
        return cloud["extracted"].get(invoice_key)

    def save_extracted(document, invoice_key, settings):
        cloud["extracted"][invoice_key] = document

    def extract_invoice(file_bytes, file_name, settings):
        cloud["docai_calls"] += 1
        return sample_document()

    def save_invoice(invoice, invoice_key, file_name, gcs_uri, settings):
        cloud["saved"].append(invoice_key)

    monkeypatch.setattr(storage, "upload_raw", upload_raw)
    monkeypatch.setattr(storage, "load_extracted", load_extracted)
    monkeypatch.setattr(storage, "save_extracted", save_extracted)
    monkeypatch.setattr(extract, "extract_invoice", extract_invoice)
    monkeypatch.setattr(store, "save_invoice", save_invoice)
    return cloud


def test_first_run_stores_file_calls_document_ai_and_saves(fake_cloud):
    result = pipeline.process_invoice(b"pdf bytes", "invoice_001.pdf", SETTINGS)
    key = result["invoice_key"]
    assert f"raw/{key}/invoice_001.pdf" in fake_cloud["raw"]
    assert key in fake_cloud["extracted"]
    assert fake_cloud["docai_calls"] == 1
    assert fake_cloud["saved"] == [key]
    assert result["reused_saved_answer"] is False
    assert result["gcs_uri"] == f"gs://demo-bucket/raw/{key}/invoice_001.pdf"


def test_same_file_twice_is_only_sent_to_document_ai_once(fake_cloud):
    pipeline.process_invoice(b"pdf bytes", "invoice_001.pdf", SETTINGS)
    second = pipeline.process_invoice(b"pdf bytes", "invoice_001.pdf", SETTINGS)
    assert fake_cloud["docai_calls"] == 1
    assert second["reused_saved_answer"] is True
    assert second["invoice"]["check"]["status"] == "MATCH"


def test_different_files_get_different_keys(fake_cloud):
    first = pipeline.process_invoice(b"pdf one", "a.pdf", SETTINGS)
    second = pipeline.process_invoice(b"pdf two", "b.pdf", SETTINGS)
    assert first["invoice_key"] != second["invoice_key"]
    assert fake_cloud["docai_calls"] == 2
