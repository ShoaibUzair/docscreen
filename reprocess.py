"""Rebuild the BigQuery tables from the files kept in GCS.

Every original invoice in raw/ is parsed and saved again. Document AI's
saved answers in extracted/ are reused, so this costs nothing in Document AI
charges. Use it after changing parse.py or the table layout.

    python reprocess.py
"""

from invoice_ai.config import get_settings
from invoice_ai.pipeline import process_invoice
from invoice_ai.storage import list_raw


def main() -> None:
    settings = get_settings()
    count = 0
    for file_name, file_bytes in list_raw(settings):
        result = process_invoice(file_bytes, file_name, settings)
        source = "saved answer" if result["reused_saved_answer"] else "NEW Document AI call"
        check = result["invoice"]["check"]["status"]
        print(f"{file_name:<40} {source:<22} check: {check}")
        count += 1
    print(f"\nReprocessed {count} invoice(s). Payment status was not touched.")


if __name__ == "__main__":
    main()
