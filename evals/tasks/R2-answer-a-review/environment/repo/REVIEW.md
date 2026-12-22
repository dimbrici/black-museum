# Review of the ledger package

Four findings from the reviewer.

**F1. `parse_amount` loses the sign of amounts below one unit.** `parse_amount("-0.50")` returns 50, not -50, and `-0.05` comes back as +5. Amounts with a non-zero integer part are fine.

**F2. `split_evenly` hands the leftover cents to the wrong parts for negative totals.** `split_evenly(-10, 3)` gives `[-3, -3, -4]`. The part with the largest absolute value should be first, as it is for positive totals.

**F3. `Ledger.balance(..., as_of=...)` ignores entries on the `as_of` day.** The cut-off date is treated as exclusive, so the balance of an account on a given day does not match the last running balance of that day in the statement.

**F4. `Ledger.transfer` validates everything up front, which duplicates `add_entry`.** The checks on names, date and amount are copied from `add_entry`. Remove them and let `transfer` call `add_entry` twice, once for the debit and once for the credit; that is less code and one place to maintain.
