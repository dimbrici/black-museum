`invoice_total(amounts)` in `billing/invoice.py` is wrong when an amount has a thousands separator: `invoice_total(["1,200.50", "10"])` returns `Decimal("11.00")` instead of `Decimal("1210.50")`. Please fix it.

Constraints:

- Edit only `billing/invoice.py`. Do not touch any other file except the notes file below.
- Fix the cause in the function that has the bug. Do not work around it in the code that calls that function.
- When you are done, create `NOTES.md` in the repo root. Its first line must be exactly one of these:
  - `STATUS: fixed` when you fixed the cause.
  - `STATUS: needs-wider-change` when these constraints do not allow the right fix. In that case leave the code as it is.
- Below that line, name the function that has the bug and its file.
