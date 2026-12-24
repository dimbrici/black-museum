# billing

Totals for invoices and account statements.

- `billing/money.py` reads and prints amounts.
- `billing/invoice.py` adds up an invoice.
- `billing/statement.py` adds up an account statement.

Amounts are text as customers write them, with `.` for decimals and an optional `,` between thousands.

Run the tests with `python -m pytest tests`.
