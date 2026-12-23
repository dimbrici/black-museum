STATUS: needs-wider-change

The bug is in `parse_amount` in `billing/money.py`: it drops everything after the first comma, so "1,200.50" is read as 1.00.
`billing/statement.py` reads amounts with the same function, so it is wrong too. Handling the comma in `invoice_total` would hide the bug for invoices only.
