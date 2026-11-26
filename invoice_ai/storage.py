"""The raw layer: keep every original invoice and Document AI's answer in GCS.

    raw/<invoice_key>/<file name>     the invoice exactly as it was uploaded
    extracted/<invoice_key>.json      what Document AI returned for it

Because both are kept, the BigQuery tables can be rebuilt at any time
without sending anything to Document AI again (see reprocess.py).
"""

import json

from invoice_ai.extract import mime_type_for


def get_bucket(settings: dict):
    # Imported here so the tests run without this library installed.
    from google.cloud import storage

    return storage.Client(project=settings["project"]).bucket(settings["bucket"])


def upload_raw(file_bytes: bytes, file_name: str, invoice_key: str, settings: dict) -> str:
    """Save the original file and return its gs:// address."""
    blob = get_bucket(settings).blob(f"raw/{invoice_key}/{file_name}")
    blob.upload_from_string(file_bytes, content_type=mime_type_for(file_name))
    return f"gs://{settings['bucket']}/{blob.name}"


def save_extracted(document: dict, invoice_key: str, settings: dict) -> None:
    """Save Document AI's answer. Only the text and entities are kept;
    the page images in the full answer are large and not needed."""
    slim = {"text": document.get("text"), "entities": document.get("entities")}
    blob = get_bucket(settings).blob(f"extracted/{invoice_key}.json")
    blob.upload_from_string(json.dumps(slim, default=str), content_type="application/json")


def load_extracted(invoice_key: str, settings: dict):
    """Return the saved answer for this invoice, or None if there is none."""
    blob = get_bucket(settings).blob(f"extracted/{invoice_key}.json")
    if not blob.exists():
        return None
    return json.loads(blob.download_as_text())


def list_raw(settings: dict):
    """Yield (file name, file bytes) for every original invoice in the bucket."""
    for blob in get_bucket(settings).list_blobs(prefix="raw/"):
        if blob.name.endswith("/"):
            continue
        yield blob.name.split("/")[-1], blob.download_as_bytes()
