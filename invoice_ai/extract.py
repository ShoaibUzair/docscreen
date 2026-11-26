"""Step 1: send an invoice file to Document AI and get the raw result back.

This is the only file that talks to Document AI. It uses Google's pretrained
Invoice Parser, so there is no model training in this project.
"""

import hashlib
from pathlib import Path

# File types the Invoice Parser accepts. Add more here if Google adds them.
MIME_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}


def mime_type_for(file_name: str) -> str:
    """Work out the file type from the file extension."""
    extension = Path(file_name).suffix.lower()
    if extension not in MIME_TYPES:
        raise ValueError(
            f"Unsupported file type '{extension}'. Use PDF, PNG, JPG or TIFF."
        )
    return MIME_TYPES[extension]


def invoice_key_for(file_bytes: bytes) -> str:
    """A short fingerprint of the file content.

    The same file always gives the same key, so saving the same invoice
    twice replaces the old rows instead of creating duplicates.
    """
    return hashlib.sha256(file_bytes).hexdigest()[:16]


def extract_invoice(file_bytes: bytes, file_name: str, settings: dict) -> dict:
    """Call the Invoice Parser and return its answer as a plain dictionary."""
    # Imported here so the parser and its tests work without this library.
    from google.api_core.client_options import ClientOptions
    from google.cloud import documentai

    # The API address depends on the processor's region ("us" or "eu").
    location = settings["docai_location"]
    client = documentai.DocumentProcessorServiceClient(
        client_options=ClientOptions(
            api_endpoint=f"{location}-documentai.googleapis.com"
        )
    )
    processor_name = client.processor_path(
        settings["project"], location, settings["processor_id"]
    )
    request = documentai.ProcessRequest(
        name=processor_name,
        raw_document=documentai.RawDocument(
            content=file_bytes, mime_type=mime_type_for(file_name)
        ),
    )
    # This is the billed call. It handles one document of up to 15 pages.
    # For longer documents or large volumes, use Document AI batch processing.
    result = client.process_document(request=request)
    return documentai.Document.to_dict(result.document)
