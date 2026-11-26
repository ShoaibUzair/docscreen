"""Step 2: turn the raw Document AI result into a clean invoice.

Document AI returns a list of "entities". Each entity has a type
(for example "total_amount"), the text it found on the page, a confidence
score, and sometimes a cleaned-up value. A line item is an entity of type
"line_item" whose "properties" are its columns (description, quantity, ...).

This file has no Google imports. It only works on dictionaries, which is
why it can be tested without calling the API.
"""

import hashlib
import re

# --- What to keep from the invoice ----------------------------------------
# Left side: the name we use.  Right side: the Document AI entity type.
#
# TO ADD A FIELD (for example the purchase order number):
#   1. add  "purchase_order": "purchase_order"  to TEXT_FIELDS below
#   2. add  ("purchase_order", "STRING")  to the "invoices" table in store.py
#   3. add  "purchase_order": header["purchase_order"]  to invoice_row in store.py
#   4. delete the dataset, run setup_bigquery.py, then reprocess.py
# The Invoice Parser's full field list is in Google's Document AI docs.
TEXT_FIELDS = {
    "invoice_id": "invoice_id",
    "supplier_name": "supplier_name",
    "supplier_address": "supplier_address",
    "supplier_tax_id": "supplier_tax_id",
    "customer_name": "receiver_name",
}
DATE_FIELDS = {
    "invoice_date": "invoice_date",
    "due_date": "due_date",
}
MONEY_FIELDS = {
    "subtotal": "net_amount",
    "tax": "total_tax_amount",
    "total": "total_amount",
}

# Line amounts must add up to the subtotal within one cent.
# Raise this if your invoices round each line differently.
TOLERANCE = 0.01


def to_number(text):
    """Turn text like '$1,250.00', '1.250,00' or '(45.10)' into a number."""
    if text is None:
        return None
    cleaned = re.sub(r"[^\d,.\-()]", "", str(text))
    if not re.search(r"\d", cleaned):
        return None
    negative = cleaned.startswith("-") or cleaned.startswith("(")
    cleaned = cleaned.strip("-()")

    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            # European style: 1.250,00
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            # US style: 1,250.00
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        last_part = cleaned.split(",")[-1]
        if len(last_part) == 3:
            cleaned = cleaned.replace(",", "")  # 1,250 means 1250
        else:
            cleaned = cleaned.replace(",", ".")  # 12,50 means 12.50

    try:
        value = float(cleaned)
    except ValueError:
        return None
    return round(-value if negative else value, 2)


def money_value(entity):
    """Read an amount, preferring Document AI's cleaned value over raw text."""
    if entity is None:
        return None
    money = (entity.get("normalized_value") or {}).get("money_value") or {}
    units = int(money.get("units") or 0)
    nanos = int(money.get("nanos") or 0)
    if units or nanos:
        return round(units + nanos / 1_000_000_000, 2)
    return to_number(entity.get("mention_text"))


def date_value(entity):
    """Return the date as YYYY-MM-DD, or None if Document AI did not clean it."""
    if entity is None:
        return None
    normalized = entity.get("normalized_value") or {}
    date = normalized.get("date_value") or {}
    if date.get("year") and date.get("month") and date.get("day"):
        return f"{int(date['year']):04d}-{int(date['month']):02d}-{int(date['day']):02d}"
    text = normalized.get("text") or ""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return text
    return None


def text_value(entity):
    if entity is None:
        return None
    text = (entity.get("mention_text") or "").strip()
    return " ".join(text.split()) or None


def clean_supplier_name(name):
    """'Northfield Office-Supplies, Ltd.' -> 'northfield office supplies ltd'."""
    cleaned = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower())
    return " ".join(cleaned.split())


def supplier_id_for(name):
    """The same supplier name always gives the same id.

    Matching is on the cleaned-up name only, so 'Acme' and 'Acme Ltd'
    count as two suppliers. That is a known limit of this project.
    """
    cleaned = clean_supplier_name(name)
    if not cleaned:
        return None
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:12]


def best_entity(entities, entity_type):
    """If a field was found more than once, keep the most confident one."""
    matches = [e for e in entities if type_of(e) == entity_type]
    if not matches:
        return None
    return max(matches, key=lambda e: e.get("confidence") or 0)


def type_of(entity):
    # The Python library names this key "type_" because "type" is a Python word.
    return entity.get("type_") or entity.get("type") or ""


def parse_line_item(entity, line_number):
    columns = {}
    for prop in entity.get("properties") or []:
        name = type_of(prop).split("/")[-1]  # "line_item/amount" -> "amount"
        columns[name] = prop
    return {
        "line_number": line_number,
        "description": text_value(columns.get("description")),
        "product_code": text_value(columns.get("product_code")),
        "quantity": to_number((columns.get("quantity") or {}).get("mention_text")),
        "unit_price": money_value(columns.get("unit_price")),
        "amount": money_value(columns.get("amount")),
        "confidence": round(entity.get("confidence") or 0, 3),
    }


def check_totals(line_items, subtotal, tax, total):
    """The one check in this project: do the line amounts add up?

    We compare against the subtotal when the invoice has one. If not, we use
    total minus tax, and if there is no tax either, the total.
    """
    amounts = [item["amount"] for item in line_items if item["amount"] is not None]
    if subtotal is not None:
        expected, compared_to = subtotal, "subtotal"
    elif total is not None and tax is not None:
        expected, compared_to = round(total - tax, 2), "total minus tax"
    elif total is not None:
        expected, compared_to = total, "total"
    else:
        expected, compared_to = None, None

    if not amounts or expected is None:
        return {
            "status": "NOT_CHECKED",
            "line_items_sum": round(sum(amounts), 2) if amounts else None,
            "expected": expected,
            "compared_to": compared_to,
            "difference": None,
        }

    line_items_sum = round(sum(amounts), 2)
    difference = round(line_items_sum - expected, 2)
    return {
        "status": "MATCH" if abs(difference) <= TOLERANCE else "MISMATCH",
        "line_items_sum": line_items_sum,
        "expected": expected,
        "compared_to": compared_to,
        "difference": difference,
    }


def parse_invoice(document: dict) -> dict:
    """Turn a Document AI result into {'header', 'line_items', 'check'}."""
    entities = document.get("entities") or []

    header = {}
    for field, source in TEXT_FIELDS.items():
        header[field] = text_value(best_entity(entities, source))
    for field, source in DATE_FIELDS.items():
        header[field] = date_value(best_entity(entities, source))
    header["supplier_id"] = supplier_id_for(header["supplier_name"])
    for field, source in MONEY_FIELDS.items():
        header[field] = money_value(best_entity(entities, source))

    currency = best_entity(entities, "currency")
    header["currency"] = (
        ((currency or {}).get("normalized_value") or {}).get("text")
        or text_value(currency)
    )

    line_items = [
        parse_line_item(entity, number)
        for number, entity in enumerate(
            [e for e in entities if type_of(e) == "line_item"], start=1
        )
    ]

    check = check_totals(line_items, header["subtotal"], header["tax"], header["total"])
    return {"header": header, "line_items": line_items, "check": check}
