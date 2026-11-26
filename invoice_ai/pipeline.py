"""The whole flow for one invoice, in order.

    1. fingerprint the file            -> invoice_key
    2. keep the original in GCS        -> raw/
    3. get Document AI's answer        -> extracted/  (reused if already there)
    4. parse it into header + lines
    5. save to BigQuery

Step 3 is where the money is spent, so a file that was processed before
is never sent to Document AI a second time.
"""

from invoice_ai import extract, storage, store
from invoice_ai.parse import parse_invoice


def process_invoice(file_bytes: bytes, file_name: str, settings: dict, save: bool = True) -> dict:
    invoice_key = extract.invoice_key_for(file_bytes)
    gcs_uri = storage.upload_raw(file_bytes, file_name, invoice_key, settings)

    document = storage.load_extracted(invoice_key, settings)
    reused = document is not None
    if not reused:
        document = extract.extract_invoice(file_bytes, file_name, settings)
        storage.save_extracted(document, invoice_key, settings)

    invoice = parse_invoice(document)
    if save:
        store.save_invoice(invoice, invoice_key, file_name, gcs_uri, settings)

    return {
        "invoice_key": invoice_key,
        "gcs_uri": gcs_uri,
        "reused_saved_answer": reused,
        "invoice": invoice,
    }
