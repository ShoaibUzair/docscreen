"""Process one invoice from the command line.

    python cli.py samples\\invoice_001.pdf

The file is stored in GCS, read by Document AI (or its saved answer is
reused), parsed, checked and saved to BigQuery. The result is printed.
"""

import argparse
from pathlib import Path

from invoice_ai.config import get_settings
from invoice_ai.pipeline import process_invoice


def show(value):
    return "-" if value is None else str(value)


def print_invoice(invoice: dict) -> None:
    header, check = invoice["header"], invoice["check"]
    print(f"Invoice   {show(header['invoice_id'])}   dated {show(header['invoice_date'])}   due {show(header['due_date'])}")
    print(f"Supplier  {show(header['supplier_name'])}")
    print(f"Customer  {show(header['customer_name'])}")
    print()
    print(f"{'#':<3} {'Description':<38} {'Qty':>7} {'Unit price':>11} {'Amount':>11}")
    for item in invoice["line_items"]:
        description = show(item["description"])[:38]
        print(
            f"{item['line_number']:<3} {description:<38} {show(item['quantity']):>7} "
            f"{show(item['unit_price']):>11} {show(item['amount']):>11}"
        )
    print()
    currency = header["currency"] or ""
    print(f"Subtotal  {show(header['subtotal'])} {currency}")
    print(f"Tax       {show(header['tax'])} {currency}")
    print(f"Total     {show(header['total'])} {currency}")
    print()
    if check["status"] == "MATCH":
        print(f"CHECK PASSED: line items add up to the {check['compared_to']} ({check['expected']}).")
    elif check["status"] == "MISMATCH":
        print(
            f"CHECK FAILED: line items add up to {check['line_items_sum']} but the "
            f"{check['compared_to']} is {check['expected']} (difference {check['difference']})."
        )
    else:
        print("CHECK SKIPPED: no line amounts or no total was found on this invoice.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Process one invoice end to end.")
    parser.add_argument("file", help="Invoice file: PDF, PNG, JPG or TIFF")
    args = parser.parse_args()

    settings = get_settings()
    path = Path(args.file)
    result = process_invoice(path.read_bytes(), path.name, settings)

    print_invoice(result["invoice"])
    print()
    print(f"Original file   {result['gcs_uri']}")
    if result["reused_saved_answer"]:
        print("Document AI     not called: this file was read before, saved answer reused")
    else:
        print("Document AI     called, answer saved to GCS")
    print(f"BigQuery        saved to {settings['project']}.{settings['bq_dataset']}")


if __name__ == "__main__":
    main()
