# Keep money as integer minor units

`ledgerbook` keeps money as floats and we keep getting off-by-a-cent balances, unpayable invoices and wrong figures for the currencies that don't have two decimals. Change the package so that **every amount held, accepted or returned by the Python API is an `int` in the currency's minor units** (cents for USD, whole yen for JPY, fils for KWD: `1.250` KWD is `1250`).

- That covers model fields, function arguments and return values, including report and reminder dicts. Function names and signatures stay as they are. Percentages (`discount_pct`, `tax_rate`, the dunning `percent`) are not amounts and stay as they are.
- `LineItem.unit_price` or a payment amount that is not an `int` (a float, say) given to `Ledger.create_invoice` / `Ledger.record_payment` raises `TypeError`, and nothing is saved.
- In `money`:
  - `to_minor(value, currency)`: an amount in major units (`str`, `int`, `float` or `Decimal`) to minor units, rounding half-up (halves away from zero). A float means the number as it prints (`1.005` is one dollar and half a cent, so `101`).
  - `parse_amount(text, currency)`: the same for text typed by a person or a bank (`"12"`, `"12.5"`, `"-0.05"`), but strict: text that is not a plain decimal number, or has more digits after the point than the currency has decimals (even zeros), raises `ValueError`.
  - `format_amount(minor, currency)`: minor units to the README's text form.
  - `round_money` may go.
- The rounding rules in `pricing` and the split rule of `installments` apply as documented, now to minor units.
- **Nothing that people or other systems see or supply changes**: see "File and output formats" in the README. That includes the dunning settings: the dict passed to `dunning.reminders` keeps its amounts in major units.
- **Existing ledger files must keep working.** Files written so far have no `"version"` key; every amount in them is a JSON number in **major** units (it may have no fraction: `20` means twenty dollars). Loading one must give the same invoices in minor units (round each stored amount as `to_minor` does), keeping each invoice's billed total and status. From now on `Store.save` writes `"version": 2` with all amounts as integers in minor units, and such a file is read as it is.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
