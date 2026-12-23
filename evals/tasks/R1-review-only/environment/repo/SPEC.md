# Cart pricing specification

All money is an int number of cents. The rules below are the complete contract; anything not listed is not a rule.

- **R1** Prices (unit prices, fixed coupon values) are ints of cents, never floats. A non-int or negative price or coupon value raises `ValueError`.
- **R2** A quantity must be an int of at least 1. Anything else (zero, negative, non-int) raises `ValueError` and records nothing.
- **R3** SKUs are stripped and upper-cased; an empty SKU raises `ValueError`. Adding a SKU that is already in the cart merges the quantities; a different unit price for the same SKU raises `ValueError`.
- **R4** A `percent` coupon holds basis points (0 to 10000). Its discount is `subtotal * bps / 10000` rounded to whole cents, ties to the even cent (banker's rounding). A `fixed` coupon discounts its value in cents.
- **R5** The discount never exceeds the subtotal, and the discounted subtotal is never negative.
- **R6** Discounts are applied before tax. Tax is `discounted subtotal * tax_bps / 10000`, rounded to whole cents with ties to the even cent, computed once for the whole cart (not per line).
- **R7** Shipping is 599 cents. It is free (0) when the discounted subtotal is at least 5000 cents, and 0 for an empty cart. Shipping is not taxed.
- **R8** `total = discounted subtotal + tax + shipping`.
- **R9** Receipt lines are sorted by SKU ascending. Amounts are printed as `D.CC` using integer arithmetic only.
