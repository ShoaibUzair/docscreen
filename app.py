"""The web page. It does two things:

    1. Upload an invoice   -> stored in GCS, read by Document AI, saved to BigQuery
    2. Mark paid / unpaid  -> adds a row to the payment_status table

Reporting (what is owed, what is overdue) is done in BigQuery, see sql/reports.sql.

Run it with:  python -m streamlit run app.py
"""

import pandas as pd
import streamlit as st

from invoice_ai.config import get_settings
from invoice_ai.extract import invoice_key_for
from invoice_ai.pipeline import process_invoice
from invoice_ai.store import list_invoices, mark_payment

st.set_page_config(page_title="DocScreen", page_icon="🧾", layout="wide")
st.title("DocScreen")
st.caption("Invoices in, itemized data out. Google Cloud Storage, Document AI and BigQuery.")

try:
    settings = get_settings()
except RuntimeError as error:
    st.error(str(error))
    st.stop()


def money(value, currency):
    return "-" if value is None else f"{value:,.2f} {currency or ''}".strip()


def show_invoice(result: dict, file_name: str) -> None:
    invoice = result["invoice"]
    header, check = invoice["header"], invoice["check"]
    currency = header["currency"]

    if result["reused_saved_answer"]:
        st.info("This file was read before, so the saved Document AI answer was reused at no cost.")
    st.caption(f"Stored at {result['gcs_uri']} and saved to BigQuery.")

    left, right = st.columns(2)
    left.markdown(f"**Supplier:** {header['supplier_name'] or '-'}")
    left.markdown(f"**Customer:** {header['customer_name'] or '-'}")
    right.markdown(f"**Invoice number:** {header['invoice_id'] or '-'}")
    right.markdown(f"**Invoice date:** {header['invoice_date'] or '-'} · **Due:** {header['due_date'] or '-'}")

    subtotal_box, tax_box, total_box = st.columns(3)
    subtotal_box.metric("Subtotal", money(header["subtotal"], currency))
    tax_box.metric("Tax", money(header["tax"], currency))
    total_box.metric("Total", money(header["total"], currency))

    if check["status"] == "MATCH":
        st.success(f"Line items add up to the {check['compared_to']} ({money(check['expected'], currency)}).")
    elif check["status"] == "MISMATCH":
        st.error(
            f"Line items add up to {money(check['line_items_sum'], currency)}, but the "
            f"{check['compared_to']} is {money(check['expected'], currency)}. "
            f"Difference: {money(check['difference'], currency)}. Check this invoice by hand."
        )
    else:
        st.warning("Totals could not be checked: no line amounts or no total was found.")

    st.subheader("Line items")
    if not invoice["line_items"]:
        st.warning("No line items were found on this invoice.")
        return
    table = pd.DataFrame(invoice["line_items"]).rename(
        columns={
            "line_number": "#",
            "description": "Description",
            "product_code": "Product code",
            "quantity": "Quantity",
            "unit_price": "Unit price",
            "amount": "Amount",
            "confidence": "Confidence",
        }
    )
    st.dataframe(table, hide_index=True)
    st.download_button(
        "Download line items as CSV",
        data=table.to_csv(index=False).encode("utf-8"),
        file_name=f"{file_name.rsplit('.', 1)[0]}_line_items.csv",
        mime="text/csv",
    )


upload_tab, payment_tab = st.tabs(["Upload invoice", "Mark paid / unpaid"])

with upload_tab:
    uploaded = st.file_uploader(
        "Invoice file (PDF, PNG, JPG or TIFF)", type=["pdf", "png", "jpg", "jpeg", "tif", "tiff"]
    )
    if uploaded is None:
        st.info("Choose an invoice to begin. Sample invoices are in the samples folder.")
    else:
        file_bytes = uploaded.getvalue()
        invoice_key = invoice_key_for(file_bytes)

        # Streamlit reruns this script on every click, so process each file only once.
        if st.session_state.get("invoice_key") != invoice_key:
            with st.spinner("Storing, reading and saving the invoice..."):
                try:
                    st.session_state["result"] = process_invoice(file_bytes, uploaded.name, settings)
                    st.session_state["invoice_key"] = invoice_key
                except Exception as error:
                    st.session_state.pop("invoice_key", None)
                    st.error(f"This invoice could not be processed: {error}")

        if st.session_state.get("invoice_key") == invoice_key:
            show_invoice(st.session_state["result"], uploaded.name)

with payment_tab:
    try:
        invoices = list_invoices(settings)
    except Exception as error:
        invoices = []
        st.error(f"Could not read invoices from BigQuery: {error}")

    if not invoices:
        st.info("No invoices saved yet. Upload one first.")
    else:
        by_key = {row["invoice_key"]: row for row in invoices}

        def label(invoice_key):
            row = by_key[invoice_key]
            total = float(row["total"]) if row["total"] is not None else None
            return (
                f"{row['invoice_id'] or invoice_key}  ·  {row['supplier_name'] or 'Unknown supplier'}"
                f"  ·  {money(total, row['currency'])}  ·  {row['payment_status']}"
            )

        chosen_key = st.selectbox("Invoice", list(by_key), format_func=label)
        chosen = by_key[chosen_key]
        st.write(f"Due date: {chosen['due_date'] or '-'} · Current status: **{chosen['payment_status']}**")

        paid_col, unpaid_col = st.columns(2)
        new_status = None
        if paid_col.button("Mark paid", disabled=chosen["payment_status"] == "PAID"):
            new_status = "PAID"
        if unpaid_col.button("Mark unpaid", disabled=chosen["payment_status"] != "PAID"):
            new_status = "UNPAID"

        if new_status:
            try:
                mark_payment(chosen_key, new_status, settings)
                updated = True
            except Exception as error:
                updated = False
                st.error(f"Could not update the status: {error}")
            if updated:
                st.rerun()  # reload the list so the new status shows

        st.caption("For reports on what is owed or overdue, run the queries in sql/reports.sql in BigQuery.")
