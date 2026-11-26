"""Create the sample invoices in the samples folder.

Every company, person and number here is invented. Never commit real
invoices to a public repository.

Run with:  python make_samples.py
"""

import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

OUT = Path(__file__).parent / "samples"

INVOICES = [
    {
        "file": "invoice_001.pdf",
        "supplier": "Northfield Office Supplies (sample)",
        "supplier_address": "12 Example Street, Springfield",
        "customer": "Bluebird Trading Co (sample)",
        "invoice_id": "INV-1001",
        "date": "2026-11-05",
        "due_date": "2026-11-20",
        "currency": "USD",
        "symbol": "$",
        "tax_rate": 0.16,
        "items": [
            ("PAP-A4", "A4 paper, box of 5 reams", 10, 25.00),
            ("CHR-01", "Office chair, mesh back", 4, 200.00),
            ("LMP-07", "Desk lamp, LED", 12, 25.00),
        ],
    },
    {
        "file": "invoice_002.pdf",
        "supplier": "Harbor Coffee Roasters (sample)",
        "supplier_address": "8 Sample Quay, Port Example",
        "customer": "Corner Cafe (sample)",
        "invoice_id": "HCR-2291",
        "date": "2026-11-12",
        "due_date": "2026-12-12",
        "currency": "USD",
        "symbol": "$",
        "tax_rate": 0.0,
        "items": [
            ("ESP-1KG", "Espresso blend, 1 kg bag", 20, 18.50),
            ("DEC-1KG", "Decaf blend, 1 kg bag", 5, 19.75),
            ("FLT-100", "Paper filters, pack of 100", 8, 4.25),
            ("CUP-12", "Takeaway cups 12 oz, case of 500", 2, 46.00),
            ("SYR-VAN", "Vanilla syrup, 750 ml", 6, 7.90),
        ],
    },
    {
        "file": "invoice_003.pdf",
        "supplier": "Indus Print House (sample)",
        "supplier_address": "45 Demo Road, Lahore",
        "customer": "Sample Events Pvt Ltd",
        "invoice_id": "IPH/26/0457",
        "date": "2026-11-18",
        "due_date": "2026-12-18",
        "currency": "PKR",
        "symbol": "Rs ",
        "tax_rate": 0.16,
        "items": [
            ("", "Business cards, 1000 pcs", 3, 4500.00),
            ("", "Roll-up banner 3x6 ft", 2, 12500.00),
            ("", "A5 flyers, full colour, 5000 pcs", 1, 38000.00),
        ],
    },
    {
        # Same supplier as invoice_001, so the suppliers table shows one
        # supplier with two invoices.
        "file": "invoice_005.pdf",
        "supplier": "Northfield Office Supplies (sample)",
        "supplier_address": "12 Example Street, Springfield",
        "customer": "Bluebird Trading Co (sample)",
        "invoice_id": "INV-1017",
        "date": "2026-11-22",
        "due_date": "2026-12-22",
        "currency": "USD",
        "symbol": "$",
        "tax_rate": 0.16,
        "items": [
            ("TNR-BK", "Laser toner cartridge, black", 3, 62.00),
            ("PAP-A4", "A4 paper, box of 5 reams", 6, 25.00),
            ("STP-01", "Stapler, heavy duty", 2, 18.50),
            ("FLD-50", "Document folders, pack of 50", 4, 12.25),
        ],
    },
    {
        # The printed subtotal is deliberately wrong, so the check should fail.
        "file": "invoice_004_wrong_subtotal.pdf",
        "supplier": "Greenfield Hardware (sample)",
        "supplier_address": "3 Test Lane, Example City",
        "customer": "Maple Renovations (sample)",
        "invoice_id": "GH-88012",
        "date": "2026-11-20",
        "due_date": "2026-11-25",
        "currency": "USD",
        "symbol": "$",
        "tax_rate": 0.10,
        "subtotal_error": 40.00,
        "items": [
            ("DRL-18V", "Cordless drill 18V", 2, 129.00),
            ("SCR-BOX", "Wood screws, box of 200", 15, 6.40),
            ("PNT-5L", "Interior paint, white, 5 L", 6, 32.50),
            ("BRS-SET", "Paint brush set, 5 pcs", 4, 11.25),
        ],
    },
]


def money(symbol, value):
    return f"{symbol}{value:,.2f}"


