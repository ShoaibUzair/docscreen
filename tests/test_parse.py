"""Tests for the parser. They need no Google account and cost nothing.

Run with:  python -m pytest
"""

from invoice_ai.parse import check_totals, clean_supplier_name, parse_invoice, supplier_id_for, to_number


def entity(kind, text, confidence=0.95, normalized=None, properties=None):
    """Build one fake Document AI entity."""
    return {
        "type_": kind,
        "mention_text": text,
        "confidence": confidence,
        "normalized_value": normalized or {},
        "properties": properties or [],
    }


def line(description, quantity, unit_price, amount, code=None):
    properties = [
        entity("line_item/description", description),
        entity("line_item/quantity", quantity),
        entity("line_item/unit_price", unit_price),
        entity("line_item/amount", amount),
    ]
    if code:
        properties.append(entity("line_item/product_code", code))
    return entity("line_item", f"{description} {quantity} {unit_price} {amount}", properties=properties)


def sample_document(subtotal="$1,350.00", total="$1,566.00"):
    return {
        "entities": [
            entity("invoice_id", "INV-1001"),
            entity("invoice_date", "5 Nov 2026", normalized={"date_value": {"year": 2026, "month": 11, "day": 5}}),
            entity("due_date", "20 Nov 2026", normalized={"date_value": {"year": 2026, "month": 11, "day": 20}}),
            entity("supplier_name", "Northfield  Office\nSupplies"),
            entity("supplier_address", "12 Example Street, Springfield"),
            entity("receiver_name", "Example Trading Co"),
            entity("currency", "$", normalized={"text": "USD"}),
            entity("net_amount", subtotal),
            entity("total_tax_amount", "$216.00"),
            entity("total_amount", total),
            line("A4 paper, box of 5 reams", "10", "$25.00", "$250.00", code="PAP-A4"),
            line("Office chair", "4", "$200.00", "$800.00"),
            line("Desk lamp", "12", "$25.00", "$300.00"),
        ]
    }


# --- to_number -------------------------------------------------------------

def test_number_with_currency_symbol_and_thousands():
    assert to_number("$1,250.00") == 1250.00


def test_number_european_style():
    assert to_number("1.250,50") == 1250.50


def test_number_comma_as_decimal():
    assert to_number("12,50") == 12.50


def test_number_comma_as_thousands():
    assert to_number("Rs 45,000") == 45000.00


def test_number_negative_in_brackets():
    assert to_number("(45.10)") == -45.10


def test_number_from_empty_or_text_is_none():
    assert to_number("") is None
    assert to_number("n/a") is None
    assert to_number(None) is None


# --- parse_invoice ---------------------------------------------------------

def test_header_fields():
    header = parse_invoice(sample_document())["header"]
    assert header["invoice_id"] == "INV-1001"
    assert header["invoice_date"] == "2026-11-05"
    assert header["due_date"] == "2026-11-20"
    assert header["supplier_address"] == "12 Example Street, Springfield"
    assert header["supplier_tax_id"] is None
    assert header["supplier_name"] == "Northfield Office Supplies"  # extra spaces removed
    assert header["customer_name"] == "Example Trading Co"
    assert header["currency"] == "USD"
    assert header["subtotal"] == 1350.00
    assert header["tax"] == 216.00
    assert header["total"] == 1566.00


def test_line_items():
    items = parse_invoice(sample_document())["line_items"]
    assert len(items) == 3
    assert items[0] == {
        "line_number": 1,
        "description": "A4 paper, box of 5 reams",
        "product_code": "PAP-A4",
        "quantity": 10.0,
        "unit_price": 25.00,
        "amount": 250.00,
        "confidence": 0.95,
    }
    assert items[1]["product_code"] is None


def test_cleaned_money_value_is_preferred_over_text():
    document = {
        "entities": [
            entity(
                "total_amount",
                "1.566,00",
                normalized={"money_value": {"units": "1566", "nanos": 500000000, "currency_code": "USD"}},
            )
        ]
    }
    assert parse_invoice(document)["header"]["total"] == 1566.50


def test_most_confident_value_wins_when_field_found_twice():
    document = {
        "entities": [
            entity("invoice_id", "PO-77", confidence=0.40),
            entity("invoice_id", "INV-1001", confidence=0.97),
        ]
    }
    assert parse_invoice(document)["header"]["invoice_id"] == "INV-1001"


def test_date_left_empty_when_not_cleaned():
    document = {"entities": [entity("invoice_date", "sometime in November")]}
    assert parse_invoice(document)["header"]["invoice_date"] is None


def test_empty_document_does_not_crash():
    invoice = parse_invoice({})
    assert invoice["line_items"] == []
    assert invoice["check"]["status"] == "NOT_CHECKED"


# --- the totals check ------------------------------------------------------

def test_check_passes_when_lines_add_up_to_subtotal():
    check = parse_invoice(sample_document())["check"]
    assert check["status"] == "MATCH"
    assert check["compared_to"] == "subtotal"
    assert check["line_items_sum"] == 1350.00


def test_check_fails_when_subtotal_is_wrong():
    check = parse_invoice(sample_document(subtotal="$1,400.00"))["check"]
    assert check["status"] == "MISMATCH"
    assert check["difference"] == -50.00


def test_check_uses_total_minus_tax_when_no_subtotal():
    items = [{"amount": 100.00}, {"amount": 50.00}]
    check = check_totals(items, subtotal=None, tax=24.00, total=174.00)
    assert check["status"] == "MATCH"
    assert check["compared_to"] == "total minus tax"


def test_check_uses_total_when_no_subtotal_or_tax():
    check = check_totals([{"amount": 100.00}], subtotal=None, tax=None, total=100.00)
    assert check["status"] == "MATCH"
    assert check["compared_to"] == "total"


def test_check_allows_one_cent_of_rounding():
    check = check_totals([{"amount": 33.33}, {"amount": 33.33}, {"amount": 33.33}], 100.00, None, None)
    assert check["status"] == "MATCH"


def test_check_skipped_without_line_amounts():
    check = check_totals([{"amount": None}], subtotal=100.00, tax=None, total=None)
    assert check["status"] == "NOT_CHECKED"


# --- suppliers -------------------------------------------------------------

def test_supplier_name_is_cleaned_before_matching():
    assert clean_supplier_name("Northfield Office-Supplies, LTD.") == "northfield office supplies ltd"


def test_same_supplier_written_differently_gets_same_id():
    assert supplier_id_for("Northfield Office Supplies") == supplier_id_for("NORTHFIELD  office supplies.")


def test_different_suppliers_get_different_ids():
    assert supplier_id_for("Northfield Office Supplies") != supplier_id_for("Harbor Coffee Roasters")


def test_missing_supplier_has_no_id():
    assert supplier_id_for(None) is None
    assert supplier_id_for("  ") is None


def test_invoice_carries_its_supplier_id():
    header = parse_invoice(sample_document())["header"]
    assert header["supplier_id"] == supplier_id_for("Northfield Office Supplies")
