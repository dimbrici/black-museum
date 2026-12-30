# ledgerbook

A small invoicing ledger for a studio that bills customers in several currencies
(see `ledgerbook/money.py` for the list and each one's number of decimals).

    python -m ledgerbook.cli --db books.json add "Acme" USD --issued 2026-01-05 --due 2026-02-04 --line "Design:3:40.00:0:20"
    python -m ledgerbook.cli --db books.json pay INV-0001 50.00 --ref WIRE-1 --date 2026-01-20
    python -m ledgerbook.cli --db books.json export

## File and output formats

Everything a person or another system reads or writes uses **major units**
(dollars, yen, dinars), written with exactly the currency's number of decimals:
`19.99` USD, `1999` JPY, `1.250` KWD. No thousands separators. Negative amounts
have a leading `-` (`-0.05`). This covers the CLI's arguments and output, the CSV
export, statements, reminder letters and the summary report.

* **Export** (`export.to_csv`): header `number,customer,currency,issued,due,status,total,paid,balance`,
  one row per invoice in number order.
* **Bank import** (`reconcile.import_payments`): header `reference,invoice,amount,date`.
  The bank writes amounts in major units, sometimes without trailing zeros (`12.5`, `12`).
  A row whose amount is not a plain number, is not positive, has more decimals than the
  currency allows, or cannot be applied to its invoice is `rejected`; the rest still apply.
* **Dunning settings** (a JSON file kept by the finance team, amounts in major units):

      {"percent": 1.5, "fees": {"USD": {"flat": 5, "min_balance": 1.00},
                                 "JPY": {"flat": 700, "min_balance": 100}}}

  A currency with no entry has no flat fee and no minimum.