def draw_invoice(spec):
    page = canvas.Canvas(str(OUT / spec["file"]), pagesize=A4)
    width, height = A4
    left, right = 20 * mm, width - 20 * mm
    symbol = spec["symbol"]

    page.setFont("Helvetica-Bold", 22)
    page.drawString(left, height - 25 * mm, "INVOICE")
    page.setFont("Helvetica-Bold", 12)
    page.drawRightString(right, height - 22 * mm, spec["supplier"])
    page.setFont("Helvetica", 10)
    page.drawRightString(right, height - 27 * mm, spec["supplier_address"])

    page.setFont("Helvetica", 10)
    y = height - 45 * mm
    for label, value in [
        ("Invoice number:", spec["invoice_id"]),
        ("Invoice date:", spec["date"]),
        ("Due date:", spec["due_date"]),
        ("Currency:", spec["currency"]),
        ("Bill to:", spec["customer"]),
    ]:
        page.setFont("Helvetica-Bold", 10)
        page.drawString(left, y, label)
        page.setFont("Helvetica", 10)
        page.drawString(left + 32 * mm, y, value)
        y -= 6 * mm

    y -= 6 * mm
    columns = [left, left + 26 * mm, left + 104 * mm, left + 128 * mm, right]
    page.setFillColor(colors.HexColor("#E8EEF4"))
    page.rect(left, y - 2 * mm, right - left, 7 * mm, stroke=0, fill=1)
    page.setFillColor(colors.black)
    page.setFont("Helvetica-Bold", 10)
    page.drawString(columns[0] + 1 * mm, y, "Item code")
    page.drawString(columns[1], y, "Description")
    page.drawRightString(columns[2] + 14 * mm, y, "Qty")
    page.drawRightString(columns[3] + 18 * mm, y, "Unit price")
    page.drawRightString(columns[4] - 1 * mm, y, "Amount")

    page.setFont("Helvetica", 10)
    subtotal = 0.0
    expected_items = []
    for code, description, quantity, unit_price in spec["items"]:
        y -= 8 * mm
        amount = round(quantity * unit_price, 2)
        subtotal += amount
        page.drawString(columns[0] + 1 * mm, y, code)
        page.drawString(columns[1], y, description)
        page.drawRightString(columns[2] + 14 * mm, y, str(quantity))
        page.drawRightString(columns[3] + 18 * mm, y, money(symbol, unit_price))
        page.drawRightString(columns[4] - 1 * mm, y, money(symbol, amount))
        page.line(left, y - 2.5 * mm, right, y - 2.5 * mm)
        expected_items.append(
            {"description": description, "quantity": quantity, "unit_price": unit_price, "amount": amount}
        )

    subtotal = round(subtotal, 2)
    printed_subtotal = round(subtotal + spec.get("subtotal_error", 0.0), 2)
    tax = round(printed_subtotal * spec["tax_rate"], 2)
    total = round(printed_subtotal + tax, 2)

    y -= 12 * mm
    rows = [("Subtotal", printed_subtotal)]
    if spec["tax_rate"]:
        rows.append((f"Sales tax ({spec['tax_rate']:.0%})", tax))
    rows.append(("Total", total))
    for label, value in rows:
        page.setFont("Helvetica-Bold" if label == "Total" else "Helvetica", 11 if label == "Total" else 10)
        page.drawRightString(columns[3] + 18 * mm, y, label)
        page.drawRightString(columns[4] - 1 * mm, y, money(symbol, value))
        y -= 7 * mm

    page.setFont("Helvetica-Oblique", 8)
    page.drawString(left, 15 * mm, "Sample document for a software demo. All names and amounts are invented.")
    page.save()

    return {
        "file": spec["file"],
        "invoice_id": spec["invoice_id"],
        "invoice_date": spec["date"],
        "due_date": spec["due_date"],
        "supplier_name": spec["supplier"],
        "customer_name": spec["customer"],
        "currency": spec["currency"],
        "line_items": expected_items,
        "line_items_sum": subtotal,
        "printed_subtotal": printed_subtotal,
        "tax": tax,
        "total": total,
        "expected_check": "MATCH" if printed_subtotal == subtotal else "MISMATCH",
    }


def main():
    OUT.mkdir(exist_ok=True)
    expected = [draw_invoice(spec) for spec in INVOICES]
    (OUT / "expected.json").write_text(json.dumps(expected, indent=2), encoding="utf-8")
    print(f"Wrote {len(expected)} invoices and expected.json to {OUT}")


if __name__ == "__main__":
    main()
