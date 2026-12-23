# Ledger specification

Amounts are ints of cents. Dates are `YYYY-MM-DD` strings.

- **S1** `parse_amount(text)`: surrounding whitespace is ignored. The text is an optional `-`, an integer part, and optionally `.` followed by one or two digits. The integer part is plain digits or digits with commas in groups of three (`1,234`). The integer part is required (`.5` is invalid). Anything else, including more than two decimals, raises `ValueError`. The sign applies to the whole amount: `-0.50` is -50 cents.
- **S2** `split_evenly(total, n)` returns `n` parts that add up to `total`. The parts differ by at most one cent, and the parts with the larger absolute value come first. This holds for negative totals too: `split_evenly(-10, 3) == [-4, -3, -3]`. `n < 1` raises `ValueError`.
- **S3** `Ledger.balance(account, as_of=None)` sums the account's entries. With `as_of`, entries dated on or before `as_of` (inclusive) count.
- **S4** `Ledger.statement(account)` lists entries ordered by date, entries on the same day in the order they were added, each with its running balance.
- **S5** `Ledger.transfer(src, dst, cents, day)` writes a debit on `src` and a credit on `dst`. `cents` must be a positive int, `src` and `dst` must be different accounts after normalisation, and both names and the date must be valid. If anything is invalid `ValueError` is raised and nothing is recorded: a transfer is all or nothing.
- **S6** `Ledger.monthly_totals(account)` maps `YYYY-MM` to the sum for that month, keys ascending.
- **S7** Account names are case-insensitive: stripped and lower-cased. An empty name raises `ValueError`.
