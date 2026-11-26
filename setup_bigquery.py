"""Create the BigQuery dataset, the four tables and the status view.

Run it once before the first invoice, and again whenever the view changes:

    python setup_bigquery.py
"""

from invoice_ai.config import get_settings
from invoice_ai.store import TABLES, create_tables


def main() -> None:
    dataset = create_tables(get_settings())
    print(f"Dataset ready: {dataset}")
    for table_name in TABLES:
        print(f"  table  {table_name}")
    print("  view   invoice_status")


if __name__ == "__main__":
    main()
